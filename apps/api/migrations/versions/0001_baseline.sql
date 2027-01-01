-- Frozen baseline for the Digital Academy P0 PostgreSQL schema.

CREATE TABLE academy_schema_revisions (
    revision VARCHAR(24) PRIMARY KEY,
    checksum VARCHAR(64) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE chat_conversations (
	id VARCHAR(36) NOT NULL,
	title VARCHAR(120) NOT NULL,
	created_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id)
);

CREATE TABLE copilot_drafts (
	id VARCHAR(36) NOT NULL,
	owner VARCHAR(36) NOT NULL,
	profile VARCHAR(10) NOT NULL,
	deployment VARCHAR(100) NOT NULL,
	provider VARCHAR(12) NOT NULL,
	title VARCHAR(160) NOT NULL,
	description TEXT NOT NULL,
	due_at VARCHAR(40),
	needs_date BOOLEAN NOT NULL,
	status VARCHAR(12) NOT NULL,
	version INTEGER NOT NULL,
	expires_at VARCHAR(40) NOT NULL,
	task_id VARCHAR(36),
	receipt VARCHAR(64),
	PRIMARY KEY (id)
);

CREATE TABLE deployment_identity (
	key VARCHAR(20) NOT NULL,
	profile VARCHAR(10) NOT NULL,
	deployment_id VARCHAR(100) NOT NULL,
	PRIMARY KEY (key)
);

CREATE TABLE directory_import_previews (
	id VARCHAR NOT NULL,
	owner_id VARCHAR NOT NULL,
	expires_at VARCHAR NOT NULL,
	rows_json TEXT NOT NULL,
	result_json TEXT,
	PRIMARY KEY (id)
);

CREATE TABLE lms_assignments (
	id VARCHAR NOT NULL,
	course_id VARCHAR NOT NULL,
	author_id VARCHAR NOT NULL,
	title VARCHAR NOT NULL,
	description TEXT NOT NULL,
	due_at VARCHAR,
	PRIMARY KEY (id)
);

CREATE TABLE lms_materials (
	id VARCHAR NOT NULL,
	course_id VARCHAR NOT NULL,
	author_id VARCHAR NOT NULL,
	title VARCHAR NOT NULL,
	body TEXT NOT NULL,
	PRIMARY KEY (id)
);

CREATE TABLE lms_submissions (
	id VARCHAR NOT NULL,
	assignment_id VARCHAR NOT NULL,
	author_id VARCHAR NOT NULL,
	body TEXT NOT NULL,
	feedback TEXT,
	grade VARCHAR,
	PRIMARY KEY (id),
	UNIQUE (assignment_id, author_id)
);

CREATE TABLE users (
	id VARCHAR(36) NOT NULL,
	username VARCHAR(120) NOT NULL,
	display_name VARCHAR(200) NOT NULL,
	role VARCHAR(20) NOT NULL,
	active BOOLEAN NOT NULL,
	password_hash TEXT,
	PRIMARY KEY (id),
	UNIQUE (username)
);

