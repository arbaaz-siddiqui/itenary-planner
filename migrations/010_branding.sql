-- White-label branding, read from the client's company-data API.
--
-- Each client has its own deployment with its own BOOKING_TOKEN; the chat API
-- calls COMPANY_DATA_URL with that token at boot and every 24 hours, and keeps
-- the last good answer here (one row, id = 1): name, phone, email and the logo
-- itself, so the app serves the logo from its own host and a failed check
-- (or a boot while the API is down) keeps showing the last good brand.
--
-- Idempotent: safe to re-run. Migrations run on every chat-API boot.
CREATE TABLE IF NOT EXISTS branding (
    id           SMALLINT    PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    source_url   TEXT        NOT NULL DEFAULT '',
    company_name TEXT        NOT NULL DEFAULT '',
    logo_url     TEXT        NOT NULL DEFAULT '',
    phone        TEXT        NOT NULL DEFAULT '',
    email        TEXT        NOT NULL DEFAULT '',
    logo_bytes   BYTEA,
    logo_type    TEXT        NOT NULL DEFAULT '',
    checked_at   TIMESTAMPTZ,            -- last check, successful or not
    changed_at   TIMESTAMPTZ,            -- last time the details changed
    last_error   TEXT        NOT NULL DEFAULT ''
);
