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

import core
import db

ROOT = Path(__file__).parent
OUT = ROOT / "output"


def collect_jobspy(profile: dict, lookback: int, sites: list[str],
                   results: int, errors: list[str],
                   con) -> list[dict]:
    from jobspy import scrape_jobs

    rows: list[dict] = []
    for q in profile["search"]["queries"]:
        label = f"jobspy:{q['term']}@{q['location']}"
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=q["term"],
                location=q["location"],
                country_indeed="Netherlands",
                results_wanted=results,
                hours_old=lookback,
                is_remote=bool(q.get("remote")),
                description_format="plain",
                verbose=0,
            )
            got = [] if df is None or not len(df) else df.to_dict("records")
            for r in got:
                r["search_term"] = q["term"]
            rows.extend(got)
            print(f"  {label:52s} -> {len(got):3d}", file=sys.stderr)
        except Exception as exc:
            errors.append(f"{label}: {exc}")
            print(f"  {label:52s} -> ERROR {exc}", file=sys.stderr)
    db.record_source(con, "jobspy", len(rows),
                     "; ".join(e for e in errors if e.startswith("jobspy"))[:400])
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
        min_score: int | None = None) -> dict:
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
                collect_jobspy(profile, lookback, sites, results, errors, con)]
    if sources in ("all", "boards"):
        used.append("boards")
        raw += [(r, r.get("site", "boards")) for r in
                collect_boards(max_detail, errors, con)]

    kept: list[dict] = []
    seen_keys: set[str] = set()
    for row, site in raw:
        if not core.passes_filters(row, rx):
            continue
        key = core.dedupe_key(row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rec = core.normalise(row, site)
        fit, why = core.score(row, rx)
        if fit < min_score:
            continue
        rec.update(id=key, fit=fit, why="; ".join(why),
                   lang_flags=core.language_flags(row, rx))
        kept.append(rec)

    new_ids = []
    for rec in kept:
        if db.upsert_job(con, rec):
            new_ids.append(rec["id"])
            if rec["fit"] >= shortlist_at:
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
