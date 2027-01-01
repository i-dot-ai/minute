import logging

from common.database.postgres_models import Minute
from common.prompts.files import prompt_version, render_prompt
from common.prompts.messages import escape_user_text, system_message, transcript_message
from common.templates.default.general_minutes import GeneralMinutes, agenda_lines, render_general
from common.templates.structured_call import generate_structured
from common.templates.types import Template
from common.types import AgendaUsage

logger = logging.getLogger(__name__)

PROMPTS = ("system.minutes", "tasks.general")


class General(Template):
    """Minutes in General's seven sections, written in one structured call.

    The shared system prompt, the numbered transcript and the General task (with the user's agenda, if any) go to
    the model; it returns ``GeneralMinutes``, with citations on each point, and code renders the Markdown. There is
    no separate citation pass.
    """

    name = "General"
    category = "Common"
    description = "Standard meeting summary with key points, decisions, and action items"
    citations_required = False
    agenda_usage = AgendaUsage.OPTIONAL

    @classmethod
    async def generate(cls, minute: Minute) -> str:
        entries = minute.transcription.dialogue_entries or []
        agenda = agenda_lines(minute.agenda)
        task = render_prompt("tasks.general", agenda=escape_user_text("\n".join(agenda)) if agenda else None)
        messages = [system_message(), transcript_message(entries), {"role": "user", "content": task}]

        logger.info("%s: General prompt versions %s", minute.id, {key: prompt_version(key) for key in PROMPTS})
        return await generate_structured(
            messages,
            GeneralMinutes,
            lambda minutes: render_general(minutes, len(entries), agenda),
            f"{minute.id}: General",
        )
