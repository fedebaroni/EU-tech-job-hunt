"""One scan: collect from every source, filter, score, store, report.

Sources:
  jobspy    Indeed (and LinkedIn on demand), driven by profile.yaml queries
  boards    workinproduct.eu, remotepmjobs.com, thebench.jobs (see boards.py)
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
from pathlib import Path

import budget
import core
import db
import jobspy_outcome as outcome
import ratelimit
import indeed_routing

ROOT_DOC = "docs/linkedin-integration-design-v2.md"


def _queries_for(profile: dict, pol: dict) -> list[dict]:
    """Profile queries, narrowed by a per-source allow-list when present.

    The allow-list is written as "term@location" so profile.yaml stays readable.
    An unmatched entry is ignored rather than silently dropping every query.
    """
    all_q = profile["search"]["queries"]
    allow = pol.get("queries")
    if not allow:
        return all_q
    wanted = {str(x).strip() for x in allow}
    picked = [q for q in all_q if f"{q['term']}@{q['location']}" in wanted]
    return picked or all_q


def _hours_until_next_window(bpol: dict) -> int:
    """Hours from now until the budget's hours window next opens."""
    now = dt.datetime.now()
    delta = budget.next_hours_open(bpol, now) - now
    return max(1, int(delta.total_seconds() // 3600) + 1)

ROOT = Path(__file__).parent
OUT = ROOT / "output"
# country_indeed is required by JobSpy even for non-Indeed sites; unused there.
DEFAULT_INDEED = indeed_routing.DEFAULT_COUNTRY


def collect_jobspy(profile: dict, lookback: int, sites: list[str],
                   results: int, errors: list[str],
                   con, force: bool = False) -> list[dict]:
    """Collect from each JobSpy site separately, respecting its rate limits.

    One site at a time, not all sites per query: that is what makes per-source
    cooldown, backoff and request spacing possible at all. Health is tracked as
    `jobspy:<site>` so a LinkedIn block can never be mistaken for an Indeed one.
    """
    from jobspy import scrape_jobs

    rows: list[dict] = []
    for site in sites:
        source = f"jobspy:{site}"
        pol = ratelimit.policy(profile, site)
        allowed, reason = ratelimit.check(con, source, pol, force=force)
        if not allowed:
            db.record_source_skip(con, source, reason)
            print(f"  {source:52s} -> SKIP {reason}", file=sys.stderr)
            errors.append(f"{source}: skipped, {reason}")
            continue
        if reason:                      # forced through a live cooldown
            print(f"  {source:52s} -> {reason}", file=sys.stderr)

        budgeted = site == "linkedin"
        bpol = budget.policy(profile, site) if budgeted else None
        queries = _queries_for(profile, pol)
        site_results = int(pol.get("results_wanted") or results)
        site_lookback = int(pol.get("lookback_hours") or lookback)

        site_rows: list[dict] = []
        site_errors: list[str] = []
        skipped_region_queries = 0
        throttled = False
        for i, q in enumerate(queries):
            label = f"{source}:{q['term']}@{q['location']}"

            # Indeed is one site per country; a region query cannot run there.
            # Skipped before any request, so it never reads as a zero-row block.
            country = DEFAULT_INDEED
            if site == "indeed":
                country, why = indeed_routing.route(q, profile)
                if country is None:
                    skipped_region_queries += 1
                    print(f"  {label:52s} -> SKIP {why}", file=sys.stderr)
                    continue

            # Budget gate, checked per request because that is the unit that
            # leaves the machine. results_wanted == jobs_per_page keeps
            # 1 query == 1 request; test_scan_budget asserts it.
            if budgeted:
                spendable, why = budget.check(con, bpol, source)
                if not spendable:
                    db.record_source_skip(con, source, why)
                    print(f"  {source:52s} -> BUDGET STOP {why}", file=sys.stderr)
                    errors.append(f"{source}: {why}")
                    break
                budget.pace(bpol, first=(i == 0))
            else:
                ratelimit.space_requests(pol, first=(i == 0))

            exc: BaseException | None = None
            df = None
            if budgeted:
                budget.spend(con, source, label)   # counted even if it 429s
            try:
                df = scrape_jobs(
                    site_name=[site],
                    search_term=q["term"],
                    location=q["location"],
                    country_indeed=country,
                    results_wanted=site_results,
                    hours_old=site_lookback,
                    is_remote=bool(q.get("remote")),
                    description_format="plain",
                    verbose=0,
                )
            except Exception as e:                 # Indeed-shaped failure
                exc = e

            out = outcome.read_outcome(df, site, exc)
            for r in out.rows:
                r["search_term"] = q["term"]
            site_rows.extend(out.rows)

            if out.rate_limited:
                hours = ratelimit.backoff_hours(
                    pol, db.source_fail_streak(con, source) + 1)
                if pol.get("stop_day_on_429") and bpol:
                    hours = max(hours, _hours_until_next_window(bpol))
                streak, until = db.record_rate_limit(
                    con, source, f"{label}: {out.problem}", hours)
                tag = "PARTIAL, " if out.partial else ""
                print(f"  {label:52s} -> {len(out.rows):3d} RATE LIMITED ({tag}"
                      f"hit {streak}), parked {hours}h until {until}",
                      file=sys.stderr)
                errors.append(f"{source}: rate limited, parked {hours}h until {until}")
                site_errors.append(f"{label}: {out.problem}")
                throttled = True
                break                  # stop hitting a source that said no
            if out.problem:
                site_errors.append(f"{label}: {out.problem}")
                errors.append(f"{label}: {out.problem}")
                print(f"  {label:52s} -> {len(out.rows):3d} ERROR {out.problem}",
                      file=sys.stderr)
            else:
                flag = " SOFT-BLOCK?" if out.soft_blocked else ""
                print(f"  {label:52s} -> {len(out.rows):3d}{flag}", file=sys.stderr)
                if out.soft_blocked:
                    errors.append(f"{label}: zero rows with throttle wording")

        rows.extend(site_rows)
        if skipped_region_queries == len(queries) and not site_rows:
            message = "all configured queries are region-only; Indeed is per-country"
            errors.append(f"{source}: {message}")
            site_errors.append(message)
        if not throttled:
            db.record_source(con, source, len(site_rows),
                             "; ".join(site_errors)[:400])
    return rows


def collect_boards(max_detail: int, errors: list[str], con) -> list[dict]:
    import boards

    rows: list[dict] = []
    for name, fn in boards.SOURCES.items():
        try:
            got = fn(max_detail)
            rows.extend(got)
            db.record_source(con, name, len(got), "")
            print(f"  {('board:' + name):52s} -> {len(got):3d}", file=sys.stderr)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            db.record_source(con, name, 0, str(exc)[:400])
            print(f"  {('board:' + name):52s} -> ERROR {exc}", file=sys.stderr)
    return rows


def run(lookback: int | None = None, sites: list[str] | None = None,
        results: int = 40, max_detail: int = 40, sources: str = "all",
        min_score: int | None = None, force: bool = False) -> dict:
    profile = core.load_profile()
    rx = core.build_regexes(profile)
    con = db.init()
    started = db.now()

    lookback = lookback if lookback is not None else profile["cadence"]["lookback_hours"]
    sites = sites or profile["cadence"]["jobspy_sites"]
    min_score = min_score if min_score is not None else profile["scoring"]["min_score"]
    shortlist_at = profile["scoring"]["shortlist_score"]

    errors: list[str] = []
    raw: list[tuple[dict, str]] = []
    used: list[str] = []

    if sources in ("all", "jobspy"):
        used.append("jobspy")
        raw += [(r, "jobspy") for r in
                collect_jobspy(profile, lookback, sites, results, errors, con,
                               force=force)]
    if sources in ("all", "boards"):
        used.append("boards")
        raw += [(r, r.get("site", "boards")) for r in
                collect_boards(max_detail, errors, con)]

    kept: list[dict] = []
    seen_keys: set[str] = set()
    for row, site in raw:
        eligibility = core.location_decision(row, profile)
        if eligibility == "incompatible":
            # Do not create a new incompatible role or silently leave an older
            # auto-shortlisted copy recommended after its location changed.
            key = core.dedupe_key(row)
            existing = con.execute("SELECT status FROM jobs WHERE id=?", (key,)).fetchone()
            if existing and existing["status"] in ("new", "shortlisted", "briefed"):
                rec = core.normalise(row, site)
                fit, _ = core.score(row, rx)
                rec.update(id=key, fit=fit,
                           why="location incompatible: verify on employer posting",
                           lang_flags=core.language_flags(row, rx))
                db.upsert_job(con, rec)
                if existing["status"] != "new":
                    db.set_status(con, key, "new",
                                  "Location changed to incompatible; review before re-shortlisting")
            continue
        if not core.passes_filters(row, rx, profile):
            continue
        key = core.dedupe_key(row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rec = core.normalise(row, site)
        fit, why = core.score(row, rx)
        if fit < min_score:
            continue
        rec.update(id=key, fit=fit, why="; ".join(why +
                   (["eligibility unverified"] if eligibility == "unknown" else [])),
                   lang_flags=core.language_flags(row, rx))
        kept.append(rec)

    new_ids = []
    for rec in kept:
        if db.upsert_job(con, rec):
            new_ids.append(rec["id"])
            if rec["fit"] >= shortlist_at and "eligibility unverified" not in rec["why"]:
                db.set_status(con, rec["id"], "shortlisted",
                              f"auto: fit {rec['fit']} >= {shortlist_at}")
    con.commit()

    scan_id = db.log_scan(con, started, lookback, used, len(raw), len(kept),
                          len(new_ids), errors)

    OUT.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    csv_path = OUT / f"scan_{stamp}.csv"
    cols = ["id", "fit", "why", "title", "company", "location", "is_remote",
            "date_posted", "salary_min", "salary_max", "currency", "site",
            "url", "lang_flags"]
    with csv_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(kept, key=lambda r: -r["fit"]))

    return {"scan_id": scan_id, "raw": len(raw), "kept": len(kept),
            "new": len(new_ids), "new_ids": new_ids, "errors": errors,
            "csv": str(csv_path), "shortlist_at": shortlist_at,
            "rows": sorted(kept, key=lambda r: -r["fit"])}
