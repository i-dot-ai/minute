import json

import pytest

from common.llm.adapters.bedrock import to_output_schema
from common.templates.user.reader import read_document_template, read_form_template
from common.templates.user.schema import InstructionsMinutes, reply_model
from tests.user_template_examples import CARE_FORM_QUESTIONS, CARE_FORM_STYLE, MEETING_MINUTES, WEEKLY_STANDUP


def schema(html):
    return reply_model(read_document_template(html)).model_json_schema()


def test_one_required_property_per_section():
    assert schema(MEETING_MINUTES)["required"] == ["section_1", "section_2", "section_3", "section_4"]


def test_meeting_date_field_not_asked():
    model = reply_model(read_document_template(MEETING_MINUTES))
    fields = model.model_fields["section_1"].annotation.model_fields["fields"].annotation
    assert list(fields.model_fields) == ["field_1", "field_2"]


def test_groups_only_for_repeating():
    team = reply_model(read_document_template(WEEKLY_STANDUP)).model_fields["section_2"].annotation
    assert "groups" in team.model_fields
    plain = reply_model(read_document_template(MEETING_MINUTES)).model_fields["section_2"].annotation
    assert set(plain.model_fields) == {"status", "style", "points"}


def test_fixed_subsections():
    section = reply_model(read_document_template("<h2>Updates</h2><h3>Budget</h3><h3>Hiring</h3>"))
    subsections = section.model_fields["section_1"].annotation.model_fields["subsections"].annotation
    assert list(subsections.model_fields) == ["subsection_1", "subsection_2"]


def test_instructions_mode_model():
    assert reply_model(read_document_template("<p>Summarise.</p>")) is InstructionsMinutes


def test_no_user_text_in_schema():
    text = json.dumps(schema(MEETING_MINUTES) | schema(WEEKLY_STANDUP))
    for user_text in ["Meeting Information", "Agenda", "[Time]", "Attendees", "Completed", "Team Updates"]:
        assert user_text not in text


def test_same_template_same_schema():
    assert schema(WEEKLY_STANDUP) == schema(WEEKLY_STANDUP)


@pytest.mark.parametrize(
    "model",
    [
        reply_model(read_document_template(MEETING_MINUTES)),
        reply_model(read_document_template(WEEKLY_STANDUP)),
        reply_model(read_form_template(CARE_FORM_STYLE, CARE_FORM_QUESTIONS)),
        InstructionsMinutes,
    ],
)
def test_bedrock_compatible(model):
    output = to_output_schema(model.model_json_schema())
    assert output["additionalProperties"] is False
    objects = [d for d in output.get("$defs", {}).values() if d.get("type") == "object"]
    assert all(d["additionalProperties"] is False for d in objects)


def test_sections_of_the_same_shape_share_one_definition():
    model = reply_model(read_form_template(CARE_FORM_STYLE, CARE_FORM_QUESTIONS))
    output = to_output_schema(model.model_json_schema())
    assert len(output["properties"]) == 19
    assert len(output["$defs"]) <= 2
    assert len(json.dumps(output)) < 8000


def test_sections_of_different_shapes_keep_their_own_fields():
    model = reply_model(read_document_template(MEETING_MINUTES))
    section_1 = model.model_fields["section_1"].annotation
    section_2 = model.model_fields["section_2"].annotation
    assert "fields" in section_1.model_fields
    assert "fields" not in section_2.model_fields
    assert model.model_fields["section_2"].annotation is model.model_fields["section_3"].annotation
