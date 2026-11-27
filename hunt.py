#!/usr/bin/env python
"""EU-remote / NL-hybrid product-role hunt built on JobSpy.

Usage:
    ./.venv/bin/python hunt.py                 # default: last 72h, NL + EU remote
    ./.venv/bin/python hunt.py --hours 168     # last week
    ./.venv/bin/python hunt.py --sites indeed  # skip LinkedIn (it 429s on bursts)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import pandas as pd
from jobspy import scrape_jobs

ROOT = Path(__file__).parent
OUT = ROOT / "output"
SEEN = ROOT / "seen.json"

# --- what we're looking for -------------------------------------------------
SEARCHES = [
    # (search_term, location, country_indeed, is_remote)
    ("senior product manager", "Netherlands", "Netherlands", False),
    ("founding product manager", "Netherlands", "Netherlands", False),
    ("head of product", "Netherlands", "Netherlands", False),
    ("AI product manager", "Netherlands", "Netherlands", False),
    ("product manager AI", "Netherlands", "Netherlands", False),
    # EU-wide remote
    ("senior product manager remote", "Europe", "Netherlands", True),
    ("founding product manager remote", "Europe", "Netherlands", True),
    ("AI product manager remote", "Europe", "Netherlands", True),
]

TITLE_OK = re.compile(
    r"\b(?:product manager|product owner|head of product|director of product|"
    r"principal product|group product manager|product lead|cpo|vp product)\b",
    re.I,
)
TITLE_BAD = re.compile(
    r"\b(?:intern|internship|stage|werkstudent|junior|graduate|assistant|"
    r"product marketing|marketing manager|sales|recruiter|engineer|developer|"
    r"designer|analyst|scrum master|support)\b",
    re.I,
)
SENIOR = re.compile(r"\b(?:senior|sr\.?|lead|principal|staff|head|director|founding|vp)\b", re.I)
AI_SIG = re.compile(r"\b(?:ai|ml|machine learning|llm|genai|generative|agent)\b", re.I)

# EU / remote-eligibility heuristics on the location string
EU_HINT = re.compile(
    r"\b(?:netherlands|nederland|amsterdam|utrecht|rotterdam|den haag|the hague|eindhoven|"
    r"europe|emea|eu|remote|anywhere|germany|belgium|spain|portugal|france|ireland|"
    r"poland|sweden|denmark|italy|uk|united kingdom)\b",
    re.I,
)
NON_EU = re.compile(r"\b(?:united states|usa|us only|canada|india|brazil|australia|singapore)\b", re.I)


def score(row) -> tuple[int, list[str]]:
    """Fit score 0-10 with reasons, tuned to the target role set."""
    pts, why = 0, []
    title = str(row.get("title") or "")
    loc = str(row.get("location") or "")
    desc = str(row.get("description") or "")[:4000]

    if re.search(r"\bfounding\b", title, re.I):
        pts += 4; why.append("founding")
    elif re.search(r"\bhead of product|director of product|vp product\b", title, re.I):
        pts += 3; why.append("head/director")
    elif SENIOR.search(title):
        pts += 3; why.append("senior+")
    else:
        why.append("level unclear")

    if AI_SIG.search(title):
        pts += 3; why.append("AI in title")
    elif AI_SIG.search(desc):
        pts += 1; why.append("AI in JD")

    if bool(row.get("is_remote")) or re.search(r"remote", loc, re.I):
        pts += 2; why.append("remote")
    elif re.search(r"hybrid", desc, re.I):
        pts += 2; why.append("hybrid")
    elif re.search(r"netherlands|amsterdam|utrecht|rotterdam|den haag|eindhoven", loc, re.I):
        pts += 2; why.append("NL onsite-ish")

    if re.search(r"\b(b2b|saas|platform|api|integration|workflow)\b", desc, re.I):
        pts += 1; why.append("B2B/SaaS")
    if re.search(r"\b(agri|agro|food|dairy|farm|commodit)\w*", desc, re.I):
        pts += 1; why.append("ag/food")

    return min(pts, 10), why


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=72)
    ap.add_argument("--results", type=int, default=40)
    ap.add_argument("--sites", default="indeed,linkedin")
    ap.add_argument("--min-score", type=int, default=4)
    args = ap.parse_args()

    sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    OUT.mkdir(exist_ok=True)
    frames, errors = [], []

    for term, loc, country, remote in SEARCHES:
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=term,
                location=loc,
                country_indeed=country,
                results_wanted=args.results,
                hours_old=args.hours,
                is_remote=remote,
                description_format="plain",
                verbose=0,
            )
            if df is not None and len(df):
                df["search_term"] = term
                frames.append(df)
            print(f"  {term:38s} @ {loc:12s} -> {0 if df is None else len(df):3d}", file=sys.stderr)
        except Exception as exc:  # one bad board must not kill the run
            errors.append(f"{term}@{loc}: {exc}")
            print(f"  {term:38s} @ {loc:12s} -> ERROR {exc}", file=sys.stderr)

    if not frames:
        print("No results. Errors:\n" + "\n".join(errors))
        return 1

    jobs = pd.concat(frames, ignore_index=True)
    jobs["title"] = jobs["title"].astype(str)
    jobs["location"] = jobs["location"].astype(str)

    before = len(jobs)
    jobs = jobs[jobs["title"].str.contains(TITLE_OK)]
    jobs = jobs[~jobs["title"].str.contains(TITLE_BAD)]
    jobs = jobs[jobs["location"].str.contains(EU_HINT) | jobs["is_remote"].fillna(False)]
    jobs = jobs[~jobs["location"].str.contains(NON_EU)]

    jobs["dedupe_key"] = (
        jobs["company"].astype(str).str.lower().str.strip()
        + "|"
        + jobs["title"].str.lower().str.replace(r"[^a-z ]", "", regex=True).str.strip()
    )
    jobs = jobs.drop_duplicates("dedupe_key")

    scored = jobs.apply(score, axis=1)
    jobs["fit"] = [s for s, _ in scored]
    jobs["why"] = ["; ".join(w) for _, w in scored]
    jobs = jobs[jobs["fit"] >= args.min_score].sort_values("fit", ascending=False)

    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    jobs["is_new"] = ~jobs["dedupe_key"].isin(seen)
    SEEN.write_text(json.dumps(sorted(seen | set(jobs["dedupe_key"]))))

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    cols = [c for c in ["is_new", "fit", "why", "title", "company", "location", "is_remote",
                        "date_posted", "min_amount", "max_amount", "currency", "site",
                        "job_url", "search_term"] if c in jobs.columns]
    csv_path = OUT / f"jobs_{stamp}.csv"
    jobs[cols].to_csv(csv_path, index=False)

    print(f"\nraw {before} -> filtered {len(jobs)} (new: {int(jobs['is_new'].sum())})")
    print(f"saved: {csv_path}\n")
    for _, r in jobs.head(25).iterrows():
        flag = "NEW " if r["is_new"] else "    "
        print(f"{flag}[{r['fit']:>2}] {r['title'][:58]:58s} | {str(r['company'])[:24]:24s} | "
              f"{r['location'][:26]:26s} | {r['why']}")
        print(f"          {r['job_url']}")
    if errors:
        print("\nerrors:\n  " + "\n  ".join(errors))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())