import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import col, select

from backend.api.dependencies.get_current_user import BrowserUserDep
from backend.api.dependencies.get_session import SQLSessionDep
from common.database.postgres_models import ApiToken
from common.types import ApiTokenCreateRequest, ApiTokenCreateResponse, ApiTokenResponse

api_tokens_router = APIRouter(prefix="/users/me/api-tokens", tags=["API tokens"])


@api_tokens_router.post("", status_code=201)
async def create_api_token(
    request: ApiTokenCreateRequest, user: BrowserUserDep, session: SQLSessionDep, response: Response
) -> ApiTokenCreateResponse:
    response.headers["Cache-Control"] = "no-store"
    token = f"minute_{secrets.token_urlsafe(32)}"
    row = ApiToken(
        user_id=user.id,
        name=request.name,
        token_digest=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return ApiTokenCreateResponse(
        **ApiTokenResponse.model_validate(row, from_attributes=True).model_dump(), token=token
    )


@api_tokens_router.get("")
async def list_api_tokens(user: BrowserUserDep, session: SQLSessionDep, response: Response) -> list[ApiTokenResponse]:
    response.headers["Cache-Control"] = "no-store"
    rows = (
        await session.exec(
            select(ApiToken).where(ApiToken.user_id == user.id).order_by(col(ApiToken.created_datetime).desc())
        )
    ).all()
    return [ApiTokenResponse.model_validate(row, from_attributes=True) for row in rows]


@api_tokens_router.delete("/{token_id}", status_code=204)
async def revoke_api_token(token_id: UUID, user: BrowserUserDep, session: SQLSessionDep) -> None:
    row = await session.get(ApiToken, token_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found")
    await session.delete(row)
    await session.commit()
