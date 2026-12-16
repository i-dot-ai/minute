from enum import Enum, auto
from typing import TypeVar

from pydantic import BaseModel

from common.llm.adapters import BedrockModelAdapter, ModelAdapter
from common.settings import get_settings

T = TypeVar("T", bound=BaseModel)


class ChatBot:
    """A conversation with a model: each call sends the history so far plus the new messages.

    It does not retry: the Temporal activity that calls it does.
    """

    def __init__(self, adapter: ModelAdapter) -> None:
        self.adapter = adapter
        self.messages: list[dict[str, str]] = []

    async def chat(self, messages: list[dict[str, str]]) -> str:
        response = await self.adapter.chat(messages=self.messages + messages)
        self.messages.extend(messages)
        self.messages.append({"role": "assistant", "content": response})
        return response

    async def structured_chat(self, messages: list[dict[str, str]], response_format: type[T]) -> T:
        response = await self.adapter.structured_chat(
            messages=self.messages + messages, response_format=response_format
        )
        self.messages.extend(messages)
        self.messages.append({"role": "assistant", "content": response.model_dump_json()})
        return response


class ModelTier(Enum):
    PRIMARY = auto()  # minute generation and other high-complexity tasks
    LIGHTWEIGHT = auto()  # titles, speakers, citations, AI edits


def create_chatbot(model_name: str) -> ChatBot:
    """A ChatBot for a Bedrock model. Sampling uses the model's defaults: Claude Sonnet 5.5 rejects others."""
    settings = get_settings()
    adapter = BedrockModelAdapter(
        model_id=model_name,
        region=settings.AWS_REGION,
        max_tokens=settings.BEDROCK_MAX_OUTPUT_TOKENS,
        read_timeout_seconds=settings.BEDROCK_READ_TIMEOUT_SECONDS,
    )
    return ChatBot(adapter)


def model_for(tier: ModelTier) -> str:
    """The Bedrock model that serves this tier."""
    settings = get_settings()
    return settings.BEDROCK_PRIMARY_MODEL if tier == ModelTier.PRIMARY else settings.BEDROCK_LIGHTWEIGHT_MODEL


def get_chatbot(tier: ModelTier) -> ChatBot:
    """A ChatBot for the tier's model."""
    return create_chatbot(model_for(tier))
