"""路由聚合。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    agents,
    build,
    documents,
    engines,
    eval as eval_routes,
    health,
    imports,
    jobs,
    kbs,
    labels,
    retrieval,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(kbs.router)
api_router.include_router(build.router)
api_router.include_router(documents.router)
api_router.include_router(engines.router)
api_router.include_router(retrieval.router)
api_router.include_router(agents.router)
api_router.include_router(eval_routes.router)
api_router.include_router(labels.router)
api_router.include_router(jobs.router)
api_router.include_router(imports.router)
