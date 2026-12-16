import os
import uuid
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Response
from starlette.concurrency import run_in_threadpool

from app.api.v1.endpoints.analyze import authorize
from app.worker import Worker
from app.api.v1.endpoints.jobs import validate_storage
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_api_keys, settings, web_origin
from app.api.v1.router import api_router
from app.schemas.compliance import RootResponse

logging.basicConfig(level=logging.INFO)
# Never log temporary evidence URLs or model query strings.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def validate_production():
    if os.getenv("ROUNDS_ENV") != "production":
        return
    token = os.getenv("ROUNDS_SERVICE_TOKEN", "")
    if len(token) < 32 or not token.isascii() or any(c.isspace() or c in "<>" for c in token):
        raise ValueError("Set a private shared service token")
    if os.getenv("ROUNDS_LEGACY_ANALYZE") != "0":
        raise ValueError("Disable unauthenticated legacy analysis")
    if os.getenv("ROUNDS_WORKER_MODE") == "vercel":
        validate_storage()
        if os.getenv("ROUNDS_EMBEDDED_WORKER") != "0":
            raise ValueError("The queue consumer owns delivery on Vercel")
    else:
        web_origin()
        if os.getenv("ROUNDS_EMBEDDED_WORKER") != "1":
            raise ValueError("Enable the embedded worker")
    if not get_api_keys():
        raise ValueError("Set a Gemini key for private analysis")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_production()
    worker = Worker(embedded=True) if os.getenv("ROUNDS_EMBEDDED_WORKER") == "1" else None
    app.state.worker = worker
    if worker:
        worker.thread.start()
    try:
        yield
    finally:
        if worker:
            worker.stop()
            await run_in_threadpool(worker.thread.join, 5)
        app.state.worker = None


def create_application() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description="Multimodal AI vision inspection microservice for Indian Legal Metrology (Rule 6) packaging compliance.",
        docs_url="/docs",
        redoc_url="/redoc"
    )

    @app.post(f"{settings.API_V1_PREFIX}/jobs/wake", status_code=204, include_in_schema=False)
    async def wake_worker(x_rounds_service: str | None = Header(None)):
        authorize(x_rounds_service)
        worker = getattr(app.state, "worker", None)
        if not worker or worker.stopping.is_set() or not worker.thread.is_alive():
            raise HTTPException(503, "Embedded worker unavailable")
        worker.wake.set()
        return Response(status_code=204)

    # CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in os.getenv("ALLOWED_ORIGINS", "").split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def identify_request(request, call_next):
        response = await call_next(request)
        response.headers["X-Request-ID"] = uuid.uuid4().hex
        return response

    # Register API Routers
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @app.get("/", response_model=RootResponse, tags=["Root"])
    async def root():
        return RootResponse(
            service=settings.PROJECT_NAME,
            status="online",
            docs="/docs",
            health=f"{settings.API_V1_PREFIX}/health"
        )

    return app


app = create_application()
