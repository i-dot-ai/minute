import logging

import pytest

from common.llm.adapters import StructuredOutputError
from common.templates.user import render as render_module
from common.templates.user.reader import read_document_template
from common.templates.user.render import NOT_FROM_TRANSCRIPT, render_user_template
from common.templates.user.schema import InstructionsMinutes, reply_model
from tests.user_template_examples import MEETING_MINUTES, WEEKLY_STANDUP


def pt(text, *citations):
    return {"text": text, "citations": list(citations)}


def part(status="covered", style="bullets", points=(), **extra):
    return {"status": status, "style": style, "points": list(points), **extra}


def render(html, reply, length=20):
    layout = read_document_template(html)
    return render_user_template(layout, reply_model(layout).model_validate(reply), length)


MEETING_MINUTES_EXPECTED = """## Meeting Information
- Date: Shown above
- Time: Not stated in the meeting.
- Attendees: Priya (Chair), Tom [2]

## Agenda Items
- Pilot budget: Tom reported a £45,000 overspend [4-6].
- Recruitment: hires paused until March [9].

## Action Items
- Aisha to write to finance by Friday [11].

## Next Steps
- Not discussed in the meeting."""


def test_meeting_minutes_example_renders_as_in_spec():
    reply = {
        "section_1": part(fields={"field_1": [], "field_2": [pt("Priya (Chair), Tom", 2)]}),
        "section_2": part(
            points=[
                pt("Pilot budget: Tom reported a £45,000 overspend.", 4, 5, 6),
                pt("Recruitment: hires paused until March.", 9),
            ]
        ),
        "section_3": part(points=[pt("Aisha to write to finance by Friday.", 11)]),
        "section_4": part(status="not_discussed"),
    }
    assert render(MEETING_MINUTES, reply) == MEETING_MINUTES_EXPECTED


def test_not_from_transcript_line():
    md = render(
        "<h2>Recommendations</h2><p>Your recommendations</p>", {"section_1": part(status="not_from_transcript")}
    )
    assert md == (
        "## Recommendations\n- This section asks for content that wasn't in the meeting. Minute only records what "
        "was said, so it hasn't written this."
    )


def test_uncited_points_kept_without_a_marker_and_counted(caplog, monkeypatch):
    # Alembic's fileConfig (run by the migration tests) disables existing loggers; re-enable this one.
    monkeypatch.setattr(render_module.logger, "disabled", False)
    with caplog.at_level(logging.INFO):
        md = render(
            "<h2>Notes</h2>", {"section_1": part(points=[pt("Not cited."), pt("Real.", 3), pt("Out of range.", 99)])}
        )
    assert md == "## Notes\n- Not cited.\n- Real [3].\n- Out of range."
    assert "2 of 3 points" in caplog.text


def test_every_point_uncited_still_renders():
    md = render(
        "<h2>Notes</h2><h2>More</h2>",
        {"section_1": part(points=[pt("A.", 99)]), "section_2": part(points=[pt("B.", 20)])},
    )
    assert md == "## Notes\n- A.\n\n## More\n- B."


def test_uncited_point_in_one_section_is_kept():
    md = render(
        "<h2>Notes</h2><h2>More</h2>",
        {"section_1": part(points=[pt("A.", 99)]), "section_2": part(points=[pt("B.", 2)])},
    )
    assert md == "## Notes\n- A.\n\n## More\n- B [2]."


@pytest.mark.parametrize("status", ["not_discussed", "not_from_transcript"])
def test_rejects_content_in_empty_sections(status):
    with pytest.raises(StructuredOutputError, match=status):
        render("<h2>Notes</h2>", {"section_1": part(status=status, points=[pt("Real.", 3)])})


def test_rejects_covered_section_with_only_placeholders():
    with pytest.raises(StructuredOutputError, match="Covered"):
        render("<h2>Notes</h2><p><strong>Time:</strong></p>", {"section_1": part(fields={"field_1": []})})


def test_date_only_section_needs_no_model_content():
    assert (
        render("<h2>Meeting</h2><p><strong>Date:</strong></p>", {"section_1": part()})
        == "## Meeting\n- Date: Shown above"
    )


