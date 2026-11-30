"""Per-source rate-limit awareness.

Why this exists: a casual `jh.py scan` fans the same 8 profile queries across
every configured JobSpy site. On LinkedIn that is 8 requests back to back from
one residential IP, which is exactly the shape that earns a 429 and then a
longer silent block. Indeed tolerates more but not unlimited.

So every source carries three pieces of state in `source_health`:

  min_interval_hours   do not touch this source again until this much time has
                       passed since the last attempt (the "casual scan" guard)
  blocked_until        a 429 was seen, back off until this timestamp
  fail_streak          how many consecutive rate-limit hits, drives the backoff

The policy lives in profile.yaml under `rate_limits` so it can be tuned without
touching code. Anything not named there falls back to DEFAULTS below.

Nothing here ever raises on a missing table or column: a cooldown check that
fails must degrade to "allowed", never break a scan.
"""
from __future__ import annotations

import datetime as dt
import re
import time

# Conservative defaults. "unknown" applies to any source with no entry.
DEFAULTS: dict[str, dict] = {
    "linkedin": {
        "min_interval_hours": 24,
        "request_spacing_seconds": 20,
        "backoff_hours": [6, 12, 24, 48],
        "max_backoff_hours": 72,
    },
    "indeed": {
        "min_interval_hours": 0,
        "request_spacing_seconds": 4,
        "backoff_hours": [1, 3, 6, 12],
        "max_backoff_hours": 24,
    },
    "unknown": {
        "min_interval_hours": 0,
        "request_spacing_seconds": 0,
        "backoff_hours": [1, 3, 6],
        "max_backoff_hours": 12,
    },
}

# Signals that mean "you are being throttled", not "the query found nothing".
_RATE_LIMIT_PATTERNS = [
    r"\b429\b",
    r"too many requests",
    r"rate[\s_-]?limit",
    r"ratelimit",
    r"throttl",
    r"temporarily blocked",
    r"try again later",
]
_RATE_LIMIT_RX = re.compile("|".join(_RATE_LIMIT_PATTERNS), re.I)

TS_FMT = "%Y-%m-%dT%H:%M:%S"


def policy(profile: dict, source: str) -> dict:
    """Effective policy for a source: profile.yaml overrides DEFAULTS."""
    base = dict(DEFAULTS.get(source.lower(), DEFAULTS["unknown"]))
    configured = (profile or {}).get("rate_limits") or {}
    base.update(configured.get(source.lower()) or {})
    return base


def is_rate_limited(text: str) -> bool:
    """True when an error string looks like throttling rather than a real bug."""
    return bool(text and _RATE_LIMIT_RX.search(str(text)))


def _parse(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(str(ts))
    except (ValueError, TypeError):
        return None


def _fmt_delta(delta: dt.timedelta) -> str:
    secs = max(0, int(delta.total_seconds()))
    hours, rem = divmod(secs, 3600)
    mins = rem // 60
    if hours and mins:
        return f"{hours}h{mins:02d}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def backoff_hours(pol: dict, streak: int) -> int:
    """Backoff for the Nth consecutive rate-limit hit (streak is 1-based)."""
    ladder = pol.get("backoff_hours") or [1]
    idx = min(max(streak, 1), len(ladder)) - 1
    return int(min(ladder[idx], pol.get("max_backoff_hours", ladder[-1])))


def check(con, source: str, pol: dict, now: dt.datetime | None = None,
          force: bool = False) -> tuple[bool, str]:
    """May we call this source right now?

    Returns (allowed, reason). `reason` is always human-readable and is what
    gets printed and stored, so it has to say *why* and *until when*.
    """
    now = now or dt.datetime.now()
    try:
        row = con.execute(
            "SELECT last_attempt, blocked_until, fail_streak FROM source_health "
            "WHERE source=?", (source,)).fetchone()
    except Exception:
        return True, ""          # schema not migrated yet, never block a scan
    if row is None:
        return True, ""

    keys = row.keys() if hasattr(row, "keys") else []
    blocked_until = _parse(row["blocked_until"] if "blocked_until" in keys else None)
    streak = (row["fail_streak"] if "fail_streak" in keys else 0) or 0

    if blocked_until and blocked_until > now:
        if force:
            return True, (f"override: {source} is in 429 backoff for another "
                          f"{_fmt_delta(blocked_until - now)}")
        return False, (f"rate-limit backoff after {streak} hit(s), "
                       f"{_fmt_delta(blocked_until - now)} left "
                       f"(until {blocked_until.strftime('%H:%M')})")

    min_interval = float(pol.get("min_interval_hours") or 0)
    last = _parse(row["last_attempt"] if "last_attempt" in keys else None)
    if min_interval and last:
        ready = last + dt.timedelta(hours=min_interval)
        if ready > now:
            if force:
                return True, (f"override: {source} min interval "
                              f"{min_interval:g}h not yet elapsed")
            return False, (f"min interval {min_interval:g}h not elapsed, "
                           f"{_fmt_delta(ready - now)} left "
                           f"(last attempt {last.strftime('%d %b %H:%M')})")
    return True, ""


def space_requests(pol: dict, first: bool = False) -> None:
    """Sleep between consecutive requests to the same source."""
    if first:
        return
    gap = float(pol.get("request_spacing_seconds") or 0)
    if gap > 0:
        time.sleep(gap)


def describe(con, source: str, pol: dict, now: dt.datetime | None = None) -> str:
    """One-line cooldown state for status output and the dashboard."""
    allowed, reason = check(con, source, pol, now=now)
    if allowed:
        return "ready"
    return reason
