-- Phase 6: automation & scheduling (PLAN.md F-098..F-103; ADR-016).
-- WHAT an automation does lives in the encrypted payload. The schedule mechanics the
-- server needs to fire content-free reminders (interval, next/last run, enabled) are
-- plaintext references: they reveal that "something happens weekly", never what.

CREATE TABLE automations (
    id                TEXT PRIMARY KEY,
    household_id      TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    encrypted_payload TEXT NOT NULL,                -- {name, action, schedule detail} ciphertext
    nonce             TEXT NOT NULL,
    interval_seconds  INTEGER NOT NULL,             -- cadence (non-secret reference)
    next_run          TEXT NOT NULL,                -- ISO-8601; cron trigger watermark
    last_run          TEXT,                         -- set by the cron when it fires
    enabled           INTEGER NOT NULL DEFAULT 1,
    remind            INTEGER NOT NULL DEFAULT 0,   -- email a content-free nudge when due
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX idx_automations_sync ON automations(household_id, updated_at);
CREATE INDEX idx_automations_due ON automations(enabled, next_run);
