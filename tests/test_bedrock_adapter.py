"""Unit tests for the Bedrock adapter. No network calls: Converse is mocked at _converse."""

# These tests replace the adapter's private Converse seam and inspect its request config.
# ruff: noqa: SLF001

import json
import logging
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel, Field
from temporalio.api.failure.v1 import Failure
from temporalio.converter import DataConverter

from common.llm.adapters.bedrock import (
    BedrockModelAdapter,
    StructuredOutputError,
    to_output_schema,
)
from common.llm.client import ChatBot


class House(BaseModel):
    color: str
    bedrooms: int


def _adapter() -> BedrockModelAdapter:
    return BedrockModelAdapter(
        model_id="eu.anthropic.claude-sonnet-5-5",
        region="eu-west-2",
        max_tokens=1000,
        read_timeout_seconds=10,
    )


def _response(*content: dict, stop_reason: str = "end_turn") -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": list(content)}},
        "stopReason": stop_reason,
        "usage": {"inputTokens": 10, "outputTokens": 5},
    }


def test_convert_messages_splits_system_merges_roles_and_drops_blanks():
    system, conversation = BedrockModelAdapter.convert_messages(
        [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Here is the transcript."},
            {"role": "user", "content": "Summarise it."},
            {"role": "assistant", "content": "   "},
            {"role": "user", "content": ""},
            {"role": "assistant", "content": "A summary."},
            {"role": "system", "content": "Use British English."},
            {"role": "user", "content": "Shorter, please."},
        ]
    )
    assert system == [{"text": "Be brief."}, {"text": "Use British English."}]
    assert conversation == [
        {"role": "user", "content": [{"text": "Here is the transcript."}, {"text": "Summarise it."}]},
        {"role": "assistant", "content": [{"text": "A summary."}]},
        {"role": "user", "content": [{"text": "Shorter, please."}]},
    ]


def test_convert_messages_rejects_unknown_role():
    with pytest.raises(ValueError, match="Invalid role"):
        BedrockModelAdapter.convert_messages([{"role": "tool", "content": "x"}])


def test_sdk_does_not_retry():
    assert _adapter()._client_config.retries["total_max_attempts"] == 1


@pytest.mark.asyncio
async def test_chat_joins_text_blocks_and_ignores_others():
    adapter = _adapter()
    adapter._converse = AsyncMock(
        return_value=_response(
            {"reasoningContent": {"reasoningText": {"text": "..."}}}, {"text": "Hello "}, {"text": "world"}
        )
    )
    assert await adapter.chat([{"role": "user", "content": "Hi"}]) == "Hello world"


@pytest.mark.asyncio
async def test_chat_warns_and_raises_when_max_tokens_reached(caplog):
    adapter = _adapter()
    adapter._converse = AsyncMock(return_value=_response({"text": "Truncated"}, stop_reason="max_tokens"))
    with caplog.at_level(logging.WARNING), pytest.raises(StructuredOutputError, match="max_tokens"):
        await adapter.chat([{"role": "user", "content": "Hi"}])
    assert "max output tokens reached" in caplog.text


@pytest.mark.asyncio
async def test_structured_chat_sends_json_schema_and_parses_reply():
    adapter = _adapter()
    adapter._converse = AsyncMock(return_value=_response({"text": '{"color": "red", "bedrooms": 3}'}))

    result = await adapter.structured_chat([{"role": "user", "content": "A red house, 3 bedrooms"}], House)

    assert result == House(color="red", bedrooms=3)
    text_format = adapter._converse.await_args.kwargs["output_config"]["textFormat"]
    assert text_format["type"] == "json_schema"
    json_schema = text_format["structure"]["jsonSchema"]
    assert json_schema["name"] == "House"
    assert json.loads(json_schema["schema"]) == to_output_schema(House.model_json_schema())


