"""Versioned migrations for the dedicated PostgreSQL public schema."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Connection

_VERSION_DIR = Path(__file__).with_name("versions")
_MIGRATION_LOCK = 702465021237139052
_VERSION_FILES = ("0001_baseline.sql", "0002_file_parent_index.sql", "0003_account_reminder_tables.sql", "0004_push_mock_tables.sql", "0005_push_live_tables.sql")


class DatabaseToolError(RuntimeError):
    """A diagnostic suitable for an operator without printing data or credentials."""


@dataclass(frozen=True)
class Revision:
    name: str
    checksum: str
    sql: str


def revisions() -> list[Revision]:
    result = []
    for filename in _VERSION_FILES:
        content = (_VERSION_DIR / filename).read_bytes()
        result.append(Revision(filename.split("_", 1)[0], sha256(content).hexdigest(), content.decode("utf-8")))
    return result


def _postgres(db: Connection) -> None:
    if db.dialect.name != "postgresql":
        raise DatabaseToolError("Schema revisions require PostgreSQL.")
    db.execute(text("SET LOCAL search_path TO public"))


def lock_database(db: Connection) -> None:
    _postgres(db)
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:lock)"), {"lock": _MIGRATION_LOCK}):
        raise DatabaseToolError("Another migration or recovery operation is already using this database.")


def require_empty_postgres(db: Connection) -> None:
    """Require the empty dedicated database created from PostgreSQL template0."""
    _postgres(db)
    if not db.scalar(text("SELECT to_regnamespace('public') IS NOT NULL")) or db.scalar(text("""
        SELECT EXISTS (
            SELECT 1 FROM pg_namespace
            WHERE nspname NOT IN ('public', 'information_schema')
                AND nspname !~ '^pg_'
        ) OR EXISTS (
            SELECT 1
            FROM pg_depend
            WHERE refclassid = 'pg_namespace'::regclass
                AND refobjid = to_regnamespace('public')
        )
    """)):
        raise DatabaseToolError("A fresh dedicated PostgreSQL database is required.")


def require_identity(db: Connection, profile: str, deployment_id: str) -> None:
    rows = db.execute(text("SELECT key, profile, deployment_id FROM deployment_identity LIMIT 2")).all()
    if rows != [("instance", profile, deployment_id)]:
        raise DatabaseToolError("Database profile or deployment identity does not match.")


def _history(db: Connection, expected: list[Revision]) -> int:
    rows = db.execute(text(
        "SELECT revision, checksum FROM public.academy_schema_revisions ORDER BY revision"
    )).all()
    if not rows or rows != [(item.name, item.checksum) for item in expected[:len(rows)]]:
        raise DatabaseToolError("Unknown, incomplete, or modified migration history.")
    return len(rows)


def verify_current(db: Connection, profile: str, deployment_id: str) -> None:
    """Optional runtime check after the operator runs migrations."""
    _postgres(db)
    if not db.scalar(text("SELECT to_regclass('public.academy_schema_revisions') IS NOT NULL")):
        raise DatabaseToolError("PostgreSQL migrations are required.")
    require_identity(db, profile, deployment_id)
    available = revisions()
    if _history(db, available) != len(available):
        raise DatabaseToolError("Apply pending PostgreSQL migrations before starting the application.")


def upgrade(db: Connection, profile: str, deployment_id: str, through: str | None = None) -> str:
    """Apply a forward prefix using the caller's PostgreSQL transaction."""
    if profile not in {"office", "lms"} or not deployment_id or len(deployment_id) > 100:
        raise DatabaseToolError("Invalid deployment identity.")
    available = revisions()
    end = len(available)
    if through is not None:
        positions = {revision.name: position for position, revision in enumerate(available, 1)}
        if through not in positions:
            raise DatabaseToolError("Unknown target revision.")
        end = positions[through]
    lock_database(db)
    existing = db.scalar(text("SELECT to_regclass('public.academy_schema_revisions') IS NOT NULL"))
    if existing:
        require_identity(db, profile, deployment_id)
        applied = _history(db, available)
    else:
        require_empty_postgres(db)
        applied = 0
    if applied > end:
        raise DatabaseToolError("Database is already ahead of the requested revision.")
    for revision in available[applied:end]:
        db.exec_driver_sql(revision.sql)
        if revision.name == available[0].name:
            db.execute(text(
                "INSERT INTO deployment_identity (key, profile, deployment_id) VALUES ('instance', :profile, :deployment)"
            ), {"profile": profile, "deployment": deployment_id})
        db.execute(text(
            "INSERT INTO academy_schema_revisions (revision, checksum) VALUES (:revision, :checksum)"
        ), {"revision": revision.name, "checksum": revision.checksum})
    return available[end - 1].name
