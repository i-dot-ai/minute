"""Read a user's template into the layout its minutes will follow, with no model involved.

A document template is the HTML the template editor saves. Code reads its headings, bold ``Label:`` fields and
guidance text, and picks a mode:

- **template**: the template has at least one heading or field. Its sections are fixed, in its order.
- **instructions**: it has neither (for example "Summarise this in 300 words"). The model chooses the sections.

The same template always gives the same layout. Text under a heading is guidance for that section and is never
copied into the minutes.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from bs4 import BeautifulSoup, NavigableString, PageElement, Tag

Mode = Literal["template", "instructions"]

_HEADING_TAGS = frozenset(f"h{level}" for level in range(1, 7))
# Tags the template editor writes. Content with none of them is plain text, so "<in 300 words>" stays text.
_EDITOR_TAG = re.compile(
    r"</?(p|h[1-6]|ul|ol|li|br|strong|b|em|i|s|u|code|pre|blockquote|div|span|hr|a)\b[^>]*>", re.IGNORECASE
)
_LIST_NUMBER = re.compile(r"^\d+[.)]\s*")
_BOLD_TAGS = ("strong", "b")
_LIST_TAGS = ("ul", "ol")
# Markdown pasted as plain text: the editor only turns "## " into a heading when it's typed.
_HASH_HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")
# A wholly bold line sits below every real heading level, so it's a section only when there are no real headings.
_BOLD_LINE_LEVEL = 7
_MEETING_DATE_LABELS = frozenset({"date", "meeting date", "date of meeting"})
_BRACKETED = re.compile(r"^\[.*\]$")
_NUMBERED = re.compile(r"^(.*\S)\s+(\d+)$")


@dataclass(frozen=True)
class TemplateField:
    label: str
    guidance: str
    meeting_date: bool


@dataclass(frozen=True)
class Block:
    guidance: str = ""
    fields: tuple[TemplateField, ...] = ()


@dataclass(frozen=True)
class Subsection:
    title: str
    block: Block


@dataclass(frozen=True)
class Section:
    heading: str
    block: Block
    subsections: tuple[Subsection, ...] = ()
    repeating: Block | None = None
    # How many fixed sub-sections come before the repeating one, so it keeps its place in the template.
    repeating_at: int = 0


@dataclass(frozen=True)
class TemplateLayout:
    mode: Mode
    overall: str
    sections: tuple[Section, ...]
    # A lone top heading above the real sections, such as "<h1>Team meeting</h1>"; rendered above them.
    title: str = ""


@dataclass(frozen=True)
class _Line:
    text: str
    level: int | None = None
    field: TemplateField | None = None


@dataclass
class _Part:
    title: str
    guidance: list[str]
    fields: list[TemplateField]

    def block(self) -> Block:
        return Block(guidance="\n".join(self.guidance), fields=tuple(self.fields))


@dataclass
class _SectionParts(_Part):
    subsections: list[_Part]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _is_list(node: object) -> bool:
    return isinstance(node, Tag) and node.name in _LIST_TAGS


def _text(nodes: list[PageElement]) -> str:
    return _clean("".join(node.get_text() if isinstance(node, Tag) else str(node) for node in nodes))


def _segments(element: Tag) -> list[list[PageElement]]:
    """The element's children split at hard breaks (Shift+Enter), leaving out nested lists, which are lines of
    their own."""
    segments: list[list[PageElement]] = [[]]
    for child in element.children:
        if isinstance(child, Tag) and child.name == "br":
            segments.append([])
        elif not _is_list(child):
            segments[-1].append(child)
    return segments


def _is_meeting_date(label: str) -> bool:
    return _LIST_NUMBER.sub("", label).strip().lower() in _MEETING_DATE_LABELS


def _field(nodes: list[PageElement], text: str) -> TemplateField | None:
    """A field when the line starts with a bold label and a colon, inside the bold or just after it."""
    first = next((node for node in nodes if not (isinstance(node, NavigableString) and not node.strip())), None)
    if not (isinstance(first, Tag) and first.name in _BOLD_TAGS):
        return None
    bold = _clean(first.get_text())
    if not text.startswith(bold):
        return None
    rest = text[len(bold) :].lstrip()
    if bold.endswith(":"):
        label, guidance = bold[:-1].strip(), rest
    elif rest.startswith(":"):
        label, guidance = bold, rest[1:].strip()
    else:
        return None
    return TemplateField(label=label, guidance=guidance, meeting_date=_is_meeting_date(label)) if label else None


def _wholly_bold(nodes: list[PageElement]) -> bool:
    for node in nodes:
        strings = [node] if isinstance(node, NavigableString) else list(node.strings)
        if any(string.strip() and string.find_parent(_BOLD_TAGS) is None for string in strings):
            return False
    return True


def _segment_line(element: Tag, nodes: list[PageElement]) -> _Line | None:
    text = _text(nodes)
    if not text:
        return None
    if field := _field(nodes, text):
        return _Line(text, field=field)
    in_list = element.name == "li" or element.find_parent("li") is not None
    if element.name == "p" and (match := _HASH_HEADING.match(text)):
        return _Line(_clean(match.group(2)), level=len(match.group(1)))
    if element.name == "p" and not in_list and not text.endswith(":") and _wholly_bold(nodes):
        return _Line(text, level=_BOLD_LINE_LEVEL)
    return _Line(f"- {text}" if in_list else text)


def _element_lines(element: Tag) -> list[_Line]:
    if element.name in _HEADING_TAGS:
        text = _clean(element.get_text())
        return [_Line(text, level=int(element.name[1]))] if text else []
    if element.name == "pre":
        return [_Line(text) for raw in element.get_text().splitlines() if (text := _clean(raw))]
    return [line for nodes in _segments(element) if (line := _segment_line(element, nodes))]


def _plain_lines(text: str) -> list[_Line]:
    """Lines of plain text, as an older or API-made template may be."""
    lines = []
    for raw in text.splitlines():
        cleaned = _clean(raw)
        if match := _HASH_HEADING.match(cleaned):
            lines.append(_Line(_clean(match.group(2)), level=len(match.group(1))))
        elif cleaned:
            lines.append(_Line(cleaned))
    return lines


def _lines(content: str) -> list[_Line]:
    """The template's headings, fields and guidance, in document order."""
    if not _EDITOR_TAG.search(content):
        return _plain_lines(content)
    lines: list[_Line] = []
    soup = BeautifulSoup(content, "html.parser")
    for node in soup.descendants:
        if isinstance(node, Tag):
            is_line = (
                node.name in _HEADING_TAGS
                or node.name in {"p", "pre"}
                or (node.name == "li" and not node.find("p", recursive=False))
            )
            if is_line and node.find_parent("pre") is None:
                lines += _element_lines(node)
        elif node.parent is soup and node.strip():
            lines += _plain_lines(str(node))
    # Text only in other tags (a <div> from the API, say) is still the user's guidance.
    return lines or _plain_lines(soup.get_text("\n"))


