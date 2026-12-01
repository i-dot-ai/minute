"""Search helpers and the pilot endpoint against local Postgres; no paid APIs."""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
import pytest_asyncio
from fastapi import Response
from sqlalchemy import update
from sqlmodel import col, delete
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.api.routes.transcriptions import search_transcriptions
from backend.utils import semantic_search
from backend.utils.transcription_search import matching_sources, search_patterns, search_previews, summary_plain_text
from common.auth import get_user_info
from common.database.postgres_database import async_engine
from common.database.postgres_models import JobStatus, Minute, MinuteVersion, Transcription, User
from common.sentry import _redact_search_query
from common.services.exceptions import MissingAuthTokenError
from common.types import TranscriptionSearchSource
from tests.utils import get_or_create_user, get_test_client


def test_search_queries_are_redacted_from_backend_telemetry():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1", "GET", "/transcriptions/search?search=private", "1.1", 200),
        None,
    )
    assert logging.getLogger("uvicorn.access").filter(record)
    assert "private" not in record.getMessage()
    event = {"request": {"url": "http://test/transcriptions/search?search=private", "query_string": "search=private"}}
    assert _redact_search_query(event, {})["request"] == {"url": "http://test/transcriptions/search"}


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
    monkeypatch.setattr("backend.api.routes.transcriptions.SEARCH_BATCH_SIZE", 2)
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.embed_query",
        Mock(side_effect=AssertionError("Literal matches must not expand")),
    )
    previews = Mock(wraps=search_previews)
    monkeypatch.setattr("backend.api.routes.transcriptions.search_previews", previews)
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
        page_rows = [row for row in rows if row.id in expected_page and row.id != deleted_id]
        results = batches + ([page_rows] if expected_page else [])
        session = SimpleNamespace(exec=AsyncMock(side_effect=[SimpleNamespace(all=lambda b=b: b) for b in results]))
        user = User(data_retention_days=None)
        response = await search_transcriptions(
            session, user, Response(), search=search, page=page, page_size=page_size, sources=sources
        )
        assert response.total_count == len(expected)
        assert response.total_pages == total_pages
        assert [item.id for item in response.items] == [item_id for item_id in expected_page if item_id != deleted_id]
        assert previews.call_count == len(page_rows)
        assert session.exec.await_count == len(results)
        if expected_page:
            parameters = session.exec.call_args.args[0].compile().params
            assert parameters["id_1"] == expected_page
            assert parameters["user_id_1"] == user.id
        for item in response.items:
            if item.id == rows[9].id:
                assert [match.source for match in item.matches] == [
                    source for source in ("title", "speaker", "summary", "transcript", "keyword") if source in sources
                ]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    ("source", "key"),
    [(TranscriptionSearchSource.TITLE, "title"), (TranscriptionSearchSource.SUMMARY, "history")],
)
async def test_search_omits_rows_edited_after_matching(searchable, monkeypatch, source, key):
    token, rows, versions = searchable
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        # Keep the scanned object alive so the page query must refresh it.
        transcription = await session.get(Transcription, rows[key].id)
        user = await session.get(User, transcription.user_id)
        exec_query = session.exec

        async def exec_with_edit(statement):
            if "id_1" in statement.compile().params:
                # Commit the edit from another session just before fetching the page.
                async with AsyncSession(async_engine) as writer:
                    if source == TranscriptionSearchSource.TITLE:
                        await writer.exec(
                            update(Transcription).where(Transcription.id == transcription.id).values(title="Changed")
                        )
                    else:
                        await writer.exec(
                            delete(MinuteVersion).where(MinuteVersion.minute_id == versions[key][0].minute_id)
                        )
                    await writer.commit()
            return await exec_query(statement)

        monkeypatch.setattr(session, "exec", exec_with_edit)
        response = await search_transcriptions(session, user, Response(), search=f"{token} approval", sources=(source,))

    assert response.total_count == 1
    assert response.total_pages == 1
    assert response.items == []