CREATE TABLE calendar_events (
	id VARCHAR(64) NOT NULL,
	owner_id VARCHAR(64) NOT NULL,
	title VARCHAR(160) NOT NULL,
	description TEXT NOT NULL,
	start_at VARCHAR(40) NOT NULL,
	end_at VARCHAR(40),
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE INDEX ix_work_calendar_owner ON calendar_events (owner_id);

CREATE TABLE chat_members (
	conversation_id VARCHAR(36) NOT NULL,
	user_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (conversation_id, user_id),
	FOREIGN KEY(conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE,
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_chat_members_user ON chat_members (user_id, conversation_id);

CREATE TABLE chat_messages (
	id VARCHAR(36) NOT NULL,
	conversation_id VARCHAR(36) NOT NULL,
	sender_id VARCHAR(36) NOT NULL,
	text TEXT NOT NULL,
	created_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE,
	FOREIGN KEY(sender_id) REFERENCES users (id)
);

CREATE INDEX ix_chat_messages_history ON chat_messages (conversation_id, created_at, id);

CREATE TABLE copilot_draft_sources (
	draft_id VARCHAR(36) NOT NULL,
	conversation_id VARCHAR(36) NOT NULL,
	revision VARCHAR(64) NOT NULL,
	PRIMARY KEY (draft_id),
	FOREIGN KEY(draft_id) REFERENCES copilot_drafts (id) ON DELETE CASCADE
);

CREATE TABLE files (
	id VARCHAR(36) NOT NULL,
	profile VARCHAR(10) NOT NULL,
	deployment_id VARCHAR(100) NOT NULL,
	parent_type VARCHAR(16) NOT NULL,
	parent_id VARCHAR(36) NOT NULL,
	uploader_id VARCHAR(36) NOT NULL,
	name VARCHAR(255) NOT NULL,
	media_type VARCHAR(127) NOT NULL,
	size_bytes INTEGER NOT NULL,
	created_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	CHECK (parent_type IN ('conversation', 'course')),
	CHECK (size_bytes BETWEEN 0 AND 20971520),
	FOREIGN KEY(uploader_id) REFERENCES users (id)
);

CREATE TABLE groups (
	id VARCHAR(36) NOT NULL,
	name VARCHAR(200) NOT NULL,
	kind VARCHAR(20) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE TABLE notifications (
	id VARCHAR(64) NOT NULL,
	recipient_id VARCHAR(64) NOT NULL,
	kind VARCHAR(80) NOT NULL,
	source_type VARCHAR(32) NOT NULL,
	source_id VARCHAR(64) NOT NULL,
	created_at VARCHAR(40) NOT NULL,
	read_at VARCHAR(40),
	PRIMARY KEY (id),
	FOREIGN KEY(recipient_id) REFERENCES users (id)
);

CREATE INDEX ix_work_notifications_recipient ON notifications (recipient_id, created_at);

CREATE TABLE sessions (
	id VARCHAR(64) NOT NULL,
	user_id VARCHAR(36) NOT NULL,
	csrf_token VARCHAR(100) NOT NULL,
	expires_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE work_reminders (
	id VARCHAR(64) NOT NULL,
	owner_id VARCHAR(64) NOT NULL,
	title VARCHAR(160) NOT NULL,
	remind_at VARCHAR(40) NOT NULL,
	source_type VARCHAR(32),
	source_id VARCHAR(64),
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
);

CREATE INDEX ix_work_reminders_owner ON work_reminders (owner_id, remind_at);

CREATE TABLE announcements (
	id VARCHAR(64) NOT NULL,
	group_id VARCHAR(64) NOT NULL,
	author_id VARCHAR(64) NOT NULL,
	title VARCHAR(160) NOT NULL,
	body TEXT NOT NULL,
	created_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(group_id) REFERENCES groups (id),
	FOREIGN KEY(author_id) REFERENCES users (id)
);

CREATE INDEX ix_work_announcements_group ON announcements (group_id);

CREATE TABLE calendar_event_groups (
	event_id VARCHAR(64) NOT NULL,
	group_id VARCHAR(64) NOT NULL,
	PRIMARY KEY (event_id),
	FOREIGN KEY(event_id) REFERENCES calendar_events (id) ON DELETE CASCADE,
	FOREIGN KEY(group_id) REFERENCES groups (id)
);

CREATE INDEX ix_work_calendar_group ON calendar_event_groups (group_id);

CREATE TABLE memberships (
	group_id VARCHAR(36) NOT NULL,
	user_id VARCHAR(36) NOT NULL,
	PRIMARY KEY (group_id, user_id),
	FOREIGN KEY(group_id) REFERENCES groups (id),
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE tasks (
	id VARCHAR(64) NOT NULL,
	creator_id VARCHAR(64) NOT NULL,
	assignee_id VARCHAR(64) NOT NULL,
	group_id VARCHAR(64),
	title VARCHAR(160) NOT NULL,
	description TEXT NOT NULL,
	due_at VARCHAR(40),
	status VARCHAR(16) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(creator_id) REFERENCES users (id),
	FOREIGN KEY(assignee_id) REFERENCES users (id),
	FOREIGN KEY(group_id) REFERENCES groups (id)
);

CREATE INDEX ix_work_tasks_assignee ON tasks (assignee_id);

CREATE TABLE announcement_acknowledgements (
	announcement_id VARCHAR(64) NOT NULL,
	user_id VARCHAR(64) NOT NULL,
	acknowledged_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (announcement_id, user_id),
	FOREIGN KEY(announcement_id) REFERENCES announcements (id),
	FOREIGN KEY(user_id) REFERENCES users (id)
);
