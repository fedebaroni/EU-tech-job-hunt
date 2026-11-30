# Design v3: budgeted LinkedIn discovery, ATS enrichment

Status: **DECIDED and partly implemented.** Supersedes the recommendation in
`linkedin-integration-design-v2.md` (which argued for retiring automated
LinkedIn access entirely). Decision taken by the account owner on 2026-11-30.

Reading order: `linkedin-integration-research.md` (how the integration behaves,
F1-F14), `linkedin-account-safety-research.md` (what endangers the account,
A-G), then this file for what we actually built and why.

## The decision, in the owner's words

> "ATS-first would be technically viable, I don't know how efficient a search
> would be. Versus scraping LinkedIn (guest), which can be a slightly smaller
> problem than abusing the MCP. We could set a budget for LinkedIn scraping
> based on human-like behaviour. Although the IP is shared, I get the feeling
> the security blockers and their consequences are really different compared to
> maxing out the MCP access."
>
> Chosen shape: "LinkedIn guest (raw data: titles, etc) -> ATS enrichment".

## Why this overrides v2

v2 treated "violates Section 8.2" as one undifferentiated risk and concluded
that the only safe move was to stop. The owner's objection is correct and v2 was
too coarse: the *enforcement mechanics* differ in kind, not degree.

- Guest path: anonymous, cookie-free, no account identity in the request
  (research A). Enforcement observed and expected: HTTP 429 against an IP. Cost
  of being wrong: a lost sweep.
- MCP path: authenticated as the member, Patchright Chromium on his own session
  cookies. Enforcement: account challenge, checkpoint or restriction
  (research D, F). Cost of being wrong: the professional network he is job
  hunting through, two months before his contract ends.

Preferring a capped guest footprint over authenticated automation is a rational
trade, not a loophole. What v2 got right and v3 keeps: no evasion, no proxies,
no TLS or user-agent rotation, and the MCP never used for collection.

## Invariants, unchanged

1. the account owner's LinkedIn account stays safe. Non-negotiable, project-specific.
2. No disguise. If a source only works when we hide who we are, we do not use
   it. This permanently rules out TLS rotation (ADR 003-v2), proxy pools and UA
   cycling, all of which are technically trivial here and were declined.
3. One automation surface per platform. While a logged-in LinkedIn MCP exists in
   this setup, the pipeline runs no authenticated LinkedIn access (ADR 004-v2).
4. The budget is enforced by code, not by intention.

## Architecture

```text
LinkedIn guest           title, company, location, job id, date, url
(budgeted, 1 req/query)  no description: fetch_description stays false
        │
        ▼
local pre-filter         titles_include / titles_exclude / geography
(free, zero requests)    discards the obvious misses before any enrichment
        │
        ▼
ATS resolve              company -> {provider, slug} via registry
        │
        ▼
ATS enrich               employer JSON: full description, apply url, liveness
(unbudgeted, employer    Greenhouse / Ashby / Lever / Recruitee / Workable /
 domains, plain HTTP)    Teamtailor. No browser: these are JSON board APIs.
        │
        ▼
score                    now WITH description, so "AI in JD", B2B/SaaS and the
                         industry bonuses finally apply to LinkedIn finds
        │
        ▼
board                    canonical key = ATS posting id
```

Scope answer, asked and worth restating: **the budget is LinkedIn-only.** The
discovery/enrichment split is only *required* for LinkedIn, because it is the
one source that returns no description (research F10: 22 of 29 rows empty, zero
scored "AI in JD"). Enrichment itself runs for every source, because liveness,
the apply URL and a stable dedupe key are worth having everywhere.

## The budget (implemented)

`budget.py`, policy in `profile.yaml:rate_limits.linkedin`, ledger in
`source_requests`.

| Gate | Value | Why |
|---|---|---|
| per_day_requests | 6 | rolling 24h, hard refusal |
| per_week_requests | 30 | rolling 168h, independent of the daily gate |
| hours_window | 08:00-22:00 local | a 03:00 crawl is a bot signal |
| spacing_seconds | 30-90 jittered | a fixed interval is itself a fingerprint |
| results_wanted | 10 | = `jobs_per_page`, so 1 query is provably 1 request |
| lookback_hours | 24 | own window; `--weekly` no longer widens LinkedIn |
| queries | 4 allow-listed | the highest-yield terms, not all 8 |
| stop_day_on_429 | true | first 429 parks LinkedIn past the window |

