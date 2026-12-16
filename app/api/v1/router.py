from fastapi import APIRouter
from app.api.v1.endpoints import health, analyze, assessment, jobs

api_router = APIRouter()
api_router.include_router(jobs.router)
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(analyze.router, tags=["Compliance Analysis"])
api_router.include_router(assessment.router, tags=["Compliance Analysis"])
