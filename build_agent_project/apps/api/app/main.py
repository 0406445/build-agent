"""FastAPI 入口：/api 前缀 + 根路径 /health 兼容。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.api.routes.health import router as health_router
from app.core.config import get_settings
from app.core.errors import AppError, app_error_handler
from app.core.logging import setup_logging
from app.db.session import SessionLocal, engine
from app.services.image_gc import prune_agent_images
from app.services.runtime_manager import reap_idle_draft_runtimes


async def _runtime_reaper_loop() -> None:
    logger = logging.getLogger("app.runtime")
    interval = max(10, get_settings().runtime_reaper_interval_seconds)
    while True:
        try:
            stopped = await reap_idle_draft_runtimes()
            if stopped:
                logger.info("reaped %s idle draft runtime(s)", stopped)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 回收失败不应影响 API 主进程
            logger.warning("draft runtime reaper failed", exc_info=True)
        await asyncio.sleep(interval)


async def _image_gc_loop() -> None:
    logger = logging.getLogger("app.runtime")
    interval = max(60, get_settings().image_gc_interval_seconds)
    while True:
        try:
            # 先回收闲置运行时，避免已退出容器的陈旧 runtime 记录让旧镜像被误保留
            await reap_idle_draft_runtimes()
            async with SessionLocal() as session:
                result = await prune_agent_images(session)
            if result["removed"] or result.get("retagged"):
                logger.info(
                    "pruned %s old agent image(s), retagged %s legacy image(s)",
                    result["removed"],
                    result.get("retagged", 0),
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 回收失败不应影响 API 主进程
            logger.warning("agent image gc failed", exc_info=True)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    reaper = asyncio.create_task(_runtime_reaper_loop())
    image_gc = asyncio.create_task(_image_gc_loop())
    try:
        yield
    finally:
        for task in (reaper, image_gc):
            task.cancel()
        for task in (reaper, image_gc):
            with suppress(asyncio.CancelledError):
                await task
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Agent Builder API",
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        if (
            settings.control_plane_token
            and request.method != "OPTIONS"
            and request.url.path.startswith(settings.api_prefix)
            and request.url.path not in {f"{settings.api_prefix}/health"}
        ):
            key = request.headers.get("X-API-Key")
            authorization = request.headers.get("Authorization", "")
            if not key and authorization.startswith("Bearer "):
                key = authorization[7:]
            if key != settings.control_plane_token:
                return JSONResponse(
                    status_code=401,
                    content={
                        "error": {
                            "code": "UNAUTHORIZED",
                            "message": "invalid or missing API token",
                            "details": {},
                            "request_id": str(uuid.uuid4()),
                        }
                    },
                )
        return await call_next(request)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "request validation failed",
                    "details": {"errors": jsonable_encoder(exc.errors())},
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def db_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logging.getLogger("app.db").warning("database error: %s", exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "RUNTIME_UNAVAILABLE",
                    "message": "database temporarily unavailable",
                    "details": {},
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = {
            401: "UNAUTHORIZED",
            404: "NOT_FOUND",
            405: "VALIDATION_ERROR",
            409: "CONFLICT",
            502: "RUNTIME_UNAVAILABLE",
        }.get(exc.status_code, "VALIDATION_ERROR")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": code,
                    "message": str(exc.detail),
                    "details": {},
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )
    app.include_router(api_router, prefix=settings.api_prefix)
    # 兼容 README 里的 GET /health
    app.include_router(health_router)
    return app


app = create_app()
