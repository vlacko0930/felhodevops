import pytest

from app.worker.worker import extract_title


def test_extract_title_basic():
    html = "<html><head><title>Hello World</title></head><body></body></html>"
    assert extract_title(html) == "Hello World"


def test_extract_title_entities_and_whitespace():
    html = "<html><head><title>  Hello &amp;  World \n </title></head></html>"
    assert extract_title(html) == "Hello & World"


def test_extract_title_missing():
    assert extract_title("<html><body>No title</body></html>") is None


@pytest.mark.asyncio
async def test_process_code_missing_link(test_engine):
    # uses configured test DB; no link exists
    from app.worker.worker import process_code

    result = await process_code("doesnotexist")
    assert result["status"] == "missing"