Design notes that cost something to rediscover:

- **Windows are rolling, not calendar.** A calendar reset would let six requests
  at 23:59 be followed by six more at 00:01, which is the burst the budget
  exists to prevent. Consequence: "renews" is a per-slot timestamp (oldest
  request + 24h), not a daily reset time, and the dashboard shows it that way.
- **The ledger counts HTTP requests, not queries.** JobSpy paginates internally,
  so a per-query counter would undercount by up to 4x. `results_wanted: 10`
  makes the two identical, and `test_scan_budget.py` proves it by driving the
  real page loop with a stubbed session: 10 issues 1 request, 40 issues 4.
- **A request is spent before it is sent**, so a 429 still consumes budget. A
  blocked request happened; pretending otherwise would let a blocked sweep
  retry for free.
- **Three gates are independent.** The weekly cap can refuse while the daily
  window is empty, and the hours window can refuse while both caps are free.

## Seeing the swallowed errors (implemented)

`jobspy_outcome.py`. A LinkedIn 429 never raises (research F1): JobSpy catches
it, calls `self.fail()` and breaks the page loop, returning partial rows. The
old reaction lived in an `except` block and was dead code for the exact case it
was written for (F5). The signal is on the DataFrame:
`jobs_df.attrs["errors"][site]` and `attrs["warnings"][site]`.

`QueryOutcome` classifies each call as `clean`, `rate_limited`, `partial`
(rows plus a block, so the data is incomplete) or `soft_blocked` (zero rows with
throttle wording, treated as suspicion and surfaced, not acted on). Chosen over
attaching a logging handler: public, structured, per-site keyed, and a contract
test fails loudly if a JobSpy upgrade drops `attrs`.

## What is built vs pending

| # | Change | State |
|---|---|---|
| 1 | `budget.py`: rolling ledger, 3 gates, jittered pacing | done |
| 2 | `source_requests` table, additive migration | done |
| 3 | `jobspy_outcome.py`: attrs reader, 4-way classifier | done |
| 4 | `scan.py`: budget gate per request, allow-list, per-site results/lookback, 429 day-stop, partial and soft-block reporting | done |
| 5 | Dashboard budget bars: today, week, next slot, window, pacing | done |
| 6 | Tests: 118 assertions across budget, ratelimit, scan wiring | done |
| 7 | `ats.py` + registry: company -> provider + slug | pending |
| 8 | `enrich.py`: ATS JSON -> full row, score after enrichment | pending |
| 9 | ATS posting id as canonical dedupe key | pending |
| 10 | `jh.py add-url` for hand-pasted postings | pending |

Until 7-9 land, LinkedIn rows are still title-scored. The budget is live, so the
footprint is already reduced; the quality half of the trade is not yet delivered.

## Bug found while wiring, worth not repeating

`db.record_source` cleared `skip_reason` on any clean run. A budget stop records
its reason and then falls through to the same clean-run path, so the stop erased
its own explanation and the dashboard showed a mute source. Fixed: a clean run
clears the *block* (`fail_streak`, `blocked_until`) and leaves `skip_reason`,
which is paired with `last_skip` so its age stays visible.

## Watch-outs

1. Enrichment must never fetch the LinkedIn page to fill a gap. That would
   reintroduce exactly what the budget exists to bound. A network tripwire test
   guards it.
2. Yield will look worse before it looks better: pre-filtering before enrichment
   stores fewer rows per sweep by design. Judge on applications sent.
3. `stop_day_on_429` takes the later of the ladder and the next window open, so
   a late-evening 429 parks LinkedIn until the morning rather than for a token
   six hours.

## Revisit trigger

- A 429 on a budgeted daily sweep means the ceiling is still too high, not that
  we need a costume. Lower the caps.
- Any LinkedIn security challenge on the account: LinkedIn drops to zero
  automated contact the same day and v2's retirement plan becomes the design.
