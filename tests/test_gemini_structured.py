from types import SimpleNamespace

import pytest
from google.genai.types import Candidate, FinishReason, GenerateContentConfig
from pydantic import BaseModel

from common.llm.adapters import StructuredOutputError, gemini


class Reply(BaseModel):
    text: str


def adapter_for(monkeypatch, reason, text, parsed=None):
    async def generate_content(**_kwargs):
        candidates = [Candidate(finish_reason=reason)] if reason else []
        return SimpleNamespace(candidates=candidates, parsed=parsed, text=text)

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setattr(gemini.genai, "Client", lambda **_kwargs: client)
    return gemini.GeminiModelAdapter(model="gemini", generate_content_config=GenerateContentConfig())


MESSAGES = [{"role": "user", "content": "hi"}]


@pytest.mark.asyncio
async def test_unparsed_reply_raises_structured_output_error(monkeypatch):
    adapter = adapter_for(monkeypatch, FinishReason.STOP, "not json")
    with pytest.raises(StructuredOutputError):
        await adapter.structured_chat(MESSAGES, Reply)


@pytest.mark.parametrize("reason", [FinishReason.MAX_TOKENS, FinishReason.SAFETY, None])
@pytest.mark.asyncio
async def test_incomplete_reply_rejected_even_if_parseable(monkeypatch, reason):
    adapter = adapter_for(monkeypatch, reason, "partial", Reply(text="partial"))
    with pytest.raises(StructuredOutputError):
        await adapter.structured_chat(MESSAGES, Reply)
    with pytest.raises(StructuredOutputError):
        await adapter.chat(MESSAGES)


@pytest.mark.asyncio
async def test_completed_reply(monkeypatch):
    reply = Reply(text="complete")
    adapter = adapter_for(monkeypatch, FinishReason.STOP, reply.text, reply)
    assert await adapter.chat(MESSAGES) == reply.text
    assert await adapter.structured_chat(MESSAGES, Reply) == reply


@pytest.mark.parametrize("text", [None, "  "])
@pytest.mark.asyncio
async def test_empty_reply_rejected(monkeypatch, text):
    adapter = adapter_for(monkeypatch, FinishReason.STOP, text)
    with pytest.raises(StructuredOutputError):
        await adapter.chat(MESSAGES)
