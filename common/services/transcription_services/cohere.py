import asyncio
import json
from pathlib import Path

from common.database.postgres_models import Recording
from common.services.errors import RetryableError
from common.services.transcription_services.adapter import AdapterType, TranscriptionAdapter
from common.settings import get_settings
from common.types import TranscriptionJobMessageData

settings = get_settings()
# cohere/inference.py's exit code for audio it cannot decode. Kept in step by tests/test_cohere.py: this module
# runs in images without the cohere folder, and inference.py runs without minute's packages.
UNREADABLE_AUDIO = 3


class CohereAdapter(TranscriptionAdapter):
    name = "cohere"
    adapter_type = AdapterType.SYNCHRONOUS
    max_audio_length = 17999

    @classmethod
    def is_available(cls) -> bool:
        return bool(settings.COHERE_PYTHON)

    @classmethod
    async def check(cls, data: TranscriptionJobMessageData) -> TranscriptionJobMessageData:
        return data

    @classmethod
    async def start(
        cls,
        audio_file_path_or_recording: Path | Recording,
        timeout_seconds: float | None = None,
        attempt: int = 1,  # noqa: ARG003
    ) -> TranscriptionJobMessageData:
        path = audio_file_path_or_recording
        if not isinstance(path, Path):
            msg = "Cohere requires a local audio file"
            raise TypeError(msg)
        output = path.with_suffix(".json")
        # Separate interpreter isolates CUDA dependencies and lets cancellation release GPU memory.
        process = await asyncio.create_subprocess_exec(
            settings.COHERE_PYTHON, "-m", "cohere.inference", str(path), str(output)
        )
        try:
            async with asyncio.timeout(timeout_seconds):
                returncode = await process.wait()
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if returncode == UNREADABLE_AUDIO:
            msg = "The recording could not be decoded"
            raise ValueError(msg)
        if returncode:
            # A crash, CUDA fault or out-of-memory kill may not recur on a fresh process, so let Temporal retry.
            msg = f"Cohere inference process exited with code {returncode}"
            raise RetryableError(msg)
        return TranscriptionJobMessageData(
            transcription_service=cls.name, transcript=json.loads(await asyncio.to_thread(output.read_text))
        )
