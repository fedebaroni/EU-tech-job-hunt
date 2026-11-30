# Design v2: LinkedIn under an account-safety constraint

Supersedes the ADRs in `linkedin-integration-design.md`. Grounded in
`linkedin-account-safety-research.md` (sections A-G referenced below) and
`linkedin-integration-research.md` (facts F1-F14).
Status: **SUPERSEDED on 2026-11-30 by `linkedin-integration-design-v3.md`.**
Its recommendation (Option A, retire automated LinkedIn access) was NOT taken.
the account owner chose budgeted guest discovery plus ATS enrichment; v3 records that
decision and why this document's risk model was too coarse. Kept because its
option comparison, ADR 003 (no evasion) and ADR 004 (one automation surface per
platform) still hold, and because v2 is the fallback if the account is ever
challenged.

New top-level constraint, stated by the user and treated as an invariant:
**the account owner's LinkedIn account stays safe. Non-negotiable, exclusive to this
project.** Every option below is judged against that first and coverage second.

## 1. CTO read

The v1 design solved the wrong problem well. It made our collector notice a
block and back off politely, which is good engineering, but it accepted
automated LinkedIn collection as a given. Once account safety is an invariant
rather than a preference, the honest question is not "how do we get throttled
less" but "why are we touching the Service with a script at all".

Three facts decide this.

1. The pipeline is anonymous today: guest endpoint, cookies cleared on every
   request, no credential anywhere in the repo (A). So enforcement currently
   lands on our IP, not on the account. Yesterday's six 429s produced zero
   account signals, which is the system working as the sources describe (D).
2. But Section 8.2 prohibits scripted collection by a member regardless of
   login state, and the stated remedy is account restriction or closure (B).
   `hiQ` makes it not-a-crime, not permitted (C). The residual path from
   anonymous traffic back to the account is IP correlation: LinkedIn knows which
   accounts log in from this home IP. That risk is small, real, and
   unquantifiable from outside (D).
3. The source does not earn that risk. LinkedIn is 55% of collected volume and
   a small share of applications in the measured local sample. Its rows carry no description, so they are scored on
   title and location only (G, F10).

A constraint that cannot be traded is not a tuning parameter. If the account
must stay safe, the lever is not a better backoff, it is removing the automated
access.

## 2. Recommendation

**Option A: retire automated LinkedIn collection. Keep LinkedIn as a
human-in-the-loop intake path.**

- Remove `linkedin` from every automated code path, including `--weekly`.
- Keep the manual intake that already works: the account owner browses LinkedIn himself
  as a normal member, pastes a job URL into chat, and the pipeline ingests it.
  This is how manually supplied roles entered the DB (G), and it involves no script
  touching linkedin.com at all.
- Recover coverage where it is cheap and ToS-clean: strengthen employer-ATS
  discovery, which the skill already prefers for liveness checking anyway.
- Make the removal explicit and loud in config, so a future session cannot
  quietly re-enable it.

Why this and not the v1 plan: it satisfies the invariant with certainty rather
than with probability, and the measured cost is 1 application in 23.

## 3. Options considered

| Option | Account risk | ToS posture | Coverage cost | Verdict |
|---|---|---|---|---|
| A. Retire automated collection, manual URL intake | None. No script touches the Service | Compliant | 55% of volume, 4% of outcomes | **Recommended** |
| B. v1 plan: keep 8 queries, add probe + `attrs` detection | Low but non-zero via IP correlation | Violates 8.2 | None | Rejected: keeps an unbounded risk to save a source worth 4% |
| C. Minimal sweep: 1 query/day, probe, hard stop on first 429 | Lower than B, still non-zero | Violates 8.2 | ~85% of LinkedIn volume | Fallback if the user wants to keep a toehold |
| D. Proxy or UA rotation to break correlation | Lowers attribution, raises severity | Violates 8.2 twice (scraping plus circumventing use limits) | None | Rejected on principle, see ADR 003-v2 |
| E. Official LinkedIn API | None | Compliant | Not available: partner-only | Not an option for a personal hunt |
| F. Paid licensed aggregator | None | Vendor's problem | Costs money | Out of scope, no-spend default |

## 4. ADR 001-v2: LinkedIn leaves the automated source registry

Decision. `linkedin` is removed as an automated JobSpy site. `jh.py scan
--weekly` no longer adds it; it only widens the lookback to 168h for the sources
that remain.

Context. Sections B, C, D: scripted collection is prohibited for a member
irrespective of login, the remedy is the account, and anonymity only moves
enforcement to the IP that the account also uses. Section G: the source is worth
a small share of applications in the measured local sample.

Consequences.
- The invariant becomes structural rather than behavioural. There is no
  throttle to mistune, no ladder to get wrong, no 429 to misclassify.
- The whole v1 mechanism (probe, `attrs` reading, soft-block counter,
  `partial_rows`) becomes unnecessary for LinkedIn. Keep the `attrs` reader
  anyway, scoped to Indeed, because F1-F5 showed we are blind to swallowed
  errors generally and Indeed silently returned zero rows on 2026-11-29.
- Existing LinkedIn rows in the DB are untouched. existing tracked roles keep their
  history; only new collection stops.

