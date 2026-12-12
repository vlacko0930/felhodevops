import pytest

from app.api.main import generate_code


def test_generate_code_length_and_charset():
    code = generate_code()
    assert len(code) == 8
    assert code.isalnum()

    code16 = generate_code(16)
    assert len(code16) == 16
    assert code16.isalnum()


def test_generate_code_unique_enough():
    codes = {generate_code() for _ in range(100)}
    assert len(codes) == 100


@pytest.mark.asyncio
async def test_healthz(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_metrics_endpoint(client):
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "http_requests_total" in resp.text
