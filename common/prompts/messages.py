"""The messages every call on the new prompt path starts with, and escaping for text we don't control."""

import re

from common.database.postgres_models import DialogueEntry
from common.format_transcript import transcript_as_index_speaker_and_utterance
from common.prompts.files import render_prompt

# Tags the prompts use to mark text from users or the meeting. Only these are neutralised: summaries and
# templates legitimately contain other HTML.
_OUR_TAGS = re.compile(r"<(/?)(transcript|agenda|template|instructions|questions)(?=[\s>/])([^>]*)>", re.IGNORECASE)


def escape_user_text(text: str) -> str:
    """Neutralise our own tags in text we don't control, so it can't close or open a block early."""
    return _OUR_TAGS.sub(r"&lt;\1\2\3&gt;", text)


def system_message() -> dict[str, str]:
    """The shared system prompt, the same for every call on the new path."""
    return {"role": "system", "content": render_prompt("system.minutes")}


def transcript_message(entries: list[DialogueEntry]) -> dict[str, str]:
    """The transcript as a user message, each turn numbered by its position in ``entries``.

    The numbers are the ones citations use, so they must match the list the editor opens.
    """
    escaped: list[DialogueEntry] = [
        {**entry, "speaker": escape_user_text(entry["speaker"]), "text": escape_user_text(entry["text"])}
        for entry in entries
    ]
    return {
        "role": "user",
        "content": f"<transcript>\n{transcript_as_index_speaker_and_utterance(escaped)}\n</transcript>",
    }
