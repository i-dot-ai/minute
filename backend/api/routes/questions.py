import math
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from sqlmodel import col, func, select, update

from backend.api.dependencies import SQLSessionDep, UserDep
from backend.api.dependencies.authorization import authorize_resource
from backend.utils import temporal
from common.authz import Action
from common.database.postgres_models import JobStatus, QuestionAnswer, Transcription
from common.types import PaginatedQuestionAnswersResponse, QuestionAnswerCreateRequest

questions_router = APIRouter(prefix="/transcriptions/{transcription_id}/questions", tags=["Questions"])


@questions_router.post("", status_code=202)
async def create_question_answer(
    transcription_id: UUID, request: QuestionAnswerCreateRequest, session: SQLSessionDep, user: UserDep
) -> QuestionAnswer:
    transcription = await authorize_resource(
        session, user.id, await session.get(Transcription, transcription_id), Action.EDIT
    )
    if transcription.status != JobStatus.COMPLETED or not transcription.dialogue_entries:
        raise HTTPException(409, "A completed, non-empty transcription is required")
    question_answer = QuestionAnswer(transcription_id=transcription_id, question=request.question)
    session.add(question_answer)
    await session.commit()
    try:
        await temporal.start_question_answer_workflow(
            question_answer.id, user_id=user.id, transcription_id=transcription_id
        )
    except Exception as exc:
        result = await session.exec(
            update(QuestionAnswer)
            .where(QuestionAnswer.id == question_answer.id, QuestionAnswer.status == JobStatus.AWAITING_START)
            .values(status=JobStatus.FAILED, error="Failed to enqueue answer generation")
        )
        await session.commit()
        if result.rowcount:
            raise HTTPException(503, "Failed to enqueue answer generation") from exc
    await session.refresh(question_answer)
    return question_answer


@questions_router.get("")
async def list_question_answers(
    transcription_id: UUID,
    session: SQLSessionDep,
    user: UserDep,
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedQuestionAnswersResponse:
    await authorize_resource(session, user.id, await session.get(Transcription, transcription_id), Action.READ)
    response.headers["Cache-Control"] = "private, no-store"
    total_count = (
        await session.exec(select(func.count()).where(QuestionAnswer.transcription_id == transcription_id))
    ).one()
    result = await session.exec(
        select(QuestionAnswer)
        .where(QuestionAnswer.transcription_id == transcription_id)
        .order_by(col(QuestionAnswer.created_datetime).desc(), col(QuestionAnswer.id).desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return PaginatedQuestionAnswersResponse(
        items=result.all(),
        total_count=total_count,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total_count / page_size) or 1,
    )


@questions_router.get("/{question_id}")
async def get_question_answer(
    transcription_id: UUID, question_id: UUID, session: SQLSessionDep, user: UserDep, response: Response
) -> QuestionAnswer:
    await authorize_resource(session, user.id, await session.get(Transcription, transcription_id), Action.READ)
    question_answer = await session.get(QuestionAnswer, question_id)
    if question_answer is None or question_answer.transcription_id != transcription_id:
        raise HTTPException(404, "Not found")
    response.headers["Cache-Control"] = "private, no-store"
    return question_answer
