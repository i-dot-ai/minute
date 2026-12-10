import uuid
from datetime import datetime
from enum import StrEnum, auto
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, computed_field

from common.audit import AuditEventType
from common.authz import AccessBasis, Permission, RoleName
from common.database.postgres_models import ContentSource, DialogueEntry, JobStatus, ResourceType, TemplateType


class TranscriptionListFilter(StrEnum):
    EXPIRING_SOON = "expiring-soon"
    FAILED = "failed"


class OrgMemberListFilter(StrEnum):
    ALL = "all"
    ADMINS = "admins"


class TranscriptionMetadata(BaseModel):
    """Pydantic model for transcription metadata."""

    id: uuid.UUID
    created_datetime: datetime
    meeting_datetime: datetime
    title: str | None = None
    text: str
    status: JobStatus
    expiring: bool
    no_speech_detected: bool = Field(default=False, description="Transcription completed without detected speech.")
    org_id: uuid.UUID | None = Field(default=None, description="Owning organisation, or null if personal.")


class PaginatedTranscriptionsResponse(BaseModel):
    """Paginated response for transcriptions."""

    items: list[TranscriptionMetadata]
    total_count: int
    page: int
    page_size: int
    total_pages: int


class SearchHighlight(BaseModel):
    start: int = Field(description="Inclusive UTF-16 offset within the snippet.")
    end: int = Field(description="Exclusive UTF-16 offset within the snippet.")


class TranscriptionSearchSource(StrEnum):
    TITLE = "title"
    TRANSCRIPT = "transcript"
    SUMMARY = "summary"
    SPEAKER = "speaker"
    KEYWORD = "keyword"


class TranscriptionSearchMatch(BaseModel):
    source: TranscriptionSearchSource
    snippet: str
    snippet_start: int = Field(
        description="UTF-16 offset in the title, entry text, summary plain text, speaker label, or AI keyword."
    )
    highlights: list[SearchHighlight]
    entry_index: int | None = None
    speaker: str | None = None
    speech_excerpt: str | None = Field(default=None, description="Unhighlighted speech context for a speaker match.")
    start_time: float | None = None
    end_time: float | None = None
    minute_id: uuid.UUID | None = None
    minute_version_id: uuid.UUID | None = None


class TranscriptionSearchResult(TranscriptionMetadata):
    matches: list[TranscriptionSearchMatch]
    matches_truncated: bool = Field(description="Additional matching excerpts or summary versions were omitted.")


class PaginatedTranscriptionSearchResponse(BaseModel):
    items: list[TranscriptionSearchResult]
    expanded_search: bool = Field(
        default=False, description="Related themes returned because literal search found no matches."
    )
    total_count: int
    page: int
    page_size: int
    total_pages: int


class AuditLogEntry(BaseModel):
    """A single audit log record."""

    id: uuid.UUID
    created_datetime: datetime
    org_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    actor_display_name: str | None = None
    event_type: AuditEventType
    resource_type: ResourceType | None = None
    resource_id: uuid.UUID | None = None
    resource_owner_user_id: uuid.UUID | None = None
    metadata: dict = Field(default_factory=dict)
    transcription_title: str | None = None
    transcription_deleted: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def actor_email(self) -> str | None:
        """The acting user's email, snapshotted at write time."""
        value = self.metadata.get("actor_email")
        return value if isinstance(value, str) else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def access_basis(self) -> AccessBasis | None:
        """Whether the actor reached their own content (own) or another's (any)."""
        value = self.metadata.get("access_basis")
        return AccessBasis(value) if value in tuple(AccessBasis) else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reason(self) -> str | None:
        """Justification, present only for privileged (any) access."""
        value = self.metadata.get("reason")
        return value if isinstance(value, str) else None


class PaginatedAuditLogResponse(BaseModel):
    items: list[AuditLogEntry]
    total_count: int
    page: int
    page_size: int
    total_pages: int


class AuditAccessScope(BaseModel):
    """Identifies the content an access grant applies to."""

    type: ResourceType
    id: uuid.UUID
    action: str


class AuditAccessGrantRequest(BaseModel):
    scope: AuditAccessScope
    reason: str


class TranscriptionCreateRequest(BaseModel):
    recording_id: uuid.UUID
    template_name: str
    template_id: uuid.UUID | None = None
    language: Literal["en", "cy"] = "en"
    agenda: str | None = None
    title: str | None = None
    meeting_datetime: AwareDatetime | None = Field(
        default=None, description="When the meeting started. Defaults to the upload time if omitted."
    )


class TranscriptionRetryRequest(BaseModel):
    template_name: str
    template_id: uuid.UUID | None = None
    language: Literal["en", "cy"] = "en"
    agenda: str | None = None


