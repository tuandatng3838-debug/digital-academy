-- Supports deployment-scoped parent lookups for attachment listing.
CREATE INDEX ix_da_files_parent_lookup
    ON files (profile, deployment_id, parent_type, parent_id, created_at, id);
