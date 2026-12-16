"""Stateless panel processing. Only the authenticated web queue can dispatch work."""
import os
import re
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.api.v1.endpoints.analyze import authorize
from app.worker import process

router = APIRouter()


class PanelTask(BaseModel):
    id: UUID
    inspectionId: UUID
    url: str = Field(max_length=4096)


def validate_storage():
    project = os.getenv("SUPABASE_PROJECT_REF", "")
    bucket = os.getenv("S3_BUCKET", "")
    if not re.fullmatch("[a-z0-9]{20}", project) or not re.fullmatch("[a-z0-9-]{3,63}", bucket):
        raise ValueError("Missing evidence storage configuration")
    return f"{project}.storage.supabase.co", bucket


@router.post("/jobs/panel", include_in_schema=False)
def process_panel(body: PanelTask, x_rounds_service: str | None = Header(None)):
    authorize(x_rounds_service)
    if os.getenv("ROUNDS_WORKER_MODE") != "vercel":
        raise HTTPException(404, "Panel dispatch unavailable")
    host, bucket = validate_storage()
    expected_path = f"/storage/v1/s3/{bucket}/evidence/{body.inspectionId}/{body.id}"
    try:
        parsed = urlsplit(body.url)
        signed = parse_qs(parsed.query).get("X-Amz-Signature")
        if (parsed.scheme != "https" or parsed.netloc != host or parsed.path != expected_path
                or parsed.fragment or not signed):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Unexpected evidence location") from None
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        return process(client, {"id": str(body.id), "url": body.url})
