"""Transcription workflow. Deterministic orchestration only: no I/O, no service imports.

Activities are referenced by name so the workflow sandbox never imports the
transcription stack (ffmpeg, DB, LLM clients). They run in common/workflows/activities/
and pass only ids and small values: transcripts and summaries stay in Postgres.

The STT step heartbeats (only it, since it blocks longest on a provider with no progress to report),
so an abrupt worker death is retried in its heartbeat_timeout; every step still has a start_to_close
timeout above its slowest healthy run, and the SDK cancels an attempt locally when it expires. The
STT step's timeout scales with the audio duration measured by prepare_audio.
"""

from dataclasses import dataclass
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

# One task queue per limited resource. A queue's worker slot count is that resource's cap:
# total concurrency = slots x worker processes polling the queue (worker/temporal_worker.py).
TASK_QUEUE = "transcription"  # workflow tasks + DB status writes (fast, uncapped)
STT_TASK_QUEUE = "stt"  # prepare_audio + transcribe: ffmpeg and Azure STT, capped by STT_MAX_CONCURRENCY
LLM_TASK_QUEUE = "llm"  # speakers, title, summary: shared Gemini quota, capped by MAX_LLM_PROCESSES

PREPARE_AUDIO = "prepare_audio"
TRANSCRIBE = "transcribe"
AWAIT_SCAN_RESULT = "await_scan_result"
FAIL_TRANSCRIPTION = "fail_transcription"
IDENTIFY_SPEAKERS = "identify_speakers"
GENERATE_TITLE = "generate_title"
COMPLETE_TRANSCRIPTION = "complete_transcription"
SUMMARISE = "summarise"
FAIL_SUMMARISE = "fail_summarise"
AUDIO_SECONDS_MEMO = "AudioDurationSeconds"
TRANSCRIBE_SECONDS_MEMO = "TranscribeSeconds"

# STT timeout = floor + factor x audio duration. Measured: Azure took 119s for a 2h file (~2% of
# the duration), so 10% is ~5x headroom; the floor covers download, upload and short files.
# 2h audio -> 17 min, 5h (Azure's limit) -> 35 min.
STT_TIMEOUT_FLOOR = timedelta(minutes=5)
STT_TIMEOUT_PER_AUDIO_SECOND = 0.1
# Part of the STT activity timeout kept back from the provider's budget for the mp3 download, so a
# hung provider fails as a retryable error rather than by exhausting the activity timeout.
STT_DOWNLOAD_MARGIN = timedelta(minutes=1)

MALWARE_SCAN_MAX_WAIT = timedelta(minutes=10)
MALWARE_SCAN_ATTEMPT_TIMEOUT = timedelta(seconds=30)

# Each Temporal attempt makes one request, rotating through configured Azure regions.
# Four attempts visit all three regions and then retry the primary, with backoff between them.
_STT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=30),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=5),
    maximum_attempts=4,
)
# prepare_audio (download + ffmpeg): a couple of quick retries for transient S3/ffmpeg hiccups.
_PREPARE_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=1),
    maximum_attempts=3,
)
# Malware scan: the activity raises a retryable error while GuardDuty's verdict is still
# PENDING, so Temporal re-polls.
_MALWARE_SCAN_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=10),
    backoff_coefficient=1.0,
    maximum_interval=timedelta(seconds=10),
    maximum_attempts=0,  # infinite
)
# The LLM client does not retry; Temporal owns it, so give transient provider errors a few tries.
# Shared with the minute-version workflows (same LLM activities, same task queue).
LLM_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=15),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=5,
)
# Status transitions (complete/fail): cheap, idempotent writes, so ride out a DB blip rather than
# giving up after ~30s. The 2min cap is reached and the last two waits hold there (~6min total).
DB_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=10,
)


@dataclass
class PreparedAudio:
    duration_seconds: float
    upload_size_bytes: int | None = None  # Older activity results contain only duration.


@dataclass
class TranscribeInput:
    minute_id: str
    stt_timeout_seconds: float
    language: str = "en"


@dataclass
class FailTranscriptionInput:
    minute_id: str
    error: str


def workflow_id(transcription_id: str) -> str:
    return f"transcription-{transcription_id}"


def stt_timeout(duration_seconds: float, language: str = "en") -> timedelta:
    timeout = STT_TIMEOUT_FLOOR + timedelta(seconds=duration_seconds * STT_TIMEOUT_PER_AUDIO_SECOND)
    # Sibrwdx needs up to 960s even for short recordings, plus time to download the audio.
    return max(timeout, timedelta(seconds=960) + STT_DOWNLOAD_MARGIN) if language == "cy" else timeout


