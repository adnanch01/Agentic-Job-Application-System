"""SQLite storage."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config
from .apply.detect import BOARDS, detect_ats
from .dedupe import canonical_url, dedupe_key
from .models import STATUSES, Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    url TEXT NOT NULL,
    url_canon TEXT,
    apply_url TEXT,
    ats TEXT,
    source TEXT,
    sources TEXT,            -- comma-separated, every source that found it
    recipe TEXT,
    scope TEXT,
    posted_at TEXT,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_url ON jobs(url_canon);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, first_seen);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    new_jobs INTEGER DEFAULT 0,
    report TEXT              -- JSON: per-source counts and errors
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    config.ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _better_apply_url(old: str, new: str) -> bool:
    """A direct ATS link beats a job-board link, which beats nothing."""
    if not new:
        return False
    if not old:
        return True
    old_ats, new_ats = detect_ats(old), detect_ats(new)
    return old_ats in BOARDS | {"other"} and new_ats not in BOARDS | {"other"}


def upsert_job(conn: sqlite3.Connection, job: Job) -> bool:
    """Insert a job, or merge it into an existing one. Returns True if it's new."""
    key = dedupe_key(job.company, job.title, job.location)
    canon = canonical_url(job.url)
    apply_url = job.apply_url or (job.url if detect_ats(job.url) not in BOARDS else "")
    ts = now()
    row = conn.execute("SELECT * FROM jobs WHERE key = ?", (key,)).fetchone()
    if row is None and canon:
        row = conn.execute("SELECT * FROM jobs WHERE url_canon = ?", (canon,)).fetchone()
    if row is None:
        posted = job.posted_at.isoformat() if job.posted_at else None
        conn.execute(
            """INSERT INTO jobs (key,title,company,location,url,url_canon,apply_url,ats,source,sources,
               recipe,scope,posted_at,description,status,first_seen,last_seen,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'new', ?,?,?)""",
            (key, job.title, job.company, job.location, job.url, canon, apply_url,
             detect_ats(apply_url or job.url), job.source, job.source, job.recipe, job.scope,
             posted, job.description[:20000], ts, ts, ts),
        )
        return True

    sources = set(filter(None, (row["sources"] or "").split(",")))
    sources.add(job.source)
    updates = {"last_seen": ts, "sources": ",".join(sorted(sources))}
    if _better_apply_url(row["apply_url"] or "", apply_url):
        updates.update(apply_url=apply_url, ats=detect_ats(apply_url))
    if not row["description"] and job.description:
        updates["description"] = job.description[:20000]
    if job.scope == "atlanta" and row["scope"] != "atlanta":
        updates["scope"] = "atlanta"
    sets = ", ".join(f"{k} = ?" for k in updates)
    conn.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*updates.values(), row["id"]))
    return False


def set_status(conn: sqlite3.Connection, job_id: int, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    conn.execute("UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?", (status, now(), job_id))


def get_job(conn: sqlite3.Connection, job_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def start_run(conn: sqlite3.Connection) -> int:
    cur = conn.execute("INSERT INTO runs (started_at) VALUES (?)", (now(),))
    conn.commit()
    return cur.lastrowid


def finish_run(conn: sqlite3.Connection, run_id: int, new_jobs: int, report: dict) -> None:
    conn.execute(
        "UPDATE runs SET finished_at = ?, new_jobs = ?, report = ? WHERE id = ?",
        (now(), new_jobs, json.dumps(report), run_id),
    )


def last_run(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return None
    d = dict(row)
    d["report"] = json.loads(d["report"]) if d["report"] else {}
    return d
