import logging

import pytest

from common.llm.adapters import StructuredOutputError
from common.llm.adapters.bedrock import to_output_schema
from common.templates.default.general_minutes import (
    Action,
    Attendee,
    Decision,
    DiscussionItem,
    GeneralMinutes,
    Point,
    agenda_lines,
    render_general,
)


def p(text: str, *citations: int) -> Point:
    return Point(text=text, citations=list(citations))


def minimal(**overrides) -> GeneralMinutes:
    fields = {
        "purpose": p("Agree the pilot budget.", 0),
        "attendees": [Attendee(name="Priya", role="Chair")],
        "summary": [p("Hires were paused until March.", 3)],
        "items": [DiscussionItem(title="Pilot budget", points=[p("Tom reported an overspend.", 1)])],
        "decisions": [],
        "actions": [],
        "next_steps": [],
    }
    return GeneralMinutes(**(fields | overrides))


FULL = minimal(
    attendees=[Attendee(name="Priya", role="Chair"), Attendee(name="Tom", role=None)],
    items=[DiscussionItem(title="Pilot budget", points=[p("Tom reported a £45,000 overspend.", 1, 2)])],
    decisions=[Decision(decision=p("Pause hires until March.", 3), made_by="Priya", dissent=None)],
    actions=[Action(task=p("Write to finance.", 4), owner="Aisha", due="by Friday")],
    next_steps=[p("Meet again in two weeks.", 11)],
)

FULL_EXPECTED = """## 1. Meeting Overview
- Agree the pilot budget [0].

## 2. Attendees
- Priya (Chair)
- Tom

## 3. Executive Summary
- Hires were paused until March [3].

## 4. Discussion Points
### Pilot budget
- Tom reported a £45,000 overspend [1-2].

## 5. Key Decisions
- Pause hires until March [3]. Agreed by Priya.

## 6. Action Items
- Aisha: Write to finance [4]. Due by Friday.

## 7. Next Steps
- Meet again in two weeks [11]."""


def test_full_render():
    assert render_general(FULL, transcript_length=20, agenda=[]) == FULL_EXPECTED


def test_empty_sections_show_friendly_lines():
    md = render_general(minimal(purpose=None, attendees=[], decisions=[], actions=[], next_steps=[]), 20, [])
    for line in [
        "- The purpose of the meeting wasn't stated.",
        "- Attendees weren't named in the recording.",
        "- No decisions were recorded.",
        "- No actions to follow up on.",
        "- No next steps proposed.",
    ]:
        assert line in md


def test_speaker_label_attendees_are_dropped():
    people = [Attendee(name=name, role=None) for name in ["spk_0", "Speaker 2", "SPEAKER_3", "speaker-4"]]
    assert "- Attendees weren't named in the recording." in render_general(minimal(attendees=people), 20, [])
    assert "- Priya (Chair)" in render_general(minimal(attendees=[Attendee(name="Priya", role="Chair")]), 20, [])


def test_actions_and_decisions_formats():
    md = render_general(
        minimal(
            actions=[
                Action(task=p("Write to finance.", 4), owner="Aisha", due="by Friday"),
                Action(task=p("Review the lease.", 7), owner=None, due=None),
            ],
            decisions=[
                Decision(decision=p("Pause hires until March.", 3), made_by="Priya", dissent="Tom preferred May")
            ],
        ),
        20,
        [],
    )
    assert "- Aisha: Write to finance [4]. Due by Friday." in md
    assert "- Review the lease [7]." in md
    assert "- Pause hires until March [3]. Agreed by Priya. Disagreement: Tom preferred May." in md


def test_agenda_keeps_original_wording():
    items = [
        DiscussionItem(title=" PILOT   budget ", points=[p("A.", 1)]),
        DiscussionItem(title="Other business", points=[p("B.", 2)]),
    ]
    md = render_general(minimal(items=items), 20, ["Pilot budget"])
    assert "### Pilot budget" in md
    assert "### Other business" in md


@pytest.mark.parametrize(
    "titles",
    [
        ["Hiring", "Budget"],
        ["Budget"],
        ["Budget", "Other business"],
        ["Budget", "Hiring", "Unrelated"],
        ["Budget", "Hiring", "AOB", "AOB"],
    ],
)
def test_rejects_mismatched_agenda(titles):
    items = [DiscussionItem(title=title, points=[p("A.", 1)]) for title in titles]
    with pytest.raises(StructuredOutputError, match="agenda"):
        render_general(minimal(items=items), 20, ["Budget", "Hiring"])


