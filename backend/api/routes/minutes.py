import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy.orm import selectinload
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.api.dependencies import SQLSessionDep, UserDep
from backend.api.dependencies.audit import (
    authorize_resource_audited,
    create_resource_audited,
    delete_resource_audited,
    edit_resource_audited,
)
from backend.api.dependencies.authorization import authorize_resource
from backend.utils import temporal
from common.audit import AuditEventType
from common.authz import Action
from common.database.postgres_models import JobStatus, Minute, MinuteVersion, Transcription, UserTemplate
from common.types import (
    MinuteListItem,
    MinutesCreateRequest,
    MinuteVersionCreateRequest,
    MinuteVersionResponse,
)

minutes_router = APIRouter(tags=["Minutes"])


async def _start_generation(
    session: AsyncSession, minute_version: MinuteVersion, minute: Minute, user_id: uuid.UUID
) -> None:
    """Commit before starting the workflow so the worker can always see the row."""
    await session.commit()
    try:
        await temporal.start_minute_generation_workflow(
            minute_version.id, user_id=user_id, transcription_id=minute.transcription_id, minute_id=minute.id
        )
    except Exception as exc:
        minute_version.status = JobStatus.FAILED
        minute_version.error = "Failed to enqueue minute generation"
        await session.commit()
        raise HTTPException(status_code=503, detail="Failed to enqueue minute generation") from exc


async def _start_edit(
    session: AsyncSession,
    minute_version: MinuteVersion,
    source_minute_version_id: uuid.UUID,
    minute: Minute,
    user_id: uuid.UUID,
) -> None:
    await session.commit()
    try:
        await temporal.start_minute_edit_workflow(
            minute_version.id,
            source_minute_version_id,
            user_id=user_id,
            transcription_id=minute.transcription_id,
            minute_id=minute.id,
        )
    except Exception as exc:
        minute_version.status = JobStatus.FAILED
        minute_version.error = "Failed to enqueue minute edit"
        await session.commit()
        raise HTTPException(status_code=503, detail="Failed to enqueue minute edit") from exc


@minutes_router.get("/transcription/{transcription_id}/minutes")
async def list_minutes_for_transcription(
    transcription_id: uuid.UUID, session: SQLSessionDep, user: UserDep
) -> list[MinuteListItem]:
    transcription = await session.get(Transcription, transcription_id)
    if not transcription:
        raise HTTPException(404, "Not found")
    await authorize_resource(session, user.id, transcription, Action.READ)

    query = (
        select(Minute).where(Minute.transcription_id == transcription_id).order_by(col(Minute.updated_datetime).desc())
    )
    result = await session.exec(query)
    minutes = result.all()
    return [
        MinuteListItem(
            id=minute.id,
            created_datetime=minute.created_datetime,
            updated_datetime=minute.updated_datetime,
            transcription_id=minute.transcription_id,
            template_name=minute.template_name,
            agenda=minute.agenda,
        )
        for minute in minutes
    ]


@minutes_router.post("/transcription/{transcription_id}/minutes")
async def create_minute(
    transcription_id: uuid.UUID, request: MinutesCreateRequest, session: SQLSessionDep, user: UserDep
) -> MinuteListItem:
    transcription = await session.get(Transcription, transcription_id)
    if not transcription:
        raise HTTPException(404, "Not found")
    _, ownership, basis = await authorize_resource(session, user.id, transcription, Action.EDIT)
    if request.source_minute_id:
        source_minute = await session.get(Minute, request.source_minute_id)
        if not source_minute or source_minute.transcription_id != transcription_id:
            raise HTTPException(404, "Source minute not found")
        template_name = source_minute.template_name
        user_template_id = source_minute.user_template_id
        agenda = source_minute.agenda
    else:
        if request.template_name is None:
            raise HTTPException(422, "template_name is required when source_minute_id is not provided")
        template_name = request.template_name
        user_template_id = request.template_id
        agenda = request.agenda
        if user_template_id is not None:
            template = (
                await session.exec(
                    select(UserTemplate).where(
                        UserTemplate.id == user_template_id,
                        UserTemplate.user_id == user.id,
                    )
                )
            ).first()
            if template is None:
                msg = f"User template not found: {user_template_id}"
                raise HTTPException(status_code=404, detail=msg)

    minute = Minute(
        transcription_id=transcription_id,
        template_name=template_name,
        agenda=agenda,
        user_template_id=user_template_id,
    )
    minute.transcription = transcription
    session.add(minute)
    minute_version = MinuteVersion(id=uuid.uuid4(), minute_id=minute.id)
    session.add(minute_version)
    await create_resource_audited(session, user, minute, ownership, basis)
    await _start_generation(session, minute_version, minute, user.id)
    await session.refresh(minute_version)
    await session.refresh(minute)
    return MinuteListItem(
        id=minute.id,
        created_datetime=minute.created_datetime,
        updated_datetime=minute.updated_datetime,
        transcription_id=minute.transcription_id,
        template_name=minute.template_name,
        agenda=minute.agenda,
    )


@minutes_router.get("/minutes/{minutes_id}")
async def get_minute(minutes_id: uuid.UUID, session: SQLSessionDep, user: UserDep) -> Minute:
    query = (
        select(Minute)
        .where(Minute.id == minutes_id)
        .options(selectinload(Minute.transcription), selectinload(Minute.minute_versions))
    )
    result = await session.exec(query)
    minute = result.first()
    if not minute:
        raise HTTPException(404, "Not found")
    await authorize_resource_audited(session, user, minute, Action.READ, event_type=AuditEventType.VIEW)

    return minute