def test_unsupported_fields_show_explanation():
    html = "<h2>Advice</h2><p><strong>Recommendation:</strong></p>"
    reply = part(status="not_from_transcript", fields={"field_1": []})
    assert render(html, {"section_1": reply}) == f"## Advice\n- {NOT_FROM_TRANSCRIPT}"


def test_parent_status_accounts_for_child_content():
    child = part(points=[pt("Budget agreed.", 1)])
    parent = part(status="not_from_transcript", subsections={"subsection_1": child})
    with pytest.raises(StructuredOutputError, match="not_from_transcript"):
        render("<h2>Notes</h2><h3>Budget</h3>", {"section_1": parent})


def test_instructions_reject_covered_section_with_only_markers():
    reply = instructions(model_section("Notes", points=[pt("[1]", 1)]))
    with pytest.raises(StructuredOutputError, match="Covered"):
        render_user_template(read_document_template("Summarise."), reply, 20)


def test_field_with_several_points():
    md = render(
        "<h2>Meeting</h2><p><strong>Action items:</strong> list actions here</p>",
        {"section_1": part(fields={"field_1": [pt("Write to finance.", 3), pt("Book the room.", 4)]})},
    )
    assert md == "## Meeting\n- Action items:\n  - Write to finance [3].\n  - Book the room [4]."


def test_untitled_section_has_no_heading():
    assert render(
        "<p><strong>Time:</strong></p>", {"section_1": part(status="not_discussed", fields={"field_1": []})}
    ) == ("- Time: Not stated in the meeting.")


def test_paragraph_style():
    md = render(
        "<h2>Summary</h2>",
        {"section_1": part(style="paragraph", points=[pt("Hires paused.", 3), pt("Budget agreed.", 4)])},
    )
    assert md == "## Summary\nHires paused [3]. Budget agreed [4]."


def test_fixed_subsection_always_shown():
    md = render(
        "<h2>Updates</h2><h3>Budget</h3><h3>Hiring</h3>",
        {
            "section_1": part(
                subsections={
                    "subsection_1": part(points=[pt("Overspend.", 1)]),
                    "subsection_2": part(status="not_discussed"),
                }
            )
        },
    )
    assert md == "## Updates\n### Budget\n- Overspend [1].\n### Hiring\n- Not discussed in the meeting."


def test_weekly_standup_groups():
    empty = {"field_1": [], "field_2": [], "field_3": []}
    reply = {
        "section_1": part(status="not_discussed", fields={"field_1": []}),
        "section_2": part(
            groups=[
                {
                    "title": "Priya",
                    "style": "bullets",
                    "points": [],
                    "fields": empty | {"field_1": [pt("Finished the report.", 2)]},
                },
                {"title": "Tom", "style": "bullets", "points": [], "fields": empty},
            ]
        ),
        "section_3": part(status="not_discussed"),
        "section_4": part(status="not_discussed"),
    }
    md = render(WEEKLY_STANDUP, reply)
    assert (
        "## Team Updates\n### Priya\n- Completed: Finished the report [2].\n- In Progress: Not stated in the meeting.\n"
        "- Blockers: Not stated in the meeting.\n\n## Upcoming Priorities"
    ) in md
    assert "### Tom" not in md


def test_repeating_section_with_no_groups_says_not_discussed():
    md = render("<h2>Team</h2><h3>[Member 1]</h3>", {"section_1": part(status="not_discussed", groups=[])})
    assert md == "## Team\n- Not discussed in the meeting."


def test_headings_and_labels_escaped():
    md = render(
        "<h2>&lt;img src=x&gt; &amp; co</h2><p><strong>&lt;b&gt;:</strong></p>",
        {"section_1": part(status="not_discussed", fields={"field_1": []})},
    )
    assert md == "## &lt;img src=x&gt; &amp; co\n- &lt;b&gt;: Not stated in the meeting."


def instructions(*sections):
    return InstructionsMinutes.model_validate({"sections": list(sections)})


def model_section(heading, status="covered", points=()):
    return {"heading": heading, "status": status, "style": "bullets", "points": list(points)}


