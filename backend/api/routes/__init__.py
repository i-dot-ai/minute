from fastapi import APIRouter

from .api_tokens import api_tokens_router
from .health import health_router
from .minutes import minutes_router
from .organisations import orgs_router
from .questions import questions_router
from .recordings import recordings_router
from .status import status_router
from .support import support_router
from .templates import templates_router
from .transcriptions import transcriptions_router
from .users import users_router

router = APIRouter()

router.include_router(api_tokens_router)
router.include_router(health_router)
router.include_router(status_router)
router.include_router(transcriptions_router)
router.include_router(recordings_router)
router.include_router(users_router)
router.include_router(minutes_router)
router.include_router(questions_router)
router.include_router(templates_router)
router.include_router(support_router)
router.include_router(orgs_router)
