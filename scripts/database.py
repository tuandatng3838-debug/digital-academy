#!/usr/bin/env python3
"""Offline database migrations and attachment snapshots for one deployment."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

from migrations.runner import (
    DatabaseToolError,
    lock_database,
    require_empty_postgres,
    require_identity,
    upgrade,
    verify_current,
)

_FORMAT = 1
_CHUNK = 1024 * 1024
_SQLITE_PAYLOAD = "database.sqlite"
_POSTGRES_PAYLOAD = "database.dump"
_TLS_OPTIONS = {
    "sslmode", "sslrootcert", "sslcert", "sslkey", "sslcrl", "sslcrldir", "connect_timeout",
}


@dataclass(frozen=True)
class Settings:
    profile: str
    deployment_id: str
    backend: str
    url: URL
    storage_root: Path

    @classmethod
    def from_env(cls):
        profile = os.environ.get("ACADEMY_PROFILE", "")
        deployment = os.environ.get("ACADEMY_DEPLOYMENT_ID", "").strip()
        if profile not in {"office", "lms"} or not 1 <= len(deployment) <= 100 or not deployment.isprintable():
            raise DatabaseToolError("Set the deployment profile and identity.")
        raw=os.environ.get("ACADEMY_DATABASE_URL", "")
        file=os.environ.get("ACADEMY_DATABASE_URL_FILE", "")
        if raw and file: raise DatabaseToolError("Use one database configuration source.")
        if file:
            try: raw=Path(file).read_text().strip()
            except OSError: raise DatabaseToolError("Database configuration unavailable.") from None
        try: url=make_url(raw)
        except Exception: raise DatabaseToolError("Invalid database configuration.") from None
        backend = url.get_backend_name()
        if backend == "postgresql":
            if not url.host or not url.username or not url.database:
                raise DatabaseToolError("Set an explicit PostgreSQL host, user, and database.")
            if url.database.startswith("-") or "=" in url.database or "/" in url.database:
                raise DatabaseToolError("Use a PostgreSQL database name without DSN syntax.")
            if any(key not in _TLS_OPTIONS or not isinstance(value, str) for key, value in url.query.items()):
                raise DatabaseToolError("Unsupported or repeated PostgreSQL connection option.")
            url = url.set(drivername="postgresql+psycopg")
        elif backend == "sqlite":
            if os.environ.get("ACADEMY_DEMO") != "1" or url.query or not url.database:
                raise DatabaseToolError("SQLite snapshots require an explicit persistent demo database.")
            _canonical(Path(url.database))
        else:
            raise DatabaseToolError("Unsupported database backend.")
        root = _canonical(Path(os.environ.get("ACADEMY_STORAGE_ROOT", "")))
        return cls(profile, deployment, backend, url, root)

    @property
    def marker(self):
        return f"{self.profile}\n{self.deployment_id}\n".encode("utf-8")

    @property
    def payload_name(self):
        return _SQLITE_PAYLOAD if self.backend == "sqlite" else _POSTGRES_PAYLOAD

    def connect(self):
        timeout = {} if "connect_timeout" in self.url.query else {"connect_timeout": 5}
        return create_engine(self.url, connect_args=timeout, hide_parameters=True)


def _canonical(path: Path) -> Path:
    if not path.is_absolute() or path == Path(path.anchor) or path.resolve() != path:
        raise DatabaseToolError("Use absolute, dedicated paths without symlinks or parent traversal.")
    return path


def _uuid(value):
    if not isinstance(value, str):
        raise DatabaseToolError("Invalid attachment identifier.")
    try:
        parsed = UUID(value)
    except ValueError:
        raise DatabaseToolError("Invalid attachment identifier.") from None
    if str(parsed) != value:
        raise DatabaseToolError("Invalid attachment identifier.")
    return value


@contextmanager
def _private_input(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise DatabaseToolError("Snapshot input must be a regular file with one hard link.")
        yield source


def _record(path, destination=None):
    digest = hashlib.sha256()
    size = 0
    with _private_input(path) as source:
        target = destination.open("xb") if destination is not None else None
        try:
            while chunk := source.read(_CHUNK):
                digest.update(chunk)
                size += len(chunk)
                if target is not None:
                    target.write(chunk)
            if target is not None:
                target.flush()
                os.fsync(target.fileno())
        finally:
            if target is not None:
                target.close()
    return {"size_bytes": size, "sha256": digest.hexdigest()}


def _write(path, content):
    with path.open("xb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def _sync_file(path):
    with _private_input(path) as stream:
        os.fsync(stream.fileno())


def _sync_dir(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _read_marker(settings):
    with _private_input(settings.storage_root / ".deployment") as marker:
        if marker.read(512) != settings.marker:
            raise DatabaseToolError("Attachment storage profile or deployment identity does not match.")


def _roster(rows, settings):
    files = {}
    for file_id, profile, deployment, size in rows:
        if (profile, deployment) != (settings.profile, settings.deployment_id):
            raise DatabaseToolError("Attachment metadata contains a different deployment identity.")
        if not isinstance(size, int) or not 0 <= size <= 20 * 1024 * 1024:
            raise DatabaseToolError("Invalid attachment size in database.")
        files[_uuid(file_id)] = size
    return files


def _postgres_roster(db, settings):
    verify_current(db, settings.profile, settings.deployment_id)
    rows = db.execute(text("SELECT id, profile, deployment_id, size_bytes FROM public.files"))
    return _roster(rows, settings)


@contextmanager
def _sqlite_connection(path):
    with _private_input(path):
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            yield db
        finally:
            db.close()


def _sqlite_roster(db, settings):
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise DatabaseToolError("SQLite integrity check failed.")
    marker = db.execute("SELECT key, profile, deployment_id FROM deployment_identity LIMIT 2").fetchall()
    if marker != [("instance", settings.profile, settings.deployment_id)]:
        raise DatabaseToolError("Database profile or deployment identity does not match.")
    return _roster(db.execute("SELECT id, profile, deployment_id, size_bytes FROM files"), settings)


def _postgres_command(settings, executable, *arguments):
    # Supply credentials through the child environment, never through its command line or output.
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    url = settings.url
    env.update(
        PGHOST=url.host, PGPORT=str(url.port or 5432), PGUSER=url.username,
        PGCONNECT_TIMEOUT="5",
    )
    if url.password is not None:
        env["PGPASSWORD"] = url.password
    env.update({"PG" + key.upper(): value for key, value in url.query.items()})
    try:
        subprocess.run(
            [executable, f"--dbname={url.database}", "--no-password", *arguments],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True,
        )
    except FileNotFoundError:
        raise DatabaseToolError(f"Install PostgreSQL client tools and add {executable} to PATH.") from None
    except subprocess.CalledProcessError:
        raise DatabaseToolError(f"{executable} failed. Check database access and client/server versions.") from None


def _backup_database(settings, database):
    if settings.backend == "sqlite":
        with _sqlite_connection(Path(settings.url.database)) as source:
            _sqlite_roster(source, settings)
            destination = sqlite3.connect(database)
            try:
                source.backup(destination)
                destination.execute("DELETE FROM sessions")
                destination.execute("DELETE FROM account_enrollments")
                destination.execute("DELETE FROM push_live_claims")
                destination.execute("DELETE FROM push_live_subscriptions")
                destination.execute("DELETE FROM push_deliveries")
                destination.execute("DELETE FROM push_subscriptions")
                destination.commit()
                return _sqlite_roster(destination, settings)
            finally:
                destination.close()
    engine = settings.connect()
    try:
        with engine.begin() as db:
            lock_database(db)
            roster = _postgres_roster(db, settings)
            _postgres_command(
                settings, "pg_dump", "--format=custom", "--schema=public", "--no-owner", "--no-privileges",
                "--exclude-table-data=public.sessions", "--exclude-table-data=public.account_enrollments", "--exclude-table-data=public.push_deliveries", "--exclude-table-data=public.push_subscriptions", "--exclude-table-data=public.push_live_claims", "--exclude-table-data=public.push_live_subscriptions", f"--file={database}",
            )
            return roster
    finally:
        engine.dispose()


def backup(settings, snapshot):
    _read_marker(settings)
    snapshot = _canonical(snapshot)
    if snapshot.is_relative_to(settings.storage_root):
        raise DatabaseToolError("Keep backups outside the application storage root.")
    snapshot.mkdir(mode=0o700)
    try:
        attachments = snapshot / "attachments"
        attachments.mkdir(mode=0o700)
        database = snapshot / settings.payload_name
        files = _backup_database(settings, database)
        _sync_file(database)
        inventory = {}
        for file_id, expected_size in sorted(files.items()):
            entry = _record(settings.storage_root / file_id, attachments / file_id)
            if entry["size_bytes"] != expected_size:
                raise DatabaseToolError("Attachment bytes do not match database metadata.")
            inventory[file_id] = entry
        _sync_dir(attachments)
        manifest = {
            "format": _FORMAT, "profile": settings.profile, "deployment_id": settings.deployment_id,
            "backend": settings.backend, "database": _record(database), "attachments": inventory,
        }
        _write(snapshot / "manifest.json", (json.dumps(manifest, sort_keys=True) + "\n").encode())
        _sync_dir(snapshot)
        _sync_dir(snapshot.parent)
    except BaseException:
        shutil.rmtree(snapshot)
        raise
    return len(files)


def _check_manifest(settings, snapshot):
    if snapshot.stat().st_mode & 0o077:
        raise DatabaseToolError("The snapshot directory must be private to its owner.")
    with _private_input(snapshot / "manifest.json") as manifest_file:
        manifest = json.load(manifest_file)
    if not isinstance(manifest, dict) or (
        manifest.get("format"), manifest.get("profile"), manifest.get("deployment_id"), manifest.get("backend")
    ) != (_FORMAT, settings.profile, settings.deployment_id, settings.backend):
        raise DatabaseToolError("Snapshot format, backend, or deployment identity does not match.")
    database = snapshot / settings.payload_name
    if _record(database) != manifest.get("database"):
        raise DatabaseToolError("Database snapshot checksum or size does not match.")
    attachments = _canonical(snapshot / "attachments")
    inventory = manifest.get("attachments")
    if not isinstance(inventory, dict) or set(inventory) != {entry.name for entry in attachments.iterdir()}:
        raise DatabaseToolError("Snapshot attachment inventory does not match.")
    for file_id, record in inventory.items():
        if _record(attachments / _uuid(file_id)) != record:
            raise DatabaseToolError("Attachment snapshot checksum or size does not match.")
    return database, attachments, inventory


def _expected_files(inventory):
    return {file_id: record["size_bytes"] for file_id, record in inventory.items()}


def _restore_database(settings, database, inventory):
    expected = _expected_files(inventory)
    if settings.backend == "sqlite":
        target = Path(settings.url.database)
        with _sqlite_connection(database) as db:
            if _sqlite_roster(db, settings) != expected or db.execute("SELECT 1 FROM sessions LIMIT 1").fetchone() or db.execute("SELECT 1 FROM account_enrollments LIMIT 1").fetchone() or db.execute("SELECT 1 FROM push_subscriptions LIMIT 1").fetchone() or db.execute("SELECT 1 FROM push_live_subscriptions LIMIT 1").fetchone() or db.execute("SELECT 1 FROM push_live_claims LIMIT 1").fetchone():
                raise DatabaseToolError("Snapshot database does not match the file inventory or contains sessions.")
        # Reserve the target exclusively. Delete it only if our copy fails.
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as output, _private_input(database) as source:
                shutil.copyfileobj(source, output, _CHUNK)
                output.flush()
                os.fsync(output.fileno())
            _sync_dir(target.parent)
        except BaseException:
            target.unlink()
            raise
        return
    engine = settings.connect()
    try:
        with engine.begin() as db:
            lock_database(db)
            require_empty_postgres(db)
            _postgres_command(
                settings, "pg_restore", "--schema=public", "--no-owner", "--no-privileges",
                "--exit-on-error", "--single-transaction", str(database),
            )
            if _postgres_roster(db, settings) != expected or db.scalar(text("SELECT 1 FROM public.sessions LIMIT 1")) or db.scalar(text("SELECT 1 FROM public.account_enrollments LIMIT 1")) or db.scalar(text("SELECT 1 FROM public.push_subscriptions LIMIT 1")) or db.scalar(text("SELECT 1 FROM public.push_live_subscriptions LIMIT 1")) or db.scalar(text("SELECT 1 FROM public.push_live_claims LIMIT 1")):
                raise DatabaseToolError("Restored database does not match the attachment inventory or contains sessions.")
    finally:
        engine.dispose()


def restore(settings, snapshot):
    snapshot = _canonical(snapshot)
    root = settings.storage_root
    if root.is_relative_to(snapshot) or snapshot.is_relative_to(root):
        raise DatabaseToolError("Keep the snapshot and target storage root separate.")
    if settings.backend == "postgresql":
        prefix = f"academy_restore_{settings.profile}_"
        name = settings.url.database
        if not name.startswith(prefix) or len(name) == len(prefix):
            raise DatabaseToolError("Restore requires a fresh, explicitly named recovery database.")
    else:
        path = Path(settings.url.database)
        if path.is_relative_to(root) or path.is_relative_to(snapshot):
            raise DatabaseToolError("Keep the restore database separate from the snapshot and storage.")
    database, attachments, inventory = _check_manifest(settings, snapshot)
    root.mkdir(mode=0o700)
    try:
        for file_id, expected in sorted(inventory.items()):
            if _record(attachments / file_id, root / file_id) != expected:
                raise DatabaseToolError("Attachment changed during recovery.")
        _sync_dir(root)
        _restore_database(settings, database, inventory)
        _write(root / ".deployment", settings.marker)
        _sync_dir(root)
        _sync_dir(root.parent)
    except BaseException:
        shutil.rmtree(root)
        raise
    return len(inventory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    migrate = commands.add_parser("migrate", help="Apply PostgreSQL schema revisions")
    migrate.add_argument("--through", choices=("0001", "0002"))
    for command in ("backup", "restore"):
        subparser = commands.add_parser(command)
        subparser.add_argument("snapshot", type=Path, help="Absolute snapshot directory path")
        subparser.add_argument("--offline", action="store_true", required=True, help="Confirm all writers are stopped")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        settings = Settings.from_env()
        if args.command == "migrate":
            if settings.backend != "postgresql":
                raise DatabaseToolError("Schema revisions require PostgreSQL.")
            engine = settings.connect()
            try:
                with engine.begin() as db:
                    revision = upgrade(db, settings.profile, settings.deployment_id, args.through)
            finally:
                engine.dispose()
            print(f"PostgreSQL schema at revision {revision}.")
        else:
            action = backup if args.command == "backup" else restore
            count = action(settings, args.snapshot)
            print(f"{args.command.capitalize()} complete for {count} attachment(s).")
        return 0
    except DatabaseToolError as error:
        print(error, file=sys.stderr)
    except (OSError, SQLAlchemyError, sqlite3.Error, ValueError, KeyError, TypeError):
        print("Database operation failed. Check configuration, permissions, and snapshot integrity.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
