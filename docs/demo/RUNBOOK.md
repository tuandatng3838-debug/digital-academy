# Local prototype demo

**Not an Internet/LAN production deployment.** The two demo instances run on separate loopback hosts and ports with separate database, deployment marker, cookie name and storage. SQLite is deliberately restricted to explicit demo mode. Use synthetic accounts and files only; do not expose either listener to the Internet. Real PostgreSQL/TLS networking, physical isolation, PWA mobile and production acceptance are deferred/HOLD (see `../checkpoints/DEFERRED-TESTS.md`).

## Setup and start

Requirements: Python 3.12, Node 22+ and npm. On Linux/macOS or compatible shell, run `bash scripts/setup-demo.sh`. Before starting, set a synthetic demo password in your terminal without writing it to shell history (e.g. `read -rs ACADEMY_DEMO_PASSWORD; export ACADEMY_DEMO_PASSWORD`). Use the same explicitly chosen password for the synthetic seed accounts; this is not a real deployment setup. Run separate terminals for `bash scripts/start-demo.sh office` and `bash scripts/start-demo.sh lms`. Office: `http://127.0.0.1:18081/`, LMS: `http://127.0.0.2:18082/`. Stop with Ctrl+C. Do not commit `runtime/`, env files, databases, or model weights.

## Accounts

Office: staff1, staff2, admin. LMS: teacher1, student1, student2, admin. Use only synthetic demo password, never personal credentials. Role-specific UI and APIs deny unauthorized access. The two profiles have no shared accounts or database.

## Demonstration

1. Office staff1: sign in, create conversation with staff2, send message. Staff2 sees it; admin must not read it. Create task, deadline appears in calendar, mark done.
2. Office Copilot: Run `bash scripts/setup-local-ai.sh` on Linux x86_64 to download and verify pinned Qwen3-1.7B Q8 and llama.cpp artifacts (about 1.8 GiB; model Apache 2.0, runtime MIT), then `bash scripts/start-local-ai.sh` in a separate terminal. Set `ACADEMY_OFFICE_AI_MODE=local` before starting Office. The trusted llama.cpp server is restricted to 127.0.0.1:18749 and runs offline. Generate a task draft, review/edit, explicitly confirm, verify task creation and idempotency. Without a real model service the app intentionally returns unavailable; mock tests are not model acceptance.
3. LMS teacher1: publish a material and assignment. Student1 reads, submits, sees feedback after teacher review. Student cannot publish. Calendar projects the assignment deadline. LMS Copilot is explicitly a synthetic fixture; no real cloud AI is connected.
4. Admin: preview a synthetic .xlsx account import. The rows must be clean before confirmation. New accounts require a separate enrollment/password set workflow; never import passwords.
5. Upload/download synthetic permitted files within an authorized parent conversation/course; revoke access and verify download denial.

## Essential checks

From the repository root, `PYTHONPATH=apps/api .venv/bin/python -m unittest discover -s apps/api/tests -v`. Frontend: `cd apps/web && npm run build`. The API tests use isolated temporary synthetic data; Office AI mock verifies control flow only, not inference. A clean test reports the scope, not production certification.

Headless browser smoke (optional, after installing Playwright and its Chromium): `python scripts/browser-smoke.py`. To use an installed compatible Chromium set `ACADEMY_CHROMIUM_EXECUTABLE` to its executable. Verified with Chromium 156.0.8078.159 on Linux against two separate loopback demo instances: Office user-to-user chat and task completion; LMS teacher assignment, student submission and teacher feedback. This is not mobile/PWA or production acceptance.

Optional real AI browser smoke: with the verified local model server running, set `ACADEMY_TEST_LOCAL_AI=1` when running `scripts/browser-smoke.py`. Verified Office chat→authorized context→real local AI draft→explicit confirmation, in addition to Office manual tasks and LMS teacher/student workflows. Stop the AI server after use.

### Optional DeepSeek pilot for LMS
The owner selected DeepSeek. The product adapter uses the official [`deepseek-flash` Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/) and [JSON output](https://api-docs.deepseek.com/guides/json_mode/). It has passed mock-transport tests only. The default remains fixture; **real inference requires a separately configured API key and consent to send a synthetic sample**. No private chat, names, personal data, files or system credentials are transmitted. Never paste the API key into GitHub, a chat message or shell history. Use a protected key file outside the repo, readable only by the LMS service account. Configure in a separate LMS shell:

```sh
export ACADEMY_LMS_AI_MODE=cloud
export ACADEMY_CLOUD_PROVIDER=deepseek
export ACADEMY_CLOUD_ENDPOINT=https://api.deepseek.com/chat/completions
export ACADEMY_CLOUD_TOKEN_FILE=/absolute/private/deepseek-key-file
export ACADEMY_CLOUD_SYNTHETIC_ONLY=1
export ACADEMY_CLOUD_DATA_APPROVED=1
# Set synthetic demo password separately, then start LMS.
bash scripts/start-demo.sh lms
```

The UI requires consent for one of three exact synthetic prompts, and confirmation separately creates the task. Do not run the Office instance with those cloud settings; it deliberately rejects any cloud configuration. Actual provider inference is not marked PASS until an authorized synthetic request succeeds.

### Offline bundle
On a connected Linux x86_64/Python 3.12 development host: `bash scripts/build-offline.sh /empty/output/directory`. Transfer the bundle privately to the disconnected target. Then run `bash source/scripts/install-offline.sh /path/to/bundle` while in the bundle directory. It verifies SHA-256 checksums and installs only local wheels, with no package index. The bundled frontend is prebuilt. Start either synthetic demo from the `source` directory. The local AI model/runtime may be downloaded separately on a connected computer using `scripts/setup-local-ai.sh` and transferred as verified `runtime/local-ai/` files; weights are intentionally not in the code repo. PostgreSQL/TLS production acceptance remains distinct from the demo package.

For a separately authorized **single potentially billed synthetic** DeepSeek API acceptance request, configure the protected LMS cloud variables above and run `ACADEMY_APPROVE_ONE_LIVE_CALL=1 .venv/bin/python scripts/check-deepseek-pilot.py`. The script uses a disposable synthetic database and sends only “Nhắc học”; it never confirms/executes a task, prints no secret and makes no retries. Do not run until the API account owner approves and configures the key file.
