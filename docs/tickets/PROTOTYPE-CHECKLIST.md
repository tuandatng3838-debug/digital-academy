# P0 function-first readiness ledger (52 tickets)

Status at 2027-01-01: **35 prototype-ready, 17 partial/HOLD/deferred**. READY means the reduced, user-approved prototype scope has implementation/evidence, not full original acceptance or production readiness. Full verification remains pending owner review, including all deferred criteria. Existing tests stay in the repository. Do not count a fixture as cloud inference.

| Ticket | Scope | Prototype status / evidence |
|---|---|---|
| DA001 | Repository/bootstrap | READY: source committed and remotely backed up |
| DA002 | Architecture | READY: two independent profile design and recovery contract |
| DA003 | Complete protocol review | PARTIAL: reduced recovery API; full prior protocol matrix not rerun |
| DA004 | Ticket register | READY: P0/roadmap and readiness ledger |
| DA005 | Constraints and safety scope | READY: separate identity/storage; synthetic data; no production claim |
| DA010 | Backend bootstrap | READY: 6 routers and runtime/health |
| DA011 | Web bootstrap | READY: TypeScript/Vite build and real browser |
| DA012 | Database | PARTIAL: isolated SQLite demo tested; PostgreSQL migration acceptance pending |
| DA013 | Deployment | PARTIAL: separate loopback demo; physical LAN/Internet/TLS isolation pending |
| DA014 | Synthetic seed | READY: distinct roles and sample groups |
| DA015 | Harness | READY: focused backend and browser tests |
| DA016 | Dependency locking | PARTIAL: frontend lock/direct backend pins; full transitive lock review pending |
| DA020 | Authentication | READY: login/session/CSRF and isolation smoke |
| DA021 | Directory and account import | PARTIAL: search, Excel preview/confirm works; account activation/admin lifecycle pending |
| DA022 | Messaging | READY: role/member-scoped chat via polling, browser tested |
| DA023 | Tasks | READY: create/update/done and AI confirmation tested |
| DA024 | LMS learning modules | READY: course materials, assignments, submission, feedback |
| DA025 | Attachments | READY: upload/list/download and revocation smoke |
| DA026 | Announcements | READY: scoped publishing, acknowledgment and in-app notification |
| DA027 | Calendar/reminders/dashboard | PARTIAL: personal/shared events and reminders implemented; scheduled delivery deferred |
| DA028 | Integration | READY: integrated routes and metadata |
| DA030 | Login UI | READY: actual browser login |
| DA031 | Dashboard/calendar UI | READY: profile-specific dashboard, calendar/reminders forms |
| DA032 | Chat UI | READY: member selection, send, poll and attachment UI |
| DA033 | Task UI | READY: create/finish in real browser |
| DA034 | LMS UI | READY: teacher/student actual browser workflow |
| DA035 | Directory UI | READY: search, preview, confirm |
| DA036 | Notices UI | READY: announcements and notification read |
| DA037 | PWA | PARTIAL: manifest and icon; installability, push and devices pending |
| DA038 | UI integration | READY: both profiles real browser flows |
| DA040 | AI adapter base | READY: scoped proposal schema and fail closed |
| DA041 | Office local AI | READY: pinned local CPU model, direct/context and actual browser confirmation |
| DA042 | LMS cloud AI | PARTIAL: explicit fixture only; approved provider/credentials pending |
| DA043 | Authorized context | READY: bounded conversation context and revocation smoke |
| DA044 | Draft lifecycle | READY: edit, explicit confirm, idempotency and cancel |
| DA045 | AI UI | READY: real browser draft and explicit confirmation |
| DA046 | AI security tests | PARTIAL: essential access/idempotency checks; full injection/concurrency deferred |
| DA047 | AI integration | READY: Office real local and LMS fixture integrated |
| DA050 | Regression suite | PARTIAL: essential smoke passes; exhaustive cases deferred |
| DA051 | Auth and security | READY for demo: essential access/CSRF and file denial checks; broader security not certified |
| DA052 | PostgreSQL | HOLD: restored code requires migrations/database acceptance |
| DA053 | Instance isolation | READY for demo: separate DB, cookies, storage and wrong identity denial; physical network separate acceptance deferred |
| DA054 | Realtime | DEFERRED: HTTP polling only, WebSocket acceptance pending |
| DA055 | Browser E2E | READY: three actual browser workflows; broader client matrix deferred |
| DA056 | Backup/restore | PARTIAL: Git source backup verified; DB/file disaster recovery pending |
| DA057 | Operational readiness | DEFERRED: performance, reliability and production controls |
| DA060 | Packaging | READY for demo: setup/start scripts and pinned local AI installer |
| DA061 | Offline clean installation | HOLD: full offline distribution not validated |
| DA062 | Runbook | READY: local demo setup and scope |
| DA063 | Demo evidence | READY: backend/build/browser and actual local AI evidence |
| DA064 | Owner acceptance | HOLD: owner review required |
| DA065 | Production release | HOLD: not production ready |

Remaining 20 P1/P2 roadmap items are not part of this approval gate. Full test matrix and release require explicit owner approval; see ../checkpoints/DEFERRED-TESTS.md.
