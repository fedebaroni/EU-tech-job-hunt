"""Request budget for sources that must stay inside human-like volume.

LinkedIn only, by design: it is the one source whose terms make our access a
problem and whose blocks escalate. Everything else (boards, employer ATS JSON)
is unbudgeted.

The ledger is one row per HTTP request, so the number shown on the dashboard is
the number that actually left the machine, not an estimate derived from queries.

Windows are ROLLING, not calendar. A calendar reset lets six requests at 23:59
be followed by six more at 00:01, which is exactly the burst the budget exists
to prevent. The trade-off is that "renews" is not a single daily time: it is the
moment the oldest request in the window ages out, which `state()` reports.

Three independent gates, all of which must pass:
  1. daily  cap   rolling 24h
  2. weekly cap   rolling 168h
  3. hours  window local clock, so we never crawl at 03:00
Plus jittered spacing between requests, because a fixed interval is itself a
fingerprint.
"""
from __future__ import annotations

import datetime as dt
import random
import time

DEFAULTS = {
    "per_day_requests": 6,
    "per_week_requests": 30,
    "hours_window": [8, 22],      # inclusive start, exclusive end, local time
    "spacing_seconds": [30, 90],  # random range between consecutive requests
}

SOURCE = "jobspy:linkedin"


def policy(profile: dict, source_key: str = "linkedin") -> dict:
    """Budget policy for a source: profile.yaml rate_limits overrides DEFAULTS."""
    pol = dict(DEFAULTS)
    configured = ((profile or {}).get("rate_limits") or {}).get(source_key) or {}
    for key in DEFAULTS:
        if key in configured:
            pol[key] = configured[key]
    return pol


def _since(con, source: str, hours: float, now: dt.datetime) -> list[dt.datetime]:
    """Request timestamps for a source inside the trailing window, oldest first."""
    cutoff = (now - dt.timedelta(hours=hours)).isoformat(timespec="seconds")
    try:
        rows = con.execute(
            "SELECT at FROM source_requests WHERE source=? AND at >= ? ORDER BY at",
            (source, cutoff)).fetchall()
    except Exception:
        return []            # table missing: never block a scan on bookkeeping
    out = []
    for r in rows:
        try:
            out.append(dt.datetime.fromisoformat(r[0]))
        except (ValueError, TypeError):
            continue
    return out


def spend(con, source: str = SOURCE, note: str = "") -> None:
    """Record one real HTTP request. Call this at the request, not per query."""
    con.execute(
        "INSERT INTO source_requests (source, at, note) VALUES (?,?,?)",
        (source, dt.datetime.now().isoformat(timespec="seconds"), note[:200]))
    con.commit()


def in_hours(pol: dict, now: dt.datetime) -> bool:
    start, end = pol.get("hours_window") or DEFAULTS["hours_window"]
    return start <= now.hour < end


def next_hours_open(pol: dict, now: dt.datetime) -> dt.datetime:
    """The next moment the hours window opens."""
    start, end = pol.get("hours_window") or DEFAULTS["hours_window"]
    today = now.replace(hour=start, minute=0, second=0, microsecond=0)
    if now.hour < start:
        return today
    return today + dt.timedelta(days=1)


def state(con, pol: dict, source: str = SOURCE,
          now: dt.datetime | None = None) -> dict:
    """Everything the CLI and the dashboard need to render the budget."""
    now = now or dt.datetime.now()
    day = _since(con, source, 24, now)
    week = _since(con, source, 168, now)
    day_cap = int(pol["per_day_requests"])
    week_cap = int(pol["per_week_requests"])

    day_left = max(0, day_cap - len(day))
    week_left = max(0, week_cap - len(week))

    # With a rolling window the budget "renews" one slot at a time: the oldest
    # request in the window ages out and frees exactly one.
    def frees_at(stamps: list[dt.datetime], hours: int) -> dt.datetime | None:
        return (stamps[0] + dt.timedelta(hours=hours)) if stamps else None

    day_renews = frees_at(day, 24)
    week_renews = frees_at(week, 168)

    if not day_left:
        blocker, renews = "daily cap reached", day_renews
    elif not week_left:
        blocker, renews = "weekly cap reached", week_renews
    elif not in_hours(pol, now):
        blocker, renews = "outside hours window", next_hours_open(pol, now)
    else:
        blocker, renews = None, day_renews

    return {
        "source": source,
        "day_used": len(day), "day_cap": day_cap, "day_left": day_left,
        "week_used": len(week), "week_cap": week_cap, "week_left": week_left,
        "day_renews": day_renews, "week_renews": week_renews,
        "in_hours": in_hours(pol, now),
        "hours_window": pol.get("hours_window") or DEFAULTS["hours_window"],
        "blocker": blocker, "renews": renews,
        "spendable": blocker is None,
        "last_request": week[-1] if week else None,
    }


def check(con, pol: dict, source: str = SOURCE,
          now: dt.datetime | None = None) -> tuple[bool, str]:
    """May we send one more request right now? (allowed, human reason)."""
    st = state(con, pol, source, now)
    if st["spendable"]:
        return True, ""
    when = st["renews"]
    suffix = f", next slot {when.strftime('%d %b %H:%M')}" if when else ""
    if st["blocker"] == "daily cap reached":
        return False, (f"daily budget spent ({st['day_used']}/{st['day_cap']} "
                       f"requests in 24h){suffix}")
    if st["blocker"] == "weekly cap reached":
        return False, (f"weekly budget spent ({st['week_used']}/{st['week_cap']} "
                       f"requests in 7d){suffix}")
    start, end = st["hours_window"]
    return False, (f"outside the {start:02d}:00-{end:02d}:00 window"
                   f"{suffix}")


def pace(pol: dict, first: bool = False, sleeper=time.sleep) -> float:
    """Jittered gap between consecutive requests. Returns the seconds waited."""
    if first:
        return 0.0
    lo, hi = pol.get("spacing_seconds") or DEFAULTS["spacing_seconds"]
    gap = random.uniform(float(lo), float(hi))
    sleeper(gap)
    return gap
