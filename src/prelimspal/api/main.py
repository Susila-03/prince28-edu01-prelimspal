"""App factory: build a fully wired FastAPI app from settings."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, FastAPI

from prelimspal.api.errors import register_error_handlers
from prelimspal.api.middleware import RequestContextMiddleware
from prelimspal.api.routes import chat, documents, health, ingest
from prelimspal.config import Settings, get_settings
from prelimspal.db.llm_calls import make_recorder
from prelimspal.db.session import make_engine, make_sessionmaker
from prelimspal.llm.gateway import build_gateway
from prelimspal.logging_setup import setup_logging

logger = logging.getLogger("prelimspal")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    setup_logging(settings.log_level)
    engine = make_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("starting", extra={"status": settings.app_env})
        logger.info("embedded worker setting: %s", settings.worker_in_api)

        worker = None
        if settings.worker_in_api:
            from prelimspal.workers.main import run_embedded

            worker = asyncio.create_task(run_embedded(settings))

        yield

        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker

        if getattr(app.state, "queue", None):
            await app.state.queue.close()

        await engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.system_prompt = chat.load_prompt(settings.prompts_dir)
    app.state.gateway = build_gateway(settings, make_recorder(app.state.sessionmaker))

    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    v1 = APIRouter(prefix="/v1")
    v1.include_router(documents.router)
    v1.include_router(chat.router)
    v1.include_router(ingest.router)

    app.include_router(health.router)
    app.include_router(v1)

    return app
