-- Phase 5: shared finances & responsibilities (PLAN.md F-078..F-094, F-104..F-108).
-- money / chores / reference are household-scoped ciphertext collections shaped exactly
-- like items: the row *type* (expense, settlement, bill, chore, note, contact) lives
-- INSIDE the encrypted payload, so the server cannot even tell an expense from a note
-- (exceeds ADR-015's minimum, which only required the values be encrypted).
-- Attachments (ADR-017): the ciphertext blob lives on disk outside the web root; this
-- table holds references plus the encrypted name/type/file-key envelope. Only the byte
-- size is a plaintext reference (needed for quotas).

CREATE TABLE money (
    id                TEXT PRIMARY KEY,
    household_id      TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    encrypted_payload TEXT NOT NULL,
    nonce             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX idx_money_sync ON money(household_id, updated_at);

CREATE TABLE chores (
    id                TEXT PRIMARY KEY,
    household_id      TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    encrypted_payload TEXT NOT NULL,
    nonce             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX idx_chores_sync ON chores(household_id, updated_at);

CREATE TABLE reference (
    id                TEXT PRIMARY KEY,
    household_id      TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    encrypted_payload TEXT NOT NULL,
    nonce             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX idx_reference_sync ON reference(household_id, updated_at);

CREATE TABLE attachments (
    id             TEXT PRIMARY KEY,
    household_id   TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    parent_type    TEXT NOT NULL,                -- 'money' | 'item' (reference, not content)
    parent_id      TEXT NOT NULL,
    encrypted_meta TEXT NOT NULL,                -- {name, type, file key, header} ciphertext
    nonce          TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL DEFAULT 0,   -- ciphertext size; needed for the quota
    uploaded       INTEGER NOT NULL DEFAULT 0,   -- blob received and size-verified
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    deleted_at     TEXT
);
CREATE INDEX idx_attachments_sync ON attachments(household_id, updated_at);
CREATE INDEX idx_attachments_parent ON attachments(parent_type, parent_id);