@minutes_router.delete("/minutes/{minute_id}", status_code=204)
async def delete_minute(minute_id: uuid.UUID, session: SQLSessionDep, user: UserDep) -> None:
    query = select(Minute).where(Minute.id == minute_id).options(selectinload(Minute.transcription))
    minute = (await session.exec(query)).first()
    if not minute:
        raise HTTPException(404, "Not found")
    minute, ownership, basis = await authorize_resource(session, user.id, minute, Action.DELETE)
    await delete_resource_audited(session, user, minute, ownership, basis)
    await session.commit()


@minutes_router.get("/minutes/{minute_id}/versions")
async def list_minute_versions(
    minute_id: uuid.UUID, session: SQLSessionDep, user: UserDep
) -> list[MinuteVersionResponse]:
    result = await session.exec(
        select(Minute)
        .where(Minute.id == minute_id)
        .options(selectinload(Minute.minute_versions), selectinload(Minute.transcription))
    )
    minute = result.first()
    if not minute:
        raise HTTPException(404)
    await authorize_resource_audited(session, user, minute, Action.READ, event_type=AuditEventType.VIEW)

    return [
        MinuteVersionResponse(
            id=version.id,
            minute_id=minute_id,
            status=version.status,
            created_datetime=version.created_datetime,
            updated_datetime=version.updated_datetime,
            error=version.error,
            ai_edit_instructions=version.ai_edit_instructions,
            html_content=version.html_content,
            content_source=version.content_source,
        )
        for version in minute.minute_versions
    ]


@minutes_router.post("/minutes/{minute_id}/versions")
async def create_minute_version(
    minute_id: uuid.UUID, request: MinuteVersionCreateRequest, session: SQLSessionDep, user: UserDep
) -> MinuteVersionResponse:
    query = select(Minute).where(Minute.id == minute_id).options(selectinload(Minute.transcription))
    minute = (await session.exec(query)).first()
    minute, ownership, basis = await authorize_resource(session, user.id, minute, Action.EDIT)
    # An authenticated user CANNOT submit an AI edit for their own minute
    # while naming another user's minute version as the source.
    if request.ai_edit_instructions:
        source_minute_version = (
            await session.exec(
                select(MinuteVersion)
                .where(MinuteVersion.id == request.ai_edit_instructions.source_id)
                .options(selectinload(MinuteVersion.minute).selectinload(Minute.transcription))
            )
        ).first()
        if not source_minute_version or not source_minute_version.minute.transcription.user_id:
            msg = "Source minute version not found"
            raise HTTPException(status_code=404, detail=msg)

        await authorize_resource(session, user.id, source_minute_version, Action.READ)

    minute_version = MinuteVersion(
        id=uuid.uuid4(),
        minute_id=minute.id,
        content_source=request.content_source,
        html_content=request.html_content,
        ai_edit_instructions=request.ai_edit_instructions.instruction if request.ai_edit_instructions else None,
        status=JobStatus.AWAITING_START if request.ai_edit_instructions else JobStatus.COMPLETED,
    )
    # Touched explicitly: adding a version leaves the minute row itself unchanged, so
    # the column's onupdate never fires and the list ordering would miss the edit.
    minute.updated_datetime = datetime.now(tz=UTC)
    session.add(minute_version)
    await edit_resource_audited(
        session, user, minute, ownership, basis, extra_metadata={"content_source": str(request.content_source)}
    )
    if request.ai_edit_instructions:
        await _start_edit(session, minute_version, request.ai_edit_instructions.source_id, minute, user.id)
    else:
        await session.commit()
    await session.refresh(minute_version)
    return MinuteVersionResponse(
        id=minute_version.id,
        minute_id=minute_id,
        status=minute_version.status,
        created_datetime=minute_version.created_datetime,
        updated_datetime=minute_version.updated_datetime,
        error=minute_version.error,
        ai_edit_instructions=minute_version.ai_edit_instructions,
        html_content=minute_version.html_content,
        content_source=minute_version.content_source,
    )


@minutes_router.get("/minute_versions/{minute_version_id}")
async def get_minute_version(minute_version_id: uuid.UUID, session: SQLSessionDep, user: UserDep) -> MinuteVersion:
    query = (
        select(MinuteVersion)
        .where(MinuteVersion.id == minute_version_id)
        .options(selectinload(MinuteVersion.minute).selectinload(Minute.transcription))
    )
    minute_version = (await session.exec(query)).first()
    if not minute_version or not minute_version.minute.transcription.user_id:
        raise HTTPException(404, "Not found")
    await authorize_resource_audited(session, user, minute_version, Action.READ, event_type=AuditEventType.VIEW)

    return minute_version


@minutes_router.delete("/minute_versions/{minute_version_id}")
async def delete_minute_version(minute_version_id: uuid.UUID, session: SQLSessionDep, user: UserDep):
    query = (
        select(MinuteVersion)
        .where(MinuteVersion.id == minute_version_id)
        .options(selectinload(MinuteVersion.minute).selectinload(Minute.transcription))
    )
    minute_version = (await session.exec(query)).first()
    if not minute_version or not minute_version.minute.transcription.user_id:
        raise HTTPException(404, "Not found")
    minute_version, ownership, basis = await authorize_resource(session, user.id, minute_version, Action.DELETE)
    await delete_resource_audited(session, user, minute_version, ownership, basis)
    await session.commit()
