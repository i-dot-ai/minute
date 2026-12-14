import json
import logging
from typing import Any, TypeVar

from aiobotocore.session import get_session
from botocore.config import Config
from pydantic import BaseModel, ValidationError

from .base import ModelAdapter, StructuredOutputError

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# Keywords Bedrock structured output rejects. Pydantic still enforces them when the reply is validated.
UNSUPPORTED_SCHEMA_KEYWORDS = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "uniqueItems",
    }
)


def to_output_schema(schema: Any) -> Any:
    """Make a Pydantic JSON schema acceptable to Bedrock structured output.

    Every object gets `additionalProperties: false` (Bedrock requires it) and unsupported
    constraint keywords are removed. Property names are left alone, so a field called
    `minimum` survives.
    """
    if isinstance(schema, list):
        return [to_output_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result: dict[str, Any] = {}
    for key, value in schema.items():
        if key in UNSUPPORTED_SCHEMA_KEYWORDS:
            continue
        if key in {"properties", "$defs"}:
            result[key] = {name: to_output_schema(sub) for name, sub in value.items()}
        else:
            result[key] = to_output_schema(value)
    if result.get("type") == "object" or "properties" in result:
        result["additionalProperties"] = False
    return result


class BedrockModelAdapter(ModelAdapter):
    """Calls an Amazon Bedrock model through the Converse API.

    Messages arrive in the OpenAI shape the rest of the app uses ({"role", "content"}) and are
    converted here. The SDK makes a single attempt: Temporal owns retries, and is_transient in
    common/services/errors.py decides which Bedrock errors are worth retrying.
    """

    def __init__(
        self,
        model_id: str,
        region: str | None,
        max_tokens: int,
        read_timeout_seconds: int,
    ) -> None:
        self._model_id = model_id
        self._region = region
        self._inference_config = {"maxTokens": max_tokens}
        self._client_config = Config(
            retries={"total_max_attempts": 1, "mode": "standard"},
            read_timeout=read_timeout_seconds,
        )
        self._session = get_session()

    @staticmethod
    def convert_messages(messages: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
        """Split OpenAI-style messages into Converse `system` blocks and `messages` turns.

        System messages become system blocks wherever they appear. Blank content is dropped, and
        consecutive turns with the same role are merged, since Converse needs user and assistant
        turns to alternate.
        """
        system: list[dict[str, str]] = []
        conversation: list[dict[str, Any]] = []
        for message in messages:
            role = message["role"]
            content = message.get("content") or ""
            if not content.strip():
                continue
            if role == "system":
                system.append({"text": content})
            elif role in {"user", "assistant"}:
                if conversation and conversation[-1]["role"] == role:
                    conversation[-1]["content"].append({"text": content})
                else:
                    conversation.append({"role": role, "content": [{"text": content}]})
            else:
                msg = f"Invalid role: {role}"
                raise ValueError(msg)
        return system, conversation

    async def _converse(
        self, messages: list[dict[str, str]], output_config: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        system, conversation = self.convert_messages(messages)
        request: dict[str, Any] = {
            "modelId": self._model_id,
            "messages": conversation,
            "inferenceConfig": self._inference_config,
        }
        if system:
            request["system"] = system
        if output_config:
            request["outputConfig"] = output_config
        async with self._session.create_client(
            "bedrock-runtime", region_name=self._region, config=self._client_config
        ) as client:
            return await client.converse(**request)

    def _warn_if_truncated(self, response: dict[str, Any]) -> None:
        if response.get("stopReason") == "max_tokens":
            usage = response.get("usage", {})
            logger.warning(
                "max output tokens reached: model: %s input_tokens: %s output_tokens: %s",
                self._model_id,
                usage.get("inputTokens"),
                usage.get("outputTokens"),
            )

    @staticmethod
    def _text(response: dict[str, Any]) -> str:
        reason = response.get("stopReason")
        blocks = response.get("output", {}).get("message", {}).get("content", [])

        text = "".join(block["text"] for block in blocks if "text" in block)

        if reason != "end_turn" or not text.strip():
            message = f"Unusable Bedrock response (stop_reason: {reason})"
            raise StructuredOutputError(message)

        return text


    async def chat(self, messages: list[dict[str, str]]) -> str:
        response = await self._converse(messages)
        self._warn_if_truncated(response)
        return self._text(response)

    async def structured_chat(self, messages: list[dict[str, str]], response_format: type[T]) -> T:
        output_config = {
            "textFormat": {
                "type": "json_schema",
                "structure": {
                    "jsonSchema": {
                        "name": response_format.__name__,
                        "schema": json.dumps(to_output_schema(response_format.model_json_schema())),
                    }
                },
            }
        }
        response = await self._converse(messages, output_config=output_config)
        self._warn_if_truncated(response)
        try:
            return response_format.model_validate_json(self._text(response))
        except ValidationError as e:
            msg = (
                f"{self._model_id} did not return a valid {response_format.__name__} "
                f"(stop_reason: {response.get('stopReason')})"
            )
            raise StructuredOutputError(msg) from None
