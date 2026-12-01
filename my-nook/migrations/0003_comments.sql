-- Phase 4: per-item comments (PLAN.md F-096; ADR-016).
-- The comment author is a member reference kept INSIDE the encrypted payload, so the
-- server never learns which member wrote on which item; only the item link is plaintext.

CREATE TABLE comments (
    id                TEXT PRIMARY KEY,
    item_id           TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    encrypted_payload TEXT NOT NULL,               -- {author, text, ts} ciphertext
    nonce             TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX idx_comments_item ON comments(item_id, updated_at);
