"""
storage.py — all database access.

Cross-user isolation is enforced in ONE place: UserStore. A UserStore is bound
to a single user_id when it is created (by auth.get_store(), which takes the id
from the authenticated session only), and every query it runs filters on that
bound id. Pages never pass a user_id themselves, so nothing a page, form, or
URL contains can redirect a query to another user's rows.

Works with Postgres (Supabase/Neon) in production and SQLite for local tests.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Integer, MetaData, String, Table, create_engine, delete,
                        insert, select, update)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

import schema

JSONType = JSON().with_variant(JSONB(), "postgresql")
metadata = MetaData()

users = Table(
    "users", metadata,
    Column("user_id", String(255), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

profiles = Table(
    "profiles", metadata,
    Column("user_id", String(255), ForeignKey("users.user_id"), primary_key=True),
    Column("age", Float), Column("gender", Integer), Column("family_history", Integer),
    Column("favc", Integer), Column("fcvc", Integer), Column("ncp", Integer),
    Column("caec", Integer), Column("smoke", Integer), Column("ch2o", Integer),
    Column("scc", Integer), Column("calc", Integer), Column("mtrans", Integer),
    Column("tue", Integer), Column("usual_activity_level", Integer),
    Column("last_edited", DateTime(timezone=True)),
)

activity_days = Table(
    "activity_days", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("date", Date, nullable=False),
    Column("steps", Integer), Column("exercise_minutes", Float),
    Column("valid_day", Boolean, nullable=False),
)

assessments = Table(
    "assessments", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("timestamp", DateTime(timezone=True), nullable=False),
    Column("activity_level_used", Integer), Column("activity_source", String(16)),
    Column("activity_days_used", Integer), Column("predicted_class", String(64)),
    Column("probabilities", JSONType), Column("confidence_label", String(16)),
    Column("top_factors", JSONType), Column("profile_snapshot", JSONType),
    Column("model_version", String(32)),
)

PROFILE_COLUMNS = schema.PROFILE_FEATURES + ["usual_activity_level"]


class StorageError(RuntimeError):
    """Database unreachable or a write failed; nothing was partially saved."""


def make_engine(url: str) -> Engine:
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    return engine


def init_db(engine: Engine) -> None:
    """Create tables if they don't exist (safe to call on every start)."""
    try:
        metadata.create_all(engine)
    except SQLAlchemyError as e:
        raise StorageError(f"Could not initialise database: {e}") from e


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class UserStore:
    """Every read and write for one authenticated user. All queries filter by
    self.user_id — never by an id supplied from a page."""

    def __init__(self, engine: Engine, user_id: str):
        if not user_id:
            raise ValueError("UserStore requires an authenticated user_id")
        self._engine = engine
        self.user_id = user_id

    # -- helpers ------------------------------------------------------------
    def _run(self, fn):
        """Run fn(conn) inside one transaction; any error rolls it all back."""
        try:
            with self._engine.begin() as conn:
                return fn(conn)
        except SQLAlchemyError as e:
            raise StorageError(str(e)) from e

    def ensure_user(self) -> None:
        def fn(conn):
            exists = conn.execute(select(users.c.user_id)
                                  .where(users.c.user_id == self.user_id)).first()
            if not exists:
                conn.execute(insert(users).values(user_id=self.user_id, created_at=_now()))
        self._run(fn)

    # -- profiles -----------------------------------------------------------
    def save_profile(self, answers: dict) -> None:
        values = {c: answers.get(c) for c in PROFILE_COLUMNS}
        problems = schema.validate_answers(values, schema.PROFILE_FEATURES)
        if problems:
            raise schema.SchemaError("; ".join(problems))
        values["last_edited"] = _now()

        def fn(conn):
            exists = conn.execute(select(profiles.c.user_id)
                                  .where(profiles.c.user_id == self.user_id)).first()
            if exists:
                conn.execute(update(profiles).where(profiles.c.user_id == self.user_id)
                             .values(**values))
            else:
                conn.execute(insert(profiles).values(user_id=self.user_id, **values))
        self._run(fn)

    def get_profile(self) -> dict | None:
        def fn(conn):
            row = conn.execute(select(profiles).where(profiles.c.user_id == self.user_id)).first()
            return dict(row._mapping) if row else None
        return self._run(fn)

    # -- activity -----------------------------------------------------------
    def save_activity_days(self, days: list[dict]) -> None:
        """Insert parsed days; a re-imported date replaces the earlier row."""
        def fn(conn):
            for d in days:
                conn.execute(delete(activity_days).where(
                    (activity_days.c.user_id == self.user_id) & (activity_days.c.date == d["date"])))
                conn.execute(insert(activity_days).values(
                    user_id=self.user_id, date=d["date"], steps=d["steps"],
                    exercise_minutes=d["exercise_minutes"], valid_day=bool(d["valid_day"])))
        self._run(fn)

    def get_activity_days(self) -> list[dict]:
        def fn(conn):
            rows = conn.execute(select(activity_days)
                                .where(activity_days.c.user_id == self.user_id)
                                .order_by(activity_days.c.date)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    # -- assessments (insert-only) -----------------------------------------
    def save_assessment(self, result: dict) -> None:
        def fn(conn):
            conn.execute(insert(assessments).values(
                user_id=self.user_id, timestamp=_now(),
                activity_level_used=result["activity_level_used"],
                activity_source=result["activity_source"],
                activity_days_used=result["activity_days_used"],
                predicted_class=result["predicted_class"],
                probabilities=result["probabilities"],
                confidence_label=result["confidence_label"],
                top_factors=result["top_factors"],
                profile_snapshot=result.get("profile_snapshot"),
                model_version=result["model_version"]))
        self._run(fn)

    def get_latest_assessment(self) -> dict | None:
        def fn(conn):
            row = conn.execute(select(assessments)
                               .where(assessments.c.user_id == self.user_id)
                               .order_by(assessments.c.timestamp.desc(), assessments.c.id.desc())
                               .limit(1)).first()
            return dict(row._mapping) if row else None
        return self._run(fn)

    def get_history(self) -> list[dict]:
        def fn(conn):
            rows = conn.execute(select(assessments)
                                .where(assessments.c.user_id == self.user_id)
                                .order_by(assessments.c.timestamp, assessments.c.id)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    # -- deletion -------------------------------------------------------------
    def delete_account(self) -> None:
        """Deletes this user's rows from all four tables in one transaction."""
        def fn(conn):
            for t in (assessments, activity_days, profiles):
                conn.execute(delete(t).where(t.c.user_id == self.user_id))
            conn.execute(delete(users).where(users.c.user_id == self.user_id))
        self._run(fn)
