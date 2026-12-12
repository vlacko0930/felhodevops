from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl


class LinkCreateRequest(BaseModel):
    url: HttpUrl = Field(..., description="Target URL to shorten and check")


class LinkCreateResponse(BaseModel):
    code: str
    short_url: str
    target_url: str
    status: str


class LinkStatusResponse(BaseModel):
    code: str
    target_url: str
    status: str
    http_status: int | None = None
    title: str | None = None
    clicks: int
    last_error: str | None = None
    created_at: datetime
    checked_at: datetime | None = None


class HealthResponse(BaseModel):
    status: str
