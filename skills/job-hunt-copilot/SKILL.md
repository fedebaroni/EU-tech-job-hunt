---
name: job-hunt-copilot
description: Run this repo's local job-hunt pipeline (scan, brief, prep, log). Use when the user asks to run the job hunt, scan for roles, check hunt status, brief or log an application, open the dashboard, or change search criteria.
version: 1.0.0
license: MIT
metadata:
  hermes:
    tags: [job-hunt, applications, pipeline, cv]
    related_skills: [tech-job-hunt-eu, job-posting-liveness-verification, resume-html-tailoring]
---

# Job hunt copilot

Drives the `jh.py` pipeline in this repository. The script does the deterministic
work (collect, filter, score, dedupe, store, match evidence). The agent does the
judgment (read briefs, write documents, ask the user for missing facts). The agent
never submits applications.

## When to Use

- "Run the job hunt", "scan for roles", "what's new", "show the dashboard"
- Brief a role, build an interview prep pack, log a sent application
- Change titles, geography, scoring or sources
- Don't use for: debugging a specific job board (use `tech-job-hunt-eu`),
  re-checking whether stored roles are still open (use
  `job-posting-liveness-verification`), building the CV itself (use
  `resume-html-tailoring`).

## Prerequisites

1. Locate the repo root: the folder containing `jh.py`. If the current directory
   is not it, ask the user for the path. Every command below runs from there.
2. Python 3.11/3.12 (the current dependency set requires 3.11+). Set up once:

       python3.11 -m venv .venv
       .venv/bin/python -m pip install -r requirements.txt

   If `python3` is 3.9/3.10, use an explicit newer binary or `uv venv --python 3.12 .venv` plus `uv pip install --python .venv/bin/python -r requirements.txt`.

3. Private config exists. If `profile.yaml` or `evidence.yaml` is missing, copy
   the examples and stop to let the user fill them in. Do not invent their
   details:

       cp profile.example.yaml profile.yaml
       cp evidence.example.yaml evidence.yaml

   To scan, the user must set candidate name, home country, work authorization,
   review queries/geography and set `search.target_confirmed: true`. Evidence
   can remain TODO during discovery, but do not create briefs, prep packs, CVs or
   letters until at least one real claim and proof are present.
4. `.venv/bin/python jh.py init` exits 0. It reports setup problems and the
   `TODO` evidence entries the user still has to fill.

## Quick Reference

    .venv/bin/python jh.py init                       # DB + config sanity check
    .venv/bin/python jh.py scan                       # daily sweep, all sources
    .venv/bin/python jh.py scan --weekly              # 168h lookback, adds budgeted LinkedIn
    .venv/bin/python jh.py scan --sources boards      # product boards only
    .venv/bin/python jh.py scan --force               # override a live cooldown (prints that it did)
    .venv/bin/python jh.py status                     # terminal digest
    .venv/bin/python jh.py brief "<job_id>"           # writes applications/<slug>/brief.md
    .venv/bin/python jh.py brief --shortlist          # briefs for every shortlisted role
    .venv/bin/python jh.py prep "<job_id>"            # interview-prep/<stem>.html
    .venv/bin/python jh.py set-status "<job_id>" dropped -n "why"
    .venv/bin/python jh.py log-application "<job_id>" --channel greenhouse --cv "<file>"
    .venv/bin/python jh.py dashboard --open           # serves 127.0.0.1:8765, keep running
    .venv/bin/python jh.py dashboard --static         # read-only dashboard.html
    .venv/bin/python jh.py config                     # effective config as JSON

Job ids look like `company|normalised title` and contain a pipe and spaces.
Always quote them.

Statuses: new, shortlisted, briefed, applied, replied, interviewing, offer,
rejected, dropped. Roles at or above `scoring.shortlist_score` auto-shortlist.

## Procedure: "run the job hunt"

1. Run `jh.py init`. Done when it exits 0. If it lists `TODO` evidence entries,
   mention them once at the end of the report.
2. Run `jh.py scan` (or `--weekly` once a week). Done when it prints a per-source
   summary. An all-source failure exits nonzero. A partial scan keeps its data
   with a warning. A source with zero rows while others are healthy may be a
   soft block, not an empty market.
3. Run `jh.py status`. Report new and shortlisted roles with company, title,
   location, score and URL. A remote role with `eligibility unverified` remains
   new, never auto-shortlisted; ask the user to confirm work location on the
   employer posting before treating it as a fit.
