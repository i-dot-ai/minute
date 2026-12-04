"""Shared data-retention rule."""

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement

from common.database.postgres_models import Organisation, User


def effective_retention_days() -> ColumnElement[int | None]:
    """A transcription's effective retention in days (NULL = keep forever)."""
    return func.least(User.data_retention_days, Organisation.data_retention_days)


def retention_cutoff(as_of: datetime | None = None) -> ColumnElement:
    anchor = func.now() if as_of is None else as_of
    return anchor - effective_retention_days() * timedelta(days=1)
