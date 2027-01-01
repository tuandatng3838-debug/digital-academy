# P0 function-first readiness ledger (52 tickets)

Status at 2027-01-01: **49 prototype-ready, 3 partial/HOLD/deferred**. READY means the reduced, user-approved prototype scope has implementation/evidence, not full original acceptance or production readiness. Owner approved the demo and further work; production acceptance remains pending. Existing tests stay in the repository. Do not count a fixture as cloud inference.

| Ticket | Scope | Prototype status / evidence |
|---|---|---|
| DA001 | Repository/bootstrap | READY: source committed and remotely backed up |
| DA002 | Architecture | READY: two independent profile design and recovery contract |
| DA003 | Complete protocol review | READY: independent route/authorization review 48 HTTP + one WebSocket, findings fixed and browser/PG smoke verified |
| DA004 | Ticket register | READY: P0/roadmap and readiness ledger |
| DA005 | Constraints and safety scope | READY: separate identity/storage; synthetic data; no production claim |
| DA010 | Backend bootstrap | READY: 6 routers and runtime/health |
| DA011 | Web bootstrap | READY: TypeScript/Vite build and real browser |
| DA012 | Database | READY: isolated SQLite and PostgreSQL 17.12 migrated profile databases and readiness passed |
| DA013 | Deployment | PARTIAL: independent loopback PostgreSQL SCRAM clusters and separate verified HTTPS hosts passed; Docker runtime and physical LAN/Internet target acceptance pending |
| DA014 | Synthetic seed | READY: distinct roles and sample groups |
| DA015 | Harness | READY: focused backend and browser tests |
| DA016 | Dependency locking | READY: frontend lock, Linux/Python 3.12 fully hashed wheel lock, clean install, audit and license inventory |
| DA020 | Authentication | READY: login/session/CSRF and isolation smoke |
| DA021 | Directory and account import | READY: bounded Excel import plus admin status, one-time activation and revocation smoke |
| DA022 | Messaging | READY: role/member-scoped chat via polling, browser tested |
| DA023 | Tasks | READY: create/update/done and AI confirmation tested |
| DA024 | LMS learning modules | READY: course materials, assignments, submission, feedback |
| DA025 | Attachments | READY: upload/list/download and revocation smoke |
| DA026 | Announcements | READY: scoped publishing, acknowledgment and in-app notification |
| DA027 | Calendar/reminders/dashboard | READY: personal/shared calendar, durable reminders delivered by 30-second in-app worker, retry/dedup tests |
| DA028 | Integration | READY: integrated routes and metadata |
| DA030 | Login UI | READY: actual browser login |
| DA031 | Dashboard/calendar UI | READY: profile-specific dashboard, calendar/reminders forms |
| DA032 | Chat UI | READY: member selection, send, poll and attachment UI |
| DA033 | Task UI | READY: create/finish in real browser |
| DA034 | LMS UI | READY: teacher/student actual browser workflow |
| DA035 | Directory UI | READY: search, preview, confirm |
| DA036 | Notices UI | READY: announcements and notification read |
| DA037 | PWA | PARTIAL: static-only service worker and foreground notifications, LMS mock and optional live Web Push implementation, explicit browser opt-in/revocation, encrypted subscription, generic payload, durable claim; synthetic tests and PostgreSQL migration passed; actual device/vendor delivery pending |
| DA038 | UI integration | READY: both profiles real browser flows |
| DA040 | AI adapter base | READY: scoped proposal schema and fail closed |
| DA041 | Office local AI | READY: pinned local CPU model, direct/context and actual browser confirmation |
| DA042 | LMS cloud AI | PARTIAL: owner selected DeepSeek Flash, exact official endpoint adapter and mocked contract tests; live API key/call pending |
| DA043 | Authorized context | READY: bounded conversation context and revocation smoke |
| DA044 | Draft lifecycle | READY: edit, explicit confirm, idempotency and cancel |
| DA045 | AI UI | READY: real browser draft and explicit confirmation |
| DA046 | AI security tests | READY: focused injection, fail-closed provider, context access/revocation, stale and idempotency tests; PG concurrency separately tracked |
| DA047 | AI integration | READY: Office real local and LMS fixture integrated |
| DA050 | Regression suite | READY: risk-based 19 backend tests + actual Chromium workflows; extended matrix recorded separately |
| DA051 | Auth and security | READY for demo: essential access/CSRF and file denial checks; broader security not certified |
| DA052 | PostgreSQL | READY: three versioned revisions, real PG rollback/upgrade, wrong-profile rejection and concurrent confirmation; production migration rehearsal remains separately scoped |
| DA053 | Instance isolation | READY for demo: separate DB, cookies, storage and wrong identity denial; physical network separate acceptance deferred |
| DA054 | Realtime | READY: actual single-worker WebSocket signal and session/membership revocation; multiworker/ingress acceptance remains limited |
| DA055 | Browser E2E | READY: three actual browser workflows; broader client matrix deferred |
| DA056 | Backup/restore | READY: source Git backup and actual offline Office/LMS PostgreSQL plus SQLite data/file recovery; production retention/DR remains separately scoped |
| DA057 | Operational readiness | READY for demo: readiness, bounded request, 24 concurrent reads and scheduler checks; scale/production observability not certified |
| DA060 | Packaging | READY for demo: setup/start scripts and pinned local AI installer |
| DA061 | Offline clean installation | READY for demo: Linux/Python 3.12 hashed wheelhouse and prebuilt frontend installed from local package index disabled, clean smoke passed |
| DA062 | Runbook | READY: local demo setup and scope |
| DA063 | Demo evidence | READY: backend/build/browser and actual local AI evidence |
| DA064 | Owner acceptance | READY: owner explicitly approved the functional demo on 2027-01-01; not production acceptance |
| DA065 | Production release | READY for demo: immutable demo-v0.1 branch and downloadable source/offline artifact; production release remains HOLD |

Remaining 20 P1/P2 roadmap items are not part of this approval gate. Expanded production checks and release remain separately scoped; see ../checkpoints/DEFERRED-TESTS.md.
