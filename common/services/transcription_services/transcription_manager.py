import asyncio
import logging
import tempfile
import uuid
from pathlib import Path

import sentry_sdk

from common.audio.ffmpeg import convert_to_mp3, get_duration, get_num_audio_channels
from common.audio.speech_detection import SpeechCheck, detect_speech
from common.convert_american_to_british_spelling import convert_american_to_british_spelling
from common.database.postgres_database import SessionLocal
from common.database.postgres_models import Recording, Transcription
from common.services.exceptions import NoSpeechDetectedError, TranscriptionFailedError
from common.services.storage_services import get_storage_service
from common.services.transcription_services.adapter import AdapterType, TranscriptionAdapter
from common.services.transcription_services.aws import AWSTranscribeAdapter
from common.services.transcription_services.azure import AzureSpeechAdapter
from common.services.transcription_services.sibrwdx import SibrwdxAdapter
from common.settings import get_settings, get_structured_logger
from common.types import TranscriptionJobMessageData

logger = logging.getLogger(__name__)
slogger = get_structured_logger()

settings = get_settings()
SUPPORTED_FORMATS = {".mp3"}
# add any new adapters here
_adapters = {adapter.name: adapter for adapter in [AzureSpeechAdapter, AWSTranscribeAdapter, SibrwdxAdapter]}
storage_service = get_storage_service(get_settings().STORAGE_SERVICE_NAME)


async def _check_speech(file_path: Path, duration: float) -> SpeechCheck | None:
    """Logs why a transcript came back empty.

    Args:
        file_path: Path to the prepared local audio file.
        duration: Recording duration in seconds, included in diagnostic logs.

    Returns:
        The speech check result, or None if detection fails. No retry logic
    """
    try:
        speech = await asyncio.to_thread(detect_speech, file_path)
    except Exception:
        slogger.exception("Speech detection failed after an empty transcript")
        return None
    slogger.info(
        "[TAG]",
        tag="speech_check",
        has_speech=speech.has_speech,
        result=speech.result,
        max_volume_db=speech.max_volume_db,
        duration_seconds=duration,
    )
    return speech