4. Offer next steps for shortlisted roles only: verify they are still open
   (`job-posting-liveness-verification`), brief them, or tailor a CV.
5. Offer `jh.py dashboard --open` for the visual board. It is a long-running
   local server; run it in the background or tell the user to run it.

## Procedure: brief and tailor one role

1. Verify the role is still open first (see `job-posting-liveness-verification`).
   Aggregator copies outlive postings by weeks.
2. `jh.py brief "<job_id>"`, then read `applications/<slug>/brief.md`. Done when
   you can list the requirements and the matched evidence ids.
3. Write the CV and letter with `resume-html-tailoring`, using ONLY claims in
   `evidence.yaml`. If a requirement has no matching evidence, ask the user. Do
   not invent it and do not soften it into something vague.
4. Hand the documents to the user. Generating a document does not mean it was
   sent.
5. Only after the user confirms they sent it: `jh.py log-application`. This is
   the only command that sets `applied`.

## Config changes users ask for

All in `profile.yaml`. Edit config, not code.

- "Also look for X roles": add to `search.titles_include` AND add a query to
  `search.queries`. The include list filters; the queries fetch.
- "Only remote" / "add a city": `geography.include_hints`, `exclude_hints`.
- "Too much noise": raise `scoring.min_score`.
- LinkedIn queries live under `rate_limits.linkedin.queries` (term@location).
- "Search Indeed in Germany too": add a query with `location: Germany` or
  `indeed_country: germany`. Indeed is per country; region locations like
  "Europe" are skipped on Indeed and only go to LinkedIn. Default country is
  `search.indeed_country`. `jh.py init` rejects unsupported names.
- After any edit, run `jh.py config` to confirm it parsed, then scan.

## Hard guardrails

Declared in `profile.yaml:guardrails`. Not negotiable unless the user edits that
file.

- `auto_submit: false`: never submit an application or press apply.
- `create_accounts: false`: never register on a job board or ATS.
- `claims_source: evidence.yaml`: no claim in any CV, letter or form answer
  without an entry there.
- Human approval for any application and any message to a recruiter.
- No cron or scheduled scans unless the user explicitly asks. Scans run when the
  user asks.

## LinkedIn safety (do not weaken)

- Collection is logged-out guest search only, capped by `budget.py`: 6 requests
  per rolling 24h, 30 per rolling 7 days, 08:00-22:00, 30-90s jittered gaps,
  stop on first 429.
- Never add proxies, TLS or user-agent rotation, or cookies. If a source only
  works when disguised, do not use it.
- Never use a logged-in LinkedIn browser session or LinkedIn MCP for
  collection. Member-attributed automation is what gets accounts restricted.
- `results_wanted: 10` keeps one query equal to one HTTP request. Raising it
  makes the budget ledger undercount.
- Before changing `budget.py`, `jobspy_outcome.py` or the LinkedIn branch of
  `scan.py`, read `docs/linkedin-integration-design-v3.md` and
  `docs/linkedin-account-safety-research.md`.

## Pitfalls

- A LinkedIn 429 does not raise. JobSpy swallows it into `df.attrs["errors"]`;
  `jobspy_outcome.py` reads that. Never put throttle handling in an `except`.
- Indeed throttles by returning zero rows with no error. Treat "every Indeed
  query returned 0" as a suspected block.
- Indeed returns 401 and LinkedIn 429 to plain fetches, so their stored URLs
  cannot be liveness-checked directly. Resolve to the employer ATS.
- Bulk status changes: back up `job_hunt.db` first and use `jh.py set-status`
  so every change lands in `job_events`. Never DELETE rows; `dropped` is a status.
- `budget.pace` really sleeps. Stub it in tests.
- Research in `jh.py prep --research` is off by default and sends the posting
  plus candidate summary to a model provider. Only enable it if the user asks,
  via `research.enabled` and an env var key. Never write a key to a file.

## Verification

- `jh.py init` exits 0 only after identity and target search are confirmed;
  TODO evidence can remain for discovery. `jh.py status` prints the digest.
- Tests: install `requirements-dev.txt`, install Playwright Chromium with
  `.venv/bin/python -m playwright install chromium`, then run
  `.venv/bin/python -m pytest tests -q` plus `.venv/bin/python test_budget.py`,
  `test_ratelimit.py`, `test_scan_budget.py`. The budget test uses a fixed
  all-day window for its ledger assertion so it works at night.
- `git status` shows no private file (`profile.yaml`, `evidence.yaml`,
  `job_hunt.db`, `applications/`, rendered CVs) staged. They are gitignored.
