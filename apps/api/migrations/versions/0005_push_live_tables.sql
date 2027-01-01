-- Live push opt-ins are independent of mock subscriptions and delivery receipts.
CREATE TABLE push_live_subscriptions (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fingerprint VARCHAR(64) NOT NULL UNIQUE,
    vapid_key_id VARCHAR(64) NOT NULL,
    sealed BYTEA NOT NULL,
    opted_in_at VARCHAR(40) NOT NULL,
    expiration_ms BIGINT
);
CREATE INDEX ix_push_live_subscriptions_owner ON push_live_subscriptions(owner_id);
CREATE TABLE push_live_claims (
    subscription_id VARCHAR(36) REFERENCES push_live_subscriptions(id) ON DELETE CASCADE,
    notification_id VARCHAR(64) REFERENCES notifications(id) ON DELETE CASCADE,
    claimed_at VARCHAR(40) NOT NULL,
    PRIMARY KEY (subscription_id, notification_id)
);
