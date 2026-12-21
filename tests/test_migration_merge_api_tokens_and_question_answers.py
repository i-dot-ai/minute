"""Upgrade fresh databases and either deployed branch without losing existing rows."""

from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

import common.database.postgres_database as pgdb
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


@pytest.fixture
def migration_db(monkeypatch):
    maintenance = sa.create_engine(pgdb.engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with maintenance.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
    except OperationalError:
        maintenance.dispose()
        pytest.skip("Postgres is not reachable; this test requires docker-compose Postgres running.")

    name = f"minute_mig_test_{uuid4().hex[:10]}"
    with maintenance.connect() as conn:
        conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    engine = sa.create_engine(pgdb.engine.url.set(database=name))
    monkeypatch.setattr(pgdb, "engine", engine)
    try:
        yield engine, Config("alembic.ini")
    finally:
        engine.dispose()
        with maintenance.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE "{name}"'))
        maintenance.dispose()


@pytest.mark.parametrize("starting_revision", [None, "b6e3d7c9a2f1", "b1f4a7c9d2e6"])
def test_upgrade_preserves_both_migration_branches(migration_db, starting_revision):
    engine, cfg = migration_db
    if starting_revision is not None:
        command.upgrade(cfg, starting_revision)
        with engine.begin() as conn:
            if starting_revision == "b6e3d7c9a2f1":
                transcription_id = conn.execute(
                    sa.text("INSERT INTO transcription DEFAULT VALUES RETURNING id")
                ).scalar_one()
                conn.execute(
                    sa.text(
                        "INSERT INTO transcription_question_answer (transcription_id, question, answer) "
                        "VALUES (:id, 'What was agreed?', 'Keep this answer')"
                    ),
                    {"id": transcription_id},
                )
            else:
                user_id = conn.execute(
                    sa.text("INSERT INTO \"user\" (email) VALUES ('migration@example.gov.uk') RETURNING id")
                ).scalar_one()
                conn.execute(
                    sa.text(
                        "INSERT INTO api_token (user_id, name, token_digest, expires_at) "
                        "VALUES (:id, 'Existing token', :digest, now() + interval '1 day')"
                    ),
                    {"id": user_id, "digest": "a" * 64},
                )

    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        assert {"api_token", "transcription_question_answer"} <= set(sa.inspect(conn).get_table_names())
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalars().all() == [
            ScriptDirectory.from_config(cfg).get_current_head()
        ]
        if starting_revision == "b6e3d7c9a2f1":
            assert (
                conn.execute(sa.text("SELECT answer FROM transcription_question_answer")).scalar_one()
                == "Keep this answer"
            )
        elif starting_revision == "b1f4a7c9d2e6":
            assert conn.execute(sa.text("SELECT token_digest FROM api_token")).scalar_one() == "a" * 64
