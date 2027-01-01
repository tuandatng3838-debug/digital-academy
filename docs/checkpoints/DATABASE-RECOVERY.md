# Database migrations and offline recovery

DA-012, DA-052 and DA-056 share this operator tool. Run it from the repository root with the API dependencies installed. Operate on one profile at a time. Use a dedicated PostgreSQL database and attachment directory for each deployment. SQLite is supported for disposable demos with `ACADEMY_DEMO=1`.

## PostgreSQL migrations

Provision a dedicated database from `template0` and a database owner with permission to create schema objects in `public`. For the rehearsal use PostgreSQL 17 and the matching `pg_dump` and `pg_restore` binaries on `PATH`. Set `ACADEMY_PROFILE`, `ACADEMY_DEPLOYMENT_ID`, `ACADEMY_DATABASE_URL` and `ACADEMY_STORAGE_ROOT` for the selected deployment. Use the existing secret-management workflow for database credentials. Use an explicit PostgreSQL host, username and database with the `postgresql+psycopg` driver in the application configuration. Keep database settings out of history, logs and backup manifests.

Run before application startup:

```sh
.venv/bin/python scripts/database.py migrate
```

Revision `0001` freezes the current SQLAlchemy Core schema and binds the database to the deployment. Revision `0002` adds the attachment parent-list index. Use `migrate --through 0001` to exercise the forward upgrade in a throwaway database. Revision `0003` adds account enrollment and reminder delivery receipts; `0004` adds LMS mock push receipts; `0005` adds independent encrypted live subscription and claim tables. The runner uses a single transaction for pending revisions, a database advisory lock, and a checksummed ledger. Repeated runs at head are safe. A different identity, modified migration ledger or existing unversioned database is rejected. Future schema changes need new forward SQL revisions. Keep applied revision files immutable. Recover from a failed transaction by fixing the cause and retrying. Rehearse recovery to a fresh target before accepting a destructive or irreversible production schema change.

Runtime integration can call `migrations.runner.verify_current(db, config.profile, config.deployment_id)` in an engine transaction for PostgreSQL startup. In that branch use the revision ledger for schema initialization and keep existing storage-marker checks. SQLite demos can keep metadata-based initialization. Existing unversioned PostgreSQL databases require a separate, explicit adoption or migration plan.

## Snapshot

Stop the web application, queues and other database or attachment writers for the deployment. Confirm there are no in-flight operations. Pick a new snapshot directory outside the attachment root, under a protected backup volume with adequate free space. The tool verifies deployment identity in the database and the local storage marker. It writes a PostgreSQL custom archive or an SQLite online-backup image, committed attachment bytes and a checksum manifest. Staging files and unreferenced blobs are excluded. Restored accounts retain their password hashes and users must sign in again because session, pending account-enrollment and push subscription/delivery rows are excluded. Keep the entire snapshot private and use appropriately protected backup storage. The manifest checks bytes for corruption and assumes a trusted snapshot producer.

```sh
.venv/bin/python scripts/database.py backup --offline /absolute/private/snapshot
```

The application must remain stopped until the snapshot finishes. Keep the snapshot directory owner-only and retain the whole directory as one unit. A missing or inconsistent referenced attachment fails the snapshot. Resolve the storage discrepancy against the original deployment before retrying.

## Restore rehearsal

1. Stop writers and provision a new target for the same profile and deployment identity. PostgreSQL needs an empty database named `academy_restore_office_<suffix>` or `academy_restore_lms_<suffix>`, created from `template0`. SQLite needs a new database file path in a separate existing directory.
2. Set the database URL to the target. Set `ACADEMY_STORAGE_ROOT` to a path that does not yet exist. Keep the target paths separate from the source snapshot.
3. Restore only a snapshot from an operator you trust, under the same backend and identity. PostgreSQL restore executes the SQL represented by its archive.

```sh
.venv/bin/python scripts/database.py restore --offline /absolute/private/snapshot
```

The tool checks the snapshot before making changes. It rejects an existing SQLite target or a PostgreSQL target with schema objects and stops on a restore error. Attachments are verified against the restored database before the deployment marker is written. The application should stay stopped until the command succeeds. If a process is interrupted or final storage publication fails after database restore commits, set aside the affected target and repeat against another fresh target. The tool never drops databases or cleans a pre-existing storage directory. Verify sign-in, an authorized attachment download, and access isolation before directing any application at the recovered target.

## Rehearsal evidence

Run `PYTHONPATH=apps/api .venv/bin/python -m unittest discover -s apps/api/tests -p test_database_recovery.py -v` for the SQLite rehearsal. For PostgreSQL, start an empty disposable test cluster on IPv4 loopback with role `academy_test`, put its client binaries on `PATH`, and set `ACADEMY_TEST_POSTGRES_PORT` to the dedicated cluster's port. Never point that test at an existing or shared server.

Two test cases passed using PostgreSQL 17.12 over loopback and a persistent SQLite demo file. The PostgreSQL case covered schema rollback, baseline adoption into a fresh database, forward upgrade, idempotence, wrong-profile denial, synthetic row and attachment recovery, and denial of an occupied restore target. The SQLite case covered byte-correct recovery, session removal from the backup only, wrong-identity denial, refusal of an existing target, and tamper detection. Production backup scheduling, remote retention, encrypted storage provisioning, live-write recovery, point-in-time recovery and disaster-recovery timing remain pending separate operational acceptance.

Additional integrated rehearsal: PostgreSQL 17.12 verified all five revisions, startup readiness, wrong-profile identity denial, concurrent AI confirmation returning exactly one task, Office and LMS backup/restore, and authorized byte-identical LMS attachment download on the restored target. SCRAM authentication and loopback were used for disposable synthetic test clusters. Both profiles were separate database/storage instances; this is not physical LAN or production backup acceptance.
