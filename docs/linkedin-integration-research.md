# Research: LinkedIn collection path, as-is

Phase 1 of the ai-tech-lead workflow. Facts only, no recommendations.
Date: 2026-11-30. Scope: how a LinkedIn block reaches (or fails to reach) our
rate-limit guard.

Paths are relative to `~/Documents/Hermes/job-hunt`. JobSpy lives at
`.venv/lib/python3.12/site-packages/jobspy` (version metadata absent,
`jobspy.__version__` is undefined).

## F1. A LinkedIn 429 never raises out of JobSpy

`jobspy/linkedin/__init__.py:69-77`

```python
try:
    response = self.session.get(.../seeMoreJobPostings/search, params=...)
    check_status(response)
except Exception as e:
    self.fail(str(e))
    break
```

`check_status` (`jobspy/util.py:105-108`) raises `ValueError` on any non-200 and
formats the message as `response status code 429 (blocked: use a proxy)` for 403
and 429. The exception is caught one frame up by the `except` above, converted by
`self.fail(...)`, and the page loop `break`s. The call returns normally with
whatever rows were already collected.

Consequence: `scrape_jobs` does not raise on a LinkedIn block.

## F2. `fail()` both logs and stores the error on the scraper

`jobspy/model.py:289-295`

```python
def fail(self, message: str) -> None:
    self.log.error(message)
    self.error = message

def warn(self, message: str) -> None:
    self.log.warning(message)
    self.warnings.append(message)
```

The `ERROR:jobspy.linkedin:response status code 429 (blocked: use a proxy)` lines
seen in the 2026-11-30 10:44 scan are the `self.log.error` half of this.

## F3. The error is exposed programmatically on the returned DataFrame

`jobspy/__init__.py:143-146`

```python
jobs_df.attrs = {
    "errors": {site: s.error for site, s, _ in results if s.error},
    "warnings": {site: s.warnings for site, s, _ in results if s.warnings},
}
```

Verified with a stubbed scraper and zero network requests
(`jobspy.SCRAPER_MAPPING[Site.LINKEDIN]` replaced by a fake that calls `warn()`
then `fail()`):

```text
rows: 0
attrs['errors']  : {'linkedin': 'response status code 429 (blocked: use a proxy)'}
attrs['warnings']: {'linkedin': ['empty page at start=10 (the end of the results, or throttled)']}
```

## F4. Our collector discards `attrs`

`scan.py:64`

```python
got = [] if df is None or not len(df) else df.to_dict("records")
```

`to_dict("records")` returns row data only. `df.attrs` is never read anywhere in
the repository (no occurrence of `attrs` in `scan.py`, `core.py`, `db.py`,
`ratelimit.py`, `jh.py`).

## F5. The exception branch in our collector is unreachable for LinkedIn blocks

`scan.py:69-83` holds the whole rate-limit reaction: `ratelimit.is_rate_limited`,
`db.record_rate_limit`, the `break` that stops the remaining queries. It is
inside `except Exception as exc:`. Given F1, a LinkedIn 429 never enters it.

`ratelimit.is_rate_limited` itself does match the message: its `\b429\b` pattern
matches `response status code 429 (blocked: use a proxy)`. The classifier is
correct; it is never called with this input.

## F6. Observed state after a scan with six visible 429s

Scan 11, `2026-11-30T10:44:53`, after a run that printed six
`ERROR:jobspy.linkedin:response status code 429` lines:

```text
scans.errors          = '[]'
source_health row for jobspy:linkedin:
  last_rows     = 130
  last_error    = ''
  last_ok       = 2026-11-30T10:44:44
  fail_streak   = 0
  blocked_until = None
jh.py status          = "ok, COOLING DOWN: min interval 24h not elapsed"
```

The 24h cooldown shown is the time-based guard from `min_interval_hours`, not a
reaction to the block. `fail_streak` and `blocked_until` are untouched, so the
429 ladder (6/12/24/48h) did not engage.

## F7. Per-query row counts in that run

```text
senior product manager@Netherlands          20   (429 logged)
founding product manager@Netherlands         0   (429 logged)
head of product@Netherlands                 10   (429 logged)
AI product manager@Netherlands              40   (no 429)
product manager AI@Netherlands               0   (429 logged)
senior product manager remote@Europe        30   (429 logged)
founding product manager remote@Europe       0   (429 logged)
AI product manager remote@Europe            30   (429 logged)
```

