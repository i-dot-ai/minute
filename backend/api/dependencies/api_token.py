import hashlib
import re
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlmodel import select

from backend.api.dependencies.get_session import SQLSessionDep
from common.database.postgres_models import ApiToken, User
from common.settings import get_structured_logger


def not_authenticated() -> HTTPException:
    return HTTPException(401, "Invalid or missing API token", headers={"WWW-Authenticate": "Bearer"})


async def get_api_user(request: Request, session: SQLSessionDep) -> User | None:
    authorization = request.headers.get("authorization")
    if authorization is None:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not re.fullmatch(r"minute_[A-Za-z0-9_-]{43}", token):
        raise not_authenticated()

    # SHA-256 is sufficient for a randomly generated 256-bit secret, unlike a human password.
    digest = hashlib.sha256(token.encode()).hexdigest()
    result = (
        await session.exec(
            select(User, ApiToken.id)
            .join(ApiToken, ApiToken.user_id == User.id)
            .where(ApiToken.token_digest == digest, ApiToken.expires_at > datetime.now(UTC))
        )
    ).first()
    if result is None:
        raise not_authenticated()
    # shortcut: SSO offboarding does not revoke API tokens; integrate revocation before production use.
    user, token_id = result
    logger = get_structured_logger()
    logger.set_context_field("user_id", str(user.id))
    logger.set_context_field("api_token_id", str(token_id))
    return user


ApiUserDep = Annotated[User | None, Depends(get_api_user)]


async def require_api_user(user: ApiUserDep) -> User:
    if user is None:
        raise not_authenticated()
    return user
