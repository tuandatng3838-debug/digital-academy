# Demo release candidate v0.1 (2027-01-01)

The immutable demo source branch is `demo-v0.1`, commit `2a14d26cc95e800f8db04363adb3f6fa5f2184cb`. It is a local, synthetic prototype. See [Vietnamese demo guide](../release/DEMO-VI.md) and [runbook](../demo/RUNBOOK.md). The main branch contains subsequent completion work; the demo branch is intentionally stable.

A matching Linux x86_64 / Python 3.12 offline bundle was built from the corresponding source (prebuilt web assets, hash-pinned wheelhouse, source, and manifest; no model weights or real data). Installation in a fresh virtual environment used `--no-index --require-hashes`; dependency check, API readiness, bundled frontend and essential smoke checks passed. Archive SHA-256: `869d4d3180c6dc9d97fed1e4904830cb299e5d5a36db3ad0961baa60a03fd921`.

No real DeepSeek call, physical LAN/Internet deployment, real push vendor/mobile acceptance, or production release is implied. Those items require the approved target environment, secrets and separate acceptance. This repository contains source and technical documentation only; actual data, credentials, AI weights and runtime databases remain outside Git.
