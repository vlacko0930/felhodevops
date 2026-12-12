import pytest

from app.worker.worker import process_code


@pytest.mark.asyncio
async def test_link_create_process_redirect_flow(client, monkeypatch):
    # 1) Create link
    payload = {"url": "https://example.com/docs"}
    create_resp = await client.post("/api/links", json=payload)
    assert create_resp.status_code == 201
    data = create_resp.json()
    assert data["status"] == "pending"
    assert data["target_url"] == "https://example.com/docs"
    code = data["code"]
    assert len(code) >= 6
    assert data["short_url"].endswith(f"/{code}")

    # 2) Async processing (worker) - mock outbound HTTP check
    async def fake_check_url(url: str, timeout_seconds: int | None = None):
        assert url == "https://example.com/docs"
        return 200, "Example Docs"

    monkeypatch.setattr("app.worker.worker.check_url", fake_check_url)
    result = await process_code(code)
    assert result["status"] == "ok"
    assert result["http_status"] == 200
    assert result["title"] == "Example Docs"

    # 3) Status endpoint reflects processed result
    status_resp = await client.get(f"/api/links/{code}")
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert status["status"] == "ok"
    assert status["http_status"] == 200
    assert status["title"] == "Example Docs"
    assert status["clicks"] == 0
    assert status["checked_at"] is not None

    # 4) Redirect + click counting
    redirect_resp = await client.get(f"/{code}", follow_redirects=False)
    assert redirect_resp.status_code == 307
    assert redirect_resp.headers["location"] == "https://example.com/docs"

    status_after = await client.get(f"/api/links/{code}")
    assert status_after.status_code == 200
    assert status_after.json()["clicks"] == 1


@pytest.mark.asyncio
async def test_redirect_missing_returns_404(client):
    resp = await client.get("/nope1234", follow_redirects=False)
    assert resp.status_code == 404
