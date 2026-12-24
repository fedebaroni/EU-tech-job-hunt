# Release notes

Local-only pipeline. Versions are dated, not semver-published.

---

## Unreleased: copy-and-run onboarding

- Private per-application Python builders and portraits are ignored by Git.
  Editable CV and letter content lives in the copied builder, not tracked
  renderers. Untouched TODOs and missing evidence IDs block document output.
- The published profile is explicitly an NL/senior-PM preset. A fresh copy must
  confirm name, home location, work authorization and target before scanning;
  example evidence remains TODO and never appears as a real claim. Scanning can
  proceed without evidence, while candidate documents wait for real proof.
- Remote eligibility is separate from relevance: incompatible location is
  excluded, unclear location stays visible without auto-shortlisting.
- `jh.py config` returns valid JSON with Indeed routing; an error-only, zero-row
  scan exits nonzero. The dashboard explains incomplete setup and evidence.
- Supported Python 3.11/3.12 installation and optional test/browser setup are
  documented. Dependency ranges and dev requirements are explicit.

---

## 2026-12-23: Indeed routed per country

### Fixed

- Indeed queries with a region location ("Europe") were sent to Dutch Indeed
  with `country_indeed` hardcoded to Netherlands. Indeed has no Europe-wide
  site, so they returned 0 rows every scan and looked like a soft block.
- New `indeed_routing.py` picks the Indeed country per query: the query's own
  `indeed_country`, else its location when that is a country, else skip Indeed
  for region locations (they still go to LinkedIn), else the new
  `search.indeed_country` default (`netherlands`). Existing configs keep working.

### Added

- `jh.py init` fails with the list of supported countries on a typo.
- `jh.py config` prints where every query goes on Indeed.
- `tests/test_indeed_routing.py`, no network.

---

## 2026-11-30 — Budget-gated LinkedIn discovery

First tracked release. The repository starts here; the pipeline itself predates
it and the history before this commit lives only in the scan log and the DB.

### Why this release exists

A weekly sweep on 2026-11-30 10:44 printed six `429 (blocked: use a proxy)`
lines from LinkedIn and then reported the source as healthy: `scans.errors` was
`[]`, `last_error` was empty, `fail_streak` was 0, and the dashboard showed
"ok, 130 rows". The 130 rows were partial, silently.

Root cause: a LinkedIn 429 never raises. JobSpy catches it internally
(`jobspy/linkedin/__init__.py:69-77`), calls `self.fail()` and breaks its page
loop, returning whatever rows it already had. Our entire rate-limit reaction sat
inside an `except Exception` block, so it was dead code for the one case it was
written for.

### Added

- **`budget.py`** — hard request budget for LinkedIn, enforced in code rather
  than by intention. Rolling 24h and 168h windows, an hours-of-day window, and
  jittered pacing. Three independent gates; any one can refuse.
- **`jobspy_outcome.py`** — reads `df.attrs["errors"]` and `attrs["warnings"]`,
  which is where JobSpy exposes the errors it swallowed. Classifies every call
  as clean, rate-limited, partial (rows plus a block) or soft-blocked (zero rows
  with throttle wording).
- **`source_requests` table** — one row per real HTTP request, with the query
  that caused it. Additive migration, applied by the existing `db._migrate`.
- **Dashboard budget bars** — today and this week, segment ticks per request,
  the blocker when there is one, next-slot time, the hours window, the pacing
  range, and the age of the last request. Extends the existing design tokens;
  no new visual language.
- **Tests** — 118 assertions: `test_budget.py` (38), `test_ratelimit.py` (44),
  `test_scan_budget.py` (36). All offline. The LinkedIn page loop is driven with
  a stubbed HTTP session, so no test can reach linkedin.com.

### Changed

- **LinkedIn is now 1 HTTP request per query.** `results_wanted: 10` equals
  JobSpy's `jobs_per_page`, so the internal page loop never paginates. Verified
  by test: 10 issues one request, 40 issues four.
- **LinkedIn runs 4 allow-listed queries, not 8.** Both `founding product
  manager` variants returned zero rows even when unblocked, and `product manager
  AI` duplicated `AI product manager`.
- **LinkedIn keeps its own 24h lookback.** `--weekly` no longer widens it; the
  168h window is what turned a sweep into 32 requests.
- **`scan.py` reacts to outcomes, not exceptions.** A detected 429 parks the
  source for the later of the backoff ladder and the next window open, and stops
  the remaining queries. Partial sweeps and soft blocks are reported instead of
  being reported as success.
- **Per-source `results_wanted` and `lookback_hours`** now override the CLI
  values, so one source can be cautious without changing the others.

### Fixed

- `db.record_source` cleared `skip_reason` on any clean run. A budget stop
  records its reason and then falls through to that path, so the stop erased its
  own explanation and the dashboard showed a mute source. A clean run now clears
  only the block state (`fail_streak`, `blocked_until`).
- Two test assertions were wrong rather than the code, and are kept as
  documentation of the real semantics: the backoff and min-interval gates stack
  (the longer one wins), and JobSpy's seen-id dedupe ends pagination early when
  pages repeat ids.

### Numbers

| | Before | After |
|---|---|---|
| Requests per LinkedIn sweep | up to 32, in one burst | 4, spaced 30-90s |
| Pages per query | up to 4 | 1 |
| Queries per sweep | 8 | 4 |
| Lookback | 168h on `--weekly` | 24h always |
| Daily ceiling | none | 6, hard refusal |
| Weekly ceiling | none | 30, hard refusal |
| Time of day | any | 08:00-22:00 |
| A swallowed 429 | reported as healthy | parks the source, logged |

### Decisions recorded

`docs/linkedin-integration-design-v3.md` is the live design. It supersedes v2,
which recommended retiring automated LinkedIn access and was deliberately not
adopted: the enforcement mechanics differ in kind, since guest access risks an
IP while the logged-in MCP risks the account itself.

Standing constraints, all still in force:

- The LinkedIn account stays safe. Non-negotiable, project-specific.
- No disguise: no TLS impersonation, no proxy pools, no UA rotation. All three
  are trivial to add here (`curl_cffi` with 63 impersonation targets is already
  installed and JobSpy ships a `TLSRotating` session) and all three were
  declined, because rotating fingerprints to defeat fingerprint-based limits is
  circumventing a use limit rather than respecting one.
- The LinkedIn MCP is never used for collection. It drives a real browser on a
  live member session, which is the category that produces account restrictions.
- No cron. Scans run when the account owner asks.

### Known gaps

- LinkedIn rows are still scored on title and location only. ATS enrichment
  (`ats.py`, `enrich.py`, ATS id as dedupe key, `jh.py add-url`) is designed and
  pending, and is the half of the trade that buys back quality.
- Indeed can return zero rows without raising, which the outcome reader now
  surfaces as a soft block but nothing acts on yet.
- `postings/`, `applications/`, `cv-variants/*.pdf`, `Sources/` and the live DB
  are deliberately untracked: this repo versions the pipeline, not the personal
  application material.
