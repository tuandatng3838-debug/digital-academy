# DA037 live LMS Web Push adapter

Live push defaults to disabled and has a separate API and database tables. Mock subscriptions cannot become live subscriptions. Treat mobile acceptance and production egress as **HOLD**. Keep both live gates off until the deployment owner approves the production outbound policy and test plan.

## Integration

1. Register `app.modules.push_live.router` in the root app. Include the new `0005_push_live_tables.sql` in the versioned migration runner and update the expected schema head. Apply the schema independently per deployment. Both new tables remain empty in Office.
2. Set `app.state.live_push_policy = live_policy_from_env(config, environ)` after reading configuration. If the policy is enabled, run `deliver_pending_live_push(engine, config, policy=app.state.live_push_policy)` after the existing notification pass. The return value is a count. Log only generic failures and aggregate counts. Keep SQL parameter logging and HTTP request-body logging disabled.
3. Install the optional pinned dependencies from `apps/api/requirements-push-live-linux-py312.txt` alongside the API dependencies. Review and hash them through the release dependency process before production installation.

Live operation requires an HTTPS, non-demo LMS instance, a secure session cookie, a PostgreSQL engine bound to the configured deployment, and both `ACADEMY_LIVE_PUSH=1` and `ACADEMY_LIVE_PUSH_EGRESS_APPROVED=1`.

The operator provides these additional values.

| Setting | Format |
| --- | --- |
| `ACADEMY_LIVE_PUSH_VAPID_FILE` | Absolute path to a P-256 PEM private key dedicated to the deployment |
| `ACADEMY_LIVE_PUSH_ENCRYPTION_FILE` | Absolute path to a dedicated file of exactly 32 random bytes |
| `ACADEMY_LIVE_PUSH_CONTACT` | Operator VAPID contact using a `mailto:` URI |

Secret files must be private regular files owned by the service account or root. The VAPID public key is derived from the private key. Keep keys outside the repository and manage them separately from database backups. VAPID key rotation requires users to opt in again against the new public key. An encryption-key rotation requires revoking or purging old live rows before enabling the new key. Disable live sending after any restore until subscription and claim state has been reviewed and reconciled. A database rewind can erase prior claims.

## HTTPS API

`GET /api/push/live/config` returns `{enabled, public_key}` to the authenticated caller. The disabled response has a null key. A user-initiated opt-in sends the browser's `PushSubscription.toJSON()` to `POST /api/push/live/subscriptions`. A successful response contains the opaque subscription ID as `{id}`. To revoke server authorization, call `DELETE /api/push/live/subscriptions/{id}`, then unsubscribe through the browser. Revocation remains available when the operator disables live mode. Writes use the existing cookie, Origin and CSRF checks. Account-level opt-ins remain in force across a session logout.

In the service worker, display only a fixed generic notification after a valid push. Use an authenticated in-app notification view for details. Do not call PushManager from test or demo workflows.

## Delivery semantics

The endpoint and browser keys are AES-GCM encrypted with deployment-bound associated data. A separately derived HMAC key produces the endpoint ownership fingerprint. A separate table commits a unique subscription and notification claim before any send. Already claimed notifications are never sent again by a later pass. Account status, unread state, current source authorization, subscription and expiry are checked again after the claim. Opt-out and dispatch serialize on the subscription row. A process crash after claiming or a provider failure can drop the signal. In-app delivery remains authoritative.

The sender uses pywebpush for VAPID and RFC 8291 payload encoding. At dispatch, the transport validates the exact HTTPS vendor authority/path again, rejects a result set containing a nonpublic IPv4 address, and connects to the selected numeric address with vendor SNI and certificate verification. It uses no proxy or redirect transport, skips IPv6-only destinations, and reads only the response status. The notification title and body are fixed, with no application, resource, account or session identifiers. A 404 or 410 retires the subscription. All other uncertain or failing outcomes are left claimed, with no retry.

The optional dependency and HTTP construction were checked against the [pinned pywebpush source](https://github.com/web-push-libs/pywebpush/blob/fdc93ec447244647d6393e46ec2cd1a274e4900f/pywebpush/__init__.py) and the [PyPI release](https://pypi.org/project/pywebpush/2.5.0/). Synthetic tests mock DNS and TCP, run the actual VAPID and payload encoder, and exercise the SQLite claim and revoke paths without contacting a vendor. Review real vendor paths, network egress restrictions, browser/device behavior, and aggregate database migration acceptance before enabling a production instance.

## Integrated release status

Root registered the routes for LMS only, wired the scheduler, revision 0005 and backup exclusions, and added an opt-in/opt-out control in the LMS notification inbox plus a generic service-worker handler. The base demo remains disabled. For an approved production build, optional hash-pinned dependencies are in `apps/api/requirements-push-live-linux-py312.lock`; install alongside the base lock. The Docker build can include them using `ACADEMY_INSTALL_LIVE_PUSH=1`; this does not enable sending or modify the internal-only compose network. An approved egress configuration, HTTPS and actual device test are still required. 29 synthetic API tests passed with PostgreSQL 17.12, including the three live-adapter tests with simulated transport. No vendor requests were made.
