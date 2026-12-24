"""Budget ledger tests. Run: ./.venv/bin/python test_budget.py

Throwaway DBs in TMPDIR. No network, no LinkedIn.
"""
from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path

import budget
import db

POL = {
    "per_day_requests": 6,
    "per_week_requests": 30,
    "hours_window": [8, 22],
    "spacing_seconds": [30, 90],
}

ok = fail = 0


def check(label, got, want):
    global ok, fail
    if got == want:
        ok += 1
        print(f"  pass  {label}")
    else:
        fail += 1
        print(f"  FAIL  {label}\n        got  {got!r}\n        want {want!r}")


def fresh():
    return db.init(Path(tempfile.mkdtemp(prefix="jh_bud_")) / "t.db")


def at(con, when, n=1):
    for _ in range(n):
        con.execute("INSERT INTO source_requests (source, at, note) VALUES (?,?,?)",
                    (budget.SOURCE, when.isoformat(timespec="seconds"), "test"))
    con.commit()


NOON = dt.datetime(2026, 11, 30, 12, 0, 0)

print("policy")
check("profile overrides defaults",
      budget.policy({"rate_limits": {"linkedin": {"per_day_requests": 4}}})["per_day_requests"], 4)
check("missing keys fall back",
      budget.policy({})["per_week_requests"], budget.DEFAULTS["per_week_requests"])

print("\nempty ledger")
con = fresh()
st = budget.state(con, POL, now=NOON)
check("nothing spent", (st["day_used"], st["week_used"]), (0, 0))
check("full day budget", st["day_left"], 6)
check("spendable", st["spendable"], True)
check("no blocker", st["blocker"], None)
check("check() allows", budget.check(con, POL, now=NOON)[0], True)

print("\nspending counts real requests")
con = fresh()
for i in range(4):
    budget.spend(con)
st = budget.state(con, {**POL, "hours_window": [0, 24]})
check("4 spent", st["day_used"], 4)
check("2 left", st["day_left"], 2)
check("still spendable", st["spendable"], True)

print("\ndaily ceiling refuses")
con = fresh()
at(con, NOON - dt.timedelta(hours=1), 6)
allowed, reason = budget.check(con, POL, now=NOON)
check("refused at cap", allowed, False)
check("reason names the cap", "daily budget spent (6/6" in reason, True)
check("reason gives next slot", "next slot" in reason, True)
st = budget.state(con, POL, now=NOON)
check("blocker set", st["blocker"], "daily cap reached")

print("\nrolling window, not calendar day")
con = fresh()
# 6 spent late on the 29th. A calendar reset would free all six at 00:01.
# Times stay inside the hours window so this tests the cap gate, not the clock.
at(con, dt.datetime(2026, 11, 29, 21, 0), 6)
check("still refused the next morning (12h later)",
      budget.check(con, POL, now=dt.datetime(2026, 11, 30, 9, 0))[0], False)
check("frees only after a full 24h",
      budget.check(con, POL, now=dt.datetime(2026, 11, 30, 21, 0, 30))[0], True)

print("\none slot frees at a time")
con = fresh()
at(con, NOON - dt.timedelta(hours=23, minutes=30))        # ages out in 30 min
at(con, NOON - dt.timedelta(hours=2), 5)
st = budget.state(con, POL, now=NOON)
check("at cap now", st["day_left"], 0)
check("renews at the oldest + 24h",
      st["day_renews"], NOON - dt.timedelta(hours=23, minutes=30) + dt.timedelta(hours=24))
check("one slot later it is spendable",
      budget.check(con, POL, now=NOON + dt.timedelta(minutes=31))[0], True)

print("\nweekly ceiling independent of daily")
con = fresh()
for d in range(2, 8):              # 5/day on days 2..7 back = 30 in the week,
    at(con, NOON - dt.timedelta(days=d), 5)   # and nothing inside the last 24h
st = budget.state(con, POL, now=NOON)
check("day window clear", st["day_used"], 0)
check("week window full", st["week_used"], 30)
allowed, reason = budget.check(con, POL, now=NOON)
check("weekly cap refuses even with daily free", allowed, False)
check("reason names the week", "weekly budget spent (30/30" in reason, True)

print("\nhours window")
con = fresh()
check("03:00 refused", budget.check(con, POL, now=NOON.replace(hour=3))[0], False)
check("07:59 refused", budget.check(con, POL, now=NOON.replace(hour=7, minute=59))[0], False)
check("08:00 allowed", budget.check(con, POL, now=NOON.replace(hour=8))[0], True)
check("21:59 allowed", budget.check(con, POL, now=NOON.replace(hour=21, minute=59))[0], True)
check("22:00 refused", budget.check(con, POL, now=NOON.replace(hour=22))[0], False)
_, reason = budget.check(con, POL, now=NOON.replace(hour=3))
check("reason names the window", "outside the 08:00-22:00 window" in reason, True)
check("next open is 08:00 today",
      budget.next_hours_open(POL, NOON.replace(hour=3)), NOON.replace(hour=8))
check("next open after 22:00 is tomorrow",
      budget.next_hours_open(POL, NOON.replace(hour=23)),
      NOON.replace(hour=8) + dt.timedelta(days=1))

print("\npacing is jittered, never constant")
gaps = []
budget.pace(POL, first=True, sleeper=gaps.append)
check("first request does not wait", gaps, [])
for _ in range(12):
    budget.pace(POL, sleeper=gaps.append)
check("12 gaps recorded", len(gaps), 12)
check("all inside the range", all(30 <= g <= 90 for g in gaps), True)
check("not a fixed interval", len(set(round(g, 3) for g in gaps)) > 1, True)

print("\ndegrades safely without the table")
con = db.connect(Path(tempfile.mkdtemp(prefix="jh_bud_")) / "bare.db")
check("missing table never blocks a scan",
      budget.check(con, POL, now=NOON)[0], True)

print("\nledger is auditable")
con = fresh()
budget.spend(con, note="senior product manager@Netherlands p1")
row = con.execute("SELECT source, note FROM source_requests").fetchone()
check("source recorded", row[0], "jobspy:linkedin")
check("note recorded", row[1], "senior product manager@Netherlands p1")

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)
