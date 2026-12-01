-- Nook: initial schema (DRAFT). Refine against ARCHITECTURE.md §4.
-- All sensitive fields are ciphertext blobs; everything else is an internal reference.
-- SQLite + WAL. UUIDs stored as TEXT; timestamps as ISO-8601 TEXT.

PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id         TEXT PRIMARY KEY,                 -- uuid
    email      TEXT NOT NULL UNIQUE,             -- the only plaintext PII (ADR-007)
    auth_hash  TEXT NOT NULL,                    -- derived auth verifier (not the password)
    kdf_salt   TEXT NOT NULL,
    kdf_params TEXT NOT NULL,
    public_key TEXT NOT NULL,                    -- public by definition
    created_at TEXT NOT NULL
);

CREATE TABLE wrapped_keys (                      -- "one key, many unlocks" (ADR-006)
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    method              TEXT NOT NULL,           -- 'password' | 'prf' | 'recovery'
    credential_id       TEXT,                    -- nullable; set for method='prf'
    wrapped_master_key  TEXT NOT NULL,           -- ciphertext
    wrapped_private_key TEXT,                     -- ciphertext (master-wrapped X25519 priv key)
    wrap_params         TEXT NOT NULL,           -- iv / nonce / kdf metadata
    created_at          TEXT NOT NULL
);

CREATE TABLE webauthn_credentials (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    credential_id TEXT NOT NULL UNIQUE,
    public_key    TEXT NOT NULL,
    sign_count    INTEGER NOT NULL DEFAULT 0,
    transports    TEXT,
    prf_salt      TEXT NOT NULL,
    device_label  TEXT,
    created_at    TEXT NOT NULL,
    last_used_at  TEXT
);

CREATE TABLE magic_tokens (
    id              TEXT PRIMARY KEY,
    user_id         TEXT REFERENCES users(id) ON DELETE CASCADE,  -- nullable for invites
    token_hash      TEXT NOT NULL,
    browser_binding TEXT,
    purpose         TEXT NOT NULL,               -- 'login' | 'invite'
    expires_at      TEXT NOT NULL,
    used_at         TEXT
);

CREATE TABLE households (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL                      -- no plaintext name
);

CREATE TABLE household_members (
    household_id           TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    user_id                TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role                   TEXT NOT NULL,         -- 'owner' | 'member'
    wrapped_household_key  TEXT NOT NULL,         -- household key sealed to this member
    encrypted_display_name TEXT,
    joined_at              TEXT NOT NULL,
    PRIMARY KEY (household_id, user_id)
);

CREATE TABLE lists (
    id             TEXT PRIMARY KEY,
    household_id   TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL DEFAULT 0,    -- plaintext: sort order (not sensitive)
    encrypted_meta TEXT NOT NULL,                 -- name/color/icon ciphertext
    nonce          TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    deleted_at     TEXT                            -- soft delete for sync
);

CREATE TABLE items (
    id                TEXT PRIMARY KEY,
    list_id           TEXT NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    position          INTEGER NOT NULL DEFAULT 0,
    encrypted_payload TEXT NOT NULL,              -- name/qty/notes/checked ciphertext
    nonce             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);

CREATE INDEX idx_lists_household ON lists(household_id, position);
CREATE INDEX idx_items_list      ON items(list_id, position);
CREATE INDEX idx_lists_sync      ON lists(household_id, updated_at);
CREATE INDEX idx_items_sync      ON items(list_id, updated_at);
