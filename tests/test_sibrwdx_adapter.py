import asyncio
from uuid import uuid4

import httpx
import pytest

from common.services.exceptions import TranscriptionFailedError
from common.services.transcription_services import sibrwdx
from common.services.transcription_services.sibrwdx import SibrwdxAdapter


@pytest.fixture(autouse=True)
def endpoint(monkeypatch):
    monkeypatch.setattr(sibrwdx.settings, "SIBRWDX_URL", "http://sibrwdx.test/transcribe/sync")


@pytest.mark.asyncio
@pytest.mark.parametrize("segments", [[], [{"speaker": "SPEAKER_00", "text": "Bore da", "start": 0.5, "end": 2.0}]])
async def test_sibrwdx_uploads_audio_and_id_and_maps_segments(monkeypatch, tmp_path, segments):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"test audio")
    transcription_id = str(uuid4())
    real_client = httpx.AsyncClient

    async def respond(request):
        assert str(request.url) == sibrwdx.settings.SIBRWDX_URL
        assert request.method == "POST"
        body = await request.aread()
        assert b'name="transcription_id"' in body
        assert transcription_id.encode() in body
        assert b'name="file"; filename="audio.mp3"' in body
        assert b"test audio" in body
        return httpx.Response(200, json={"language": "cy", "segments": segments})

    def client(**kwargs):
        assert kwargs["timeout"] == 960
        return real_client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(sibrwdx.httpx, "AsyncClient", client)
    result = await SibrwdxAdapter.start(audio, transcription_id=transcription_id, timeout_seconds=1200)
    assert await SibrwdxAdapter.check(result) is result
    assert result.transcription_service == "sibrwdx"
    assert result.transcript == [
        {"speaker": s["speaker"], "text": s["text"], "start_time": s["start"], "end_time": s["end"]} for s in segments
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "payload", "error"),
    [
        (503, {"detail": "unavailable"}, httpx.HTTPStatusError),
        (200, {"segments": [{"text": "missing timestamps"}]}, TranscriptionFailedError),
        (200, {"segments": [{"speaker": "A", "text": "hi", "start": "invalid", "end": 1}]}, TranscriptionFailedError),
        (200, {"segments": None}, TranscriptionFailedError),
        (200, {"segments": {}}, TranscriptionFailedError),
        (200, {}, TranscriptionFailedError),
        (200, [], TranscriptionFailedError),
    ],
)
async def test_sibrwdx_rejects_http_errors_and_malformed_responses(monkeypatch, tmp_path, status, payload, error):
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"test audio")
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        sibrwdx.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(lambda _request: httpx.Response(status, json=payload)), **kwargs
        ),
    )
    with pytest.raises(error):
        await SibrwdxAdapter.start(audio, transcription_id=str(uuid4()))


@pytest.mark.asyncio
async def test_sibrwdx_requires_audio_path_and_transcription_id(tmp_path):
    with pytest.raises(TypeError, match="requires a local audio file"):
        await SibrwdxAdapter.start("not a Path", transcription_id=str(uuid4()))
    with pytest.raises(ValueError, match="requires a transcription_id"):
        await SibrwdxAdapter.start(tmp_path / "audio.mp3")


@pytest.mark.asyncio
async def test_sibrwdx_whole_request_obeys_activity_budget(monkeypatch, tmp_path):
    async def hang(*_args, **_kwargs):
        await asyncio.Event().wait()

    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"test audio")
    monkeypatch.setattr(sibrwdx.httpx.AsyncClient, "post", hang)
    with pytest.raises(TimeoutError):
        await SibrwdxAdapter.start(audio, transcription_id=str(uuid4()), timeout_seconds=0.01)