class RecordingCreateRequest(BaseModel):
    file_extension: str
    org_id: uuid.UUID | None = Field(
        default=None, description="Owning organisation. Omit or null to save to the user's personal space."
    )


class RecordingCreateResponse(BaseModel):
    id: uuid.UUID
    upload_url: str


class TranscriptionCreateResponse(BaseModel):
    id: uuid.UUID


class TranscriptionConfirmResponse(BaseModel):
    id: uuid.UUID


class TranscriptionPatchRequest(BaseModel):
    title: str | None = None
    dialogue_entries: list[DialogueEntry] | None = None
    meeting_datetime: AwareDatetime | None = None


class GetUserResponse(BaseModel):
    id: uuid.UUID
    created_datetime: datetime
    updated_datetime: datetime
    email: str
    display_name: str
    data_retention_days: int | None
    default_template_id: uuid.UUID | None = None
    default_template_name: str | None = None


class MyPermissionsResponse(BaseModel):
    permissions: list[Permission]


class SetDisplayNameRequest(BaseModel):
    # "None" clears the stored name so it derives the name from the email again
    # Distinct from blank strings which are rejected by the route
    display_name: str | None = Field(default=None, max_length=100)


class DataRetentionUpdateResponse(BaseModel):
    data_retention_days: int | None


class SetDefaultTemplateRequest(BaseModel):
    template_id: uuid.UUID | None = None
    template_name: str | None = None


class TranscriptionGetResponse(BaseModel):
    id: uuid.UUID
    title: str | None
    meeting_datetime: datetime
    dialogue_entries: list[DialogueEntry] | None
    search_keywords: list[str] | None = None
    status: JobStatus
    created_datetime: datetime
    error: str | None = None
    no_speech_detected: bool = Field(default=False, description="Transcription completed without detected speech.")
    org_id: uuid.UUID | None = Field(default=None, description="Owning organisation, or null if personal.")


class SingleRecording(BaseModel):
    id: uuid.UUID
    url: str
    extension: str


class MinuteListItem(BaseModel):
    id: uuid.UUID
    created_datetime: datetime
    updated_datetime: datetime
    transcription_id: uuid.UUID
    template_name: str
    agenda: str | None


class MinutesCreateRequest(BaseModel):
    template_name: str | None = Field(description="Name of the template to use for the minutes", default=None)
    template_id: uuid.UUID | None = Field(description="Optional id of user template", default=None)
    agenda: str | None = Field(description="The agenda for the meeting", default=None)
    source_minute_id: uuid.UUID | None = Field(
        description="If set, copy template_name, user_template_id and agenda from this minute",
        default=None,
    )


class AiEdit(BaseModel):
    instruction: str
    source_id: uuid.UUID


class MinuteVersionCreateRequest(BaseModel):
    ai_edit_instructions: AiEdit | None = Field(
        default=None,
        description="If the content source is an AI edit, store the instruction and source version id here",
    )
    content_source: ContentSource
    html_content: str = Field(default="")


class MinutesPatchRequest(BaseModel):
    html_content: str | None = None


class MinuteVersionResponse(BaseModel):
    id: uuid.UUID
    minute_id: uuid.UUID
    status: JobStatus
    created_datetime: datetime
    updated_datetime: datetime
    html_content: str
    error: str | None
    ai_edit_instructions: str | None
    content_source: ContentSource


class SpeakerPrediction(BaseModel):
    original_speaker: str
    predicted_name: str
    confidence: float


class SpeakerPredictionOutput(BaseModel):
    predictions: list[SpeakerPrediction]


class MinutesResponse(BaseModel):
    minutes: str


class MeetingCheck(BaseModel):
    is_long_meeting: bool


class TranscriptionJobMessageData(BaseModel):
    transcription_service: str = Field(description="Name of the transcription service")
    job_name: str = Field(
        description="job name to identify asynchronous jobs. Not used in case of synchronous jobs",
        default="synchronous",
    )
    transcript: list[DialogueEntry] | None = Field(description="Transcript of the transcription", default=None)
    transcript_key: str | None = Field(
        description="Provider output object to delete once the transcript is persisted",
        default=None,
    )


class MeetingType(StrEnum):
    too_short = auto()
    short = auto()
    standard = auto()


class AgendaUsage(StrEnum):
    NOT_USED = auto()
    OPTIONAL = auto()
    REQUIRED = auto()


class TemplateMetadata(BaseModel):
    name: str
    description: str
    category: str
    agenda_usage: AgendaUsage
    is_default: bool = False


class CreateQuestion(BaseModel):
    position: int
    title: str
    description: str


