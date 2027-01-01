# Function-first prototype status

Verified on 2027-01-01: eight focused backend smoke tests pass (authentication/CSRF, database identity denial, files and parent access, Excel preview/confirmation, Office task/AI draft-confirm with mocked local inference, LMS assignment/submission/feedback, shared calendar, notifications), TypeScript + Vite build pass, and two actual Chromium browser workflows pass (Office chat/task; LMS assignment/submission/feedback).

Not yet verified: real local model in the rebuilt environment, approved cloud AI (LMS fixture only), PostgreSQL schema migrations/production and isolated physical LAN/TLS deployment, mobile installation/push, full security/regression/scale matrices. See DEFERRED-TESTS.md. No production-readiness claim.
