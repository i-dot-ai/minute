import asyncio
import json
from pathlib import Path

from common.database.postgres_models import Recording
from common.services.transcription_services.adapter import AdapterType, TranscriptionAdapter
from common.settings import get_settings
from common.types import TranscriptionJobMessageData

settings = get_settings()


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
                if await process.wait():
                    msg = "Cohere inference process failed"
                    raise ChildProcessError(msg)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        return TranscriptionJobMessageData(
            transcription_service=cls.name, transcript=json.loads(await asyncio.to_thread(output.read_text))
        )
