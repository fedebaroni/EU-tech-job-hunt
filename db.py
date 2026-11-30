"""SQLite store for the job hunt. One file: job_hunt.db.

CSV cannot represent an update, and this tracks state transitions (found ->
shortlisted -> briefed -> applied -> replied), so it is a real table store.
CSVs are still written per scan as a historical record.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).parent
DB_PATH = ROOT / "job_hunt.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    company        TEXT,
    location       TEXT,
    is_remote      INTEGER DEFAULT 0,
    date_posted    TEXT,
    salary_min     TEXT,
    salary_max     TEXT,
    currency       TEXT,
    site           TEXT,
    url            TEXT,
    search_term    TEXT,
    description    TEXT,
    fit            INTEGER,
    why            TEXT,
    lang_flags     TEXT,
    first_seen     TEXT,
    last_seen      TEXT,
    status         TEXT DEFAULT 'new',
    status_updated TEXT,
    notes          TEXT
);
CREATE TABLE IF NOT EXISTS scans (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at     TEXT,
    finished_at    TEXT,
    lookback_hours INTEGER,
    sources        TEXT,
    raw_rows       INTEGER,
    kept_rows      INTEGER,
    new_rows       INTEGER,
    errors         TEXT
);
CREATE TABLE IF NOT EXISTS source_health (
    source       TEXT PRIMARY KEY,
    last_attempt TEXT,
    last_ok      TEXT,
    last_rows    INTEGER,
    last_error   TEXT,
    fail_streak   INTEGER DEFAULT 0,
    blocked_until TEXT,
    last_skip     TEXT,
    skip_reason   TEXT
);
CREATE TABLE IF NOT EXISTS applications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      TEXT,
    applied_at  TEXT,
    channel     TEXT,
    cv_variant  TEXT,
    letter_path TEXT,
    brief_path  TEXT,
    notes       TEXT,
    outcome     TEXT,
    outcome_at  TEXT,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);
CREATE TABLE IF NOT EXISTS job_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      TEXT,
    at          TEXT,
    from_status TEXT,
    to_status   TEXT,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS source_requests (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    at     TEXT NOT NULL,
    note   TEXT
);
CREATE INDEX IF NOT EXISTS idx_req_source_at ON source_requests(source, at);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_fit    ON jobs(fit);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _migrate(con: sqlite3.Connection) -> None:
    """Additive column migrations for databases created before a feature.

    Safe to run on every init: each ALTER is guarded by the live column list.
    """
    wanted = {
        "source_health": [
            ("fail_streak", "INTEGER DEFAULT 0"),
            ("blocked_until", "TEXT"),
            ("last_skip", "TEXT"),
            ("skip_reason", "TEXT"),
        ],
    }
    for table, cols in wanted.items():
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if not have:
            continue
        for name, decl in cols:
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    # JobSpy health used to be one row for all sites. Rate limiting is
    # per-site, so the legacy row becomes the Indeed one (the only site the
    # default cadence ever used) instead of lingering as stale state.
    rows = {r["source"] for r in con.execute("SELECT source FROM source_health")}
    if "jobspy" in rows and "jobspy:indeed" not in rows:
        con.execute("UPDATE source_health SET source='jobspy:indeed' "
                    "WHERE source='jobspy'")
    elif "jobspy" in rows:
        con.execute("DELETE FROM source_health WHERE source='jobspy'")


def init(path: Path | None = None) -> sqlite3.Connection:
    con = connect(path)
    con.executescript(SCHEMA)
    _migrate(con)
    con.commit()
    return con


def upsert_job(con: sqlite3.Connection, row: dict) -> bool:
    """Insert or refresh a job. Returns True when this is a first sighting."""
    ts = now()
    cur = con.execute("SELECT id FROM jobs WHERE id = ?", (row["id"],))
    exists = cur.fetchone() is not None
    if exists:
        con.execute(
            """UPDATE jobs SET last_seen=?, fit=?, why=?, lang_flags=?,
                   location=COALESCE(NULLIF(?,''), location),
                   url=COALESCE(NULLIF(?,''), url),
                   salary_min=COALESCE(?, salary_min),
                   salary_max=COALESCE(?, salary_max),
                   date_posted=COALESCE(NULLIF(?,''), date_posted)
               WHERE id=?""",
            (ts, row["fit"], row["why"], row["lang_flags"], row["location"],
             row["url"], row["salary_min"], row["salary_max"],
             row["date_posted"], row["id"]),
        )
        return False
    cols = ["id", "title", "company", "location", "is_remote", "date_posted",
            "salary_min", "salary_max", "currency", "site", "url",
            "search_term", "description", "fit", "why", "lang_flags"]
    con.execute(
        f"INSERT INTO jobs ({','.join(cols)}, first_seen, last_seen, status, status_updated) "
        f"VALUES ({','.join('?' * len(cols))}, ?, ?, 'new', ?)",
        [row.get(c) for c in cols] + [ts, ts, ts],
    )
    return True


def set_status(con: sqlite3.Connection, job_id: str, status: str,
               note: str = "") -> None:
    cur = con.execute("SELECT status FROM jobs WHERE id=?", (job_id,))
    hit = cur.fetchone()
    if not hit:
        raise KeyError(f"no job {job_id!r}")
    ts = now()
    con.execute("UPDATE jobs SET status=?, status_updated=? WHERE id=?",
                (status, ts, job_id))
    con.execute("INSERT INTO job_events (job_id, at, from_status, to_status, note) "
                "VALUES (?,?,?,?,?)", (job_id, ts, hit["status"], status, note))
    con.commit()


def log_scan(con: sqlite3.Connection, started: str, lookback: int,
             sources: list[str], raw: int, kept: int, new: int,
             errors: list[str]) -> int:
    cur = con.execute(
        "INSERT INTO scans (started_at, finished_at, lookback_hours, sources, "
        "raw_rows, kept_rows, new_rows, errors) VALUES (?,?,?,?,?,?,?,?)",
        (started, now(), lookback, ",".join(sources), raw, kept, new,
         json.dumps(errors)),
    )
    con.commit()
    return cur.lastrowid


def record_source(con: sqlite3.Connection, source: str, rows: int,
                  error: str = "") -> None:
    """Record an attempt. A clean run clears any rate-limit backoff."""
    ts = now()
    con.execute(
        """INSERT INTO source_health (source, last_attempt, last_ok, last_rows, last_error)
           VALUES (?,?,?,?,?)
           ON CONFLICT(source) DO UPDATE SET
             last_attempt=excluded.last_attempt,
             last_ok=CASE WHEN excluded.last_error='' THEN excluded.last_attempt ELSE source_health.last_ok END,
             last_rows=excluded.last_rows,
             last_error=excluded.last_error""",
        (source, ts, ts if not error else None, rows, error),
    )
    if not error:
        # A clean run clears a BLOCK. It deliberately does not clear
        # skip_reason: a budget stop records a reason and then falls through to
        # here, and wiping it would erase the explanation the dashboard shows.
        # skip_reason is paired with last_skip, so its age is always visible.
        con.execute(
            "UPDATE source_health SET fail_streak=0, blocked_until=NULL "
            "WHERE source=?", (source,))
    con.commit()


def source_fail_streak(con: sqlite3.Connection, source: str) -> int:
    row = con.execute("SELECT fail_streak FROM source_health WHERE source=?",
                      (source,)).fetchone()
    return (row["fail_streak"] or 0) if row else 0


def record_rate_limit(con: sqlite3.Connection, source: str, error: str,
                      hours: int) -> tuple[int, str]:
    """Mark a source as throttled and park it for `hours`.

    Returns (new_streak, blocked_until_iso) so the caller can report it.
    """
    ts = now()
    streak = source_fail_streak(con, source) + 1
    until = (dt.datetime.now() + dt.timedelta(hours=hours)).isoformat(
        timespec="seconds")
    con.execute(
        """INSERT INTO source_health (source, last_attempt, last_rows, last_error,
                                      fail_streak, blocked_until)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(source) DO UPDATE SET
             last_attempt=excluded.last_attempt,
             last_rows=excluded.last_rows,
             last_error=excluded.last_error,
             fail_streak=excluded.fail_streak,
             blocked_until=excluded.blocked_until""",
        (source, ts, 0, error[:400], streak, until),
    )
    con.commit()
    return streak, until


def record_source_skip(con: sqlite3.Connection, source: str,
                       reason: str) -> None:
    """A deliberate skip. Deliberately does NOT touch last_attempt, so a skip
    never postpones the min-interval window it is enforcing."""
    con.execute(
        """INSERT INTO source_health (source, last_rows, last_error, last_skip, skip_reason)
           VALUES (?,?,?,?,?)
           ON CONFLICT(source) DO UPDATE SET
             last_skip=excluded.last_skip,
             skip_reason=excluded.skip_reason""",
        (source, 0, "", now(), reason[:400]),
    )
    con.commit()


def record_application(con: sqlite3.Connection, job_id: str, channel: str,
                       cv_variant: str = "", letter_path: str = "",
                       brief_path: str = "", notes: str = "") -> int:
    cur = con.execute(
        "INSERT INTO applications (job_id, applied_at, channel, cv_variant, "
        "letter_path, brief_path, notes) VALUES (?,?,?,?,?,?,?)",
        (job_id, now(), channel, cv_variant, letter_path, brief_path, notes),
    )
    con.commit()
    return cur.lastrowid


def activity_metrics(con: sqlite3.Connection) -> dict[str, int]:
    """Dashboard success metrics, deliberately excluding parked pipeline states."""
    counts = {r["status"]: r["n"] for r in con.execute(
        "SELECT status, COUNT(*) AS n FROM jobs WHERE status IN ('new','applied') GROUP BY status")}
    new = counts.get("new", 0)
    applied = counts.get("applied", 0)
    return {"new": new, "applied": applied, "total": new + applied}


def stats(con: sqlite3.Connection) -> dict:
    g = lambda q, *a: con.execute(q, a).fetchall()
    one = lambda q, *a: (con.execute(q, a).fetchone() or [0])[0]
    return {
        "total": one("SELECT COUNT(*) FROM jobs"),
        "by_status": {r["status"]: r["n"] for r in
                      g("SELECT status, COUNT(*) n FROM jobs GROUP BY status")},
        "last_scan": con.execute(
            "SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone(),
        "scans": one("SELECT COUNT(*) FROM scans"),
        "applications": one("SELECT COUNT(*) FROM applications"),
        "sources": g("SELECT * FROM source_health ORDER BY source"),
        "flagged": one("SELECT COUNT(*) FROM jobs WHERE lang_flags != ''"),
    }
