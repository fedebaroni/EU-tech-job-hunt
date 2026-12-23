---
name: job-posting-liveness-verification
description: Re-check whether tracked job postings are still open and fix their apply links. Use before briefing or tailoring a CV for a stored role, or when the user asks to update or re-check their shortlist.
version: 1.0.0
license: MIT
metadata:
  hermes:
    tags: [job-hunt, applications, ats, verification]
    related_skills: [job-hunt-copilot, tech-job-hunt-eu]
---

# Job posting liveness verification

Aggregator rows (Indeed, LinkedIn, boards, ATS mirrors) outlive the real posting
by days or weeks. This skill checks each stored role against the employer's own
ATS, drops the dead ones with evidence, and replaces aggregator links with
direct apply links. It never applies or creates accounts.

## When to Use

- "Update my standing positions", "are these still open", "re-check the shortlist"
- Before `jh.py brief` or writing a CV for any role older than a day or two
- Don't use for: discovering new roles (use `job-hunt-copilot`).

## Prerequisites

Repo root (folder with `jh.py`) with a populated `job_hunt.db`. Network access
for HTTP fetches; a web search tool helps resolve aggregator rows.

## Procedure

1. Ask before rewriting any status: which roles did the user actually apply to?
   "Update the positions, I couldn't apply" usually means "check they're still
   open", not "mark them missed". Done when you know which rows are in scope.
2. Pull the standing set:

       .venv/bin/python -c "import db; con=db.init(); [print(dict(r)) for r in con.execute(\"SELECT id, company, title, url FROM jobs WHERE status IN ('shortlisted','briefed')\")]"

3. Resolve each row to its native ATS posting (see below). Then check the whole
   set in ONE batched script that prints, per role: HTTP status, page title,
   whether an apply form is present, and the resolved URL. Done when every row
   has a verdict: live, closed, or unclear.
4. Closed: `jh.py set-status "<job_id>" dropped -n "<evidence>"`, e.g. "Ashby
   posting 404 and absent from live board", so nobody re-verifies it later.
5. Live: update the stored `url` to the native ATS link and note the
   verification date. There is no CLI command for this, so use one parameterised
   update (never DELETE):

       .venv/bin/python -c "import sys, db; con=db.init(); con.execute('UPDATE jobs SET url=?, notes=? WHERE id=?', sys.argv[1:4]); con.commit()" "<ats_url>" "verified live <date> on <ATS>" "<job_id>"
6. If the live posting contradicts the stored row on geography, seniority or
   salary, surface it and let the user decide. Never auto-drop on geography.
7. Run `jh.py scan` so the user also sees what opened meanwhile. Report two
   lists: closed (with evidence) and still open (direct apply URL each, one per
   line). No narration of the checking process.

## Resolving an aggregator row

Indeed answers 401 and LinkedIn 429 to plain fetches, so a failed fetch says
nothing about the role. Search `"<company> <title> careers"`; it almost always
surfaces the Greenhouse, Ashby, Lever, Recruitee, Teamtailor or Workable
posting. Use that URL for both the check and the application.

## Per-ATS liveness signals

- Ashby: `https://api.ashbyhq.com/posting-api/job-board/<company-slug>` returns
  JSON for every live posting (`title`, `location`, `jobUrl`,
  `descriptionPlain`, `isRemote`, `publishedAt`). Posting URL 404 AND title absent
  from this board means closed. One call verifies and reads the description.
- Recruitee: `https://<company>.recruitee.com/api/offers/` lists live offers with
  `careers_url`. The HTML board is JS-rendered; don't regex it.
- Greenhouse (`job-boards.greenhouse.io`, `job-boards.eu.greenhouse.io`): live
  returns 200 with `<title>Job Application for <role> at <company>` and a form;
  pulled ones 404 or redirect to the board.
- Teamtailor: a pulled posting returns 410 Gone. Definitive.
- Company pages proxying Greenhouse (`careers.<co>.com/?gh_jid=NNN`): always 200
  because the whole board ships. Search the HTML for the `gh_jid` value; absent
  means gone.
- Workday (`*.myworkdayjobs.com`) and Workable: 200 plus the role title in
  `<title>` is enough; both 404 once pulled.
- Large corporate career sites: 404 across several locale prefixes while
  aggregators still list the role means pulled, not a wrong path.

## Pitfalls

- Don't decide closure by searching the page for "expired" or "no longer".
  Cookie and job-alert boilerplate contains those words. Decide on HTTP status
  plus presence in the ATS board index.
- Postings reappear under a new ATS id after a refresh. Search the live board
  for the title before declaring a role dead.
- A "remote within <one country>" variant is often the only survivor of a closed
  role. Check eligibility before re-shortlisting.
- Never submit or register during verification (`guardrails.auto_submit: false`,
  `create_accounts: false`). Hand over the link; log only after the user sends.

## Verification

- Every in-scope row ends as dropped-with-note or live-with-native-URL.
- `jh.py status` reflects the changes; `job_events` has one entry per change.
