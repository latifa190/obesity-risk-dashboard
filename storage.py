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
import hashlib
import math
import secrets

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Integer, MetaData, String, Table, create_engine, delete, event,
                        insert, select, update)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.exc import ArgumentError, IntegrityError, SQLAlchemyError

import schema

# Use PostgreSQL's JSONB type in production while remaining
# compatible with SQLite during local testing.
JSONType = JSON().with_variant(JSONB(), "postgresql")

# Collect the database table definitions in one place.
metadata = MetaData()


# Stores each registered user's unique identity.
users = Table(
    "users", metadata,
    Column("user_id", String(255), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


# Stores the user's questionnaire responses.
# Each profile belongs to one registered user.
profiles = Table(
    "profiles", metadata,
    Column("user_id", String(255), ForeignKey("users.user_id"), primary_key=True),
    Column("age", Float), Column("gender", Integer), Column("family_history", Integer),
    Column("favc", Integer), Column("fcvc", Integer), Column("ncp", Integer),
    Column("caec", Integer), Column("smoke", Integer), Column("ch2o", Integer),
    Column("scc", Integer), Column("calc", Integer), Column("mtrans", Integer),
    Column("tue", Integer), Column("usual_activity_level", Integer),
   # Time the questionnaire was first saved.
    Column("last_edited", DateTime(timezone=True)),
)


# Stores daily activity records for each user.
# The activity module determines whether a day is valid.
activity_days = Table(
    "activity_days", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("date", Date, nullable=False),
    Column("steps", Integer), Column("exercise_minutes", Float),
    Column("valid_day", Boolean, nullable=False),
)


# Stores each saved assessment with its inputs, results,
# activity source, and model version for later review.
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


# A patient grants one physician email access
# Stores patient-controlled physician access, which can be revoked.
physician_shares = Table(
    "physician_shares", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("patient_user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("patient_label", String(120), nullable=False),
    Column("physician_email", String(320), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
)

# Stores physician notes linked to individual assessments.
physician_reviews = Table(
    "physician_reviews", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("assessment_id", Integer, ForeignKey("assessments.id"), nullable=False, index=True),
    Column("patient_user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("physician_user_id", String(255), nullable=False),
    Column("physician_email", String(320), nullable=False),
    Column("note", String(500), nullable=False),
    Column("reviewed_at", DateTime(timezone=True), nullable=False),
)

# Logs physician access to patient results for accountability.
physician_access_events = Table(
    "physician_access_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("physician_user_id", String(255), nullable=False),
    Column("patient_user_id", String(255), nullable=False),
    Column("timestamp", DateTime(timezone=True), nullable=False),
)

# Phone link: one per user. Only a SHA-256 hash of the code is stored; the
# Supabase function submit_activity (sql/phone_upload.sql) looks users up by it.
phone_upload_tokens = Table(
    "phone_upload_tokens", metadata,
    Column("user_id", String(255), ForeignKey("users.user_id"), primary_key=True),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_used_at", DateTime(timezone=True)),
)

# Upload history for the phone link: one row per call to submit_activity
# (written only by that SQL function; the app just reads it).
phone_uploads = Table(
    "phone_uploads", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False),     # ok | partial | empty | error
    Column("rows_received", Integer, nullable=False, server_default="0"),
    Column("rows_saved", Integer, nullable=False, server_default="0"),
    Column("rows_skipped", Integer, nullable=False, server_default="0"),
    Column("days_worn", Integer, nullable=False, server_default="0"),
    Column("first_day", Date), Column("last_day", Date),
    Column("message", String(200)),
)

# Optional measured body data (BMI tracker). Never used as model input:
# bmi.py only calculates and displays BMI beside the habit-based result.
body_profiles = Table(
    "body_profiles", metadata,
    Column("user_id", String(255), ForeignKey("users.user_id"), primary_key=True),
    Column("height_cm", Float, nullable=False),
    Column("consented_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

body_weights = Table(
    "body_weights", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", String(255), ForeignKey("users.user_id"), nullable=False, index=True),
    Column("date", Date, nullable=False),
    Column("weight_kg", Float, nullable=False),
    Column("source", String(16), nullable=False),     # manual | file | iphone
    Column("created_at", DateTime(timezone=True), nullable=False),
)

MAX_NOTE_LENGTH = 500


# Hashes phone link codes so the original codes are never stored.
def hash_token(token: str) -> str:
    """Must match encode(sha256(convert_to(token, 'UTF8')), 'hex') in SQL."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()



# Standardizes email addresses before validating and comparing them.
def normalize_email(email) -> str:
    if not isinstance(email, str):
        raise ValueError("Email is required")
    e = email.strip().lower()
    if "@" not in e or " " in e or len(e) > 320 or e.startswith("@") or e.endswith("@"):
        raise ValueError("Please enter a valid email address")
    return e


PROFILE_COLUMNS = schema.PROFILE_FEATURES + ["usual_activity_level"]
APP_AGE_MIN, APP_AGE_MAX = 20, 61   # adults covered by the research model


class StorageError(RuntimeError):
    """Database unreachable or a write failed; nothing was partially saved."""


class ProfileLockedError(Exception):
    """The questionnaire was already saved for this user. It is never overwritten.

    Deliberately NOT a StorageError: it is an expected outcome (for example a double
    click on "Save"), not a database failure."""


# A saved questionnaire is final. The database refuses any UPDATE of a profiles row, so the
# rule holds even if application code is bypassed. Deleting the row (account deletion) is
# still allowed, which is the only way to start again.
_LOCK_MESSAGE = "questionnaire already saved; answers cannot be changed"
PROFILE_LOCK_DDL = {
    "sqlite": [
        "DROP TRIGGER IF EXISTS profiles_no_update",
        "CREATE TRIGGER profiles_no_update BEFORE UPDATE ON profiles "
        f"BEGIN SELECT RAISE(ABORT, '{_LOCK_MESSAGE}'); END",
    ],
    "postgresql": [
        "CREATE OR REPLACE FUNCTION profiles_no_update() RETURNS trigger LANGUAGE plpgsql AS $$ "
        f"BEGIN RAISE EXCEPTION '{_LOCK_MESSAGE}' USING ERRCODE = 'check_violation'; END $$",
        "DROP TRIGGER IF EXISTS profiles_no_update ON profiles",
        "CREATE TRIGGER profiles_no_update BEFORE UPDATE ON profiles "
        "FOR EACH ROW EXECUTE FUNCTION profiles_no_update()",
    ],
}



# Creates the database engine and enables foreign-key checks for SQLite.
def make_engine(url: str) -> Engine:
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    try:
        engine = create_engine(url, **kwargs)
    except (ImportError, ArgumentError) as e:
        # e.g. "postgresql://" needs psycopg v3 under SQLAlchemy 2.1; use "postgresql+psycopg2://"
        raise StorageError(f"Database URL/driver problem: {type(e).__name__}: {e}") from e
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
    for stmt in PROFILE_LOCK_DDL.get(engine.dialect.name, []):
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql(stmt)
        except SQLAlchemyError as e:
            # Not fatal at runtime (the storage layer is insert-only as well), but the
            # database-level lock is then missing: sql/questionnaire_lock.sql adds it.
            import logging
            logging.getLogger(__name__).warning("Could not create the questionnaire lock trigger: %s", e)
    if engine.dialect.name == "postgresql":
        # Supabase's Data API exposes every table in "public"; without row-level
        # security a new table would be readable with the publishable key. The
        # app connects as the table owner, so RLS never blocks the app itself.
        for t in metadata.sorted_tables:
            try:
                with engine.begin() as conn:
                    conn.exec_driver_sql(f'alter table "{t.name}" enable row level security')
            except SQLAlchemyError:
                pass    # e.g. not the owner; sql/*.sql enables it as well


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
        """Save the questionnaire ONCE. A second call raises ProfileLockedError and changes nothing.

        A single INSERT on the user_id primary key makes this safe against double clicks and
        concurrent requests: only one insert can succeed. The database trigger additionally
        refuses any UPDATE of a saved row."""
        values = {c: answers.get(c) for c in PROFILE_COLUMNS}
        problems = schema.validate_answers(values, schema.PROFILE_FEATURES)
        if problems:
            raise schema.SchemaError("; ".join(problems))
        activity_errors = schema.validate_answers({"faf": values["usual_activity_level"]}, ["faf"])
        if activity_errors:
            raise schema.SchemaError("; ".join(activity_errors))
        if not APP_AGE_MIN <= float(values["age"]) <= APP_AGE_MAX:
            # The app serves adults 20-61 (the model's range). Answers are final, so a younger
            # age would lock the person out of assessments permanently.
            raise schema.SchemaError(f"Age must be between {APP_AGE_MIN} and {APP_AGE_MAX}")
        values["last_edited"] = _now()      # the time it was saved (never changes afterwards)
        if self.get_profile() is not None:
            raise ProfileLockedError(_LOCK_MESSAGE)
        try:
            with self._engine.begin() as conn:
                conn.execute(insert(profiles).values(user_id=self.user_id, **values))
        except IntegrityError as e:
            # Lost a race with another submission (e.g. a double click): the first one won.
            if self.get_profile() is not None:
                raise ProfileLockedError(_LOCK_MESSAGE) from e
            raise StorageError(str(e)) from e
        except SQLAlchemyError as e:
            raise StorageError(str(e)) from e

    def profile_is_locked(self) -> bool:
        return self.get_profile() is not None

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
        binary_labels = {"BMI_below_25", "BMI_25_plus"}
        labels = binary_labels if result["model_version"].startswith("binary-research-") else set(schema.CATEGORY_LABELS)
        if result["predicted_class"] not in labels:
            raise ValueError("Unknown predicted category")
        probs = result["probabilities"]
        if not isinstance(probs, dict) or set(probs) != labels:
            raise ValueError("Probabilities must match the model's category labels")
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

    # -- physician sharing (patient side) -----------------------------------
    def share_with_physician(self, physician_email: str, patient_label: str) -> None:
        email = normalize_email(physician_email)
        label = (patient_label or "Patient").strip()[:120] or "Patient"

        def fn(conn):
            active = conn.execute(select(physician_shares.c.id).where(
                (physician_shares.c.patient_user_id == self.user_id)
                & (physician_shares.c.physician_email == email)
                & physician_shares.c.revoked_at.is_(None))).first()
            if not active:
                conn.execute(insert(physician_shares).values(
                    patient_user_id=self.user_id, patient_label=label,
                    physician_email=email, created_at=_now()))
        self._run(fn)

    def get_shares(self) -> list[dict]:
        def fn(conn):
            rows = conn.execute(select(physician_shares)
                                .where((physician_shares.c.patient_user_id == self.user_id)
                                       & physician_shares.c.revoked_at.is_(None))
                                .order_by(physician_shares.c.created_at)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    def revoke_share(self, share_id: int) -> None:
        def fn(conn):
            conn.execute(update(physician_shares)
                         .where((physician_shares.c.id == share_id)
                                & (physician_shares.c.patient_user_id == self.user_id)
                                & physician_shares.c.revoked_at.is_(None))
                         .values(revoked_at=_now()))
        self._run(fn)

    def get_reviews(self) -> dict[int, list[dict]]:
        """Physician notes on this user's assessments, keyed by assessment id."""
        def fn(conn):
            rows = conn.execute(select(physician_reviews)
                                .where(physician_reviews.c.patient_user_id == self.user_id)
                                .order_by(physician_reviews.c.reviewed_at)).all()
            out: dict[int, list[dict]] = {}
            for r in rows:
                out.setdefault(r.assessment_id, []).append(dict(r._mapping))
            return out
        return self._run(fn)

    # -- phone link (automatic Watch upload) --------------------------------
    def create_phone_token(self) -> str:
        """Create (or replace) this user's phone link code and return it.
        The plain code is shown once; only its hash is stored."""
        token = secrets.token_urlsafe(24)

        def fn(conn):
            conn.execute(delete(phone_upload_tokens)
                         .where(phone_upload_tokens.c.user_id == self.user_id))
            conn.execute(insert(phone_upload_tokens).values(
                user_id=self.user_id, token_hash=hash_token(token), created_at=_now()))
        self._run(fn)
        return token

    def get_phone_link(self) -> dict | None:
        def fn(conn):
            row = conn.execute(select(phone_upload_tokens.c.created_at,
                                      phone_upload_tokens.c.last_used_at)
                               .where(phone_upload_tokens.c.user_id == self.user_id)).first()
            return dict(row._mapping) if row else None
        return self._run(fn)

    def get_phone_uploads(self, limit: int = 30) -> list[dict]:
        """Most recent automatic uploads first."""
        def fn(conn):
            rows = conn.execute(select(phone_uploads)
                                .where(phone_uploads.c.user_id == self.user_id)
                                .order_by(phone_uploads.c.received_at.desc(),
                                          phone_uploads.c.id.desc())
                                .limit(limit)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    # -- body data (BMI tracker) -------------------------------------------
    def set_height(self, height_cm: float) -> None:
        """Store or update height; the first call records the user's consent."""
        import bmi
        h = bmi.validate_height(height_cm)

        def fn(conn):
            now = _now()
            if conn.execute(select(body_profiles.c.user_id)
                            .where(body_profiles.c.user_id == self.user_id)).first():
                conn.execute(update(body_profiles).where(body_profiles.c.user_id == self.user_id)
                             .values(height_cm=h, updated_at=now))
            else:
                conn.execute(insert(body_profiles).values(user_id=self.user_id, height_cm=h,
                                                          consented_at=now, updated_at=now))
        self._run(fn)

    def get_body_profile(self) -> dict | None:
        def fn(conn):
            row = conn.execute(select(body_profiles)
                               .where(body_profiles.c.user_id == self.user_id)).first()
            return dict(row._mapping) if row else None
        return self._run(fn)

    def save_weights(self, readings: list[dict], source: str) -> int:
        """Save {date, weight_kg} readings; a date entered again replaces the earlier reading."""
        import bmi
        if source not in {"manual", "file", "iphone"}:
            raise ValueError("Invalid weight source")
        today = dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=1)  # allow UAE 'today'
        clean = []
        for r in readings:
            d = r.get("date")
            if not isinstance(d, dt.date) or isinstance(d, dt.datetime):
                raise ValueError("Weight date must be a date")
            if d > today:
                raise bmi.BodyDataError("Weight dates cannot be in the future")
            clean.append((d, round(bmi.validate_weight(r.get("weight_kg")), 2)))

        def fn(conn):
            for d, w in clean:
                conn.execute(delete(body_weights).where(
                    (body_weights.c.user_id == self.user_id) & (body_weights.c.date == d)))
                conn.execute(insert(body_weights).values(user_id=self.user_id, date=d, weight_kg=w,
                                                         source=source, created_at=_now()))
            return len(clean)
        return self._run(fn)

    def get_weights(self) -> list[dict]:
        def fn(conn):
            rows = conn.execute(select(body_weights.c.date, body_weights.c.weight_kg, body_weights.c.source)
                                .where(body_weights.c.user_id == self.user_id)
                                .order_by(body_weights.c.date)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    def delete_weight(self, date: dt.date) -> None:
        def fn(conn):
            conn.execute(delete(body_weights).where(
                (body_weights.c.user_id == self.user_id) & (body_weights.c.date == date)))
        self._run(fn)

    def delete_body_data(self) -> None:
        """Stop tracking: remove height, consent and every weight reading."""
        def fn(conn):
            conn.execute(delete(body_weights).where(body_weights.c.user_id == self.user_id))
            conn.execute(delete(body_profiles).where(body_profiles.c.user_id == self.user_id))
        self._run(fn)

    def revoke_phone_token(self) -> None:
        def fn(conn):
            conn.execute(delete(phone_upload_tokens)
                         .where(phone_upload_tokens.c.user_id == self.user_id))
        self._run(fn)

    # -- deletion -------------------------------------------------------------
    def delete_account(self) -> None:
        """Deletes this user's rows (incl. physician shares/notes and phone link) in one transaction."""
        def fn(conn):
            conn.execute(delete(phone_upload_tokens)
                         .where(phone_upload_tokens.c.user_id == self.user_id))
            conn.execute(delete(phone_uploads).where(phone_uploads.c.user_id == self.user_id))
            conn.execute(delete(body_weights).where(body_weights.c.user_id == self.user_id))
            conn.execute(delete(body_profiles).where(body_profiles.c.user_id == self.user_id))
            conn.execute(delete(physician_reviews)
                         .where(physician_reviews.c.patient_user_id == self.user_id))
            conn.execute(delete(physician_shares)
                         .where(physician_shares.c.patient_user_id == self.user_id))
            for t in (assessments, activity_days, profiles):
                conn.execute(delete(t).where(t.c.user_id == self.user_id))
            conn.execute(delete(users).where(users.c.user_id == self.user_id))
        self._run(fn)


PHYSICIAN_SNAPSHOT_FIELDS = ("age", "gender", "family_history", "faf")   # the model's inputs


class PhysicianStore:
    """Reads for one verified physician. Every query is restricted to patients
    who have an ACTIVE share for this physician's email; a patient id passed in
    without such a share raises PermissionError."""

    def __init__(self, engine: Engine, physician_user_id: str, physician_email: str):
        if not physician_user_id or not physician_email:
            raise ValueError("PhysicianStore requires an authenticated physician")
        self._engine = engine
        self.physician_user_id = physician_user_id
        self.email = normalize_email(physician_email)

    def _run(self, fn):
        try:
            with self._engine.begin() as conn:
                return fn(conn)
        except SQLAlchemyError as e:
            raise StorageError(str(e)) from e

    def _active(self):
        return ((physician_shares.c.physician_email == self.email)
                & physician_shares.c.revoked_at.is_(None))

    def _require_share(self, conn, patient_user_id: str) -> None:
        ok = conn.execute(select(physician_shares.c.id).where(
            self._active() & (physician_shares.c.patient_user_id == patient_user_id))).first()
        if not ok:
            raise PermissionError("This patient has not shared their results with you")

    def list_patients(self) -> list[dict]:
        def fn(conn):
            rows = conn.execute(select(physician_shares.c.patient_user_id,
                                       physician_shares.c.patient_label,
                                       physician_shares.c.created_at)
                                .where(self._active())
                                .order_by(physician_shares.c.created_at)).all()
            return [dict(r._mapping) for r in rows]
        return self._run(fn)

    def get_patient_history(self, patient_user_id: str) -> list[dict]:
        def fn(conn):
            self._require_share(conn, patient_user_id)
            conn.execute(insert(physician_access_events).values(
                physician_user_id=self.physician_user_id,
                patient_user_id=patient_user_id, timestamp=_now()))
            rows = conn.execute(select(assessments.c.id, assessments.c.timestamp,
                                       assessments.c.predicted_class, assessments.c.probabilities,
                                       assessments.c.confidence_label, assessments.c.top_factors,
                                       assessments.c.activity_source,
                                       assessments.c.activity_level_used,
                                       assessments.c.activity_days_used,
                                       assessments.c.model_version,
                                       assessments.c.profile_snapshot)
                                .where(assessments.c.user_id == patient_user_id)
                                .order_by(assessments.c.timestamp, assessments.c.id)).all()
            out = []
            for r in rows:
                h = dict(r._mapping)
                # Only the four model inputs (already listed among the factors shown to the
                # physician) are passed on, so the likely range can be computed; the patient's
                # other habit answers stay private.
                snap = h.pop("profile_snapshot") or {}
                h["profile_snapshot"] = {k: snap[k] for k in PHYSICIAN_SNAPSHOT_FIELDS if k in snap} or None
                out.append(h)
            return out
        return self._run(fn)

    def get_patient_reviews(self, patient_user_id: str) -> dict[int, list[dict]]:
        def fn(conn):
            self._require_share(conn, patient_user_id)
            rows = conn.execute(select(physician_reviews)
                                .where(physician_reviews.c.patient_user_id == patient_user_id)
                                .order_by(physician_reviews.c.reviewed_at)).all()
            out: dict[int, list[dict]] = {}
            for r in rows:
                out.setdefault(r.assessment_id, []).append(dict(r._mapping))
            return out
        return self._run(fn)

    def add_review(self, patient_user_id: str, assessment_id: int, note: str) -> None:
        note = (note or "").strip()
        if len(note) > MAX_NOTE_LENGTH:
            raise ValueError(f"Note must be at most {MAX_NOTE_LENGTH} characters")
        if not note:
            note = "Reviewed."

        def fn(conn):
            self._require_share(conn, patient_user_id)
            owns = conn.execute(select(assessments.c.id).where(
                (assessments.c.id == assessment_id)
                & (assessments.c.user_id == patient_user_id))).first()
            if not owns:
                raise PermissionError("That assessment does not belong to this patient")
            conn.execute(insert(physician_reviews).values(
                assessment_id=assessment_id, patient_user_id=patient_user_id,
                physician_user_id=self.physician_user_id, physician_email=self.email,
                note=note, reviewed_at=_now()))
        self._run(fn)