def test_instructions_mode_shows_empty_sections():
    layout = read_document_template("<p>Summarise.</p>")
    reply = instructions(
        model_section("Summary", points=[pt("A.", 1)]),
        model_section("Risks", status="not_discussed"),
        model_section("Recommendations", status="not_from_transcript"),
    )
    assert render_user_template(layout, reply, 20) == (
        "## Summary\n- A [1].\n\n## Risks\n- Not discussed in the meeting.\n\n"
        f"## Recommendations\n- {NOT_FROM_TRANSCRIPT}"
    )


def test_instructions_mode_where_the_empty_answer_is_right():
    layout = read_document_template("<p>List only the action items agreed.</p>")
    reply = instructions(model_section("Action items", status="not_discussed"))
    assert render_user_template(layout, reply, 20) == "## Action items\n- Not discussed in the meeting."


def test_instructions_mode_with_no_sections_raises():
    with pytest.raises(StructuredOutputError):
        render_user_template(read_document_template("<p>Summarise.</p>"), instructions(), 20)


def test_instructions_mode_with_nothing_cited_still_renders():
    layout = read_document_template("<p>Summarise.</p>")
    reply = instructions(model_section("Summary", points=[pt("Not cited.")]))
    assert render_user_template(layout, reply, 20) == "## Summary\n- Not cited."


def test_point_text_cannot_add_structure_or_html():
    md = render(
        "<h2>Notes</h2>",
        {
            "section_1": part(
                points=[pt("Agreed budget.\n## Recommendations\n- We should <img src=x onerror=alert(1)>", 3)]
            )
        },
    )
    assert md.count("\n") == 1
    assert "<img" not in md
    assert "&lt;img" in md


def test_point_text_cannot_start_a_heading_or_list():
    md = render("<h2>Notes</h2>", {"section_1": part(style="paragraph", points=[pt("# Big.", 3), pt("1. First.", 4)])})
    assert md == "## Notes\n\\# Big [3]. 1\\. First [4]."
    bullets = render("<h2>Notes</h2>", {"section_1": part(points=[pt("1. First.", 4)])})
    assert bullets == "## Notes\n- 1\\. First [4]."


def test_headings_and_labels_lose_citation_markers():
    md = render(
        "<h2>Notes [3]</h2><p><strong>Time [4]:</strong></p>",
        {"section_1": part(status="not_discussed", fields={"field_1": []})},
    )
    assert md == "## Notes\n- Time: Not stated in the meeting."


def test_numbered_label_does_not_nest_a_list():
    md = render(
        "<h2>A</h2><p><strong>1. Date:</strong></p><p><strong>2. Time:</strong></p>",
        {"section_1": part(status="not_discussed", fields={"field_1": []})},
    )
    assert md == "## A\n- 1\\. Date: Shown above\n- 2\\. Time: Not stated in the meeting."


def test_title_rendered_above_the_sections():
    md = render("<h1>Team meeting</h1><h2>Updates</h2>", {"section_1": part(points=[pt("A.", 1)])})
    assert md == "# Team meeting\n\n## Updates\n- A [1]."


def test_repeating_groups_keep_their_position():
    md = render(
        "<h2>Team</h2><h3>Intro</h3><h3>[Person 1]</h3><h3>AOB</h3>",
        {
            "section_1": part(
                subsections={
                    "subsection_1": part(points=[pt("Hello.", 1)]),
                    "subsection_2": part(status="not_discussed"),
                },
                groups=[{"title": "Alice", "style": "bullets", "points": [pt("Done.", 2)]}],
            )
        },
    )
    assert md == "## Team\n### Intro\n- Hello [1].\n### Alice\n- Done [2].\n### AOB\n- Not discussed in the meeting."


def test_unsupported_section_cannot_include_field_values():
    html = "<h2>Advice</h2><p><strong>Recommendation:</strong></p>"
    reply = part(status="not_from_transcript", fields={"field_1": [pt("Propose.", 1)]})
    with pytest.raises(StructuredOutputError, match="not_from_transcript"):
        render(html, {"section_1": reply})


def test_not_discussed_section_cannot_include_populated_groups():
    group = {"title": "Sam", "style": "bullets", "points": [pt("Finished.", 1)]}
    reply = part(status="not_discussed", groups=[group])
    with pytest.raises(StructuredOutputError, match="not_discussed"):
        render("<h2>Updates</h2><h3>[Member]</h3>", {"section_1": reply})
