import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from cohere import inference
from common.services.errors import RetryableError, is_transient
from common.services.transcription_services import cohere


def test_assign_words_by_midpoint_and_split_long_pauses():
    words = [("Good", 0, 0.4), ("morning.", 0.5, 1), ("Hi.", 1.5, 2), ("Next", 5, 6)]
    turns = [(0, 1, "1"), (1.5, 6, "2")]
    assert inference.dialogue(words, turns) == [
        {"speaker": "1", "text": "Good morning.", "start_time": 0, "end_time": 1},
        {"speaker": "2", "text": "Hi.", "start_time": 1.5, "end_time": 2},
        {"speaker": "2", "text": "Next", "start_time": 5, "end_time": 6},
    ]
    assert inference.dialogue([], []) == []
    assert inference.dialogue(words, [])[0]["speaker"] == "1"


def test_chunks_cut_only_in_silence_and_skip_long_silence(monkeypatch):
    monkeypatch.setattr(inference, "RATE", 10)
    monkeypatch.setattr(inference, "CHUNK", 10)
    monkeypatch.setattr(inference, "PAD", 0.5)
    # Speech that fits joins one chunk with its pauses; the long silence before 20s is skipped beyond the padding.
    speech = [(10, 30), (40, 60), (70, 90), (200, 250)]
    assert inference.speech_chunks(speech, 300) == [(5, 95), (195, 255)]
    # A short pause where a chunk must end: the padding stops at the next speech, so chunks never overlap.
    assert inference.speech_chunks([(0, 50), (52, 120)], 130) == [(0, 52), (52, 125)]
    assert inference.speech_chunks([], 300) == []


def test_batches_group_similar_lengths_within_the_memory_bound(monkeypatch):
    monkeypatch.setattr(inference, "RATE", 10)
    monkeypatch.setattr(inference, "BATCH", 10)
    chunks = [(0, 50), (50, 60), (60, 100), (100, 110)]
    assert inference.batches(chunks) == [[(50, 60), (100, 110)], [(60, 100), (0, 50)]]


def test_words_get_global_time_in_spoken_order(monkeypatch):
    monkeypatch.setattr(inference, "RATE", 10)
    batches = []

    def recognise(audios):
        batches.append([audio[0] for audio in audios])
        said = {5: ("hello", (1, 1.5)), 195: ("again", (0.2, 0.6))}
        return [
            {"text": said[audio[0]][0], "chunks": [dict(zip(("text", "timestamp"), said[audio[0]], strict=False))]}
            for audio in audios
        ]

    words = list(inference.timed_words(range(300), recognise, [(5, 95), (195, 255)]))
    assert words == [("hello", 1.5, 2.0), ("again", pytest.approx(19.7), pytest.approx(20.1))]
    assert batches == [[195, 5]]  # One batch, shortest chunk first.


def test_unaligned_words_are_preserved():
    result = inference.restore_missing_words(
        {
            "chunks": [{"text": "first", "timestamp": (0, 1)}, {"text": "last", "timestamp": (2, 3)}],
            "unaligned_words": [{"text": "middle", "index": 1}],
        },
        3,
    )
    assert result[1] == {"text": "middle", "timestamp": (1, 2)}
    assert inference.restore_missing_words({"text": "", "chunks": []}, 1) == []


@pytest.fixture
def process(monkeypatch):
    child = Mock(returncode=0, wait=AsyncMock(return_value=0))
    monkeypatch.setattr(cohere.settings, "COHERE_PYTHON", "/opt/model/bin/python")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=child))
    return child


@pytest.mark.asyncio
async def test_adapter_returns_minute_entries(tmp_path, process):
    entries = [{"speaker": "1", "text": "Hello.", "start_time": 0.1, "end_time": 0.6}]
    (tmp_path / "audio.json").write_text(json.dumps(entries))
    job = await cohere.CohereAdapter.start(tmp_path / "audio.mp3")
    assert job.transcription_service == "cohere"
    assert job.transcript == entries
    process.kill.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("returncode", [1, -9])  # A crash or CUDA fault, or the kernel's out-of-memory kill.
async def test_failed_process_is_retried_not_silence(tmp_path, process, returncode):
    process.wait.return_value = process.returncode = returncode
    with pytest.raises(RetryableError, match=str(returncode)) as failure:
        await cohere.CohereAdapter.start(tmp_path / "audio.mp3")
    assert is_transient(failure.value)


@pytest.mark.asyncio
async def test_unreadable_audio_is_not_retried(tmp_path, process):
    assert cohere.UNREADABLE_AUDIO == inference.UNREADABLE_AUDIO
    process.wait.return_value = process.returncode = inference.UNREADABLE_AUDIO
    with pytest.raises(ValueError, match="could not be decoded") as failure:
        await cohere.CohereAdapter.start(tmp_path / "audio.mp3")
    assert not is_transient(failure.value)


def test_inference_exits_with_a_code_for_unreadable_audio(tmp_path, monkeypatch):
    def unreadable(path):
        raise inference.UnreadableAudioError(path)

    monkeypatch.setattr(inference, "transcribe", unreadable)
    assert inference.main([str(tmp_path / "audio.mp3"), str(tmp_path / "audio.json")]) == inference.UNREADABLE_AUDIO
    monkeypatch.setattr(inference, "transcribe", lambda _path: [{"speaker": "1", "text": "Hi."}])
    assert inference.main([str(tmp_path / "audio.mp3"), str(tmp_path / "audio.json")]) == 0
    assert json.loads((tmp_path / "audio.json").read_text()) == [{"speaker": "1", "text": "Hi."}]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [TimeoutError, asyncio.CancelledError])
async def test_stop_inference_when_activity_ends(tmp_path, process, failure):
    process.returncode = None
    process.wait.side_effect = [failure, -9]
    with pytest.raises(failure):
        await cohere.CohereAdapter.start(tmp_path / "audio.mp3")
    process.kill.assert_called_once()
    assert process.wait.await_count == 2
