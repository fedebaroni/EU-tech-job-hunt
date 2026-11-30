# Research: what actually puts a LinkedIn account at risk

Addendum to `linkedin-integration-research.md`, prompted by the standing
constraint for this project: the account owner's LinkedIn account stays safe, and that is
non-negotiable. Date: 2026-11-30. Facts and sources only; the decision lives in
the design doc.

## A. What our pipeline sends to LinkedIn today

Code facts, verified by reading the installed package and grepping the repo.

- The scraper calls the logged-out guest endpoint
  `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search`
  (`jobspy/linkedin/__init__.py:71`).
- The session is constructed with `clear_cookies=True`
  (`jobspy/linkedin/__init__.py:52`), and `RequestsRotating.request` clears the
  cookie jar before every request (`jobspy/util.py:71-74`). No cookie is ever
  sent.
- Headers are three static values: accept, accept-language, and one hardcoded
  Chrome 120 macOS user-agent (`jobspy/linkedin/constant.py:9-13`).
- Repository-wide grep for `li_at`, `JSESSIONID`, `csrf`, `cookie`, `LINKEDIN_`,
  `password`, `session_token`, `auth` across all `.py`, `.yaml` and `.json`
  outside `.venv` returns no LinkedIn credential or session handling. The only
  hits are a form-field value in `prefill/prefill.py:50`
  (`"linkedin": "https://www.linkedin.com/in/your-profile"`, the public profile
  URL typed into application forms) and a label regex at line 77.

So: the job-hunt pipeline never authenticates to LinkedIn. From LinkedIn's side
the traffic is an anonymous visitor, identified by IP address and user-agent, not
by a member account.

## B. What the rules say

LinkedIn User Agreement, Section 8.2 ("Don'ts"), version effective
2025-11-03, retrieved from <https://www.linkedin.com/legal/user-agreement>:

> "Develop, support or use software, devices, scripts, robots or any other means
> or processes (such as crawlers, browser plugins and add-ons or any other
> technology) to scrape or copy the Services, including profiles and other data
> from the Services"

The same section also prohibits using "bots or other unauthorized automated
methods to access the Services" and overriding or circumventing "any access
controls or use limits of the Services (such as search results, profiles, or
videos)".

LinkedIn Help, "Prohibited software and extensions"
(<https://www.linkedin.com/help/linkedin/answer/a1341387>):

> "we don't permit the use of any third party software, including 'crawlers',
> bots, browser plug-ins, or browser extensions that scrape, modify the
> appearance of, or automate activity on LinkedIn's website ... Any member who
> uses tools for such purposes is in violation of the User Agreement. This means
> that they risk having their accounts restricted or shut down."

Two consequences of the wording that matter for us:

1. The prohibition attaches to the member, and it is not conditioned on being
   logged in. Secondary analyses of the 2025 text make this explicit: the clause
   covers data obtained "from our Services through any means", including publicly
   visible pages.
2. The stated penalty is account restriction or closure, i.e. it is a
   contractual matter enforced against accounts, not only a technical one.

## C. Legality is not permission

`hiQ Labs v. LinkedIn` (9th Cir., 2022) held that scraping publicly accessible
data does not violate the Computer Fraud and Abuse Act, because public pages
require no authorisation to view. The same litigation ended with LinkedIn
prevailing on breach-of-contract grounds, and the settlement included an
injunction and deletion obligations against hiQ. LinkedIn has continued to
enforce in the same direction, including against Proxycurl in 2025 (deletion
order plus a ban on further scraping).

Reading for us: "not a federal crime" does not mean "allowed", and the remedy
LinkedIn actually reaches for against an individual member is the account.

## D. The attribution question, which is the whole ball game

Multiple practitioner sources converge on the same mechanism, and it matches the
code facts in section A.

- Tools that run inside your browser or on your session cookie make every
  request as you, so your account absorbs the enforcement. This is the category
  that produces the restriction and ban reports: browser extensions, Sales
  Navigator exporters, connection and messaging bots.
- Logged-out collectors read the public version of the site without your
  account, see less data, and are detected and throttled at the network level
  (429, soft blocks, CAPTCHA) rather than at the account level.

Our scraper is in the second category today. That is why yesterday's sweep
produced six HTTP 429 responses and zero account signals: LinkedIn throttled an
anonymous IP.

The residual path from anonymous scraping back to the account is correlation:
LinkedIn knows which member accounts authenticate from a given residential IP,
and sustained anonymous guest-API traffic from that same IP is attributable by
inference. Nobody outside LinkedIn can quantify how aggressively that inference
is acted on, and I found no authoritative source claiming it is. Honest summary:
the risk is not zero, it is unquantifiable from outside, and it scales with
volume and persistence from the IP your account also uses.

## E. Good practice, as the sources actually support it

Ranked by how much account risk each removes, most to least.

1. Do not collect from LinkedIn with automation at all. The only approach with
   no ToS exposure and no attribution path. Human browsing stays unrestricted,
   including copying a job URL by hand.
2. Use an authorised channel. LinkedIn's official job APIs are partner-only and
   not available for a personal job hunt, so this reduces in practice to option
   1 for us.
3. If collecting anyway, never authenticate. Keep it logged-out and
   cookie-free (already true), because this is what keeps enforcement at the IP
   rather than the account.
4. Keep volume indistinguishable from a human reading job ads: single-digit
   requests, well spaced, at most once a day, and stop immediately on the first
   429 rather than finishing the sweep.
5. Do not evade. Proxy rotation, user-agent rotation and residential proxy pools
   are explicitly aimed at circumventing use limits, which Section 8.2 names as
   a separate violation. They lower attribution while raising the severity of
   what is being attributed.
6. Never run two automation surfaces against LinkedIn at once. Multiple
   simultaneous tools is repeatedly cited as a compounding detection signal.

## F. Where the real account risk sits in this setup

Out of scope for the job-hunt pipeline, in scope for the non-negotiable, so it
belongs on the record.

The scan path cannot restrict the account because the account is not involved
(section A). The surfaces that genuinely can are the ones that act as the member:
the `mcp__linkedin__*` tool family available in this Hermes profile (feed reads,
`connect_with_person`, `send_message`, inbox and conversation access) and the
`linkedin-profile-maintenance` and `linkedin-recruiter-networking` skills, all of
which operate a logged-in session. Per section D those are exactly the category
that produces restrictions, and per section E.6 running them alongside an
automated guest scraper is the worst combination available.

## G. Measure the source locally

Do not assume LinkedIn is worth its footprint. Run this query against the local
DB before choosing or revisiting the budget:

```sql
SELECT j.site, COUNT(*)
FROM applications a JOIN jobs j ON j.id = a.job_id
GROUP BY j.site ORDER BY COUNT(*) DESC;
```

Compare applications, not raw collected rows. Guest LinkedIn cards often have no
description, so their pre-enrichment score is title- and location-heavy. Once ATS
enrichment is in place, re-measure the conversion from discovery source to
application before changing the budget.
