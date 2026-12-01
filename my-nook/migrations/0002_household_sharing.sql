-- Phase 2: household sharing (PLAN.md F-021, F-022, F-026; ADR-013).
-- Invites are their own table (an invite has a household + email before any user exists).
-- household_members gains a status and a nullable wrapped key: a member is 'pending' from
-- registration until an existing member seals the household key to them ('active').

CREATE TABLE invites (
    id           TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    email        TEXT NOT NULL,                 -- delivery + match target (plaintext PII, ADR-007)
    token_hash   TEXT NOT NULL,                 -- token never stored raw
    invited_by   TEXT NOT NULL REFERENCES users(id),
    expires_at   TEXT NOT NULL,
    used_at      TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX idx_invites_token ON invites(token_hash);

ALTER TABLE household_members RENAME TO household_members_old;
CREATE TABLE household_members (
    household_id           TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    user_id                TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role                   TEXT NOT NULL,        -- 'owner' | 'member'
    status                 TEXT NOT NULL DEFAULT 'active',  -- 'active' | 'pending'
    wrapped_household_key  TEXT,                 -- NULL until an active member admits them
    encrypted_display_name TEXT,
    joined_at              TEXT NOT NULL,
    PRIMARY KEY (household_id, user_id)
);
INSERT INTO household_members
    (household_id, user_id, role, status, wrapped_household_key, encrypted_display_name, joined_at)
SELECT household_id, user_id, role, 'active', wrapped_household_key, encrypted_display_name, joined_at
FROM household_members_old;
DROP TABLE household_members_old;
