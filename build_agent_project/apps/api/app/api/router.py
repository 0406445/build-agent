"""路由聚合。新增模块在这里挂载。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    agents,
    attachments,
    builder,
    builds,
    debug,
    design,
    health,
    releases,
    runtime as runtime_routes,
    requirement,
    settings as settings_routes,
    tasks,
    threads,
    tools,
    verify,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(agents.router)
api_router.include_router(attachments.router)
api_router.include_router(builds.router)
api_router.include_router(design.router)
api_router.include_router(runtime_routes.router)
api_router.include_router(debug.router)
api_router.include_router(verify.router)
api_router.include_router(requirement.router)
api_router.include_router(tasks.router)
api_router.include_router(releases.router)
api_router.include_router(threads.router)
api_router.include_router(tools.router)
api_router.include_router(builder.router)
api_router.include_router(settings_routes.router)
