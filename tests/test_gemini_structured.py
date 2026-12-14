from types import SimpleNamespace

import pytest
from google.genai.types import GenerateContentConfig
from pydantic import BaseModel

from common.llm.adapters import StructuredOutputError, gemini


class Reply(BaseModel):
    text: str


@pytest.mark.asyncio
async def test_unparsed_reply_raises_structured_output_error(monkeypatch):
    async def generate_content(**_kwargs):
        return SimpleNamespace(parsed=None, text="not json")

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setattr(gemini.genai, "Client", lambda **_kwargs: client)
    adapter = gemini.GeminiModelAdapter(model="gemini", generate_content_config=GenerateContentConfig())
    with pytest.raises(StructuredOutputError):
        await adapter.structured_chat([{"role": "user", "content": "hi"}], Reply)