def test_placeholders_do_not_count_as_discussion():
    items = [DiscussionItem(title="Budget", points=[]), DiscussionItem(title="Hiring", points=[p("[2]", 2)])]
    with pytest.raises(StructuredOutputError, match="discussion"):
        render_general(minimal(items=items), 20, ["Budget", "Hiring"])


def test_uncited_general_points_are_counted(caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("common.templates.default.general_minutes"), "disabled", False)
    with caplog.at_level(logging.INFO):
        md = render_general(minimal(next_steps=[p("Follow up.")]), 20, [])
    assert "Follow up." in md
    assert "1 of 4 points" in caplog.text


def test_empty_summary_or_items_raises():
    with pytest.raises(StructuredOutputError):
        render_general(minimal(summary=[]), 20, [])
    with pytest.raises(StructuredOutputError):
        render_general(minimal(items=[]), 20, [])


def test_agenda_lines():
    assert agenda_lines("  Budget \n\n Research\n") == ["Budget", "Research"]
    assert agenda_lines(None) == []
    assert agenda_lines(" \n \n") == []


def test_blank_agenda_is_no_agenda():
    items = [DiscussionItem(title="Model title", points=[p("A.", 1)])]
    md = render_general(minimal(items=items), 20, agenda_lines("\n  \n"))
    assert "### Model title" in md


def test_schema_is_bedrock_compatible():
    schema = to_output_schema(GeneralMinutes.model_json_schema())
    assert schema["additionalProperties"] is False
    assert all(definition["additionalProperties"] is False for definition in schema["$defs"].values())


def test_points_with_no_text_are_skipped():
    md = render_general(minimal(summary=[p("[3]", 3), p("Hires paused.", 3)]), 20, [])
    assert "- Hires paused [3]." in md
    assert "-  " not in md
    assert "\n- \n" not in md


def test_summary_of_only_empty_points_raises():
    with pytest.raises(StructuredOutputError):
        render_general(minimal(summary=[p("  ", 1)]), 20, [])


def test_agenda_item_with_no_points_says_not_discussed():
    items = [DiscussionItem(title="Budget", points=[p("A.", 1)]), DiscussionItem(title="Research", points=[])]
    md = render_general(minimal(items=items), 20, ["Budget", "Research"])
    assert "### Research\n- Not discussed in the meeting." in md


def test_model_item_with_no_points_is_dropped():
    items = [
        DiscussionItem(title="Budget", points=[p("A.", 1)]),
        DiscussionItem(title="Other business", points=[p("[2]", 2)]),
    ]
    md = render_general(minimal(items=items), 20, ["Budget"])
    assert "### Budget" in md
    assert "Other business" not in md


def test_any_other_business_and_aob_count_as_other_business():
    for other in ["Any other business", "AOB", " any other business "]:
        items = [
            DiscussionItem(title=" PILOT   budget ", points=[p("A.", 1)]),
            DiscussionItem(title=other, points=[p("B.", 2)]),
        ]
        md = render_general(minimal(items=items), 20, ["Pilot budget"])
        assert "### Pilot budget" in md


def test_headings_escape_html():
    items = [DiscussionItem(title="<img src=x onerror=alert(1)> & co", points=[p("A.", 1)])]
    md = render_general(minimal(items=items), 20, ["<img src=x onerror=alert(1)> & co"])
    assert "### &lt;img src=x onerror=alert(1)&gt; &amp; co" in md
    assert "<img" not in md


def test_speaker_label_owners_and_deciders_are_treated_as_missing():
    md = render_general(
        minimal(
            actions=[Action(task=p("Write to finance.", 4), owner="SPEAKER_1", due=None)],
            decisions=[Decision(decision=p("Pause hires.", 3), made_by="spk_0", dissent=None)],
        ),
        20,
        [],
    )
    assert "- Write to finance [4]." in md
    assert "- Pause hires [3]." in md
    assert "SPEAKER_1" not in md
    assert "spk_0" not in md


def test_metadata_is_inline_and_cannot_supply_citations():
    value = "<b>Test</b> [99]\n[link](url)"
    minutes = minimal(
        attendees=[Attendee(name=value, role=value)],
        items=[DiscussionItem(title=value, points=[p("Discussed.", 1)])],
        decisions=[Decision(decision=p("Agreed.", 2), made_by=value, dissent=value)],
        actions=[Action(task=p("Review.", 3), owner=value, due=value)],
    )
    md = render_general(minutes, 20, [])
    assert md.count(r"&lt;b&gt;Test&lt;/b&gt; \[link\](url)") == 7
    assert "[99]" not in md
    assert "Agreed [2]." in md
