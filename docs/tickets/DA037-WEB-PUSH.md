# DA037 LMS Web Push prototype

The default policy disables Web Push. The only supported opt-in is the LMS demo mock. Office cannot subscribe or deliver. The mock supports the subscription API and a scheduled database delivery pass. It makes no network requests, including to browser push services.

## Integration

- Register `app.modules.push.router` with the current app's module list. Set `app.state.push_policy` from `policy_from_env(config.profile, config.demo, environ)` at app creation. With the default `ACADEMY_PUSH_MODE=disabled`, it returns `None`. Setting `ACADEMY_PUSH_MODE=mock` requires an LMS demo and an unpadded base64url public key with the uncompressed P-256 byte format in `ACADEMY_PUSH_PUBLIC_KEY`. The mock validates encoding and shape only. Use a synthetic public key fixture for demo checks. No private key is needed.
- Include `push_subscriptions` and then `push_deliveries` in the root-owned migration after `users` and `notifications`. The registered SQLAlchemy metadata includes these tables, so PostgreSQL schema verification expects them wherever the module is registered. Office tables remain empty.
- The scheduler may call `deliver_pending_push(engine, config, policy=app.state.push_policy)` after the in-app notification pass. It returns committed mock delivery objects for metrics/tests. Aggregate only the count in production-style logs. Leave the feature disabled where only actual browser delivery is useful.

## API

All routes require the existing cookie session. Both subscription writes require the existing exact Origin and CSRF header.

| Request | Body and result |
| --- | --- |
| `GET /api/push/config` | `{enabled, public_key}`. Disabled and Office callers receive `false` and `null`. |
| `POST /api/push/subscriptions` | Standard browser-shaped JSON `{endpoint, expirationTime, keys: {p256dh, auth}}`. A successful opt-in or renewal returns only `{id}`. Ownership comes from the session. An endpoint owned by another account cannot be transferred by posting it again. |
| `DELETE /api/push/subscriptions` | JSON `{endpoint}`. Returns 204 for authorized LMS owners even when the record is absent or mock mode is disabled. Another account's subscription remains in place. |

A demo UI invoking these routes must label the feature as mock delivery. Use synthetic subscriptions in API demonstrations. Actual PushManager subscriptions can contact browser-vendor infrastructure and require separate acceptance.

## Data and delivery

The allowlist compares exact HTTPS authorities and a narrow vendor path format. It rejects non-default spellings, private destinations, arbitrary paths, query strings, fragments, and credentials in the URL. There is no DNS resolution, HTTP transport, or redirect-following code in this module. The mock stores only the endpoint fingerprint, owner, opt-in time and expiry. It discards submitted browser key material after validating its format.

The scheduler verifies LMS deployment identity before it selects pending work. It considers up to 100 unread notification/subscription pairs after the opt-in time per pass. It rechecks account state and the existing in-app source authorization and deduplicates by subscription and notification. Unsupported, deleted, or currently invisible sources are suppressed. Unsubscribing deletes the subscription and its mock delivery records. The mock payload has only a fixed title and body. There is no course, conversation, resource, author, or notification identifier in that payload.

## Acceptance

The mock prototype is exercised with synthetic FastAPI and SQLite tests. Live vendor delivery, Safari and Android installed/background behavior, and PostgreSQL migration integration are **HOLD**. Real delivery needs a reviewed Web Push library, new explicit subscriptions, secure credential storage, a fixed outbound policy that checks resolved addresses and disables redirects, and separately authorized browser/vendor checks.

Root integration: module registered; schema revision 0004 and scheduler wired, PostgreSQL migration/recovery rechecked. Mock tests pass. Real browser vendor delivery remains HOLD.
