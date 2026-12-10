"""SQLite storage. One file, no server, easy to inspect with any SQL client."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "jobs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id          TEXT PRIMARY KEY,        -- ats:slug:id
    dedupe_key      TEXT,                    -- company|title|location, catches reposts
    company         TEXT NOT NULL,
    title           TEXT NOT NULL,
    location        TEXT,
    remote          INTEGER,
    url             TEXT,
    description     TEXT,
    salary_min      INTEGER,
    salary_max      INTEGER,
    ats             TEXT,
    size_tier       TEXT,
    segment         TEXT,
    priority        TEXT,
    posted_at       TEXT,
    first_seen      TEXT NOT NULL,
    filter_status   TEXT NOT NULL,           -- kept | dropped
    filter_reason   TEXT,
    flags           TEXT                     -- comma-separated
);
CREATE INDEX IF NOT EXISTS ix_jobs_seen ON jobs(first_seen);
CREATE INDEX IF NOT EXISTS ix_jobs_dedupe ON jobs(dedupe_key);

CREATE TABLE IF NOT EXISTS scores (
    job_id          TEXT PRIMARY KEY REFERENCES jobs(job_id),
    keyword_score   REAL,                    -- free TF-IDF match, 0-1
    best_resume     TEXT,
    fit_score       INTEGER,                 -- Claude, 1-10 (NULL if not sent)
    fit_reason      TEXT,
    gaps            TEXT,
    key_skills      TEXT,
    scored_at       TEXT
);

CREATE TABLE IF NOT EXISTS applications (
    job_id          TEXT PRIMARY KEY REFERENCES jobs(job_id),
    status          TEXT NOT NULL DEFAULT 'New',  -- New | Reviewing | Applied | Interviewing | Skipped
    notes           TEXT,
    updated_at      TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT,
    fetched         INTEGER,
    new_jobs        INTEGER,
    kept            INTEGER,
    dropped         INTEGER,
    llm_scored      INTEGER,
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    cache_read_tokens INTEGER,
    llm_cost_usd    REAL,
    apify_cost_usd  REAL,
    notes           TEXT
);
"""


@contextmanager
def connect(path: Path = DB_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()
