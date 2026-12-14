"""The structured reply a user template asks the model for, built from the template's layout.

Template mode gets one model per layout: a required ``section_N`` for every section, with ``field_N``,
``subsection_N`` and ``groups`` where the template has them. Instructions mode uses ``InstructionsMinutes``, where
the model chooses the headings. Property names and descriptions are fixed text of ours: the user's template only
reaches the model in the task message, numbered to match (see ``prompt.describe_layout``).
"""

from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

from common.templates.user.reader import Block, TemplateLayout

Status = Literal["covered", "not_discussed", "not_from_transcript"]
Style = Literal["bullets", "paragraph"]

STATUS = (
    "covered: the meeting discussed what this part asks for. not_discussed: it asks for something from the meeting "
    "and the meeting had none, such as action items when none were agreed. not_from_transcript: only when it asks "
    "you to come up with content yourself, such as recommendations, risks nobody raised, assessments or predictions."
)
STYLE = "bullets, unless the template's guidance asks for prose; then paragraph."
POINTS = "What the meeting said for this part, in the order it came up."
FIELDS = "The fields of this part, numbered as in the template."
FIELD = "Field {n}: its value from the meeting, as one or more points. Empty if it wasn't stated."
SUBSECTIONS = "The sub-sections of this section, numbered as in the template."
SUBSECTION = "Sub-section {n} of this section."
GROUPS = "One entry for each person or item the repeating sub-section describes."
GROUP_TITLE = "Who or what this entry is about, such as a person's name."
SECTION = "Section {n} of the template."


class TemplatePoint(BaseModel):
    text: str = Field(description="One point or value, written in the template's style.")
    citations: list[int] = Field(
        description="The [n] numbers of the transcript lines that most directly support it, at most five."
    )


class ModelSection(BaseModel):
    heading: str = Field(description="A short heading for this section.")
    status: Status = Field(description=STATUS)
    style: Style = Field(description=STYLE)
    points: list[TemplatePoint] = Field(description=POINTS)


class InstructionsMinutes(BaseModel):
    sections: list[ModelSection] = Field(description="The sections the instructions call for, in a sensible order.")


# Models are built per shape (how many fields, which sub-sections, whether a section repeats), not per section,
# so sections of the same shape share one definition: Bedrock compiles the schema into a grammar with a size
# limit, and a 19-question form with a definition per question exceeds it.


def _asked(block: Block) -> int:
    """How many of the block's fields the model fills (meeting-date fields are written by code)."""
    return sum(not field.meeting_date for field in block.fields)


@lru_cache(maxsize=64)
def _fields_model(count: int) -> type[BaseModel]:
    return create_model(
        f"Fields{count}",
        **{f"field_{n}": (list[TemplatePoint], Field(description=FIELD.format(n=n))) for n in range(1, count + 1)},
    )


def _part(fields: int, *, status: bool = True) -> dict[str, Any]:
    """The properties of one fillable part: status (except for groups), style, points and any fields."""
    properties: dict[str, Any] = {}
    if status:
        properties["status"] = (Status, Field(description=STATUS))
    properties["style"] = (Style, Field(description=STYLE))
    properties["points"] = (list[TemplatePoint], Field(description=POINTS))
    if fields:
        properties["fields"] = (_fields_model(fields), Field(description=FIELDS))
    return properties


@lru_cache(maxsize=64)
def _part_model(fields: int) -> type[BaseModel]:
    return create_model(f"Part{fields}", **_part(fields))


@lru_cache(maxsize=64)
def _group_model(fields: int) -> type[BaseModel]:
    return create_model(f"Group{fields}", title=(str, Field(description=GROUP_TITLE)), **_part(fields, status=False))


@lru_cache(maxsize=64)
def _subsections_model(shape: tuple[int, ...]) -> type[BaseModel]:
    return create_model(
        "Subsections" + "".join(f"_{fields}" for fields in shape),
        **{
            f"subsection_{k}": (_part_model(fields), Field(description=SUBSECTION.format(n=k)))
            for k, fields in enumerate(shape, start=1)
        },
    )


@lru_cache(maxsize=64)
def _section_model(fields: int, subsections: tuple[int, ...], group_fields: int | None) -> type[BaseModel]:
    if not subsections and group_fields is None:
        return _part_model(fields)
    properties = _part(fields)
    if subsections:
        properties["subsections"] = (_subsections_model(subsections), Field(description=SUBSECTIONS))
    if group_fields is not None:
        properties["groups"] = (list[_group_model(group_fields)], Field(description=GROUPS))
    name = (
        f"Section{fields}"
        + "".join(f"_{n}" for n in subsections)
        + ("" if group_fields is None else f"_g{group_fields}")
    )
    return create_model(name, **properties)


@lru_cache(maxsize=256)
def reply_model(layout: TemplateLayout) -> type[BaseModel]:
    """The reply model for a layout; the same layout always gives the same model."""
    if layout.mode == "instructions":
        return InstructionsMinutes
    sections: dict[str, Any] = {}
    for i, section in enumerate(layout.sections, start=1):
        model = _section_model(
            _asked(section.block),
            tuple(_asked(subsection.block) for subsection in section.subsections),
            _asked(section.repeating) if section.repeating else None,
        )
        sections[f"section_{i}"] = (model, Field(description=SECTION.format(n=i)))
    return create_model("UserTemplateMinutes", **sections)
