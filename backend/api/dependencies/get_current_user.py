from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import func

from backend.api.dependencies.api_token import ApiUserDep
from backend.api.dependencies.get_session import SQLSessionDep
from common.auth import get_user_info
from common.database.postgres_models import User
from common.services.exceptions import MissingAuthTokenError
from common.services.user_details import has_fixed_data_retention
from common.settings import get_settings, get_structured_logger

settings = get_settings()

logger = get_structured_logger()
FIXED_RETENTION_DAYS = 30


async def get_current_user(
    session: SQLSessionDep,
    api_user: ApiUserDep,
    x_amzn_oidc_data: Annotated[str | None, Header()] = None,
) -> User:
    """
    Resolve an API token to its existing user, or authorise the browser's SSO identity.
    Browser sign-in gets or creates the user based on the authorised email.
    Args:
        x_amzn_oidc_data: The incoming JWT from the auth provider, passed via the frontend app
    Returns:
        User: The user matching the username in the token
    """
    if api_user is not None:
        if has_fixed_data_retention(api_user.email) and api_user.data_retention_days != FIXED_RETENTION_DAYS:
            api_user.data_retention_days = FIXED_RETENTION_DAYS
            await session.commit()
            await session.refresh(api_user)
        return api_user

    authorization: str | None = x_amzn_oidc_data

    try:
        user_auth_info = get_user_info(authorization)
        # Normalise email — different auth providers return different casing,
        # and we look users up by exact match, so a casing change orphans their data.
        email = user_auth_info.email.lower()

        if not user_auth_info.is_authorised:
            logger.info("User {email} does not have the required permissions", email=email)
            raise HTTPException(
                status_code=401,
                detail="User does not have the required permissions to access this resource",
                headers={"WWW-Authenticate": "Bearer"},
            )

        updates = {User.email: User.email}  # no-op, just so RETURNING fires
        if has_fixed_data_retention(email):
            updates[User.data_retention_days] = FIXED_RETENTION_DAYS

        stmt = (
            insert(User)
            .values(email=email)
            .on_conflict_do_update(
                index_elements=[func.lower(User.email)],
                set_=updates,
            )
            .returning(User)
        )
        result = await session.execute(stmt)
        await session.commit()

        user = result.scalar_one()
        # Bind for the rest of the request so structured logs carry a searchable user_id.
        logger.set_context_field("user_id", str(user.id))

        return user
    except MissingAuthTokenError as e:
        logger.warning("No authorization header provided")
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e
    except HTTPException:
        logger.exception("Unhandled HTTP exception")
        raise
    except Exception as e:
        logger.exception("Unhandled exception when getting user")
        raise HTTPException(
            status_code=500,
            detail="Unhandled Authorisation Error",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


UserDep = Annotated[User, Depends(get_current_user)]


async def get_browser_user(user: UserDep, api_user: ApiUserDep) -> User:
    # A stolen API token must not be able to mint replacements or manage other credentials.
    if api_user is not None:
        raise HTTPException(403, "Manage API tokens through your signed-in account")
    return user


BrowserUserDep = Annotated[User, Depends(get_browser_user)]