@pytest_asyncio.fixture
async def searchable():
    token = f"searchtest{uuid.uuid4().hex}"
    rows = {}
    now = datetime.now(UTC)
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        own = await get_or_create_user(session, get_user_info(None).email.lower())
        foreign = User(email=f"{token}@example.com")
        session.add(foreign)
        await session.flush()
        specifications = [
            ("title", own.id, JobStatus.FAILED, f"{token} approval", []),
            ("transcript", own.id, JobStatus.COMPLETED, "Unrelated", [f"😀 {token}", "Approval"]),
            ("history", own.id, JobStatus.COMPLETED, "Unrelated", []),
            ("cross_source", own.id, JobStatus.COMPLETED, token, ["approval"]),
            ("cross_version", own.id, JobStatus.COMPLETED, "Unrelated", []),
            ("html_only", own.id, JobStatus.COMPLETED, "Unrelated", []),
            ("processing", own.id, JobStatus.IN_PROGRESS, "Unrelated", [f"{token} approval"]),
            ("foreign", foreign.id, JobStatus.COMPLETED, f"{token} approval", [f"{token} approval"]),
            ("speaker", own.id, JobStatus.COMPLETED, "Unrelated", ["Discussed the next steps."] * 4),
            ("split_speakers", own.id, JobStatus.COMPLETED, "Unrelated", ["Nothing relevant."] * 2),
            ("keyword", own.id, JobStatus.COMPLETED, "Unrelated", []),
            ("keyword_cross_source", own.id, JobStatus.COMPLETED, "Unrelated", [token]),
        ]
        for index, (key, user_id, status, title, entries) in enumerate(specifications):
            row = Transcription(
                user_id=user_id,
                status=status,
                title=title,
                created_datetime=now - timedelta(minutes=index),
                dialogue_entries=[
                    {"text": text, "speaker": "Alex", "start_time": float(i), "end_time": float(i + 1)}
                    for i, text in enumerate(entries)
                ],
            )
            rows[key] = row
            session.add(row)
        rows["speaker"].dialogue_entries = [
            {**entry, "speaker": f"Alex {token}"} for entry in rows["speaker"].dialogue_entries
        ]
        rows["split_speakers"].dialogue_entries = [
            {**entry, "speaker": name}
            for entry, name in zip(rows["split_speakers"].dialogue_entries, ("Alex", token), strict=True)
        ]
        rows["foreign"].dialogue_entries = [
            {**entry, "speaker": f"Alex {token}"} for entry in rows["foreign"].dialogue_entries
        ]
        rows["keyword"].search_keywords = [f"😀 {token}", "Approval", "unrelated"]
        rows["keyword_cross_source"].search_keywords = ["approval"]
        for key in ("processing", "foreign"):
            rows[key].search_keywords = [f"{token} approval"]
        await session.flush()
        versions = {}
        for key, bodies in {
            "history": [f"<p>{token} approval</p>"] * 4 + ["<p>No longer mentioned</p>"],
            "cross_version": [f"<p>{token}</p>", "<p>approval</p>"],
            "html_only": [f'<p class="{token}">approval</p><script>{token}</script>'],
            "processing": [f"<p>{token} approval</p>"],
            "foreign": [f"<p>{token} approval</p>"],
        }.items():
            minute = Minute(transcription_id=rows[key].id)
            session.add(minute)
            await session.flush()
            versions[key] = []
            for index, html in enumerate(bodies):
                version = MinuteVersion(
                    minute_id=minute.id,
                    html_content=html,
                    status=JobStatus.IN_PROGRESS if key == "processing" else JobStatus.COMPLETED,
                    created_datetime=now + timedelta(seconds=index),
                )
                versions[key].append(version)
                session.add(version)
        await session.commit()
    try:
        yield token, rows, versions
    finally:
        async with AsyncSession(async_engine) as session:
            await session.exec(
                delete(Transcription).where(col(Transcription.id).in_([row.id for row in rows.values()]))
            )
            await session.exec(delete(User).where(User.id == foreign.id))
            await session.commit()