Revisit when. LinkedIn offers a job-search API usable by an individual, or
the account owner explicitly decides the trade differently in writing.

## 5. ADR 002-v2: manual intake becomes a first-class path

Decision. Add `jh.py add-url "<url>"`, which ingests a single posting the user
pasted, from any source including LinkedIn, with no crawling.

Context. It already happens informally and it is the only LinkedIn path that is
unambiguously fine: a member reading job ads in a browser. Today ingesting a
pasted URL requires me to hand-write a DB row (that is how manually supplied roles
got in, G), which is unrepeatable and undocumented.

Shape.

```text
jh.py add-url "https://www.linkedin.com/jobs/view/4492502890"
  ├─ parse company + title from the user-supplied page text, or prompt for them
  ├─ for a LinkedIn URL: do NOT fetch it (it 429s to plain fetches anyway, and
  │    fetching is the thing we just decided not to do)
  ├─ attempt employer-ATS resolution instead (Ashby/Greenhouse/Recruitee/
  │    Teamtailor by company slug), and store THAT link when found
  ├─ score with the existing core.score on whatever text we legitimately have
  └─ insert with site='manual', so the value test in G stays honest
```

Consequences. The pipeline keeps a LinkedIn-shaped intake without LinkedIn
access. `site='manual'` keeps the attribution clean so we can later measure
whether manual intake actually produces applications.

## 6. ADR 003-v2: no evasion, restated and strengthened

Decision. No proxies, no user-agent rotation, no residential pools, no
CAPTCHA-solving, not now and not as a fallback.

Context. Section 8.2 names circumventing use limits as its own violation (B), so
evasion converts a passive ToS breach into an active one while leaving the
member on the hook. Section E.5: these tools lower attribution and raise
severity. The invariant is account safety, and the cheapest way to be safe is to
not be there.

This supersedes nothing from v1; it hardens the same call with the ToS text
behind it.

## 7. ADR 004-v2: one automation surface per platform

Decision. While any logged-in LinkedIn tooling exists in this Hermes setup (the
`mcp__linkedin__*` tools, `linkedin-profile-maintenance`,
`linkedin-recruiter-networking`), the job-hunt pipeline runs no LinkedIn
automation whatsoever.

Context. Section F: those tools act as the member and are the category that
actually produces restrictions. Section E.6: multiple simultaneous automation
surfaces is a repeatedly cited compounding detection signal. Running an
anonymous scraper from the same IP as a logged-in automation session is the
worst available combination.

Consequence. This is the architectural reason option C stays a fallback rather
than a compromise: a toehold is still a second surface.

## 8. Changes to make

| # | Change | Files |
|---|---|---|
| 1 | Drop `linkedin` from `--weekly`; `--weekly` becomes lookback-only | `jh.py:79-81` |
| 2 | Reject `linkedin` in `--sites` with a message pointing at this ADR, so it cannot be re-enabled by a flag | `jh.py`, `scan.py` |
| 3 | Replace `rate_limits.linkedin` with a `blocked_sources` block carrying the reason, read at scan time | `profile.yaml`, `ratelimit.py` |
| 4 | Keep the `attrs` error reader from v1, wired for Indeed only (fixes F1-F5 blindness, catches the 2026-11-29 silent zero) | `jobspy_outcome.py` (new), `scan.py` |
| 5 | `jh.py add-url` with ATS resolution and `site='manual'` | `jh.py`, new `intake.py` |
| 6 | Status and dashboard show LinkedIn as `retired (account safety)`, not as a dead source | `jh.py`, `dashboard.py` |
| 7 | Tests: a scan can never emit a linkedin request; `--sites linkedin` refuses; `add-url` ingests without fetching; `attrs` reader classifies Indeed outcomes | `test_linkedin_retired.py` (new), `test_ratelimit.py` |
| 8 | Skill update: the invariant, the ADRs, and the one-surface rule | `job-hunt-copilot` SKILL.md |

Note on #7: the strongest available test for the invariant is a network
tripwire, the same technique that proved the cooldown worked on 2026-11-29. Stub
`jobspy.scrape_jobs`, run a full scan including `--weekly`, and assert that no
call ever carried `site_name` containing `linkedin`.

## 9. Watch-outs

1. Coverage loss is real even if small. Four of the roles I ranked highest for
   you on 2026-11-27 (DataSnipper, Leaseweb, Productboard, Altana) were
   LinkedIn-sourced. Mitigation: those companies all run their own ATS, and
   `add-url` plus ATS discovery reaches them. If after a few weeks the open
   queue is visibly thinner, that is the signal to invest in more ATS boards,
   not to re-enable the scraper.
2. `add-url` must not quietly fetch the LinkedIn page to "enrich" the row. That
   would reintroduce exactly what we removed. The test in #7 covers it.
3. Retiring a source silently is how a pipeline rots. Hence #6: the dashboard
   states the source is retired and why, so a future session does not read a
   missing source as a bug and fix it back on.

## 10. Revisit trigger

Re-open this decision only if: LinkedIn ships an individually usable job API, or
three consecutive weekly cycles produce fewer than two shortlist-grade roles
from the remaining sources, in which case the answer is more ATS boards first
and a written reconsideration of the invariant second.
