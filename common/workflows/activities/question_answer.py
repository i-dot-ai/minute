from uuid import UUID

from temporalio import activity
from temporalio.exceptions import ApplicationError

from common.services import question_answer_service
from common.services.errors import is_transient


@activity.defn
async def generate_question_answer(question_id: str) -> None:
    try:
        await question_answer_service.process_question_answer(UUID(question_id))
    except Exception as exc:  # noqa: BLE001 # Keep provider errors and SQL parameters out of Temporal history.
        raise ApplicationError(question_answer_service.ANSWER_FAILED, non_retryable=not is_transient(exc)) from None


@activity.defn
async def fail_question_answer(question_id: str) -> None:
    question_answer_service.fail_question_answer(UUID(question_id))
