"""Deterministic search helpers, mocked pagination, validation and privacy checks."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from fastapi import Response

from backend.api.routes.transcriptions.router import search_transcriptions
from backend.utils import semantic_search
from backend.utils.transcription_search import matching_sources, search_patterns, search_previews, summary_plain_text
from common.authz import ActorPermissions, Permission
from common.database.postgres_models import JobStatus, Minute, MinuteVersion, Transcription, User
from common.sentry import _redact_search_query
from common.services.exceptions import MissingAuthTokenError
from common.types import TranscriptionListFilter, TranscriptionSearchSource
from tests.utils import get_test_client


def _personal_actor(user: User) -> ActorPermissions:
    """A plain user with only personal (own-scoped) read"""
    return ActorPermissions(user_id=user.id, personal=frozenset({Permission.FILE_READ_OWN}), by_org={})


@pytest.mark.parametrize("prefix", ["", "/api/external"])
def test_search_queries_are_redacted_from_backend_telemetry(prefix):
    path = f"{prefix}/transcriptions/search"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1", "GET", f"{path}?search=private", "1.1", 200),
        None,
    )
    assert logging.getLogger("uvicorn.access").filter(record)
    assert "private" not in record.getMessage()
    event = {"request": {"url": f"http://test{path}?search=private", "query_string": "search=private"}}
    assert _redact_search_query(event, {})["request"] == {"url": f"http://test{path}"}


@pytest.mark.parametrize("prefix", ["", "/api/external"])
def test_member_searches_are_redacted_from_backend_telemetry(prefix):
    path = f"{prefix}/organisations/abc/members"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1", "GET", f"{path}?search=alice@department.gov.uk", "1.1", 200),
        None,
    )
    assert logging.getLogger("uvicorn.access").filter(record)
    assert "alice" not in record.getMessage()
    event = {
        "request": {
            "url": f"http://test{path}?search=alice@department.gov.uk",
            "query_string": "search=alice@department.gov.uk",
        }
    }
    assert _redact_search_query(event, {})["request"] == {"url": f"http://test{path}"}


def test_html_extraction_and_literal_utf16_highlights():
    text = summary_plain_text(
        '<h2>😀 R&amp;D</h2><p class="hidden">bud<strong>get</strong> approval</p>'
        "<script>secret</script><style>secret</style><template>secret</template><p>100%_\\</p>"
    )
    assert text == "😀 R&D budget approval 100%_\\"
    matches, truncated = search_previews(iter([("summary", text, {})]), search_patterns("BUD budget approval 100%_\\"))
    assert not truncated
    match = matches[0]
    encoded = match.snippet.encode("utf-16-le")
    assert [encoded[h.start * 2 : h.end * 2].decode("utf-16-le") for h in match.highlights] == [
        "budget",
        "approval",
        "100%_\\",
    ]
    assert match.highlights[0].start == 7


def test_excerpts_are_bounded_and_locate_later_hits():
    text = ("😀 " + "x" * 300 + " budget approval ") * 5
    matches, truncated = search_previews(iter([("transcript", text, {})]), search_patterns("budget approval"))
    assert len(matches) == 3
    assert truncated
    encoded = text.encode("utf-16-le")
    for match in matches:
        assert len(match.snippet) <= 100
        snippet_bytes = match.snippet.encode("utf-16-le")
        assert encoded[match.snippet_start * 2 : match.snippet_start * 2 + len(snippet_bytes)] == snippet_bytes
        assert [snippet_bytes[h.start * 2 : h.end * 2].decode("utf-16-le") for h in match.highlights] == [
            "budget",
            "approval",
        ]
    dense, truncated = search_previews(iter([("transcript", "budget" * 1_000, {})]), search_patterns("budget"))
    assert truncated
    assert len(dense) == 3
    assert all(len(match.snippet) == 102 for match in dense)
    overlapping, truncated = search_previews(iter([("transcript", "ab" * 1_000, {})]), search_patterns("aba bab"))
    assert truncated
    assert all(len(match.snippet) <= 103 for match in overlapping)


@pytest.mark.parametrize(
    ("keywords", "status", "selected", "search", "expected"),
    [
        (
            ["😀 Procurement", "Records retention", "unrelated"],
            JobStatus.COMPLETED,
            {"keyword"},
            "PROCUREMENT retention",
            ["😀 Procurement", "Records retention"],
        ),
        (["Procurement"], JobStatus.COMPLETED, {"title", "keyword"}, "procurement retention", []),
        (["100%_\\"], JobStatus.COMPLETED, {"keyword"}, "100%_\\", ["100%_\\"]),
        (None, JobStatus.COMPLETED, {"keyword"}, "procurement", []),
        ([], JobStatus.COMPLETED, {"keyword"}, "procurement", []),
        (["Procurement"], JobStatus.IN_PROGRESS, {"keyword"}, "procurement", []),
        (["Procurement"], JobStatus.FAILED, {"keyword"}, "procurement", []),
        (["Procurement"], JobStatus.COMPLETED, {"transcript"}, "procurement", []),
    ],
)
def test_keyword_matches_are_literal_and_require_all_terms_in_the_keyword_list(
    keywords, status, selected, search, expected
):
    row = Transcription(status=status, search_keywords=keywords, title="Retention", dialogue_entries=[])
    patterns = search_patterns(search)
    matches, truncated = search_previews(matching_sources(row, patterns, selected), patterns)
    assert not truncated
    assert [match.snippet for match in matches] == expected
    for match in matches:
        assert match.source == "keyword"
        assert match.snippet_start == 0
        assert match.entry_index is None
        assert match.start_time is None
        assert match.minute_id is None
    if expected and expected[0] == "😀 Procurement":
        assert matches[0].highlights[0].start == 3


def test_keyword_previews_are_bounded():
    row = Transcription(status=JobStatus.COMPLETED, search_keywords=[f"Procurement {index}" for index in range(5)])
    patterns = search_patterns("procurement")
    matches, truncated = search_previews(matching_sources(row, patterns, {"keyword"}), patterns)
    assert len(matches) == 3
    assert truncated


@pytest.mark.asyncio
@pytest.mark.parametrize("page_size", [1, 2, 3])
@pytest.mark.parametrize(
    ("sources", "search", "expected_indices", "deleted_index"),
    [
        (tuple(TranscriptionSearchSource), "budget", (4, 9, 3, 8, 2, 7, 1, 6, 0, 5), None),
        ((TranscriptionSearchSource.TRANSCRIPT,), "budget", (1, 6, 9), None),
        ((TranscriptionSearchSource.TRANSCRIPT, TranscriptionSearchSource.SUMMARY), "budget", (2, 7, 9, 1, 6), None),
        ((TranscriptionSearchSource.KEYWORD,), "budget", (0, 5, 9), None),
        (tuple(TranscriptionSearchSource), "budget", (4, 9, 3, 8, 2, 7, 1, 6, 0, 5), 9),
    ],
)
async def test_search_ranks_sources_before_date_and_paginates(
    monkeypatch, page_size, sources, search, expected_indices, deleted_index
):
    monkeypatch.setattr("backend.api.routes.transcriptions.router.SEARCH_BATCH_SIZE", 2)
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.router.embed_query",
        Mock(side_effect=AssertionError("Literal matches must not expand")),
    )
    previews = Mock(wraps=search_previews)
    monkeypatch.setattr("backend.api.routes.transcriptions.router.search_previews", previews)
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.router.query_actor_permissions",
        AsyncMock(side_effect=lambda _session, user: _personal_actor(user)),
    )
    now = datetime.now(UTC)
    rows = []
    # Even newer AI keyword matches must rank below every direct match.
    for index, source in enumerate(("keyword", "transcript", "summary", "speaker", "title") * 2):
        multiple_sources = index == 9
        row = Transcription(
            title="Budget" if source == "title" else "Unrelated",
            status=JobStatus.COMPLETED,
            created_datetime=now - timedelta(minutes=index),
            meeting_datetime=now - timedelta(minutes=index),
            search_keywords=["Budget"] if source == "keyword" or multiple_sources else None,
            dialogue_entries=[
                {
                    "speaker": "Budget" if source == "speaker" or multiple_sources else "Alex",
                    "text": "Budget" if source == "transcript" or multiple_sources else "Unrelated",
                    "start_time": 0,
                    "end_time": 1,
                }
            ],
        )
        row.minutes = []
        if source == "summary" or multiple_sources:
            minute = Minute(transcription_id=row.id)
            minute.minute_versions = [
                MinuteVersion(
                    minute_id=minute.id,
                    html_content="<p>Budget</p>",
                    status=JobStatus.COMPLETED,
                    created_datetime=now,
                )
            ]
            row.minutes = [minute]
        rows.append(row)

    batches = [rows[index : index + 2] for index in range(0, len(rows), 2)] + [[]]
    expected = [rows[index].id for index in expected_indices]
    deleted_id = rows[deleted_index].id if deleted_index is not None else None
    total_pages = (len(expected) + page_size - 1) // page_size or 1
    for page in range(1, total_pages + 2):
        previews.reset_mock()
        expected_page = expected[(page - 1) * page_size : page * page_size]
        # The page fetch returns date order, which can differ from source rank order.
        page_rows = [(row, False) for row in rows if row.id in expected_page and row.id != deleted_id]
        results = batches + ([page_rows] if expected_page else [])
        session = SimpleNamespace(exec=AsyncMock(side_effect=[SimpleNamespace(all=lambda b=b: b) for b in results]))
        user = User(data_retention_days=None)
        response = await search_transcriptions(
            session,
            user,
            Response(),
            search=search,
            page=page,
            page_size=page_size,
            sources=sources,
        )
        assert response.total_count == len(expected)
        assert response.total_pages == total_pages
        assert [item.id for item in response.items] == [item_id for item_id in expected_page if item_id != deleted_id]
        assert previews.call_count == len(page_rows)
        assert session.exec.await_count == len(results)
        if expected_page:
            parameters = session.exec.call_args.args[0].compile().params
            assert parameters["id_1"] == expected_page
            assert user.id in parameters.values()
        for item in response.items:
            if item.id == rows[9].id:
                assert [match.source for match in item.matches] == [
                    source for source in ("title", "speaker", "summary", "transcript", "keyword") if source in sources
                ]


@pytest.mark.asyncio(loop_scope="session")
async def test_search_validation_and_authentication(monkeypatch):
    async with get_test_client() as client:
        for params in (
            {},
            {"search": " "},
            {"search": "x" * 101},
            {"search": "x", "page_size": 101},
            {"search": "x", "sources": ""},
            {"search": "x", "sources": "unknown"},
        ):
            assert (await client.get("/transcriptions/search", params=params)).status_code == 422

        def unauthenticated(_token):
            raise MissingAuthTokenError

        monkeypatch.setattr("backend.api.dependencies.get_current_user.get_user_info", unauthenticated)
        assert (await client.get("/transcriptions/search", params={"search": "private"})).status_code == 401


def test_theme_model_loads_once_for_concurrent_calls(monkeypatch):
    model = Mock()
    embedding = model.encode.return_value
    start = Barrier(8)
    release = Event()

    def load(*_args, **_kwargs):
        assert release.wait(timeout=5)
        return model

    loader = Mock(side_effect=load)
    monkeypatch.setattr(semantic_search, "_cached_model", None)
    monkeypatch.setattr(semantic_search, "StaticModel", SimpleNamespace(from_pretrained=loader))

    def embed():
        start.wait(timeout=5)
        return semantic_search.embed_query("query")

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(embed) for _ in range(8)]
        try:
            wait(futures, timeout=0.1)
        finally:
            release.set()
        assert all(future.result(timeout=5) is embedding for future in futures)
    assert semantic_search.embed_query("query") is embedding
    loader.assert_called_once()


def test_theme_model_retries_after_loading_fails(monkeypatch):
    model = Mock()
    loader = Mock(side_effect=[RuntimeError("Model unavailable"), model])
    monkeypatch.setattr(semantic_search, "_cached_model", None)
    monkeypatch.setattr(semantic_search, "StaticModel", SimpleNamespace(from_pretrained=loader))

    with pytest.raises(RuntimeError, match="Model unavailable"):
        semantic_search.embed_query("query")
    assert semantic_search.embed_query("query") is model.encode.return_value
    assert semantic_search.embed_query("query") is model.encode.return_value
    assert loader.call_count == 2


def test_related_keywords_batching_threshold_and_order(monkeypatch):
    model = Mock()
    model.encode.side_effect = [
        np.array([1, 0], dtype=np.float32),
        np.array([[0.59, 0.8074], [0.60, 0.80], [0.61, 0.7924], [0.95, 0.3122], [0, 0]], dtype=np.float32),
    ]
    monkeypatch.setattr(semantic_search, "_model", lambda: model)
    query = semantic_search.embed_query("query")
    assert semantic_search.related_keywords(query, []) == []
    keywords = ["below", "boundary", "above", "best", "unknown"]
    result = semantic_search.related_keywords(query, keywords)
    assert [keyword for keyword, _ in result] == ["best", "above"]
    assert model.encode.call_args_list[0].args == ("query",)
    assert model.encode.call_args_list[1].args == (keywords,)


@pytest.mark.asyncio
async def test_theme_model_failure_does_not_log_private_content(monkeypatch, capsys):
    async def keywords():
        yield uuid.uuid4(), ["private-keyword"]

    session = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(all=list)),
        stream=AsyncMock(return_value=keywords()),
    )
    embed = Mock(side_effect=FileNotFoundError("private-model-error"))
    monkeypatch.setattr("backend.api.routes.transcriptions.router.embed_query", embed)
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.router.query_actor_permissions",
        AsyncMock(side_effect=lambda _session, user: _personal_actor(user)),
    )
    headers = Response()
    user = User(data_retention_days=None)
    response = await search_transcriptions(session, user, headers, search="private-query")
    embed.assert_called_once_with("private-query")
    assert not response.expanded_search
    assert headers.headers["Cache-Control"] == "private, no-store"
    assert user.id in session.exec.call_args.args[0].compile().params.values()
    parameters = session.stream.call_args.args[0].compile().params
    assert user.id in parameters.values()
    assert parameters["status_1"] == JobStatus.COMPLETED
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "Theme search model unavailable; keeping literal search results" in output
    assert "private" not in output


@pytest.mark.asyncio
async def test_expiring_filter_keyword_fallback_joins_retention_tables(monkeypatch):
    """The keyword-fallback statement must join the tables its retention filter references.

    Under ``expiring-soon`` the filter compares against the effective-retention cutoff, which reads
    ``User`` and ``Organisation`` columns. Without explicit joins SQLAlchemy emits an implicit cross
    join (one FROM per table), silently pairing each transcription with unrelated rows. Assert the
    streamed statement resolves to a single joined FROM instead.
    """
    session = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(all=list)),
        stream=AsyncMock(return_value=_empty_async_iter()),
    )
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.router.embed_query",
        Mock(side_effect=AssertionError("No rows to embed")),
    )
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.router.query_actor_permissions",
        AsyncMock(side_effect=lambda _session, user: _personal_actor(user)),
    )
    user = User(data_retention_days=30)
    await search_transcriptions(
        session, user, Response(), search="unmatchable", filter_by=TranscriptionListFilter.EXPIRING_SOON
    )
    keyword_statement = session.stream.call_args.args[0]
    assert len(keyword_statement.get_final_froms()) == 1, "retention filter needs User/Organisation joined, not crossed"


async def _empty_async_iter():
    return
    yield  # pragma: no cover # Marks this as an async generator.
