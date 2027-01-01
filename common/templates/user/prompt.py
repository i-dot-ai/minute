"""The task message for a user template: the layout code read from it, described for the model.

The numbering here (section, sub-section, field) is what ties the description to the reply schema's property
names (``section_1``, ``subsection_1``, ``field_1``), since the schema itself never contains the user's text.
Meeting-date fields are left out: code fills them, never the model.
"""

from common.prompts.files import render_prompt
from common.prompts.messages import escape_user_text
from common.templates.user.reader import Block, TemplateLayout

REPEATING = "Repeating sub-section (write one for each person or item it describes, each with its own title):"


def _block(block: Block) -> list[str]:
    fields = [field for field in block.fields if not field.meeting_date]
    lines = [
        f'Field {n}, "{field.label}": {field.guidance}' if field.guidance else f'Field {n}, "{field.label}"'
        for n, field in enumerate(fields, start=1)
    ]
    if block.guidance:
        # Indented, so a guidance line like "Section 2: ..." can't pose as part of the numbering.
        lines += ["Guidance:", *(f"  {line}" for line in block.guidance.splitlines())]
    return lines


def describe_layout(layout: TemplateLayout) -> str:
    """The layout as numbered plain text, in the template's order."""
    if layout.mode == "instructions":
        return f"Instructions:\n{layout.overall or '(none)'}"
    parts = [f"Overall guidance:\n{layout.overall}"] if layout.overall else []
    for i, section in enumerate(layout.sections, start=1):
        lines = [f"Section {i}: {section.heading or '(untitled)'}", *_block(section.block)]
        for k, subsection in enumerate(section.subsections, start=1):
            if section.repeating and k - 1 == section.repeating_at:
                lines += [REPEATING, *_block(section.repeating)]
            lines += [f"Sub-section {k}: {subsection.title}", *_block(subsection.block)]
        if section.repeating and section.repeating_at >= len(section.subsections):
            lines += [REPEATING, *_block(section.repeating)]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def task_message(layout: TemplateLayout) -> dict[str, str]:
    """The user-template task, with the described layout inside ``<template>``."""
    content = render_prompt("tasks.user_template", mode=layout.mode, layout=escape_user_text(describe_layout(layout)))
    return {"role": "user", "content": content}
