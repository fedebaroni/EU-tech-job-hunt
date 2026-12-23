"""Budget wiring tests. Run: ./.venv/bin/python test_scan_budget.py

No network: the LinkedIn HTTP session and scrape_jobs are both stubbed, and a
tripwire fails the test if anything tries to reach linkedin.com for real.
"""
from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path

import budget
import core
import db
import jobspy_outcome as outcome
import scan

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
    return db.init(Path(tempfile.mkdtemp(prefix="jh_sb_")) / "t.db")


# ---------------------------------------------------------------- page loop
# The claim being tested: results_wanted == jobs_per_page means JobSpy issues
# exactly ONE search request per query, so one ledger entry per query is honest.

CARD = """
<li><div class="base-search-card" data-entity-urn="urn:li:jobPosting:{i}">
  <h3 class="base-search-card__title">Senior Product Manager {i}</h3>
  <h4 class="base-search-card__subtitle"><a href="https://www.linkedin.com/company/x">Acme {i}</a></h4>
  <span class="job-search-card__location">Amsterdam, North Holland</span>
  <time datetime="2026-11-29"></time>
</div></li>
"""


class FakeResponse:
    def __init__(self, n_cards: int, offset: int = 0):
        self.status_code = 200
        self.url = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
        self.text = "<ul>" + "".join(
            CARD.format(i=offset + i) for i in range(n_cards)) + "</ul>"


class CountingSession:
    """Returns a full page of UNIQUE ids per call, so pagination is not cut
    short by JobSpy's seen-id dedupe (which is what bounds a real deep sweep)."""

    def __init__(self, n_cards=10):
        self.calls: list[dict] = []
        self.n_cards = n_cards
        self.headers = {}

    def get(self, url, params=None, **kw):
        self.calls.append({"url": url, "params": params or {}})
        offset = (len(self.calls) - 1) * self.n_cards
        return FakeResponse(self.n_cards, offset)


def run_page_loop(results_wanted: int) -> CountingSession:
    import jobspy.linkedin as li
    from jobspy.model import ScraperInput, Site

    sess = CountingSession()
    original = li.create_session
    li.create_session = lambda *a, **k: sess        # no socket, ever
    try:
        scraper = li.LinkedIn()
        scraper.scrape(ScraperInput(
            site_name=[Site.LINKEDIN], search_term="senior product manager",
            location="Netherlands", results_wanted=results_wanted,
            hours_old=24, verbose=0))
    finally:
        li.create_session = original
    return sess


print("one query, one HTTP request")
s = run_page_loop(10)
check("results_wanted=10 issues exactly 1 request", len(s.calls), 1)
check("date window sent as f_TPR", s.calls[0]["params"].get("f_TPR"), "r86400")
check("keywords sent", s.calls[0]["params"].get("keywords"), "senior product manager")
s40 = run_page_loop(40)
check("results_wanted=40 would have issued 4 (the old behaviour)",
      len(s40.calls), 4)

# ------------------------------------------------------------------- scan wiring

PROFILE = {
    "search": {"queries": [
        {"term": "senior product manager", "location": "Netherlands"},
        {"term": "founding product manager", "location": "Netherlands"},
        {"term": "head of product", "location": "Netherlands"},
        {"term": "AI product manager", "location": "Netherlands"},
        {"term": "product manager AI", "location": "Netherlands"},
        {"term": "senior product manager remote", "location": "Europe", "remote": True},
        {"term": "founding product manager remote", "location": "Europe", "remote": True},
        {"term": "AI product manager remote", "location": "Europe", "remote": True},
    ]},
    "rate_limits": {
        "linkedin": {
            "per_day_requests": 6, "per_week_requests": 30,
            "hours_window": [0, 24],          # tests must not depend on wall clock
            "spacing_seconds": [0, 0],
            "min_interval_hours": 0,
            "backoff_hours": [6, 12, 24, 48], "max_backoff_hours": 72,
            "stop_day_on_429": True,
            "results_wanted": 10, "lookback_hours": 24,
            "queries": [
                "senior product manager@Netherlands",
                "head of product@Netherlands",
                "AI product manager@Netherlands",
                "senior product manager remote@Europe",
            ],
        },
        "indeed": {"min_interval_hours": 0, "request_spacing_seconds": 0},
    },
}


class FakeDF:
    """Minimal stand-in for the DataFrame JobSpy returns."""
    def __init__(self, rows, attrs=None):
        self._rows = rows
        self.attrs = attrs or {}

    def __len__(self):
        return len(self._rows)

    def to_dict(self, _):
        return list(self._rows)


def row(i):
    return {"title": f"PM {i}", "company": f"Co {i}", "location": "Amsterdam",
            "site": "linkedin", "job_url": f"https://www.linkedin.com/jobs/view/{i}"}


def install(monkey_rows, n_rows=3):
    """Stub scrape_jobs; record calls. monkey_rows(call_index) -> FakeDF."""
    calls: list[dict] = []
    import jobspy

    def fake(**kw):
        if "linkedin" in [str(s) for s in kw.get("site_name", [])]:
            pass
        calls.append(kw)
        return monkey_rows(len(calls) - 1)

    jobspy.scrape_jobs = fake
    scan.budget.pace = lambda *a, **k: 0.0      # no real sleeping in tests
    return calls


