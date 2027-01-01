-- Account enrollment and durable reminder delivery receipts.
CREATE TABLE account_enrollments (
    digest VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id),
    expires_at VARCHAR(40) NOT NULL
);
CREATE TABLE work_reminder_deliveries (
    reminder_id VARCHAR(64) PRIMARY KEY REFERENCES work_reminders(id) ON DELETE CASCADE,
    delivered_at VARCHAR(40) NOT NULL
);
