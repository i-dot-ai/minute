"""The General template's structured output and how it's rendered.

The schema fixes General's sections and says what belongs in each (the field descriptions are part of the prompt;
change them only with a new version of ``tasks/general``). Code, not the model, writes the headings, the order,
the Markdown, the citation markers and the lines shown for empty sections.
"""

import html
import logging
import re

from pydantic import BaseModel, Field

from common.llm.adapters import StructuredOutputError
from common.templates.citation_markers import with_citations

logger = logging.getLogger(__name__)


class Point(BaseModel):
    text: str = Field(description="One point, written as a complete sentence.")
    citations: list[int] = Field(
        description="The [n] numbers of the transcript lines that most directly support this point, at most five."
    )


class Attendee(BaseModel):
    name: str = Field(description="The person's name as given in the meeting.")
    role: str | None = Field(description="Their role or organisation, if mentioned.")


class DiscussionItem(BaseModel):
    title: str = Field(description="The agenda line, word for word, or a short name for the item.")
    points: list[Point] = Field(description="What was discussed on this item, in the order it came up.")


class Decision(BaseModel):
    decision: Point = Field(description="What was agreed, with the reason for it if given.")
    made_by: str | None = Field(description="Who made or approved it, if stated.")
    dissent: str | None = Field(description="Any disagreement recorded with it.")


class Action(BaseModel):
    task: Point = Field(description="What needs to be done, including anything it depends on.")
    owner: str | None = Field(description="Who agreed to do it. Leave empty if nobody was named.")
    due: str | None = Field(description="When it's due, in the words used, such as 'by Friday'.")


class GeneralMinutes(BaseModel):
    purpose: Point | None = Field(description="Why the meeting was held, if that's clear from the discussion.")
    attendees: list[Attendee] = Field(description="People named in the meeting as taking part.")
    summary: list[Point] = Field(description="The key outcomes of the meeting and its most significant discussion.")
    items: list[DiscussionItem]
    decisions: list[Decision] = Field(
        description="Decisions actually made in the meeting. Proposals and preferences that weren't agreed belong "
        "in the discussion, not here."
    )
    actions: list[Action] = Field(description="Tasks someone agreed to do.")
    next_steps: list[Point] = Field(
        description="Follow-up meetings, upcoming milestones and items left for a future discussion."
    )


NO_PURPOSE = "The purpose of the meeting wasn't stated."
NO_ATTENDEES = "Attendees weren't named in the recording."
NO_DECISIONS = "No decisions were recorded."
NO_ACTIONS = "No actions to follow up on."
NO_NEXT_STEPS = "No next steps proposed."
NOT_DISCUSSED = "Not discussed in the meeting."
OTHER_BUSINESS = frozenset({"other business", "any other business", "aob"})

# Labels speech recognition gives unnamed speakers: spk_0, Speaker 2, SPEAKER_3, speaker-4.
_SPEAKER_LABEL = re.compile(r"^(spk|speaker)[\s_-]*\d+$", re.IGNORECASE)


def agenda_lines(agenda: str | None) -> list[str]:
    """The user's agenda as stripped, non-blank lines; no lines means there's no agenda."""
    return [line.strip() for line in (agenda or "").splitlines() if line.strip()]


def _sentence(text: str) -> str:
    """Text ending in a full stop, without doubling one the model wrote."""
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _person(name: str | None) -> str | None:
    """A named person, or None for a blank name or a speaker label such as ``SPEAKER_1``."""
    name = (name or "").strip()
    return name if name and not _SPEAKER_LABEL.match(name) else None


def _section(heading: str, lines: list[str], empty: str | None = None) -> str:
    if not lines and empty:
        lines = [f"- {empty}"]
    return "\n".join([heading, *lines])


def _titles(items: list[DiscussionItem], agenda: list[str]) -> tuple[list[str], int]:
    """Each item's heading, and how many of the items are agenda items.

    Where the items line up with the agenda (optionally followed by an "Other business" item), the headings are
    the user's agenda lines; otherwise they are the model's titles and no item counts as an agenda item.
    """
    titles = [item.title for item in items]
    if not agenda:
        return titles, 0
    with_other = len(items) == len(agenda) + 1 and titles[-1].strip().lower() in OTHER_BUSINESS
    if len(items) == len(agenda) or with_other:
        return agenda + titles[len(agenda) :], len(agenda)
    logger.warning(
        "General returned %d discussion items for a %d-line agenda; keeping the model's titles",
        len(items),
        len(agenda),
    )
    return titles, 0


def render_general(minutes: GeneralMinutes, transcript_length: int, agenda: list[str]) -> str:
    """General's Markdown, with today's headings, citation markers and a friendly line for each empty section.

    Points with no text are skipped. An agenda item with nothing under it says it wasn't discussed; any other
    empty item is dropped. Headings are HTML-escaped, since agenda lines are the user's own text.

    Raises:
        StructuredOutputError: If the summary or the discussion is empty. Transcripts too short to summarise
            are stopped before generation, so an empty one means the reply can't be used; ``General.generate``
            retries it once.
    """

    def bullets(points: list[Point]) -> list[str]:
        cited = (with_citations(point.text, point.citations, transcript_length) for point in points)
        return [f"- {text}" for text in cited if text]

    summary = bullets(minutes.summary)
    titles, agenda_items = _titles(minutes.items, agenda)
    discussion = []
    for index, (title, item) in enumerate(zip(titles, minutes.items, strict=True)):
        lines = bullets(item.points)
        if not lines and index < agenda_items:
            lines = [f"- {NOT_DISCUSSED}"]
        if lines:
            discussion += [f"### {html.escape(title.strip(), quote=False)}", *lines]
    if not summary or not discussion:
        msg = "General returned no executive summary or no discussion"
        raise StructuredOutputError(msg)

    attendees = [
        f"- {name} ({person.role})" if person.role else f"- {name}"
        for person in minutes.attendees
        if (name := _person(person.name))
    ]
    decisions = []
    for d in minutes.decisions:
        if text := with_citations(d.decision.text, d.decision.citations, transcript_length):
            made_by = _person(d.made_by)
            decisions.append(
                f"- {text}"
                + (f" Agreed by {_sentence(made_by)}" if made_by else "")
                + (f" Disagreement: {_sentence(d.dissent)}" if d.dissent and d.dissent.strip() else "")
            )
    actions = []
    for a in minutes.actions:
        if text := with_citations(a.task.text, a.task.citations, transcript_length):
            owner = _person(a.owner)
            due = (a.due or "").strip()
            actions.append((f"- {owner}: " if owner else "- ") + text + (f" Due {_sentence(due)}" if due else ""))

    return "\n\n".join(
        [
            _section("## 1. Meeting Overview", bullets([minutes.purpose] if minutes.purpose else []), NO_PURPOSE),
            _section("## 2. Attendees", attendees, NO_ATTENDEES),
            _section("## 3. Executive Summary", summary),
            _section("## 4. Discussion Points", discussion),
            _section("## 5. Key Decisions", decisions, NO_DECISIONS),
            _section("## 6. Action Items", actions, NO_ACTIONS),
            _section("## 7. Next Steps", bullets(minutes.next_steps), NO_NEXT_STEPS),
        ]
    )