@pytest.mark.parametrize(
    ("text", "stop_reason"),
    [
        ('{"color": "red", "bedrooms": 3}', "max_tokens"),
        ('{"color": "red", "bedr', "max_tokens"),
        ("", "refusal"),
        ('{"color": "red"}', "end_turn"),
    ],
)
@pytest.mark.asyncio
async def test_structured_chat_raises_when_reply_does_not_validate(text, stop_reason):
    adapter = _adapter()
    adapter._converse = AsyncMock(return_value=_response({"text": text}, stop_reason=stop_reason))
    with pytest.raises(StructuredOutputError, match=stop_reason):
        await adapter.structured_chat([{"role": "user", "content": "A red house"}], House)


class Room(BaseModel):
    minimum: str = Field(max_length=10)
    area: float = Field(ge=0)


class Plan(BaseModel):
    rooms: list[Room] = Field(min_length=1)
    owner: Room | None = None


def test_to_output_schema_closes_objects_and_drops_unsupported_constraints():
    schema = to_output_schema(Plan.model_json_schema())

    assert schema["additionalProperties"] is False
    assert "minItems" not in schema["properties"]["rooms"]
    room = schema["$defs"]["Room"]
    assert room["additionalProperties"] is False
    # A property that shares a keyword's name is kept; only the constraints go.
    assert set(room["properties"]) == {"minimum", "area"}
    assert "maxLength" not in room["properties"]["minimum"]
    assert "minimum" not in room["properties"]["area"]


@pytest.mark.asyncio
async def test_converse_request_shape():
    adapter = _adapter()
    client = AsyncMock()
    client.converse.return_value = _response({"text": "ok"})
    session_client = AsyncMock()
    session_client.__aenter__.return_value = client
    adapter._session.create_client = lambda *_args, **_kwargs: session_client

    await adapter.chat([{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}])

    client.converse.assert_awaited_once_with(
        modelId="eu.anthropic.claude-sonnet-5-5",
        messages=[{"role": "user", "content": [{"text": "Hi"}]}],
        inferenceConfig={"maxTokens": 1000},
        system=[{"text": "Be brief."}],
    )


@pytest.mark.asyncio
async def test_chatbot_structured_chat_sends_history():
    adapter = AsyncMock()
    adapter.chat.return_value = "First answer"
    adapter.structured_chat.return_value = House(color="red", bedrooms=3)
    chatbot = ChatBot(adapter)

    await chatbot.chat([{"role": "user", "content": "First question"}])
    await chatbot.structured_chat([{"role": "user", "content": "Second question"}], House)

    assert adapter.structured_chat.await_args.kwargs["messages"] == [
        {"role": "user", "content": "First question"},
        {"role": "assistant", "content": "First answer"},
        {"role": "user", "content": "Second question"},
    ]
    assert chatbot.messages[-1] == {"role": "assistant", "content": House(color="red", bedrooms=3).model_dump_json()}


@pytest.mark.parametrize(("text", "reason"), [(" ", "end_turn"), ("partial", "content_filtered"), ("", "end_turn")])
@pytest.mark.asyncio
async def test_chat_rejects_unusable_text(text, reason):
    adapter = _adapter()
    adapter._converse = AsyncMock(return_value=_response({"text": text}, stop_reason=reason))
    with pytest.raises(StructuredOutputError, match=reason):
        await adapter.chat([{"role": "user", "content": "Hi"}])


@pytest.mark.asyncio
async def test_temporal_failure_omits_validation_input():
    adapter = _adapter()
    payload = json.dumps({"color": "red", "bedrooms": "confidential-example"})
    adapter._converse = AsyncMock(return_value=_response({"text": payload}))
    with pytest.raises(StructuredOutputError) as caught:
        await adapter.structured_chat([{"role": "user", "content": "Hi"}], House)

    failure = Failure()
    await DataConverter.default.encode_failure(caught.value, failure)
    assert "House" in failure.message
    assert b"confidential-example" not in failure.SerializeToString()