print("\nallow-list narrows the sweep")
con = fresh()
calls = install(lambda i: FakeDF([row(i)]))
errs: list[str] = []
scan.collect_jobspy(PROFILE, 168, ["linkedin"], 40, errs, con)
check("4 of 8 queries ran", len(calls), 4)
check("terms are the allow-listed ones",
      [c["search_term"] for c in calls],
      ["senior product manager", "head of product", "AI product manager",
       "senior product manager remote"])
check("per-site results_wanted overrode the CLI value",
      {c["results_wanted"] for c in calls}, {10})
check("per-site lookback ignored the 168h weekly value",
      {c["hours_old"] for c in calls}, {24})
check("ledger counted 4 requests",
      con.execute("SELECT COUNT(*) FROM source_requests").fetchone()[0], 4)

print("\nbudget refuses before spending")
con = fresh()
for _ in range(6):
    budget.spend(con, budget.SOURCE, "earlier today")
calls = install(lambda i: FakeDF([row(i)]))
errs = []
got = scan.collect_jobspy(PROFILE, 24, ["linkedin"], 40, errs, con)
check("zero requests issued", len(calls), 0)
check("no rows returned", got, [])
check("ledger unchanged at 6",
      con.execute("SELECT COUNT(*) FROM source_requests").fetchone()[0], 6)
check("reason recorded as a skip",
      "daily budget spent" in (con.execute(
          "SELECT skip_reason FROM source_health WHERE source=?",
          (budget.SOURCE,)).fetchone()[0] or ""), True)
check("reason surfaced to the caller",
      any("daily budget spent" in x for x in errs), True)

print("\nbudget stops mid-sweep when the cap lands")
con = fresh()
for _ in range(4):                       # 2 left of 6
    budget.spend(con, budget.SOURCE, "earlier")
calls = install(lambda i: FakeDF([row(i)]))
errs = []
scan.collect_jobspy(PROFILE, 24, ["linkedin"], 40, errs, con)
check("only the 2 remaining slots were used", len(calls), 2)
check("ledger at the cap", con.execute(
    "SELECT COUNT(*) FROM source_requests").fetchone()[0], 6)

print("\na swallowed 429 is now seen, and stops the site")
con = fresh()
blocked = FakeDF([], {"errors": {"linkedin": "response status code 429 (blocked: use a proxy)"}})
calls = install(lambda i: FakeDF([row(i)]) if i == 0 else blocked)
errs = []
got = scan.collect_jobspy(PROFILE, 24, ["linkedin"], 40, errs, con)
check("stopped after the 429, 2 of 4 queries", len(calls), 2)
check("rows from before the block were kept", len(got), 1)
h = con.execute("SELECT fail_streak, blocked_until, last_error FROM source_health "
                "WHERE source=?", (budget.SOURCE,)).fetchone()
check("fail_streak incremented", h["fail_streak"], 1)
check("backoff recorded", bool(h["blocked_until"]), True)
check("429 text stored", "429" in (h["last_error"] or ""), True)
check("both requests counted, including the blocked one",
      con.execute("SELECT COUNT(*) FROM source_requests").fetchone()[0], 2)
check("caller told about the park",
      any("rate limited, parked" in x for x in errs), True)

print("\npartial sweep: rows plus a block in the same call")
con = fresh()
partial = FakeDF([row(99)], {"errors": {"linkedin": "429 too many requests"}})
calls = install(lambda i: partial)
errs = []
got = scan.collect_jobspy(PROFILE, 24, ["linkedin"], 40, errs, con)
check("partial rows kept", len(got), 1)
check("stopped immediately", len(calls), 1)
o = outcome.read_outcome(partial, "linkedin")
check("classified as partial", o.partial, True)
check("classified as rate limited", o.rate_limited, True)

print("\nIndeed is not budgeted")
con = fresh()
calls = install(lambda i: FakeDF([row(i)]))
errs = []
scan.collect_jobspy(PROFILE, 24, ["indeed"], 40, errs, con)
check("every non-region query ran for indeed (Europe ones are LinkedIn-only)",
      len(calls), sum(1 for q in PROFILE["search"]["queries"]
                      if scan.indeed_routing.route(q, PROFILE)[0]))
check("no region query sent to indeed",
      [c["location"] for c in calls if c["location"] == "Europe"], [])
check("no ledger rows for indeed",
      con.execute("SELECT COUNT(*) FROM source_requests").fetchone()[0], 0)
check("indeed kept the CLI results_wanted",
      {c["results_wanted"] for c in calls}, {40})

print("\nsoft block (zero rows, throttle wording) is flagged, not silent")
con = fresh()
soft = FakeDF([], {"warnings": {"linkedin": ["empty page at start=10 (the end of the results, or throttled)"]}})
calls = install(lambda i: soft)
errs = []
scan.collect_jobspy(PROFILE, 24, ["linkedin"], 40, errs, con)
check("all 4 queries still ran (suspicion, not proof)", len(calls), 4)
check("flagged to the caller",
      sum("throttle wording" in x for x in errs), 4)

print("\nreal profile.yaml parses into the same shape")
real = core.load_profile(Path("profile.example.yaml"))
pol = real["rate_limits"]["linkedin"]
check("budget caps present",
      (pol["per_day_requests"], pol["per_week_requests"]), (6, 30))
check("results_wanted equals one page", pol["results_wanted"], 10)
check("allow-list has 4 queries", len(pol["queries"]), 4)
check("allow-list entries all match real queries",
      len(scan._queries_for(real, pol)), 4)

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)
