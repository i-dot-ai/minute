import logging

import mistune
import pytest

from common.templates.citation_markers import citation_markers, with_citations


def test_only_consecutive_runs_become_ranges():
    assert citation_markers([12, 13, 14], 100) == "[12-14]"
    assert citation_markers([12, 14], 100) == "[12][14]"
    assert citation_markers([5, 3, 4, 4, 9], 100) == "[3-5][9]"


def test_out_of_range_dropped(caplog):
    with caplog.at_level(logging.WARNING):
        assert citation_markers([-1, 0, 99, 100], 100) == "[0][99]"
    assert "100" in caplog.text


def test_no_valid_citations():
    assert citation_markers([], 10) == ""
    assert with_citations("No cite.", [], 10) == "No cite."


def test_markers_before_final_punctuation():
    assert with_citations("Tom reported an overspend.", [1, 2], 10) == "Tom reported an overspend [1-2]."
    assert with_citations("No full stop", [3], 10) == "No full stop [3]"


def test_markers_before_punctuation_followed_by_quote():
    assert with_citations('Linda said "no".', [4], 10) == 'Linda said "no" [4].'
    assert with_citations("Agreed (in March).", [4], 10) == "Agreed (in March) [4]."


def test_point_text_markers_are_replaced():
    assert with_citations("Hires paused [3].", [3, 4], 10) == "Hires paused [3-4]."


def test_other_marker_forms_in_point_text_are_replaced():
    assert with_citations("Hires paused [3, 4].", [3, 4], 10) == "Hires paused [3-4]."
    assert with_citations("Hires paused [3\u20134].", [3, 4], 10) == "Hires paused [3-4]."


def test_markers_before_a_run_of_final_punctuation():
    assert with_citations("Left open...", [3, 4], 10) == "Left open [3-4]..."
    assert with_citations("Left open…", [3], 10) == "Left open [3]…"
    assert with_citations("Really?!", [3], 10) == "Really [3]?!"


def test_point_with_only_markers_is_empty():
    assert with_citations("[3]", [3], 10) == ""
    assert with_citations("   ", [3], 10) == ""


def test_point_text_is_one_line_of_escaped_inline_text():
    assert with_citations("Agreed.\n## Recommendations", [1], 10) == "Agreed. ## Recommendations [1]"
    assert with_citations("<b>Bold</b> claim.", [1], 10) == "&lt;b&gt;Bold&lt;/b&gt; claim [1]."


def test_point_text_cannot_start_a_block():
    assert with_citations("# Big.", [1], 10) == "\\# Big [1]."
    assert with_citations("1. First.", [1], 10) == "1\\. First [1]."
    assert with_citations("> Quote.", [1], 10) == "&gt; Quote [1]."  # escaped HTML can't start a quote


@pytest.mark.parametrize(
    "text",
    [
        "[report](https://example.org)",
        "![photo](image)",
        r"\[report](url)",
        "**bold**",
        "---",
        "-- -",
        "- - -",
        "`code`",
    ],
)
def test_inline_text_cannot_create_markdown_elements(text):
    plain = with_citations(text, [], 10)
    assert mistune.html(f"- {plain}") == f"<ul>\n<li>{text}</li>\n</ul>\n"
    assert "[2-3]" in mistune.html(with_citations(text, [2, 3], 10))
