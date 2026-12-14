"""The General template's structured output and how it's rendered.

The schema fixes General's sections and says what belongs in each (the field descriptions are part of the prompt;
change them only with a new version of ``tasks/general``). Code, not the model, writes the headings, the order,
the Markdown, the citation markers and the lines shown for empty sections.
"""

import logging
import re

from pydantic import BaseModel, Field

from common.llm.adapters import StructuredOutputError
from common.prompts.messages import escape_user_text
from common.templates.citation_markers import PointRenderer, heading_text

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
    if not name or _SPEAKER_LABEL.match(name):
        return None
    return heading_text(name) or None


def _section(heading: str, lines: list[str], empty: str | None = None) -> str:
    if not lines and empty:
        lines = [f"- {empty}"]
    return "\n".join([heading, *lines])


def _normalise(title: str) -> str:
    return " ".join(escape_user_text(title).split()).casefold()


def _titles(items: list[DiscussionItem], agenda: list[str]) -> list[str]:
    """Keep the user's wording only after checking each item against the agenda sent to the model."""
    titles = [item.title for item in items]
    if not agenda:
        return titles

    extra = titles[len(agenda) :]
    if extra and (len(extra) != 1 or _normalise(extra[0]) not in OTHER_BUSINESS):
        msg = "Unexpected discussion items after the agenda"
        raise StructuredOutputError(msg)

    expected = [_normalise(title) for title in agenda]
    received = [_normalise(title) for title in titles[: len(agenda)]]
    if received != expected:
        msg = "Discussion items do not match the agenda"
        raise StructuredOutputError(msg)
    return agenda + extra


def _attendees(people: list[Attendee]) -> list[str]:
    attendees = []
    for person in people:
        if name := _person(person.name):
            role = heading_text(person.role or "")
            attendees.append(f"- {name} ({role})" if role else f"- {name}")

    return attendees


def _decisions(items: list[Decision], points: PointRenderer) -> list[str]:
    decisions = []
    for item in items:
        if text := points.render(item.decision.text, item.decision.citations):
            if made_by := _person(item.made_by):
                text += f" Agreed by {_sentence(made_by)}"
            if dissent := heading_text(item.dissent or ""):
                text += f" Disagreement: {_sentence(dissent)}"
            decisions.append(f"- {text}")

    return decisions


def _actions(items: list[Action], points: PointRenderer) -> list[str]:
    actions = []
    for action in items:
        if text := points.render(action.task.text, action.task.citations):
            if owner := _person(action.owner):
                text = f"{owner}: {text}"
            if due := heading_text(action.due or ""):
                text += f" Due {_sentence(due)}"
            actions.append(f"- {text}")

    return actions


def render_general(minutes: GeneralMinutes, transcript_length: int, agenda: list[str]) -> str:
    """Render General's seven sections. Reject mismatched agendas and empty summaries or discussions."""
    points = PointRenderer(transcript_length)

    def bullets(items: list[Point]) -> list[str]:
        return [f"- {text}" for item in items if (text := points.render(item.text, item.citations))]

    summary = bullets(minutes.summary)
    titles = _titles(minutes.items, agenda)
    discussion = []
    has_points = False
    for index, (title, item) in enumerate(zip(titles, minutes.items, strict=True)):
        lines = bullets(item.points)
        if lines:
            has_points = True
        elif index < len(agenda):
            lines = [f"- {NOT_DISCUSSED}"]
        if lines:
            discussion += [f"### {heading_text(title)}", *lines]
    if not summary or not has_points:
        msg = "General returned no executive summary or no discussion"
        raise StructuredOutputError(msg)

    markdown = "\n\n".join(
        [
            _section("## 1. Meeting Overview", bullets([minutes.purpose] if minutes.purpose else []), NO_PURPOSE),
            _section("## 2. Attendees", _attendees(minutes.attendees), NO_ATTENDEES),
            _section("## 3. Executive Summary", summary),
            _section("## 4. Discussion Points", discussion),
            _section("## 5. Key Decisions", _decisions(minutes.decisions, points), NO_DECISIONS),
            _section("## 6. Action Items", _actions(minutes.actions, points), NO_ACTIONS),
            _section("## 7. Next Steps", bullets(minutes.next_steps), NO_NEXT_STEPS),
        ]
    )
    if points.uncited:
        logger.info("%d of %d points in General had no valid citation", points.uncited, points.total)
    return markdown
