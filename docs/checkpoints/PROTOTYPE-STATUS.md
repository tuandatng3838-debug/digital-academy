# Function-first prototype status

Verified on 2027-01-01: nine focused backend smoke tests pass (authentication/CSRF, database identity denial, files and parent access, Excel preview/confirmation, Office task/AI draft-confirm with mocked local inference, LMS assignment/submission/feedback, shared calendar, notifications), TypeScript + Vite build pass, and three actual Chromium browser workflows pass (Office chat/task; Office chat context → actual local CPU AI draft → explicit confirm; LMS assignment/submission/feedback). The Qwen3-1.7B-Q8_0 model and llama.cpp build 13876 release were SHA-256 verified. Two independent real inference requests passed (2.28 and 2.31 seconds in the agent test); a real browser workflow also passed.

Not yet verified: approved cloud AI (LMS fixture only), PostgreSQL schema migrations/production and isolated physical LAN/TLS deployment, mobile installation/push, full security/regression/scale matrices. See DEFERRED-TESTS.md. No production-readiness claim.
