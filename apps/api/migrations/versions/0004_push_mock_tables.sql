-- Optional LMS mock-only notification subscription receipts.
CREATE TABLE push_subscriptions (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    endpoint_digest VARCHAR(64) NOT NULL UNIQUE,
    opted_in_at VARCHAR(40) NOT NULL,
    expiration_ms BIGINT
);
CREATE INDEX ix_push_subscriptions_owner ON push_subscriptions(owner_id);
CREATE TABLE push_deliveries (
    subscription_id VARCHAR(36) REFERENCES push_subscriptions(id) ON DELETE CASCADE,
    notification_id VARCHAR(64) REFERENCES notifications(id) ON DELETE CASCADE,
    outcome VARCHAR(16) NOT NULL,
    processed_at VARCHAR(40) NOT NULL,
    CONSTRAINT ck_push_deliveries_outcome CHECK(outcome IN ('mock_sent','suppressed')),
    PRIMARY KEY(subscription_id,notification_id)
);