@pytest.mark.asyncio(loop_scope="session")
async def test_search_ownership_sources_history_and_pagination(searchable, monkeypatch):
    token, rows, versions = searchable
    # Exercise crossing candidate batches before filtering and paginating matches.
    monkeypatch.setattr("backend.api.routes.transcriptions.SEARCH_BATCH_SIZE", 2)
    async with get_test_client() as client:
        params = {
            "search": f"  {token.upper()} approval {token} ",
            "page_size": 2,
            "user_id": str(rows["foreign"].user_id),
        }
        response = await client.get("/transcriptions/search", params=params)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        body = response.json()
        assert body["total_count"] == 4
        assert body["total_pages"] == 2
        assert [item["id"] for item in body["items"]] == [str(rows[key].id) for key in ("title", "history")]
        assert body["items"][0]["matches"][0]["source"] == "title"

        second = (await client.get("/transcriptions/search", params={**params, "page": 2})).json()
        assert second["total_count"] == 4
        assert [item["id"] for item in second["items"]] == [str(rows[key].id) for key in ("transcript", "keyword")]
        assert second["items"][0]["id"] == str(rows["transcript"].id)
        transcript_matches = second["items"][0]["matches"]
        assert [match["entry_index"] for match in transcript_matches] == [0, 1]
        assert transcript_matches[0]["speaker"] == "Alex"
        assert transcript_matches[0]["start_time"] == 0.0
        assert transcript_matches[0]["highlights"] == [{"start": 3, "end": 3 + len(token)}]
        keyword_item = second["items"][1]
        assert "search_keywords" not in keyword_item
        assert [match["source"] for match in keyword_item["matches"]] == ["keyword", "keyword"]
        assert [match["snippet"] for match in keyword_item["matches"]] == [f"😀 {token}", "Approval"]
        assert keyword_item["matches"][0]["highlights"] == [{"start": 3, "end": 3 + len(token)}]
        item = body["items"][1]
        assert item["id"] == str(rows["history"].id)
        assert item["matches_truncated"]
        assert [match["minute_version_id"] for match in item["matches"]] == [
            str(version.id) for version in reversed(versions["history"][1:4])
        ]
        assert all(match["minute_id"] == str(versions["history"][0].minute_id) for match in item["matches"])

        failed = (await client.get("/transcriptions/search", params={**params, "filter_by": "failed"})).json()
        assert failed["total_count"] == 1
        assert failed["items"][0]["id"] == str(rows["title"].id)

        for source, key in (
            ("title", "title"),
            ("transcript", "transcript"),
            ("summary", "history"),
            ("keyword", "keyword"),
        ):
            scoped = await client.get("/transcriptions/search", params={**params, "sources": source})
            assert scoped.status_code == 200
            assert scoped.json()["total_count"] == 1
            assert scoped.json()["items"][0]["id"] == str(rows[key].id)
            assert all(match["source"] == source for match in scoped.json()["items"][0]["matches"])
        combined = await client.get("/transcriptions/search", params={**params, "sources": ["transcript", "summary"]})
        assert combined.json()["total_count"] == 2
        assert [item["id"] for item in combined.json()["items"]] == [
            str(rows[key].id) for key in ("history", "transcript")
        ]

        speaker_query = {"search": f"alex {token.upper()}", "sources": "speaker"}
        speakers = await client.get("/transcriptions/search", params=speaker_query)
        assert speakers.status_code == 200
        assert speakers.json()["total_count"] == 1
        speaker = speakers.json()["items"][0]
        assert speaker["id"] == str(rows["speaker"].id)
        assert len(speaker["matches"]) == 1  # Repeated turns from the same speaker are collapsed.
        match = speaker["matches"][0]
        assert match["snippet"] == f"Alex {token}"
        assert match["highlights"] == [{"start": 0, "end": 4}, {"start": 5, "end": 5 + len(token)}]
        assert match["speech_excerpt"] == "Discussed the next steps."
        assert match["entry_index"] == 0
        assert (await client.get("/transcriptions/search", params={"search": speaker_query["search"]})).json()[
            "total_count"
        ] == 1

        # The old endpoint remains title-only, despite a matching transcript and history.
        old = (await client.get("/transcriptions", params={"search": token})).json()
        assert {item["id"] for item in old["items"]} == {str(rows[key].id) for key in ("title", "cross_source")}

        # Existing edit paths are immediately reflected without a search backfill.
        edited = await client.patch(
            f"/transcriptions/{rows['transcript'].id}",
            json={"dialogue_entries": [{"text": "Changed", "speaker": "Alex", "start_time": 0, "end_time": 1}]},
        )
        assert edited.status_code == 200
        assert (await client.get("/transcriptions/search", params=params)).json()["total_count"] == 3


