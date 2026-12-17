"""Settings 路由（CONTRACTS §2.8）。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.services.settings import (
    available_models,
    delete_secret,
    list_secrets,
    model_config,
    test_model_connection,
    update_model_config,
    upsert_secret,
)

router = APIRouter(prefix="/settings", tags=["settings"])

Session = Annotated[AsyncSession, Depends(get_session)]


class ModelConfigIn(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class ModelConfigOut(BaseModel):
    provider: str
    base_url: str
    model: str
    has_key: bool


class ModelTestOut(BaseModel):
    ok: bool
    latency_ms: int
    error: str | None = None


class SecretIn(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")
    value: str = Field(min_length=1)


class SecretOut(BaseModel):
    name: str
    masked: str


@router.get("/models", response_model=ModelConfigOut)
async def get_models(session: Session) -> ModelConfigOut:
    return ModelConfigOut(**await model_config(session))


@router.post("/models", response_model=ModelConfigOut)
async def set_models(payload: ModelConfigIn, session: Session) -> ModelConfigOut:
    data: dict[str, Any] = payload.model_dump(exclude_none=True)
    return ModelConfigOut(**await update_model_config(session, data))


class AvailableModelsOut(BaseModel):
    provider: str
    models: list[dict[str, Any]]


@router.get("/models/available", response_model=AvailableModelsOut)
async def get_available_models(session: Session) -> AvailableModelsOut:
    return AvailableModelsOut(**await available_models(session))


@router.post("/models/test", response_model=ModelTestOut)
async def test_models(payload: ModelConfigIn, session: Session) -> ModelTestOut:
    data: dict[str, Any] = payload.model_dump(exclude_none=True)
    return ModelTestOut(**await test_model_connection(session, data))


@router.get("/secrets")
async def get_secrets(session: Session) -> list[dict[str, Any]]:
    return await list_secrets(session)


@router.post("/secrets", response_model=SecretOut, status_code=status.HTTP_201_CREATED)
async def create_secret(payload: SecretIn, session: Session) -> SecretOut:
    return SecretOut(**await upsert_secret(session, payload.name, payload.value))


@router.delete("/secrets/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_secret(name: str, session: Session) -> Response:
    await delete_secret(session, name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
