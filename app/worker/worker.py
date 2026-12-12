import asyncio
import html
import logging
import re
import signal
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.api.config import settings
from app.api import db as dbmod
from app.api.db import init_db
from app.api.logging_utils import configure_logging
from app.api.metrics import LINK_CHECKS_TOTAL
from app.api.models import Link
from app.api.queue import dequeue_link_check, get_redis

logger = logging.getLogger("linkpulse.worker")
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def extract_title(html_text: str) -> str | None:
    match = TITLE_RE.search(html_text or "")
    if not match:
        return None
    title = html.unescape(match.group(1))
    title = re.sub(r"\s+", " ", title).strip()
    return title[:500] if title else None


async def check_url(url: str, timeout_seconds: int | None = None) -> tuple[int | None, str | None]:
    timeout = timeout_seconds or settings.worker_http_timeout_seconds
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
        resp = await client.get(url)
        content_type = resp.headers.get("content-type", "")
        title = None
        if "text/html" in content_type or "application/xhtml" in content_type or not content_type:
            # limit read size for safety
            text = resp.text[:200_000]
            title = extract_title(text)
        return resp.status_code, title


async def process_code(code: str, *, http_timeout: int | None = None, max_retries: int | None = None) -> dict:
    retries = settings.worker_max_retries if max_retries is None else max_retries
    timeout = settings.worker_http_timeout_seconds if http_timeout is None else http_timeout
    async with dbmod.SessionLocal() as session:
        result = await session.execute(select(Link).where(Link.code == code))
        link = result.scalar_one_or_none()
        if not link:
            logger.warning("worker_link_not_found", extra={"code": code})
            return {"code": code, "status": "missing"}

        last_error = None
        http_status = None
        title = None
        for attempt in range(retries + 1):
            try:
                http_status, title = await check_url(link.target_url, timeout_seconds=timeout)
                link.http_status = http_status
                link.title = title
                link.status = "ok" if 200 <= http_status < 400 else "failed"
                link.last_error = None if link.status == "ok" else f"Unexpected HTTP status: {http_status}"
                link.checked_at = datetime.now(timezone.utc)
                await session.commit()
                LINK_CHECKS_TOTAL.labels("ok" if link.status == "ok" else "failed").inc()
                logger.info(
                    "link_checked",
                    extra={
                        "code": code,
                        "target_url": link.target_url,
                        "http_status": http_status,
                        "status": link.status,
                        "attempt": attempt + 1,
                    },
                )
                return {"code": code, "status": link.status, "http_status": http_status, "title": title}
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "link_check_attempt_failed",
                    extra={"code": code, "attempt": attempt + 1, "error": last_error},
                )
                if attempt < retries:
                    await asyncio.sleep(0.5 * (attempt + 1))

        link.status = "failed"
        link.last_error = last_error[:1000] if last_error else "Unknown error"
        link.checked_at = datetime.now(timezone.utc)
        await session.commit()
        LINK_CHECKS_TOTAL.labels("failed").inc()
        logger.error("link_check_failed", extra={"code": code, "error": link.last_error})
        return {"code": code, "status": "failed", "error": link.last_error}


async def run_worker(stop_event: asyncio.Event | None = None) -> None:
    configure_logging("linkpulse-worker")
    await init_db()
    redis = get_redis()
    logger.info("worker_started", extra={"queue": settings.redis_queue_key})
    stop = stop_event or asyncio.Event()

    try:
        while not stop.is_set():
            try:
                item = await dequeue_link_check(redis, timeout_seconds=settings.worker_poll_timeout_seconds)
            except Exception as exc:
                logger.error("worker_dequeue_error", extra={"error": str(exc)})
                await asyncio.sleep(1)
                continue
            if not item:
                continue
            code = item.get("code")
            if not code:
                logger.warning("worker_invalid_payload", extra={"payload": item})
                continue
            await process_code(code)
    finally:
        await redis.aclose()
        logger.info("worker_stopped")


def main() -> None:
    stop_event = asyncio.Event()

    def _handle(*_args):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    asyncio.run(run_worker(stop_event=stop_event))


if __name__ == "__main__":
    main()
