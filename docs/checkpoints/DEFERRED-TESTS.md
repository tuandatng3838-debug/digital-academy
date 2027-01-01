# Deferred acceptance and verification

Owner instruction 2027-01-01 09:32 ICT: feature-first prototype; do only essential tests now. Full acceptance requires explicit user approval. Deferred is **NOT PASS**.

| Ticket(s) | Scope | Status / reason | Later verification |
|---|---|---|---|
| DA-050/051 | Expanded edge cases and full regression matrix | DEFERRED: functional demo priority | Run complete backend, UI and integration suites against release candidate |
| DA-052 | Expanded PostgreSQL migration, concurrent writes and rollback | DEFERRED beyond demo-critical migration/transaction checks | Fresh DB, upgrade/downgrade and concurrent transaction tests on both profiles |
| DA-053/054 | Extended cross-instance / realtime matrix | DEFERRED beyond essential auth, isolation and revocation checks | Network, settings, token/socket and file authorization matrix |
| DA-055 | Full browser/device/compatibility matrix | DEFERRED beyond core Office and LMS E2E | Real desktop/Android/iOS/PWA acceptance |
| DA-056/057 | Extended backup/restore, load and operational/security verification | DEFERRED beyond minimal smoke | Recovery rehearsal and security/availability assessment |
| DA-060–065 | Full deployment, offline clean install, production acceptance and release | HOLD / DEFERRED: prototype first | Document preflight and formal acceptance after owner review |
| DA-013/042 | Physical LAN separation/TLS deployment and real cloud AI provider | HOLD: environment/approval incomplete | Separate hosts and authorized synthetic-data provider verification |

Retain existing tests if recovered. Required now: build/smoke; core Office and LMS workflows; login, authorization, deployment identity, resource/file access, explicit AI draft-confirm safety; deny unsupported provider and cross-profile access. Never report deferred tests as passing.

## Follow-up after prototype approval
On 2027-01-01 the owner approved the demo and continued remaining P0 work. Refer to the current ticket ledger for superseding completion evidence; unresolved physical deployment, live cloud/push, database recovery and production checks are not PASS.
