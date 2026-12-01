CREATE TABLE IF NOT EXISTS draft_web_reports (
    id BIGSERIAL PRIMARY KEY,
    company_code VARCHAR(30) NOT NULL,
    service_id INTEGER NOT NULL REFERENCES servicios(consec),
    report_number TEXT NOT NULL,
    vessel TEXT NOT NULL,
    client TEXT NOT NULL,
    workbook BYTEA NOT NULL,
    source_workbook BYTEA NOT NULL,
    source_filename TEXT NOT NULL,
    narrative JSONB NOT NULL DEFAULT '{}',
    results JSONB NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'Draft' CHECK(status IN ('Draft','Pending for review','Approved','Rejected')),
    revision INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(company_code,report_number)
);
CREATE TABLE IF NOT EXISTS draft_web_revisions (
    id BIGSERIAL PRIMARY KEY,
    report_id BIGINT NOT NULL REFERENCES draft_web_reports(id),
    revision INTEGER NOT NULL,
    workbook BYTEA NOT NULL,
    narrative JSONB NOT NULL,
    results JSONB NOT NULL,
    status TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(report_id,revision)
);
