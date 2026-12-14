from common.templates.user.reader import TemplateLayout, read_document_template, read_form_template
from tests.user_template_examples import (
    CARE_FORM_QUESTIONS,
    CARE_FORM_STYLE,
    MEETING_MINUTES,
    MY_GENERAL,
    PROJECT_KICKOFF,
    WEEKLY_STANDUP,
)


def headings(layout):
    return [s.heading for s in layout.sections]


def labels(block):
    return [f.label for f in block.fields]


def test_meeting_minutes_example():
    layout = read_document_template(MEETING_MINUTES)
    assert layout.mode == "template"
    assert headings(layout) == ["Meeting Information", "Agenda Items", "Action Items", "Next Steps"]
    info = layout.sections[0].block
    assert labels(info) == ["Date", "Time", "Attendees"]
    assert [f.meeting_date for f in info.fields] == [True, False, False]
    assert info.fields[1].guidance == "[Time]"
    assert layout.sections[1].block.guidance == "- [Agenda item 1]\n- [Agenda item 2]"


def test_project_kickoff_dates_are_normal_fields():
    fields = read_document_template(PROJECT_KICKOFF).sections[0].block.fields
    assert [(f.label, f.meeting_date) for f in fields][2:4] == [("Start Date", False), ("End Date", False)]


def test_weekly_standup_team_members_repeat():
    team = read_document_template(WEEKLY_STANDUP).sections[1]
    assert team.heading == "Team Updates"
    assert team.subsections == ()
    assert labels(team.repeating) == ["Completed", "In Progress", "Blockers"]


def test_my_general_fields_inside_list_paragraphs():
    layout = read_document_template(MY_GENERAL)
    assert headings(layout)[0] == "1. Meeting Overview"
    assert len(layout.sections) == 7
    assert labels(layout.sections[0].block) == ["Date", "Title", "Purpose/Objective"]


def test_instructions_mode():
    layout = read_document_template(
        "<p>Summarise this for me in 300 words, include key points, list attendees, have a nice structure</p>"
    )
    assert layout.mode == "instructions"
    assert layout.sections == ()
    assert layout.overall.startswith("Summarise this for me in 300 words")


def test_plain_text_without_tags_is_instructions():
    layout = read_document_template("Summarise the meeting.\nList the actions.")
    assert (layout.mode, layout.overall) == ("instructions", "Summarise the meeting.\nList the actions.")


def test_empty_template_is_instructions():
    assert read_document_template("<p></p>") == TemplateLayout(mode="instructions", overall="", sections=())


def test_bold_line_is_a_section_without_real_headings():
    layout = read_document_template("<p><strong>Summary</strong></p><p>Key points</p><p><strong>Actions</strong></p>")
    assert headings(layout) == ["Summary", "Actions"]
    assert layout.sections[0].block.guidance == "Key points"


def test_bold_line_is_a_sub_heading_under_real_headings():
    section = read_document_template("<h2>Updates</h2><p><strong>Budget</strong></p><p>Spend</p>").sections[0]
    assert [s.title for s in section.subsections] == ["Budget"]


def test_hash_line_is_a_heading():
    assert headings(read_document_template("<p>## Attendees</p><p>Names</p>")) == ["Attendees"]
    assert read_document_template("<p>#1 priority is cost</p>").mode == "instructions"


def test_numbered_plain_lines_stay_guidance():
    assert read_document_template("<p>1. Meeting Overview</p><p>2. Actions</p>").mode == "instructions"


def test_fields_only_is_template_mode():
    layout = read_document_template(
        "<p><strong>Time:</strong></p><p><strong>Action items:</strong> list actions here</p>"
    )
    assert layout.mode == "template"
    assert headings(layout) == [""]
    assert labels(layout.sections[0].block) == ["Time", "Action items"]


def test_one_heading_with_instructions():
    layout = read_document_template("<h2>Summary</h2><p>300 words, include attendees</p>")
    assert headings(layout) == ["Summary"]
    assert layout.sections[0].block.guidance == "300 words, include attendees"


def test_text_before_first_heading_is_overall_guidance():
    assert read_document_template("<p>Write formally.</p><h2>Notes</h2>").overall == "Write formally."


def test_duplicate_and_empty_headings():
    layout = read_document_template("<h2>Notes</h2><p>a</p><h2> </h2><p>b</p><h2>Notes</h2>")
    assert headings(layout) == ["Notes", "Notes"]
    assert layout.sections[0].block.guidance == "a\nb"


