import asyncio
import logging
import secrets
import string
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.config import settings
from app.api.db import get_db, init_db
from app.api.logging_utils import configure_logging
from app.api.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_FLIGHT,
    HTTP_REQUESTS_TOTAL,
    LINKS_CREATED_TOTAL,
    render_metrics,
)
from app.api.models import Link
from app.api.queue import enqueue_link_check, get_redis
from app.api.schemas import HealthResponse, LinkCreateRequest, LinkCreateResponse, LinkStatusResponse

logger = logging.getLogger("linkpulse.api")


def generate_code(length: int = 8) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _short_url(code: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/{code}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging("linkpulse-api")
    skip_external = settings.app_env == "test"
    if not skip_external:
        last_err = None
        for _ in range(30):
            try:
                await init_db()
                last_err = None
                break
            except Exception as exc:  # pragma: no cover - startup resilience
                last_err = exc
                logger.warning("db_init_retry", extra={"error": str(exc)})
                await asyncio.sleep(1)
        if last_err:
            await init_db()
        app.state.redis = get_redis()
    else:
        # Test mode: redis/db are injected by fixtures
        app.state.redis = getattr(app.state, "redis", None)
    logger.info("api_started", extra={"env": settings.app_env})
    try:
        yield
    finally:
        redis = getattr(app.state, "redis", None)
        if redis is not None and not skip_external:
            try:
                await redis.aclose()
            except Exception:
                pass
        logger.info("api_stopped")


def create_app() -> FastAPI:
    app = FastAPI(title="LinkPulse API", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def observability_middleware(request: Request, call_next):
        request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        request.state.request_id = request_id
        start = time.perf_counter()
        HTTP_REQUESTS_IN_FLIGHT.inc()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        finally:
            duration = time.perf_counter() - start
            path = request.url.path
            route = request.scope.get("route")
            path_label = getattr(route, "path", path)
            HTTP_REQUESTS_TOTAL.labels(request.method, path_label, str(status_code)).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(request.method, path_label).observe(duration)
            HTTP_REQUESTS_IN_FLIGHT.dec()
            logger.info(
                "http_request",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "path_label": path_label,
                    "status_code": status_code,
                    "duration_ms": round(duration * 1000, 2),
                },
            )

    @app.get("/healthz", response_model=HealthResponse, tags=["system"])
    async def healthz() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/readyz", tags=["system"])
    async def readyz(request: Request, db: AsyncSession = Depends(get_db)):
        try:
            await db.execute(select(1))
        except Exception as exc:
            logger.error("readyz_db_failed", extra={"error": str(exc)})
            return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "db"})
        try:
            redis = request.app.state.redis
            pong = await redis.ping()
            if not pong:
                raise RuntimeError("redis ping returned false")
        except Exception as exc:
            logger.error("readyz_redis_failed", extra={"error": str(exc)})
            return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "redis"})
        return {"status": "ready"}

    @app.get("/metrics", tags=["system"])
    async def metrics() -> Response:
        payload, content_type = render_metrics()
        return Response(content=payload, media_type=content_type)

    async def _create_link(payload: LinkCreateRequest, db: AsyncSession, redis) -> LinkCreateResponse:
        target_url = str(payload.url)
        last_exc = None
        for _ in range(5):
            code = generate_code()
            link = Link(code=code, target_url=target_url, status="pending", clicks=0)
            db.add(link)
            try:
                await db.commit()
                await db.refresh(link)
                last_exc = None
                break
            except IntegrityError as exc:
                await db.rollback()
                last_exc = exc
        if last_exc:
            raise HTTPException(status_code=500, detail="Could not generate unique code")

        await enqueue_link_check(redis, link.code)
        LINKS_CREATED_TOTAL.inc()
        logger.info("link_created", extra={"code": link.code, "target_url": target_url})
        return LinkCreateResponse(code=link.code, short_url=_short_url(link.code), target_url=link.target_url, status=link.status)

    @app.post("/api/links", response_model=LinkCreateResponse, status_code=201, tags=["links"])
    async def create_link(payload: LinkCreateRequest, request: Request, db: AsyncSession = Depends(get_db)) -> LinkCreateResponse:
        return await _create_link(payload, db, request.app.state.redis)

    @app.post("/shorten", response_model=LinkCreateResponse, status_code=201, tags=["links"])
    async def shorten_alias(payload: LinkCreateRequest, request: Request, db: AsyncSession = Depends(get_db)) -> LinkCreateResponse:
        return await _create_link(payload, db, request.app.state.redis)

    @app.get("/api/links/{code}", response_model=LinkStatusResponse, tags=["links"])
    async def get_link_status(code: str, db: AsyncSession = Depends(get_db)) -> LinkStatusResponse:
        result = await db.execute(select(Link).where(Link.code == code))
        link = result.scalar_one_or_none()
        if not link:
            raise HTTPException(status_code=404, detail="Link not found")
        return LinkStatusResponse(
            code=link.code,
            target_url=link.target_url,
            status=link.status,
            http_status=link.http_status,
            title=link.title,
            clicks=link.clicks,
            last_error=link.last_error,
            created_at=link.created_at,
            checked_at=link.checked_at,
        )

    @app.get("/{code}", tags=["links"])
    async def redirect_link(code: str, db: AsyncSession = Depends(get_db)):
        result = await db.execute(select(Link).where(Link.code == code))
        link = result.scalar_one_or_none()
        if not link:
            raise HTTPException(status_code=404, detail="Link not found")

        await db.execute(update(Link).where(Link.id == link.id).values(clicks=Link.clicks + 1))
        await db.commit()
        logger.info("link_redirect", extra={"code": code, "target_url": link.target_url})
        return RedirectResponse(url=link.target_url, status_code=307)

    return app


app = create_app()