class TranscriptionServiceManager:
    """Manager class that handles switching between different transcription adapters."""

    def __init__(self):
        self._available_adapters = self.get_available_services()

    def get_available_services(self) -> dict[str, TranscriptionAdapter]:
        """Get list of available (properly configured) services."""
        adapters = {}
        adapter_names = list(settings.TRANSCRIPTION_SERVICES)
        if SibrwdxAdapter.is_available():
            adapter_names.append(SibrwdxAdapter.name)
        for adapter_name in adapter_names:
            adapter = _adapters.get(adapter_name)
            if not adapter:
                logger.warning("Adapter not found %s", adapter_name)
            elif adapter is AWSTranscribeAdapter:
                # Async providers return a job to poll; the Temporal transcribe activity only
                # supports synchronous ones, so fail fast rather than register a dead service.
                msg = f"{adapter.name} is async and is not supported by the Temporal transcription workflow"
                raise RuntimeError(msg)
            elif not adapter.is_available():
                logger.warning("Transcription service %s is not available", adapter.name)
            else:
                logger.info("registered transcription service %s", adapter.name)
                adapters[adapter.name] = adapter
        if not adapters:
            logger.warning("No transcription services are available")

        return adapters

    def select_adaptor(self, duration_seconds: int, language: str = "en") -> TranscriptionAdapter:
        for adaptor in self._available_adapters.values():
            adapter_language = "cy" if adaptor.name == SibrwdxAdapter.name else "en"
            if adapter_language != language:
                continue
            if adaptor.max_audio_length >= duration_seconds:
                return adaptor
        msg = f"No transcription services are available. Available services: {self._available_adapters}"
        raise RuntimeError(msg)

    async def check_transcription(
        self, adapter_name: str, async_transcription_message_data: TranscriptionJobMessageData
    ) -> TranscriptionJobMessageData:
        adapter = self._available_adapters.get(adapter_name)
        if not adapter or not adapter.is_available():
            msg = f"Transcription service {adapter_name} is not available"
            raise TranscriptionFailedError(msg)
        transcription_job = await adapter.check(async_transcription_message_data)
        if transcription_job.transcript and adapter is not SibrwdxAdapter:
            for entry in transcription_job.transcript:
                entry["text"] = convert_american_to_british_spelling(entry["text"])
        return transcription_job

    async def perform_transcription_steps(
        self, transcription: Transcription, timeout_seconds: float | None = None, attempt: int = 1, language: str = "en"
    ) -> TranscriptionJobMessageData:
        """One provider attempt, with the caller's timeout budget and Temporal attempt number."""
        recording = transcription.recordings[0]
        file_extension = Path(recording.s3_file_key).suffix.lower()
        with tempfile.TemporaryDirectory() as tempdir:
            temp_file_path = Path(tempdir) / Path(recording.s3_file_key).name
            await storage_service.download(recording.s3_file_key, temp_file_path)
            recording, file_path, duration_seconds = await self.get_recording_to_process(
                recording=recording, temp_file_path=temp_file_path, file_extension=file_extension
            )
            with sentry_sdk.start_transaction(
                op="process", name="collect_file_metadata_before_transcription"
            ) as transaction:
                transaction.set_data("file_size", file_path.stat().st_size)
                transaction.set_data("file_type", file_path.suffix.lower())

            adapter = self.select_adaptor(int(duration_seconds), language)
            match adapter.adapter_type:
                case AdapterType.SYNCHRONOUS:
                    provider_options = {}
                    if adapter is AzureSpeechAdapter:
                        email = transcription.user.email if transcription.user else ""
                        provider_options["allow_fallbacks"] = not email.lower().endswith("@dwp.gov.uk")
                    elif adapter is SibrwdxAdapter:
                        provider_options["transcription_id"] = str(transcription.id)
                    transcription_job = await adapter.start(
                        audio_file_path_or_recording=file_path,
                        timeout_seconds=timeout_seconds,
                        attempt=attempt,
                        **provider_options,
                    )
                    transcript = transcription_job.transcript or []
                    has_text = any(character.isalnum() for entry in transcript for character in entry["text"])
                    if not has_text:
                        # This can happen during noisy but non voice audio such as "Speaker 1: ..."
                        await _check_speech(file_path, duration_seconds)
                        msg = "No speech detected in the recording"
                        raise NoSpeechDetectedError(msg)
                case AdapterType.ASYNC:
                    transcription_job = await adapter.start(
                        audio_file_path_or_recording=recording, timeout_seconds=timeout_seconds, attempt=attempt
                    )
                case _:
                    msg = "adapter not recognised"
                    raise RuntimeError(msg)

        return transcription_job

    @classmethod
    async def get_recording_to_process(
        cls, recording: Recording, temp_file_path: Path, file_extension: str
    ) -> tuple[Recording, Path, float]:
        num_channels = await asyncio.to_thread(get_num_audio_channels, temp_file_path)
        if file_extension in SUPPORTED_FORMATS and num_channels == 1:
            duration = await asyncio.to_thread(get_duration, temp_file_path)
            return recording, temp_file_path, duration

        with sentry_sdk.start_transaction(op="process", name="convert_mp3") as transaction:
            transaction.set_data("file_extension", file_extension)
            new_file_path = await asyncio.to_thread(convert_to_mp3, temp_file_path)

        duration = await asyncio.to_thread(get_duration, new_file_path)

        new_recording_id = uuid.uuid4()
        new_s3_key = str(Path(recording.s3_file_key).with_name(f"{new_recording_id}.mp3"))
        await storage_service.upload(new_s3_key, new_file_path)
        with SessionLocal() as session:
            new_recording = Recording(
                id=new_recording_id,
                s3_file_key=new_s3_key,
                user_id=recording.user_id,
                org_id=recording.org_id,
                transcription_id=recording.transcription_id,
            )
            session.add(new_recording)
            session.commit()
            session.refresh(new_recording)
        return new_recording, new_file_path, duration
