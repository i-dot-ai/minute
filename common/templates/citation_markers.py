"""Turn the transcript line numbers a model cited into the ``[n]`` markers the editor links to the transcript.

Unlike the citation pass's grouping, a range is only written when every line in it was cited: ``[12-14]`` always
means lines 12, 13 and 14.
"""

import html
import logging
import re

logger = logging.getLogger(__name__)

# Markers a model may write into its own text: [3], [3-4], [3, 4], and ranges with an en dash.
_EXISTING_MARKERS = re.compile(r"\s*\[\d+(?:\s*[-\u2013,]\s*\d+)*\]")
_FINAL_PUNCTUATION = re.compile(r"[.!?…]+$")
# Markdown that would start a heading, list or numbered list at the start of a line (">" is escaped as HTML).
_BLOCK_START = re.compile(r"^(#{1,6}(?=\s)|[+*-](?=\s)|\d+(?=[.)]\s))")


def markdown_inline(text: str) -> str:
    """Model or user text as one line of plain inline Markdown: whitespace collapsed (so it can't add headings or
    list items on new lines), HTML escaped (the Markdown renderer passes raw HTML through), and anything that
    would start a heading or list at its start escaped."""
    text = html.escape(" ".join(text.split()), quote=False)
    match = _BLOCK_START.match(text)
    if not match:
        return text
    if match.group(1)[0].isdigit():
        return f"{match.group(1)}\\{text[match.end() :]}"
    return f"\\{text}"


def citation_markers(citations: list[int], transcript_length: int) -> str:
    """Markers for the cited lines that exist, in order, with consecutive runs joined into ranges."""
    valid = sorted({n for n in citations if 0 <= n < transcript_length})
    dropped = sorted({n for n in citations if not 0 <= n < transcript_length})
    if dropped:
        logger.warning("Dropped citations outside a %d-line transcript: %s", transcript_length, dropped)
    runs: list[list[int]] = []
    for n in valid:
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    return "".join(f"[{run[0]}]" if len(run) == 1 else f"[{run[0]}-{run[-1]}]" for run in runs)


def with_citations(text: str, citations: list[int], transcript_length: int) -> str:
    """A point's text with its markers before its closing punctuation (``.``, ``...``, ``?!``, ``…``).

    Any markers the model wrote into the text itself are removed first, so the citation list is the only source.
    Returns an empty string when nothing but markers or whitespace is left, so callers can skip the point.
    """
    text = markdown_inline(_EXISTING_MARKERS.sub("", text))
    if not text:
        return ""
    markers = citation_markers(citations, transcript_length)
    if not markers:
        return text
    ending = _FINAL_PUNCTUATION.search(text)
    if ending:
        return f"{text[: ending.start()].rstrip()} {markers}{ending.group()}"
    return f"{text} {markers}"


def heading_text(text: str) -> str:
    """A heading, label or title as inline Markdown, without anything the editor would link as a citation."""
    return markdown_inline(_EXISTING_MARKERS.sub("", text))
