"""Unit tests for the Sentry ``before_send`` scrubbing hook."""

from common.sentry import _redact_search_query


def test_access_reason_header_is_redacted():
    event = {
        "request": {
            "url": "http://test/transcriptions/abc",
            "headers": {"X-Access-Reason": "sensitive justification", "Host": "test"},
        }
    }
    scrubbed = _redact_search_query(event, {})
    assert scrubbed["request"]["headers"]["X-Access-Reason"] == "[redacted]"
    # Unrelated headers are left alone.
    assert scrubbed["request"]["headers"]["Host"] == "test"


def test_access_reason_redaction_is_case_insensitive():
    # Sentry lowercases header keys; make sure we still catch it.
    event = {"request": {"url": "http://test/x", "headers": {"x-access-reason": "secret"}}}
    scrubbed = _redact_search_query(event, {})
    assert scrubbed["request"]["headers"]["x-access-reason"] == "[redacted]"


def test_search_query_still_redacted():
    event = {"request": {"url": "http://test/transcriptions/search?q=secret", "query_string": "q=secret"}}
    scrubbed = _redact_search_query(event, {})
    assert scrubbed["request"]["url"] == "http://test/transcriptions/search"
    assert "query_string" not in scrubbed["request"]


def test_no_request_or_headers_is_safe():
    assert _redact_search_query({}, {}) == {}
    assert _redact_search_query({"request": {}}, {}) == {"request": {}}
