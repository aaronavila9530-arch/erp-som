CREATE TABLE IF NOT EXISTS draft_excel_previews (
    token_hash TEXT PRIMARY KEY,
    report_id BIGINT NOT NULL REFERENCES draft_web_reports(id) ON DELETE CASCADE,
    company_code TEXT NOT NULL,
    created_by TEXT NOT NULL,
    workbook BYTEA NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '10 minutes'
);
CREATE INDEX IF NOT EXISTS draft_excel_previews_expiry ON draft_excel_previews(expires_at);