def _is_repeating(title: str, titles: list[str]) -> bool:
    """An example sub-heading: in brackets, or numbered with a sibling that differs only by its number."""
    if _BRACKETED.match(title):
        return True
    match = _NUMBERED.match(title)
    if not match:
        return False
    return any(
        (other := _NUMBERED.match(t)) and other.group(1) == match.group(1) and other.group(2) != match.group(2)
        for t in titles
    )


def _section(parts: _SectionParts) -> Section:
    titles = [sub.title for sub in parts.subsections]
    examples = [sub for sub in parts.subsections if _is_repeating(sub.title, titles)]
    # The schema has one repeating block per section. Keep unrelated examples separate and in order.
    kinds = {re.sub(r"\s+\d+$", "", sub.title.strip("[]").strip()).casefold() for sub in examples}
    if len(kinds) > 1:
        examples = []

    fixed = tuple(Subsection(sub.title, sub.block()) for sub in parts.subsections if sub not in examples)
    repeating = None
    repeating_at = 0
    if examples:
        fields: dict[str, TemplateField] = {}
        for sub in examples:
            for field in sub.fields:
                fields.setdefault(field.label, field)
        guidance = [line for sub in examples for line in sub.guidance]
        repeating = Block(guidance="\n".join(guidance), fields=tuple(fields.values()))
        repeating_at = titles.index(examples[0].title)
    return Section(
        heading=parts.title, block=parts.block(), subsections=fixed, repeating=repeating, repeating_at=repeating_at
    )


def read_document_template(content: str) -> TemplateLayout:
    """The layout of a document template's HTML (or plain text)."""
    lines = _lines(content)
    levels = [line.level for line in lines if line.level is not None]
    if not levels and not any(line.field for line in lines):
        return TemplateLayout(mode="instructions", overall="\n".join(line.text for line in lines), sections=())

    title = ""
    top = min(levels, default=_BOLD_LINE_LEVEL)
    tops = [i for i, line in enumerate(lines) if line.level == top]
    first_heading = next(i for i, line in enumerate(lines) if line.level is not None) if levels else None
    deeper_real = [level for level in levels if top < level < _BOLD_LINE_LEVEL]
    if top == 1 and tops == [first_heading] and deeper_real:
        # A lone h1 above all the other headings, like "<h1>Team meeting</h1>" over "<h2>" sections: a title.
        # (A lone h2 over h3s is an ordinary section with sub-sections.)
        title = lines.pop(tops[0]).text
        top = min(deeper_real)
    overall: list[str] = []
    sections: list[_SectionParts] = []
    current: _Part | None = None
    for line in lines:
        if line.level is not None and (line.level == top or not sections):
            sections.append(_SectionParts(line.text, [], [], []))
            current = sections[-1]
        elif line.level is not None:
            sections[-1].subsections.append(_Part(line.text, [], []))
            current = sections[-1].subsections[-1]
        elif line.field:
            if current is None:
                sections.append(_SectionParts("", [], [], []))
                current = sections[-1]
            current.fields.append(line.field)
        elif current is None:
            overall.append(line.text)
        else:
            current.guidance.append(line.text)
    return TemplateLayout(
        mode="template",
        overall="\n".join(overall),
        sections=tuple(_section(parts) for parts in sections),
        title=title,
    )


def read_form_template(style_guide: str, questions: Sequence[tuple[str, str]]) -> TemplateLayout:
    """The layout of a form template: one fixed section per question, the style guide as overall guidance."""
    if not questions:
        return TemplateLayout(mode="instructions", overall=style_guide.strip(), sections=())
    sections = tuple(
        Section(heading=_clean(title) or f"Question {n}", block=Block(guidance=description.strip()))
        for n, (title, description) in enumerate(questions, start=1)
    )
    return TemplateLayout(mode="template", overall=style_guide.strip(), sections=sections)
