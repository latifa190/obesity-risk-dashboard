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
import math

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Integer, MetaData, String, Table, create_engine, delete, event, func,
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

# A reviewer access event stores no account ID, password, or IP address.
reviewer_access_events = Table(
    "reviewer_access_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("timestamp", DateTime(timezone=True), nullable=False),
)


PROFILE_COLUMNS = schema.PROFILE_FEATURES + ["usual_activity_level"]


class StorageError(RuntimeError):
    """Database unreachable or a write failed; nothing was partially saved."""


def make_engine(url: str) -> Engine:
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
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
        activity_errors = schema.validate_answers({"faf": values["usual_activity_level"]}, ["faf"])
        if activity_errors:
            raise schema.SchemaError("; ".join(activity_errors))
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
        """Store already-parsed days supplied by the activity module.

        Parsing and deciding which days are valid belong to Member 3.
        """
        for day in days:
            if not isinstance(day.get("date"), dt.date) or isinstance(day.get("date"), dt.datetime):
                raise ValueError("Activity date must be a date object")
            for key in ("steps", "exercise_minutes"):
                value = day.get(key)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or value < 0):
                    raise ValueError(f"Invalid {key} in activity record")
            if not float(day["steps"]).is_integer():
                raise ValueError("Activity steps must be a whole number")
            if not isinstance(day.get("valid_day"), bool):
                raise ValueError("valid_day must be boolean")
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
        """Persist a confirmed real assessment; what-if never calls this."""
        required = ("activity_level_used", "activity_source", "activity_days_used",
                    "predicted_class", "probabilities", "confidence_label",
                    "top_factors", "model_version")
        missing = [key for key in required if key not in result]
        if missing:
            raise ValueError("Missing assessment fields: " + ", ".join(missing))
        errors = schema.validate_answers({"faf": result["activity_level_used"]}, ["faf"])
        if errors:
            raise schema.SchemaError("; ".join(errors))
        if result["activity_source"] not in {"typed", "watch"}:
            raise ValueError("Invalid activity source")
        days = result["activity_days_used"]
        if isinstance(days, bool) or not isinstance(days, int) or days < 0:
            raise ValueError("Invalid number of activity days")
        if result["activity_source"] == "typed" and days != 0:
            raise ValueError("Self-reported activity must have zero watch days")
        if result["predicted_class"] not in schema.CATEGORY_LABELS:
            raise ValueError("Unknown predicted category")
        probs = result["probabilities"]
        if not isinstance(probs, dict) or set(probs) != set(schema.CATEGORY_LABELS):
            raise ValueError("Expected probabilities for all seven categories")
        if any(isinstance(p, bool) or not isinstance(p, (int, float)) or
               not math.isfinite(p) or not 0 <= p <= 1 for p in probs.values()):
            raise ValueError("Invalid category probabilities")
        if not math.isclose(sum(probs.values()), 1.0, abs_tol=1e-5):
            raise ValueError("Category probabilities must sum to one")
        if result["confidence_label"] not in {"Low", "Moderate", "High"}:
            raise ValueError("Invalid confidence label")
        if not isinstance(result["top_factors"], list):
            raise ValueError("top_factors must be a list")
        if not isinstance(result["model_version"], str) or not result["model_version"]:
            raise ValueError("model_version is required")
        snapshot = result.get("profile_snapshot")
        if snapshot is not None:
            errors = schema.validate_answers(snapshot)
            if errors:
                raise schema.SchemaError("; ".join(errors))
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


class ReviewerStore:
    """Aggregate-only reporting service.

    IMPORTANT: only create/use this service after the Streamlit reviewer page
    has verified its reviewer password. Do not expose this service to ordinary
    user pages or place it on UserStore, which is user-scoped.
    """

    def __init__(self, engine: Engine):
        self._engine = engine

    def get_all_assessments_summary(self) -> dict:
        """Return only totals, seven category counts, and high-confidence fraction.

        total_users counts distinct users WITH saved assessments, not every
        registered user. High-confidence fraction uses the stored 'High' label.
        """
        try:
            with self._engine.connect() as conn:
                total_assessments = conn.execute(
                    select(func.count()).select_from(assessments)
                ).scalar_one()
                total_users = conn.execute(
                    select(func.count(func.distinct(assessments.c.user_id)))
                ).scalar_one()
                counts = {category: 0 for category in schema.CATEGORY_LABELS}
                category_rows = conn.execute(
                    select(assessments.c.predicted_class, func.count())
                    .group_by(assessments.c.predicted_class)
                ).all()
                for category, n in category_rows:
                    if category in counts:
                        counts[category] = n
                high_count = conn.execute(
                    select(func.count()).select_from(assessments)
                    .where(assessments.c.confidence_label == "High")
                ).scalar_one()
            return {
                "total_users": total_users,
                "total_assessments": total_assessments,
                "category_counts": counts,
                "avg_confidence_high_pct": (high_count / total_assessments
                                            if total_assessments else 0.0),
            }
        except SQLAlchemyError as e:
            raise StorageError("Could not read reviewer summary") from e

    def log_successful_access(self) -> None:
        """Call only after successful password verification (never log secrets)."""
        try:
            with self._engine.begin() as conn:
                conn.execute(insert(reviewer_access_events).values(timestamp=_now()))
        except SQLAlchemyError as e:
            raise StorageError("Could not record reviewer access") from e