class Question(CreateQuestion):
    id: uuid.UUID


class PatchUserTemplateRequest(BaseModel):
    name: str | None = None
    content: str | None = None
    description: str | None = None
    questions: list[CreateQuestion | Question] | None = None


class TemplateResponse(BaseModel):
    id: uuid.UUID
    updated_datetime: datetime
    name: str
    content: str
    description: str
    type: TemplateType
    questions: list[Question] | None
    is_default: bool = False


class CreateUserTemplateRequest(BaseModel):
    name: str
    content: str
    description: str
    type: TemplateType
    questions: list[CreateQuestion] | None = None


class StatusCounts(BaseModel):
    started: int = 0
    completed: int = 0
    failed: int = 0
    timed_out: int = 0
    canceled: int = 0
    terminated: int = 0
    continued_as_new: int = 0
    in_progress: int = 0


class StatusSummary(StatusCounts):
    failure_rate: float | None = Field(description="(failed + timed_out) / (completed + failed + timed_out); 0-1")
    completed_per_minute: float


class StatusDistribution(BaseModel):
    sample_count: int = Field(default=0, description="Number of durations read, not an approximate Count API total")
    p50: float | None = None
    p90: float | None = None
    p99: float | None = None
    max: float | None = None
    truncated: bool = Field(default=False, description="Percentiles are omitted when more than 1,000 runs match")


class StatusComponent(BaseModel):
    workflow_type: str
    counts: StatusCounts
    failure_rate: float | None
    completed_per_minute: float
    processing_time_seconds: StatusDistribution
    in_progress_age_seconds: StatusDistribution


class StatusResponse(BaseModel):
    horizon_seconds: int
    window_start: datetime
    window_end: datetime
    collected_at: datetime
    source: str = "temporal_visibility"
    counts_are_approximate: bool = True
    partial: bool
    summary: StatusSummary
    components: dict[str, StatusComponent]


class StatusBucket(BaseModel):
    start: datetime
    completed: int
    failed: int = Field(description="Failed or timed out runs")
    failure_rate: float | None = Field(description="failed / (completed + failed); 0-1, null without outcomes")
    avg_processing_seconds: float | None = Field(description="Mean start-to-close time of sampled completed runs")
    audio_hours: float = Field(description="Audio in sampled completed runs that recorded its duration")
    projected_one_hour_seconds: float | None = Field(
        description="Projected total processing for one hour of audio: audio-independent part of each run"
        " plus the transcribe time one audio hour takes"
    )


class HourlyStatusResponse(BaseModel):
    workflow_type: str
    collected_at: datetime
    partial: bool = Field(description="Timing read limit reached; counts and failure rates are not capped")
    hours: list[StatusBucket] = Field(description="Oldest first, bucketed by close time; last hour is partial")
    last_10_minutes: StatusBucket = Field(description="Runs that closed in the 10 minutes before collected_at")


class OrgMember(BaseModel):
    """A member of an organisation, as surfaced to permissions admins."""

    user_id: uuid.UUID
    email: str
    is_active: bool
    roles: list[RoleName]
    email_match: SearchHighlight | None = Field(
        default=None,
        description="Where the search term matches the email, when the list was fetched with a search.",
    )


class OrgMembersResponse(BaseModel):
    org_id: uuid.UUID
    members: list[OrgMember]


class PaginatedOrgMembersResponse(BaseModel):
    """Paginated response for an org's active members."""

    org_id: uuid.UUID
    members: list[OrgMember]
    total_count: int
    page: int
    page_size: int
    total_pages: int


class OrgCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class OrgUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    data_retention_days: int | None = Field(default=None)


class OrgSummary(BaseModel):
    """An organisation entity, as returned by organisation CRUD actions."""

    id: uuid.UUID
    name: str
    is_active: bool
    data_retention_days: int | None = None


class OrgListResponse(BaseModel):
    orgs: list[OrgSummary]


class MyOrg(OrgSummary):
    """An org the caller is an active member of, with their authz context."""

    roles: list[RoleName]
    my_permissions: list[Permission]


class MyOrgsResponse(BaseModel):
    orgs: list[MyOrg]


class AddOrgMemberRequest(BaseModel):
    """Add an existing user to an org by email, optionally with initial roles."""

    email: str = Field(min_length=1, max_length=320)
    roles: list[RoleName] = Field(default_factory=list)


class AddRolesRequest(BaseModel):
    """Grant one or more roles to an existing member."""

    roles: list[RoleName] = Field(min_length=1)


class AssignableRolesResponse(BaseModel):
    """Role names a permissions admin may grant to members within an org."""

    roles: list[RoleName]
