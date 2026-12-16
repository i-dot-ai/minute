import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from cohere import inference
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


def test_overlap_keeps_one_copy_and_global_time(monkeypatch):
    monkeypatch.setattr(inference, "RATE", 10)
    monkeypatch.setattr(inference, "WINDOW", 4)
    windows = []

    def recognise(samples):
        windows.append(len(samples))
        offset = samples[0] / 10
        return {
            "text": "just there",
            "chunks": [
                {"text": "just", "timestamp": (3 - offset, 3.5 - offset)},
                {"text": "there", "timestamp": (3.75 - offset, 4.25 - offset)},
            ],
        }

    assert list(inference.timed_words(range(80), recognise)) == [("just", 3, 3.5), ("there", 3.75, 4.25)]
    assert windows == [60, 60]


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
async def test_failed_process_is_not_silence(tmp_path, process):
    process.wait.return_value = 1
    process.returncode = 1
    with pytest.raises(ChildProcessError):
        await cohere.CohereAdapter.start(tmp_path / "audio.mp3")


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [TimeoutError, asyncio.CancelledError])
async def test_stop_inference_when_activity_ends(tmp_path, process, failure):
    process.returncode = None
    process.wait.side_effect = [failure, -9]
    with pytest.raises(failure):
        await cohere.CohereAdapter.start(tmp_path / "audio.mp3")
    process.kill.assert_called_once()
    assert process.wait.await_count == 2