@pytest.mark.asyncio(loop_scope="session")
async def test_search_validation_and_empty_results(monkeypatch):
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.embed_query", Mock(return_value=np.array([1.0, 0.0], dtype=np.float32))
    )
    monkeypatch.setattr("backend.api.routes.transcriptions.related_keywords", Mock(return_value=[]))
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
        response = await client.get("/transcriptions/search", params={"search": uuid.uuid4().hex})
        assert response.status_code == 200
        assert response.json() == {
            "items": [],
            "expanded_search": False,
            "total_count": 0,
            "total_pages": 1,
            "page": 1,
            "page_size": 20,
        }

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


@pytest.mark.asyncio(loop_scope="session")
async def test_expanded_search_uses_vendored_model(searchable, monkeypatch):
    _, rows, _ = searchable
    monkeypatch.setattr(semantic_search, "_cached_model", None)
    async with AsyncSession(async_engine) as session:
        await session.exec(
            update(Transcription)
            .where(Transcription.id == rows["keyword"].id)
            .values(search_keywords=["procurement policy"])
        )
        await session.commit()
    async with get_test_client() as client:
        response = await client.get(
            "/transcriptions/search", params={"search": "purchasing policy", "sources": "keyword"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["expanded_search"]
        assert body["total_count"] == 1
        assert body["items"][0]["id"] == str(rows["keyword"].id)
        assert body["items"][0]["matches"][0]["snippet"] == "procurement policy"
        assert body["items"][0]["matches"][0]["highlights"] == []
        unrelated = await client.get(
            "/transcriptions/search", params={"search": "giraffe conservation", "sources": "keyword"}
        )
        assert unrelated.status_code == 200
        assert unrelated.json()["total_count"] == 0
        assert not unrelated.json()["expanded_search"]


@pytest.mark.asyncio(loop_scope="session")
async def test_theme_model_failure_does_not_log_private_content(searchable, monkeypatch, capsys):
    token, rows, _ = searchable
    monkeypatch.setattr(
        "backend.api.routes.transcriptions.embed_query", Mock(side_effect=FileNotFoundError("private-model-error"))
    )
    async with AsyncSession(async_engine) as session:
        user = await session.get(User, rows["keyword"].user_id)
        response = await search_transcriptions(session, user, Response(), search="private-query")
    assert response.total_count == 0
    assert not response.expanded_search
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "Theme search model unavailable; keeping literal search results" in output
    assert "private" not in output
    assert token not in output


@pytest.mark.asyncio(loop_scope="session")
async def test_expanded_search_is_filtered_ranked_and_paginated(searchable, monkeypatch):
    _, rows, _ = searchable
    # Both match; the older meeting must rank first on similarity, not date.
    scores = {
        tuple(rows["keyword"].search_keywords): [("Related newer theme", 0.85)],
        tuple(rows["keyword_cross_source"].search_keywords): [("Related older theme", 0.95)],
    }
    embed = Mock(return_value=np.array([1.0, 0.0], dtype=np.float32))
    match = Mock(side_effect=lambda _query, keywords: scores.get(tuple(keywords), []))
    monkeypatch.setattr("backend.api.routes.transcriptions.embed_query", embed)
    monkeypatch.setattr("backend.api.routes.transcriptions.related_keywords", match)
    async with get_test_client() as client:
        params = {"search": "no literal match anywhere", "page_size": 1}
        for page, key in ((1, "keyword_cross_source"), (2, "keyword")):
            response = await client.get("/transcriptions/search", params={**params, "page": page})
            assert response.status_code == 200
            body = response.json()
            assert body["expanded_search"]
            assert (body["total_count"], body["total_pages"]) == (2, 2)
            assert [item["id"] for item in body["items"]] == [str(rows[key].id)]
            assert body["items"][0]["matches"][0]["highlights"] == []
        # Other users' and in-progress keywords must never reach the embedding model.
        assert all(
            call.args[1] not in (rows["foreign"].search_keywords, rows["processing"].search_keywords)
            for call in match.call_args_list
        )
        assert embed.call_count == 2  # Once per search, not per transcription.
        match.reset_mock()
        for extra in ({"sources": "summary"}, {"filter_by": "failed"}, {"filter_by": "expiring-soon"}):
            body = (await client.get("/transcriptions/search", params={**params, **extra})).json()
            assert not body["items"]
            assert not body["expanded_search"]
        match.assert_not_called()
        embed.side_effect = RuntimeError("Model files unavailable")
        body = (await client.get("/transcriptions/search", params=params)).json()
        assert body["total_count"] == 0
        assert not body["expanded_search"]
