from typing import Literal

from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

from app.api.v1.endpoints.analyze import authorize
from app.services.assessment import CATEGORIES, assess

router = APIRouter()


class Review(BaseModel):
    outcome: Literal["passed", "failed", "needs_review", "not_applicable"]
    reason: str = Field(min_length=1, max_length=2000)
    value: str | None = Field(None, max_length=2000)
    observationId: str | None = None


class AssessmentInput(BaseModel):
    panels: list[dict] = Field(max_length=40)
    applicability: dict[str, Literal["applicable", "not_applicable", "unknown"]] = Field(default_factory=dict)
    reviews: dict[str, Review] = Field(default_factory=dict)


@router.post("/assessment")
def compile_assessment(body: AssessmentInput, x_rounds_service: str | None = Header(None)):
    authorize(x_rounds_service)
    return assess(body.panels, body.applicability, {
        key: value.model_dump() for key, value in body.reviews.items() if key in CATEGORIES
    })
