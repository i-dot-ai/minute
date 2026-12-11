import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer

from backend.api.dependencies.api_token import require_api_user
from backend.api.routes import router as api_router
from common.sentry import init_sentry
from common.settings import get_settings

settings = get_settings()
log = logging.getLogger("uvicorn")


@asynccontextmanager
async def lifespan(app_: FastAPI):  # noqa: ARG001
    log.info("Starting up...")

    yield

    log.info("Shutting down...")


# Initialise Sentry
init_sentry()

app = FastAPI(lifespan=lifespan, openapi_url="/api/openapi.json")


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Configure CORS

origins = [settings.APP_URL]


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
# Keep the existing handlers, but never use the local dummy user or SSO on the external entry point.
app.include_router(
    api_router, prefix="/api/external", dependencies=[Depends(require_api_user)], include_in_schema=False
)

if settings.STORAGE_SERVICE_NAME == "local":
    from common.services.storage_services.local.mock_storage_service import mock_storage_app

    log.info(
        "Using 'local' storage service. We recommend only using this for development. "
        "Uploaded files are stored in .data/",
    )
    app.mount("/mock_storage", mock_storage_app)

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8080)  # noqa: S104
