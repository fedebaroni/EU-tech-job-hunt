---
name: tech-job-hunt-eu
description: Source registry and collector debugging for this repo's EU product-role scan. Use when a job source returns zero rows, a board breaks, or the user wants to add or change a job source.
version: 1.0.0
license: MIT
metadata:
  hermes:
    tags: [job-hunt, scraping, jobspy, sources, eu]
    related_skills: [job-hunt-copilot]
---

# EU tech job hunt: sources and collectors

Reference for the two collectors behind `jh.py scan`: JobSpy (Indeed, budgeted
LinkedIn guest search) and `boards.py` (product-only EU boards). Day-to-day
running lives in `job-hunt-copilot`; this skill is for source health and
parser debugging. Defaults target senior product roles in the Netherlands or
EU-remote; change the target in `profile.yaml`.

## When to Use

- A source shows "zero rows" or "cooling down" on the dashboard or in `jh.py status`
- Adding, removing or debugging a job board
- Accented company names come out garbled, or non-EU remote roles leak in
- Don't use for: running the normal scan (use `job-hunt-copilot`).

## Prerequisites

Repo root (folder with `jh.py`), `.venv` set up per `README.md`, Python 3.11/3.12.

## Quick Reference

    .venv/bin/python jh.py scan --sources jobspy          # Indeed (+ LinkedIn on --weekly)
    .venv/bin/python jh.py scan --sources boards          # product boards only
    .venv/bin/python jh.py scan --sites indeed            # LinkedIn-free run
    .venv/bin/python boards.py --sources remotepmjobs     # one board standalone
    .venv/bin/python boards.py --min-score 6 --max-detail 40
    .venv/bin/python hunt.py --hours 168 --sites indeed   # legacy standalone JobSpy collector

`hunt.py` and `boards.py` write CSVs to `output/` and share `seen.json` for
dedupe. `jh.py scan` is the productised path that writes to `job_hunt.db`.

## Source registry

Re-verify before trusting this; job boards change fast.

Automated in `boards.py`:
- `workinproduct.eu`: product-only EU board. Listing pages expose a JSON-LD
  `ItemList`; each job page has a full `JobPosting` with description.
- `remotepmjobs.com`: fully remote PM roles pulled from company ATSs, links go
  straight to Greenhouse/Lever/Ashby. The listing ships an Astro island payload
  (HTML-escaped JSON, every scalar wrapped as `[0, value]`) with title, company,
  ATS URL, date and `locationEligibleRegions`. No detail fetch needed.
- `thebench.jobs`: EU product roles. Job links on listing pages, `JobPosting`
  JSON-LD per job.

Via JobSpy (`python-jobspy`):
- Indeed: no hard rate limit seen, best NL volume.
- LinkedIn: logged-out guest endpoint only, budgeted by `budget.py`. See
  `job-hunt-copilot` for the safety rules.

Bot-walled, browser only, on request, never automated: StartupAmsterdam
(`startupmap.iamsterdam.com/jobs`), `eu-startups.com/jobs`, `startup.jobs`,
`workatastartup.com`, `matcha.fm`, `wellfound.com`. Unattended scraping of these
silently returns zero rows. If the user wants them, browse them with a browser
tool in a dedicated (non-personal) browser profile, one at a time.

Dead, do not re-add: `startupjobs.techleap.nl` (DNS gone), `dutchtechjobs.com`
(redirects elsewhere), `amsterdam-startup-jobs.com` (no response).

Checked and not worth it: `landing.jobs` API (dev-focused, no product roles),
`thehub.io` (Nordic-heavy), `scaleupjobs.nl`, `jobfluent.com` (small).

## Procedure: a source returns zero rows

1. Run `jh.py status`. Done when you know whether the source is COOLING DOWN
   (rate-limit guard working as designed) or simply empty.
2. If cooling down: report the reason and next allowed time. Do not `--force`
   unless the user asks.
3. If empty while other sources are healthy: run that source alone (table
   above). Zero again means a suspected soft block or a markup change.
4. For a board: fetch one listing page and check the parser's anchor (JSON-LD
   `ItemList`, Astro payload, job links) still exists. Fix the parser in
   `boards.py`, then re-run. Done when the standalone run returns rows.
5. Never "fix" a block with proxies, user-agent rotation or TLS impersonation.

## Procedure: add a board

1. Confirm it is publicly reachable without login and does not forbid
   automated access in its terms.
2. Prefer structured data: a JSON API, JSON-LD `JobPosting`, or an embedded
   payload over HTML scraping.
3. Add a `src_<name>` function in `boards.py` and register it in `SOURCES`.
4. Run `boards.py --sources <name>`. Done when it returns scored rows with
   correct UTF-8 company names.

## Pitfalls

- These boards omit charset in Content-Type, so `requests` falls back to
  latin-1 and "Nuitée" becomes "NuitÃ©e". Force `r.encoding = "utf-8"`.
- Filter remotepmjobs on `locationEligibleRegions`, keeping EU/EMEA/NL/UK/
  worldwide or empty. Filtering only for the absence of "us" lets LATAM-only and
  APAC-only roles through.
- `is_remote=True` is ignored by LinkedIn's logged-out search; location and
  description filters do the real remote work.
- Indeed's `date_posted` is when Indeed indexed the role, not when it was posted.
- Keep regex groups non-capturing (`(?:...)`); pandas `str.contains` warns on
  capturing groups.
- Indeed has one site per country. `indeed_routing.py` sends each query to its
  `indeed_country`, else its location's country, else skips Indeed for region
  locations ("Europe", "EMEA"; LinkedIn still gets them), else
  `search.indeed_country`. A "SKIP region" line in the scan log is expected,
  not a block. `jh.py config` shows the routing.
- Deleting `seen.json` makes every role look new again in the standalone CSVs.

## Verification

- `jh.py scan --sources boards` reports a non-zero row count per board.
- `jh.py status` shows no unexplained zero-row source.
