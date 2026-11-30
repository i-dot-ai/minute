from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError, field_validator

from common.database.postgres_models import DialogueEntry
from common.llm.client import FastOrBestLLM, create_default_chatbot
from common.prompts import get_meeting_title_prompt

_keyword_adapter = TypeAdapter(
    Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")
    ]
)


class MeetingTitleResponse(BaseModel):
    title: str = Field(description="A short title for the meeting")
    keywords: list[str] = Field(description="Short search terms or phrases")

    @field_validator("keywords")
    @classmethod
    def normalize_keywords(cls, keywords: list[str]) -> list[str]:
        # Azure OpenAI's structured output schema does not support length constraints.
        unique: dict[str, str] = {}
        for keyword in keywords:
            try:
                phrase = " ".join(_keyword_adapter.validate_python(keyword).split())
            except ValidationError:
                continue
            unique.setdefault(phrase.casefold(), phrase)
        return list(unique.values())


async def generate_meeting_title(transcript: list[DialogueEntry]) -> MeetingTitleResponse:
    """Generate the title and keywords in one call; the activity retries provider failures."""
    chatbot = create_default_chatbot(fast_or_best=FastOrBestLLM.FAST)
    return await chatbot.structured_chat(
        messages=get_meeting_title_prompt(transcript=transcript), response_format=MeetingTitleResponse
    )
