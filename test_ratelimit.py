"""Rate-limit guard tests. Run: ./.venv/bin/python test_ratelimit.py

Uses a throwaway DB in TMPDIR, never job_hunt.db.
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
from pathlib import Path

import db
import ratelimit

PROFILE = {
    "rate_limits": {
        "linkedin": {"min_interval_hours": 24, "request_spacing_seconds": 0,
                     "backoff_hours": [6, 12, 24, 48], "max_backoff_hours": 72},
        "indeed": {"min_interval_hours": 0, "request_spacing_seconds": 0,
                   "backoff_hours": [1, 3, 6, 12], "max_backoff_hours": 24},
    }
}

ok = 0
fail = 0


def check(label: str, got, want) -> None:
    global ok, fail
    if got == want:
        ok += 1
        print(f"  pass  {label}")
    else:
        fail += 1
        print(f"  FAIL  {label}\n        got  {got!r}\n        want {want!r}")


def fresh():
    path = Path(tempfile.mkdtemp(prefix="jh_rl_")) / "t.db"
    return db.init(path)


print("classifying errors")
for text, want in [
    ("Exception: 429 Client Error: Too Many Requests", True),
    ("LinkedIn rate limit exceeded", True),
    ("TooManyRequests: please try again later", True),
    ("requests.exceptions.ConnectionError: DNS failure", False),
    ("KeyError: 'description'", False),
    ("", False),
]:
    check(f"is_rate_limited({text[:34]!r})", ratelimit.is_rate_limited(text), want)

print("\nbackoff ladder (linkedin)")
pol_li = ratelimit.policy(PROFILE, "linkedin")
for streak, want in [(1, 6), (2, 12), (3, 24), (4, 48), (5, 48), (99, 48)]:
    check(f"streak {streak}", ratelimit.backoff_hours(pol_li, streak), want)

print("\npolicy resolution")
check("linkedin min_interval", pol_li["min_interval_hours"], 24)
check("indeed min_interval",
      ratelimit.policy(PROFILE, "indeed")["min_interval_hours"], 0)
check("unknown source falls back",
      ratelimit.policy(PROFILE, "glassdoor")["min_interval_hours"],
      ratelimit.DEFAULTS["unknown"]["min_interval_hours"])
check("empty profile falls back to DEFAULTS",
      ratelimit.policy({}, "linkedin")["min_interval_hours"], 24)

print("\nmin-interval guard")
con = fresh()
check("unseen source is allowed",
      ratelimit.check(con, "jobspy:linkedin", pol_li)[0], True)
db.record_source(con, "jobspy:linkedin", 12, "")
allowed, reason = ratelimit.check(con, "jobspy:linkedin", pol_li)
check("blocked right after a successful run", allowed, False)
check("reason names the interval", "min interval 24h not elapsed" in reason, True)
check("reason reports time left", "left" in reason, True)
check("indeed unaffected by its 0h interval",
      ratelimit.check(con, "jobspy:indeed",
                      ratelimit.policy(PROFILE, "indeed"))[0], True)
allowed, reason = ratelimit.check(con, "jobspy:linkedin", pol_li, force=True)
check("force overrides the interval", allowed, True)
check("force says so", reason.startswith("override:"), True)
allowed, _ = ratelimit.check(con, "jobspy:linkedin", pol_li,
                             now=dt.datetime.now() + dt.timedelta(hours=25))
check("allowed again once 25h have passed", allowed, True)

print("\n429 backoff")
con = fresh()
streak, until = db.record_rate_limit(con, "jobspy:linkedin", "429 too many", 6)
check("first hit sets streak 1", streak, 1)
allowed, reason = ratelimit.check(con, "jobspy:linkedin", pol_li)
check("blocked after a 429", allowed, False)
check("reason mentions backoff", "rate-limit backoff" in reason, True)
check("backoff until ~6h out",
      5.9 < (dt.datetime.fromisoformat(until) - dt.datetime.now()).total_seconds() / 3600 < 6.1,
      True)
streak2, until2 = db.record_rate_limit(con, "jobspy:linkedin", "429 again", 12)
check("second hit increments streak", streak2, 2)
check("second backoff is longer",
      dt.datetime.fromisoformat(until2) > dt.datetime.fromisoformat(until), True)
# The two guards stack: once the 429 backoff expires the min-interval rule
# still applies, so the effective wait is whichever is longer. For LinkedIn
# that is the 24h interval, not the 6h first backoff. This is deliberate.
allowed, reason = ratelimit.check(
    con, "jobspy:linkedin", pol_li,
    now=dt.datetime.fromisoformat(until2) + dt.timedelta(minutes=1))
check("backoff expiry alone does not reopen the source", allowed, False)
check("min interval is what still holds it", "min interval" in reason, True)
allowed, _ = ratelimit.check(
    con, "jobspy:linkedin", pol_li,
    now=dt.datetime.fromisoformat(until2) + dt.timedelta(hours=24))
check("allowed once both guards are satisfied", allowed, True)

print("\na clean run clears the block")
db.record_source(con, "jobspy:linkedin", 7, "")
row = con.execute("SELECT fail_streak, blocked_until FROM source_health "
                  "WHERE source='jobspy:linkedin'").fetchone()
check("fail_streak reset", row["fail_streak"], 0)
check("blocked_until cleared", row["blocked_until"], None)

print("\na skip must not postpone its own window")
con = fresh()
db.record_source(con, "jobspy:linkedin", 5, "")
before = con.execute("SELECT last_attempt FROM source_health "
                     "WHERE source='jobspy:linkedin'").fetchone()["last_attempt"]
db.record_source_skip(con, "jobspy:linkedin", "min interval 24h not elapsed")
after = con.execute("SELECT last_attempt, skip_reason FROM source_health "
                    "WHERE source='jobspy:linkedin'").fetchone()
check("last_attempt untouched by a skip", after["last_attempt"], before)
check("skip reason stored", "min interval" in after["skip_reason"], True)

print("\nskipping an unseen source still records it")
con = fresh()
db.record_source_skip(con, "jobspy:glassdoor", "cooling down")
row = con.execute("SELECT * FROM source_health WHERE source='jobspy:glassdoor'").fetchone()
check("row created", row is not None, True)
check("no last_attempt invented", row["last_attempt"], None)

print("\nlegacy jobspy row migration")
path = Path(tempfile.mkdtemp(prefix="jh_rl_")) / "legacy.db"
con = db.connect(path)
con.executescript("""CREATE TABLE source_health (
    source TEXT PRIMARY KEY, last_attempt TEXT, last_ok TEXT,
    last_rows INTEGER, last_error TEXT);""")
con.execute("INSERT INTO source_health VALUES ('jobspy','2026-11-29T18:00:00',"
            "'2026-11-29T18:00:00',43,'')")
con.commit()
con.close()
con = db.init(path)
rows = {r["source"]: r for r in con.execute("SELECT * FROM source_health")}
check("legacy row renamed to jobspy:indeed", sorted(rows), ["jobspy:indeed"])
check("its history survived", rows["jobspy:indeed"]["last_rows"], 43)
check("new columns exist", rows["jobspy:indeed"]["fail_streak"], 0)
con = db.init(path)   # idempotent
check("second init is a no-op",
      sorted(r["source"] for r in con.execute("SELECT source FROM source_health")),
      ["jobspy:indeed"])

print("\ndegrades safely without the migration")
path2 = Path(tempfile.mkdtemp(prefix="jh_rl_")) / "old.db"
con2 = db.connect(path2)
con2.executescript("CREATE TABLE source_health (source TEXT PRIMARY KEY, "
                   "last_attempt TEXT, last_ok TEXT, last_rows INTEGER, last_error TEXT);")
con2.execute("INSERT INTO source_health VALUES ('jobspy:linkedin','2026-11-29T18:00:00',"
             "'2026-11-29T18:00:00',5,'')")
con2.commit()
check("missing columns never block a scan",
      ratelimit.check(con2, "jobspy:linkedin", pol_li)[0], True)

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)
