# Demo release candidate v0.1 (2027-01-01)

The immutable demo source branch is `demo-v0.1`, commit `2a14d26cc95e800f8db04363adb3f6fa5f2184cb`. It is a local, synthetic prototype. See [Vietnamese demo guide](../release/DEMO-VI.md) and [runbook](../demo/RUNBOOK.md). The main branch contains subsequent completion work; the demo branch is intentionally stable.

A matching Linux x86_64 / Python 3.12 offline bundle was built from the corresponding source (prebuilt web assets, hash-pinned wheelhouse, source, and manifest; no model weights or real data). Installation in a fresh virtual environment used `--no-index --require-hashes`; dependency check, API readiness, bundled frontend and essential smoke checks passed. Archive SHA-256: `869d4d3180c6dc9d97fed1e4904830cb299e5d5a36db3ad0961baa60a03fd921`.

No real DeepSeek call, physical LAN/Internet deployment, real push vendor/mobile acceptance, or production release is implied. Those items require the approved target environment, secrets and separate acceptance. This repository contains source and technical documentation only; actual data, credentials, AI weights and runtime databases remain outside Git.

Main-branch completion: optional LMS live Web Push implementation is integrated but disabled by default. Five PostgreSQL migrations and 29 API tests passed, including encrypted subscription/claim recovery exclusions and simulated VAPID/transport. Chromium verified the disabled LMS UI and absence of the live route in Office. Both deployment hosts and real phone/vendor acceptance are still pending; see DA037. DA042 includes a one-call synthetic DeepSeek acceptance script, not a live result. Ticket ledger remains 49/52 prototype-ready.
