"""One structured model call that's rendered by code, retried once if the reply can't be used."""

import logging
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel

from common.llm.adapters import StructuredOutputError
from common.llm.client import ModelTier, get_chatbot

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# An unusable structured reply (invalid JSON, cut off, or rejected by the renderer) is retried here: the activity
# treats StructuredOutputError as a terminal failure, so Temporal wouldn't retry it.
ATTEMPTS = 2


async def generate_structured(
    messages: list[dict[str, str]], response_format: type[T], render: Callable[[T], str], label: str
) -> str:
    """Ask the primary model for ``response_format`` and render it, retrying once on ``StructuredOutputError``.

    Raises:
        StructuredOutputError: If both attempts give a reply that can't be used.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            # A fresh chatbot each time, so a failed attempt isn't sent back as conversation history.
            reply = await get_chatbot(ModelTier.PRIMARY).structured_chat(messages, response_format=response_format)
            return render(reply)
        except StructuredOutputError:
            if attempt == ATTEMPTS:
                raise
            logger.warning("%s: reply unusable on attempt %d; retrying", label, attempt)
    msg = "unreachable"
    raise AssertionError(msg)
