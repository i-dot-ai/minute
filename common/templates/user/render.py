"""Markdown for a user template's minutes, written by code from the layout and the model's reply.

Code writes every heading and field label from the template itself, the citation markers, and the fixed lines for
empty parts. A point without a citation to a real transcript line is kept, without a marker, and counted in the
log: dropping it could silently lose a key point, and the missing link already shows the reader it wasn't checked.
"""

import logging
from typing import Any

from pydantic import BaseModel

from common.llm.adapters import StructuredOutputError
from common.templates.citation_markers import PointRenderer, heading_text
from common.templates.default.general_minutes import NOT_DISCUSSED
from common.templates.user.reader import Block, Section, TemplateLayout
from common.templates.user.schema import InstructionsMinutes, Status

logger = logging.getLogger(__name__)

NOT_STATED = "Not stated in the meeting."
NOT_FROM_TRANSCRIPT = (
    "This section asks for content that wasn't in the meeting. Minute only records what was said, so it hasn't "
    "written this."
)
SHOWN_ABOVE = "Shown above"


def _validated_lines(status: Status, lines: list[str], content: bool, *, date_only: bool = False) -> list[str]:
    """Check actual meeting content separately from labels and placeholders written by the renderer."""
    if status == "covered":
        if not content and not date_only:
            msg = "Covered section has no usable content"
            raise StructuredOutputError(msg)
        return lines
    if content:
        msg = f"Section marked {status} contains meeting content"
        raise StructuredOutputError(msg)
    if status == "not_from_transcript":
        return [f"- {NOT_FROM_TRANSCRIPT}"]
    return lines or [f"- {NOT_DISCUSSED}"]


def _date_only(block: Block) -> bool:
    return bool(block.fields) and not block.guidance and all(field.meeting_date for field in block.fields)


class _Renderer:
    def __init__(self, transcript_length: int) -> None:
        self.points = PointRenderer(transcript_length)

    def texts(self, points: list[Any]) -> list[str]:
        return [text for point in points if (text := self.points.render(point.text, point.citations))]

    def block(self, block: Block, reply: Any) -> tuple[list[str], bool]:
        """A part's field lines then its points, and whether anything from the meeting survived."""
        lines: list[str] = []
        content = False
        asked = 0
        for field in block.fields:
            label = heading_text(field.label)
            if field.meeting_date:
                lines.append(f"- {label}: {SHOWN_ABOVE}")
                continue
            asked += 1
            texts = self.texts(getattr(reply.fields, f"field_{asked}"))
            if not texts:
                lines.append(f"- {label}: {NOT_STATED}")
            elif len(texts) == 1:
                lines.append(f"- {label}: {texts[0]}")
            else:
                lines += [f"- {label}:", *(f"  - {text}" for text in texts)]
            content = content or bool(texts)
        texts = self.texts(reply.points)
        if texts:
            content = True
            lines += [" ".join(texts)] if reply.style == "paragraph" else [f"- {text}" for text in texts]
        return lines, content

    def groups(self, section: Section, reply: Any) -> list[str]:
        lines = []
        for group in reply.groups:
            group_lines, content = self.block(section.repeating, group)
            if content:
                title = heading_text(group.title)
                lines += [*([f"### {title}"] if title else []), *group_lines]
        return lines

    def section(self, section: Section, reply: Any) -> str:
        lines, content = self.block(section.block, reply)
        groups = self.groups(section, reply) if section.repeating else []
        content = content or bool(groups)
        for k, subsection in enumerate(section.subsections, start=1):
            if k - 1 == section.repeating_at:
                lines += groups
            sub_reply = getattr(reply.subsections, f"subsection_{k}")
            sub_lines, sub_content = self.block(subsection.block, sub_reply)
            content = content or sub_content
            lines.append(f"### {heading_text(subsection.title)}")
            lines += _validated_lines(sub_reply.status, sub_lines, sub_content, date_only=_date_only(subsection.block))
        if section.repeating_at >= len(section.subsections):
            lines += groups
        date_only = not section.subsections and not section.repeating and _date_only(section.block)
        lines = _validated_lines(reply.status, lines, content, date_only=date_only)
        heading = heading_text(section.heading)
        return "\n".join([*([f"## {heading}"] if heading else []), *lines])

    def instructions(self, reply: InstructionsMinutes) -> str:
        if not reply.sections:
            msg = "The user template reply had no sections"
            raise StructuredOutputError(msg)
        parts = []
        for section in reply.sections:
            lines, content = self.block(Block(), section)
            lines = _validated_lines(section.status, lines, content)
            heading = heading_text(section.heading)
            parts.append("\n".join([*([f"## {heading}"] if heading else []), *lines]))
        return "\n\n".join(parts)


def render_user_template(layout: TemplateLayout, reply: BaseModel, transcript_length: int) -> str:
    """The minutes' Markdown.

    Raises:
        StructuredOutputError: If a status contradicts the content or instructions mode returned no sections.
    """
    renderer = _Renderer(transcript_length)
    if layout.mode == "instructions":
        markdown = renderer.instructions(reply)  # type: ignore[arg-type]
    else:
        sections = [
            renderer.section(section, getattr(reply, f"section_{i}"))
            for i, section in enumerate(layout.sections, start=1)
        ]
        markdown = "\n\n".join([*([f"# {heading_text(layout.title)}"] if layout.title else []), *sections])
    if renderer.points.uncited:
        # Tracked rather than enforced: the rate across the evaluation set shows whether the model keeps citing.
        logger.info(
            "%d of %d points in a user template reply had no valid citation",
            renderer.points.uncited,
            renderer.points.total,
        )
    return markdown
