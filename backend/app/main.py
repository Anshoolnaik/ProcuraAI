import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.errors import AIError
from app.api.routes import (
    assistant,
    ai, auth, dashboard, documents, extractions, knowledge, organizations, workflows, purchase_orders, purchase_requests, quotations, suppliers,
    users,
)
from app.core.config import get_settings
from app.db.session import get_db

settings = get_settings()

# Application logs (procura.*): metadata only by design; see app.ai.client for what is logged.
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
_app_log = logging.getLogger("procura")
if not _app_log.handlers:
    _app_log.addHandler(_handler)
_app_log.setLevel(logging.INFO)



@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Starts the background workflow worker with the API (disable with WORKFLOW_WORKER_ENABLED)."""
    worker = None
    if settings.workflow_worker_enabled:
        from app.workflows.worker import Worker

        worker = Worker()
        worker.start()
    yield
    if worker:
        worker.stop()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(organizations.router)
app.include_router(users.router)
app.include_router(dashboard.router)
app.include_router(suppliers.router)
app.include_router(purchase_requests.router)
app.include_router(quotations.router)
app.include_router(purchase_orders.router)
app.include_router(ai.router)
app.include_router(documents.router)
app.include_router(extractions.router)
app.include_router(knowledge.router)
app.include_router(workflows.router)
app.include_router(assistant.router)


@app.exception_handler(AIError)
async def ai_error_handler(_: Request, exc: AIError) -> JSONResponse:
    """Graceful failure: a clear, content-free message and a machine-readable error type."""
    return JSONResponse(
        status_code=exc.http_status,
        content={"detail": exc.public_message, "error_type": exc.error_type},
    )


@app.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "llm_provider": settings.llm_provider}
