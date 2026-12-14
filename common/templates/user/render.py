"""Markdown for a user template's minutes, written by code from the layout and the model's reply.

Code writes every heading and field label from the template itself, the citation markers, and the fixed lines for
empty parts. A point without a citation to a real transcript line is kept, without a marker, and counted in the
log: dropping it could silently lose a key point, and the missing link already shows the reader it wasn't checked.
"""

import logging
from typing import Any

from pydantic import BaseModel

from common.llm.adapters import StructuredOutputError
from common.templates.citation_markers import heading_text, with_citations
from common.templates.default.general_minutes import NOT_DISCUSSED
from common.templates.user.reader import Block, Section, TemplateLayout
from common.templates.user.schema import InstructionsMinutes

logger = logging.getLogger(__name__)

NOT_STATED = "Not stated in the meeting."
NOT_FROM_TRANSCRIPT = (
    "This section asks for content that wasn't in the meeting. Minute only records what was said, so it hasn't "
    "written this."
)
SHOWN_ABOVE = "Shown above"


def _empty(status: str) -> str:
    return f"- {NOT_FROM_TRANSCRIPT}" if status == "not_from_transcript" else f"- {NOT_DISCUSSED}"


class _Renderer:
    def __init__(self, transcript_length: int) -> None:
        self.transcript_length = transcript_length
        self.points = 0
        self.uncited = 0

    def texts(self, points: list[Any]) -> list[str]:
        """The points' texts with their markers; a point with no citation to a real line has no marker."""
        texts = []
        for point in points:
            text = with_citations(point.text, point.citations, self.transcript_length)
            if not text:
                continue
            texts.append(text)
            self.points += 1
            if not any(0 <= n < self.transcript_length for n in point.citations):
                self.uncited += 1
        return texts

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
        lines, _ = self.block(section.block, reply)
        groups = self.groups(section, reply) if section.repeating else []
        for k, subsection in enumerate(section.subsections, start=1):
            if k - 1 == section.repeating_at:
                lines += groups
            sub_reply = getattr(reply.subsections, f"subsection_{k}")
            sub_lines, _ = self.block(subsection.block, sub_reply)
            lines += [f"### {heading_text(subsection.title)}", *(sub_lines or [_empty(sub_reply.status)])]
        if section.repeating_at >= len(section.subsections):
            lines += groups
        if not lines:
            lines = [_empty(reply.status)]
        heading = heading_text(section.heading)
        return "\n".join([*([f"## {heading}"] if heading else []), *lines])

    def instructions(self, reply: InstructionsMinutes) -> str:
        if not reply.sections:
            msg = "The user template reply had no sections"
            raise StructuredOutputError(msg)
        parts = []
        for section in reply.sections:
            lines, _ = self.block(Block(), section)
            heading = heading_text(section.heading)
            parts.append("\n".join([*([f"## {heading}"] if heading else []), *(lines or [_empty(section.status)])]))
        return "\n\n".join(parts)


def render_user_template(layout: TemplateLayout, reply: BaseModel, transcript_length: int) -> str:
    """The minutes' Markdown.

    Raises:
        StructuredOutputError: In instructions mode, if the model wrote no sections.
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
    if renderer.uncited:
        # Tracked rather than enforced: the rate across the evaluation set shows whether the model keeps citing.
        logger.info("%d of %d points in a user template reply had no valid citation", renderer.uncited, renderer.points)
    return markdown
