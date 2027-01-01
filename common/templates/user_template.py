"""Minutes from a user's own template, document or form, in one structured call.

Code reads the template into a layout (see ``common.templates.user.reader``), builds the reply schema from it and
renders the Markdown. The template only reaches the model in the task message, under the shared system prompt.
"""

import logging

from common.database.postgres_models import Minute, TemplateType, UserTemplate
from common.prompts.files import prompt_version
from common.prompts.messages import system_message, transcript_message
from common.templates.structured_call import generate_structured
from common.templates.user.prompt import task_message
from common.templates.user.reader import read_document_template, read_form_template
from common.templates.user.render import render_user_template
from common.templates.user.schema import reply_model

logger = logging.getLogger(__name__)

PROMPTS = ("system.minutes", "tasks.user_template")


async def generate_user_template(template: UserTemplate, minute: Minute) -> str:
    entries = minute.transcription.dialogue_entries or []
    if template.type == TemplateType.DOCUMENT:
        layout = read_document_template(template.content)
    else:
        layout = read_form_template(template.content, [(q.title, q.description) for q in template.questions])
    messages = [system_message(), transcript_message(entries), task_message(layout)]

    logger.info(
        "%s: user template in %s mode, prompt versions %s",
        minute.id,
        layout.mode,
        {key: prompt_version(key) for key in PROMPTS},
    )
    return await generate_structured(
        messages,
        reply_model(layout),
        lambda reply: render_user_template(layout, reply, len(entries)),
        str(minute.id),
    )