Per F1, a 429 on the first page of a query yields 0 rows plus an error; a 429 on
a later page yields partial rows plus an error. Both are reported to us as a
successful query with N rows.

## F8. Request volume per LinkedIn sweep

- `results_wanted=40` is passed by `scan.py:58` (CLI default `--results 40`,
  `jh.py:222`).
- `jobs_per_page = 10` (`jobspy/linkedin/constant.py:5`), so a query walks up to
  4 search pages.
- `max_results = 1000` (`constant.py:6`) is not reached here.
- 8 queries in `profile.yaml:search.queries`, so up to ~32 page requests per
  sweep.
- `fetch_description` defaults to `False` (`jobspy/__init__.py:82`,
  `jobspy/model.py:257`) and we do not pass it, so `_fetch_details`
  (`linkedin/__init__.py:210-219`), which would add one request per job card, is
  not called.

## F9. Two sleep mechanisms, different scopes

- JobSpy's own: `LinkedIn.delay = (3, 7)` (`linkedin/__init__.py:47`), applied at
  `linkedin/__init__.py:66-67` only between pages inside one query
  (`if start > first_start`). The first page of every query is immediate.
- Ours: `request_spacing_seconds: 20` for linkedin (`profile.yaml:rate_limits`),
  applied by `ratelimit.space_requests` at `scan.py:51` between queries.

So within a query, pages are 3-7s apart; between queries, 20s.

## F10. LinkedIn rows arrive without descriptions

Consequence of F8 (`fetch_description=False`). Of the 29 LinkedIn rows kept in
scan 11, 22 have an empty description and 0 scored `AI in JD`:

```text
site           n   no_desc   ai_in_jd
linkedin      29        22          0
remotepmjobs  16         0          3
indeed         9         0          2
workinproduct  4         0          1
thebench       1         0          0
```

`core.score` therefore judges LinkedIn rows on title, location and company only.
(Indeed rows carry descriptions because the Indeed scraper returns them in the
search response, without a per-job request.)

## F11. Soft-block signals that exist but are unused

`linkedin/__init__.py:81-88`

```python
if not job_cards:
    if response.text.strip() != empty_page:
        self.fail("unexpected page with no jobs (blocked?)")
    elif start:
        self.log.warning(f"empty page at start={start} (the end of the results, or throttled)")
    break
```

The first is an `error` (reaches `attrs["errors"]`), the second a `warning` on
the `jobspy.linkedin` logger which lands in `self.warnings` only via `warn()`;
`log.warning` used directly here does NOT append to `self.warnings`, so this
particular line reaches stderr only.

## F12. Anti-blocking facilities we do not use

- `proxies` parameter (`jobspy/__init__.py:72`), rotated per request when more
  than one is given (`jobspy/util.py:43-44,55-57`). We pass none.
- `user_agent` parameter (`jobspy/__init__.py:81`, applied `util.py:100-101`).
  We pass none, so every request carries the single hardcoded Chrome 120 macOS
  UA in `linkedin/constant.py:10-13`.
- Cookies are cleared on every request for LinkedIn
  (`RequestsRotating(..., clear_cookies=True)`, `linkedin/__init__.py:52`,
  `util.py:71-74`).
- `request_timeout = 15` seconds, no retry logic (`util.py:38`).

## F13. Where LinkedIn is switched on

- `jh.py:80-81`: `sites = ["indeed", "linkedin"] if args.weekly else
  profile["cadence"]["jobspy_sites"]`.
- `profile.yaml:cadence.jobspy_sites = [indeed]`, so only `--weekly` includes
  LinkedIn.
- `scan.py:34` iterates sites and calls `scrape_jobs(site_name=[site], ...)`
  once per query per site.

## F14. Test coverage as-is

`test_ratelimit.py` covers `ratelimit` and the `source_health` columns: 44
assertions, all passing. None of them exercise a JobSpy return value, so the
gap in F4/F5 is invisible to the suite. The simulated-429 end-to-end check run
on 2026-11-29 raised `RuntimeError("429 ...")` from a stubbed `scrape_jobs`,
which is the shape Indeed produces, not the shape LinkedIn produces (F1).