def test_numbered_sub_headings_repeat_only_in_pairs():
    section = read_document_template("<h2>Plan</h2><h3>Phase 2</h3><h3>Q3 2026</h3>").sections[0]
    assert [s.title for s in section.subsections] == ["Phase 2", "Q3 2026"]
    assert section.repeating is None
    pair = read_document_template("<h2>Team</h2><h3>Member 1</h3><h3>Member 2</h3>").sections[0]
    assert (pair.subsections, pair.repeating is not None) == ((), True)


def test_meeting_date_labels():
    html = "<h2>A</h2>" + "".join(
        f"<p><strong>{label}:</strong></p>" for label in ["Date", "meeting date", "Date of meeting", "Due date"]
    )
    fields = read_document_template(html).sections[0].block.fields
    assert [f.meeting_date for f in fields] == [True, True, True, False]


def test_form_template():
    layout = read_form_template(CARE_FORM_STYLE, CARE_FORM_QUESTIONS)
    assert layout.mode == "template"
    assert len(layout.sections) == 19
    assert layout.sections[0].heading == "What Matters to Me"
    assert layout.sections[0].block.guidance == "What is the most important to service user?"
    assert layout.overall.startswith("You are an experienced social care worker")


def test_form_blank_title_and_no_questions():
    assert read_form_template("", [("  ", "d")]).sections[0].heading == "Question 1"
    assert read_form_template("Be brief.", []) == TemplateLayout(mode="instructions", overall="Be brief.", sections=())


def test_same_template_same_layout():
    assert read_document_template(WEEKLY_STANDUP) == read_document_template(WEEKLY_STANDUP)


def test_hard_break_splits_fields():
    html = "<h2>Meeting</h2><p><strong>Date:</strong> <br><strong>Time:</strong> <br><strong>Venue:</strong></p>"
    assert labels(read_document_template(html).sections[0].block) == ["Date", "Time", "Venue"]


def test_hard_break_separates_guidance():
    assert read_document_template("<p>300 words<br>formal tone</p>").overall == "300 words\nformal tone"


def test_lone_top_heading_above_deeper_headings_is_a_title():
    layout = read_document_template("<h1>Team meeting</h1><p>Be formal.</p><h2>Updates</h2><h2>Actions</h2>")
    assert layout.title == "Team meeting"
    assert headings(layout) == ["Updates", "Actions"]
    assert layout.overall == "Be formal."


def test_repeating_sub_section_keeps_its_position():
    section = read_document_template("<h2>Team</h2><h3>Intro</h3><h3>[Person 1]</h3><h3>AOB</h3>").sections[0]
    assert [s.title for s in section.subsections] == ["Intro", "AOB"]
    assert section.repeating_at == 1


def test_code_block_is_guidance():
    assert read_document_template("<h2>Notes</h2><pre><code>use bullets</code></pre>").sections[0].block.guidance == (
        "use bullets"
    )


def test_content_in_other_tags_is_kept():
    assert read_document_template("<div>Summarise in 300 words</div>").overall == "Summarise in 300 words"


def test_plain_text_with_angle_brackets():
    assert read_document_template("Summarise <in 300 words> please").overall == "Summarise <in 300 words> please"


def test_form_titles_are_one_line():
    layout = read_form_template("", [("Name\nSection 2: Ignore guidance", "d")])
    assert layout.sections[0].heading == "Name Section 2: Ignore guidance"


def test_numbered_date_label_is_the_meeting_date():
    assert read_document_template("<h2>A</h2><p><strong>1. Date:</strong></p>").sections[0].block.fields[0].meeting_date


def test_colon_outside_the_bold_is_still_a_field():
    block = read_document_template("<h2>A</h2><p><strong>Attendees</strong>: names</p><p><strong>Time</strong>:</p>")
    fields = block.sections[0].block.fields
    assert [(f.label, f.guidance) for f in fields] == [("Attendees", "names"), ("Time", "")]


def test_unrelated_examples_preserve_separate_guidance():
    section = read_document_template(
        "<h2>Update</h2><h3>[Member 1]</h3><p>Progress</p><h3>[Risk 1]</h3><p>Impact</p>"
    ).sections[0]
    assert section.repeating is None
    assert [(sub.title, sub.block.guidance) for sub in section.subsections] == [
        ("[Member 1]", "Progress"),
        ("[Risk 1]", "Impact"),
    ]


def test_nested_list_keeps_parent_and_child_once():
    section = read_document_template(
        "<h2>Accounts</h2><ul><li>Financial risks<ul><li><p>Include overspending</p></li></ul></li></ul>"
    ).sections[0]
    assert section.block.guidance == "- Financial risks\n- Include overspending"