@workflow.defn(name="TranscriptionWorkflow")
class TranscriptionWorkflow:
    @workflow.run
    async def run(self, minute_id: str, language: str = "en") -> dict[str, str]:
        """Returns the outcome of each optional step, e.g. {"title": "failed: ..."}."""
        try:
            return await self._run(minute_id, language)
        except ActivityError as e:
            # Retries exhausted (or a non-retryable failure) anywhere in the run: mark the row
            # terminal now rather than leaving it IN_PROGRESS for the 24h cleanup sweeper.
            await workflow.execute_activity(
                FAIL_TRANSCRIPTION,
                FailTranscriptionInput(minute_id=minute_id, error=str(e.cause)),
                task_queue=TASK_QUEUE,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=DB_RETRY,
            )
            raise

    async def _run(self, minute_id: str, language: str) -> dict[str, str]:
        transcription_id = await self._transcribe(minute_id, language)
        if not transcription_id:
            # No speech: the activity completed the row; there is nothing to enrich or summarise.
            return {TRANSCRIBE: "no speech detected"}

        outcome: dict[str, str] = {}
        # Speaker naming before title and summary: both are generated from the named transcript.
        outcome[IDENTIFY_SPEAKERS] = await self._optional(
            IDENTIFY_SPEAKERS, transcription_id, timedelta(minutes=10), LLM_RETRY
        )
        outcome[GENERATE_TITLE] = await self._optional(
            GENERATE_TITLE, transcription_id, timedelta(minutes=10), LLM_RETRY
        )

        completed: bool = await workflow.execute_activity(
            COMPLETE_TRANSCRIPTION,
            transcription_id,
            task_queue=TASK_QUEUE,
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=DB_RETRY,
        )
        if not completed:
            skipped = "skipped: transcription deleted or no longer in progress"
            outcome[SUMMARISE] = skipped
            return outcome

        # The transcript and optional enrichment are now usable; summary failure must not undo them.
        outcome[SUMMARISE] = await self._optional(SUMMARISE, minute_id, timedelta(minutes=30), LLM_RETRY)
        return outcome

    async def _transcribe(self, minute_id: str, language: str) -> str:
        if workflow.patched("malware-scan-gate"):
            await workflow.execute_activity(
                AWAIT_SCAN_RESULT,
                minute_id,
                task_queue=STT_TASK_QUEUE,
                start_to_close_timeout=MALWARE_SCAN_ATTEMPT_TIMEOUT,
                schedule_to_close_timeout=MALWARE_SCAN_MAX_WAIT,
                retry_policy=_MALWARE_SCAN_RETRY,
            )

        audio: PreparedAudio = await workflow.execute_activity(
            PREPARE_AUDIO,
            minute_id,
            result_type=PreparedAudio,
            task_queue=STT_TASK_QUEUE,
            start_to_close_timeout=timedelta(minutes=10),  # 2h wav converted in ~22s
            retry_policy=_PREPARE_RETRY,
        )
        if workflow.patched("transcription-audio-memo"):
            memo = {AUDIO_SECONDS_MEMO: audio.duration_seconds}
            if audio.upload_size_bytes is not None:
                memo["AudioUploadSizeMb"] = audio.upload_size_bytes / 1_000_000
            workflow.upsert_memo(memo)
        elif workflow.patched("audio-seconds-memo"):
            # Preserve the Memo command recorded by workflows started on the status-page branch.
            workflow.upsert_memo({"audio_seconds": audio.duration_seconds})
        timeout = stt_timeout(audio.duration_seconds, language)
        start = workflow.now()
        transcription_id = await workflow.execute_activity(
            TRANSCRIBE,
            TranscribeInput(
                minute_id=minute_id,
                stt_timeout_seconds=(timeout - STT_DOWNLOAD_MARGIN).total_seconds(),
                language=language,
            ),
            result_type=str,
            task_queue=STT_TASK_QUEUE,
            start_to_close_timeout=timeout,
            # The activity heartbeats every 15s; the server throttles sends to ~0.8x this, leaving a
            # comfortable margin, so a killed worker is retried in ~90s rather than up to the (much
            # longer) start_to_close.
            heartbeat_timeout=timedelta(seconds=90),
            retry_policy=_STT_RETRY,
        )
        # Transcribe is the pipeline's only audio-length-dependent phase; recording its wall-clock
        # (queue wait and retries included) lets the status page split fixed overhead from the
        # per-audio rate via visibility alone. Patched: older replays must not emit this command.
        if workflow.patched("transcribe-seconds-memo"):
            workflow.upsert_memo({TRANSCRIBE_SECONDS_MEMO: (workflow.now() - start).total_seconds()})
        return transcription_id

    async def _optional(self, step: str, arg: str, start_to_close: timedelta, retry: RetryPolicy) -> str:
        """Optional LLM steps degrade: a failure is recorded in the outcome and the run carries on."""
        try:
            await workflow.execute_activity(
                step,
                arg,
                task_queue=LLM_TASK_QUEUE,
                start_to_close_timeout=start_to_close,
                retry_policy=retry,
            )
        except ActivityError as e:
            workflow.logger.warning("Optional step %s failed: %s", step, e.cause)
            if step == SUMMARISE:
                await workflow.execute_activity(
                    FAIL_SUMMARISE,
                    FailTranscriptionInput(minute_id=arg, error=str(e.cause)),
                    task_queue=TASK_QUEUE,
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=DB_RETRY,
                )
            return f"failed: {e.cause}"
        return "ok"
