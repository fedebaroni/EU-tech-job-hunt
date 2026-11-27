#!/usr/bin/env python
"""Product-specific startup job boards, as a second collector next to hunt.py.

JobSpy covers Indeed/LinkedIn. This covers the three product-only EU boards
that are open to plain HTTP (verified 2026-11-19):

  workinproduct.eu   JSON-LD ItemList per listing page, JobPosting per job page
  remotepmjobs.com   Astro island payload with ATS links + enrichment metadata
  thebench.jobs      job links per listing page, JobPosting per job page

Shares hunt.py's scorer and seen.json, so a role already seen on Indeed is not
re-flagged as NEW here.

Usage:
    ./.venv/bin/python boards.py                       # all sources
    ./.venv/bin/python boards.py --sources remotepmjobs
    ./.venv/bin/python boards.py --min-score 6 --max-detail 40
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

import requests

from hunt import EU_HINT, NON_EU, TITLE_BAD, TITLE_OK, score

ROOT = Path(__file__).parent
OUT = ROOT / "output"
SEEN = ROOT / "seen.json"

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
TIMEOUT = 30

# Listing pages to sweep per source. Keep these narrow: every extra page costs
# a round trip and the boards overlap heavily.
WIP_PAGES = [
    "https://workinproduct.eu/jobs/in/netherlands",
    "https://workinproduct.eu/jobs/remote",
]
RPM_PAGES = [
    "https://remotepmjobs.com/remote-pm-jobs-last-week",
    "https://remotepmjobs.com/pm-jobs-in-europe",
]
BENCH_PAGES = [
    "https://thebench.jobs/departments/product",
    "https://thebench.jobs/jobs/country/netherlands",
]

LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def fetch(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    # These boards omit charset in Content-Type, and requests then falls back to
    # latin-1, which turns "Nuitée" into "NuitÃ©e". Force UTF-8.
    if not r.encoding or r.encoding.lower() in ("iso-8859-1", "ascii"):
        r.encoding = "utf-8"
    return r.text


def fetch_many(urls: list[str], workers: int = 6) -> dict[str, str]:
    out: dict[str, str] = {}
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fetch, u): u for u in urls}
        for f in cf.as_completed(futs):
            u = futs[f]
            try:
                out[u] = f.result()
            except Exception as exc:
                print(f"    fetch failed {u}: {exc}", file=sys.stderr)
    return out


def ld_blocks(page: str) -> list[dict]:
    blocks = []
    for raw in LD_RE.findall(page):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        blocks.extend(obj if isinstance(obj, list) else [obj])
    return blocks


def job_posting(page: str) -> dict | None:
    for b in ld_blocks(page):
        if b.get("@type") == "JobPosting":
            return b
    return None


def flatten_location(jp: dict) -> str:
    loc = jp.get("jobLocation")
    places = loc if isinstance(loc, list) else [loc]
    bits = []
    for p in places:
        if not isinstance(p, dict):
            continue
        addr = p.get("address") or {}
        for key in ("addressLocality", "addressRegion", "addressCountry"):
            v = addr.get(key)
            if isinstance(v, dict):
                v = v.get("name")
            if v and v not in bits:
                bits.append(str(v))
    if str(jp.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        bits.append("Remote")
    return ", ".join(bits)


def row_from_jobposting(jp: dict, url: str, site: str) -> dict:
    org = jp.get("hiringOrganization") or {}
    desc = re.sub(r"<[^>]+>", " ", str(jp.get("description") or ""))
    return {
        "title": str(jp.get("title") or "").strip(),
        "company": str(org.get("name") or "").strip() if isinstance(org, dict) else "",
        "location": flatten_location(jp),
        "description": html.unescape(desc)[:6000],
        "date_posted": str(jp.get("datePosted") or "")[:10],
        "is_remote": str(jp.get("jobLocationType", "")).upper() == "TELECOMMUTE",
        "job_url": url,
        "site": site,
        "search_term": site,
    }


# --- source: workinproduct.eu ------------------------------------------------
def src_workinproduct(max_detail: int) -> list[dict]:
    urls: list[str] = []
    for page_html in fetch_many(WIP_PAGES).values():
        for b in ld_blocks(page_html):
            if b.get("@type") == "ItemList":
                for item in b.get("itemListElement", []):
                    u = item.get("url")
                    name = str(item.get("name") or "")
                    if u and TITLE_OK.search(name) and not TITLE_BAD.search(name):
                        urls.append(u)
    urls = list(dict.fromkeys(urls))[:max_detail]
    rows = []
    for u, page in fetch_many(urls).items():
        jp = job_posting(page)
        if jp:
            rows.append(row_from_jobposting(jp, u, "workinproduct"))
    return rows


# --- source: remotepmjobs.com ------------------------------------------------
# The listing page ships an Astro island payload: HTML-escaped JSON where every
# scalar is wrapped as [0, value]. No detail fetch needed, everything is inline.
RPM_FIELDS = re.compile(
    r'"url":\[0,"(?P<url>[^"]+)"\].{0,200}?'
    r'"title":\[0,"(?P<title>[^"]+)"\].{0,200}?'
    r'"companyName":\[0,"(?P<company>[^"]+)"\]'
    r'(?P<rest>.{0,1400}?)"isFeatured"',
    re.S,
)


def _rpm_field(blob: str, key: str) -> str:
    m = re.search(rf'"{key}":\[0,"?([^",\]]*)"?\]', blob)
    return m.group(1) if m else ""


def src_remotepmjobs(max_detail: int) -> list[dict]:
    rows: list[dict] = []
    for page_html in fetch_many(RPM_PAGES).values():
        page = html.unescape(page_html)
        for m in RPM_FIELDS.finditer(page):
            rest = m.group("rest")
            regions = re.search(r'"locationEligibleRegions":\[1,\[(.*?)\]\]', rest)
            regions_s = regions.group(1) if regions else ""
            geo = _rpm_field(rest, "geoRestriction")
            if geo in ("null", "None"):
                geo = ""
            # Keep only roles a candidate in the Netherlands could actually take:
            # an explicit EU/EMEA/NL/UK region, or no region restriction at all.
            scope = f"{regions_s} {geo}".lower()
            eu_ok = re.search(r"europe|\beu\b|emea|worldwide|global|netherlands|\bnl\b|\buk\b",
                              scope)
            if scope.strip() and not eu_ok:
                continue
            title = m.group("title")
            if not TITLE_OK.search(title) or TITLE_BAD.search(title):
                continue
            loc_bits = [b for b in re.findall(r'"([a-z]{2,})"', regions_s)]
            rows.append({
                "title": title,
                "company": m.group("company"),
                "location": (", ".join(loc_bits) or geo or "Remote") + " (remote)",
                "description": f"{_rpm_field(rest, 'companyIndustry')} "
                               f"{_rpm_field(rest, 'productArea')} "
                               f"seniority={_rpm_field(rest, 'seniority')} "
                               f"technical={_rpm_field(rest, 'technicalPm')} "
                               f"platform={_rpm_field(rest, 'platformPm')}",
                "date_posted": _rpm_field(rest, "datePostedOn")[:10],
                "is_remote": True,
                "min_amount": _rpm_field(rest, "salaryMin"),
                "max_amount": _rpm_field(rest, "salaryMax"),
                "currency": _rpm_field(rest, "salaryCurrency"),
                "job_url": m.group("url"),
                "site": "remotepmjobs",
                "search_term": "remotepmjobs",
            })
    return rows[: max_detail * 2]


# --- source: thebench.jobs ---------------------------------------------------
def src_thebench(max_detail: int) -> list[dict]:
    paths: list[str] = []
    for page_html in fetch_many(BENCH_PAGES).values():
        paths.extend(re.findall(r'href="(/jobs/[^"?#]+)"', page_html))
    urls = ["https://thebench.jobs" + p for p in dict.fromkeys(paths)][:max_detail]
    rows = []
    for u, page in fetch_many(urls).items():
        jp = job_posting(page)
        if jp:
            rows.append(row_from_jobposting(jp, u, "thebench"))
    return rows


SOURCES = {
    "workinproduct": src_workinproduct,
    "remotepmjobs": src_remotepmjobs,
    "thebench": src_thebench,
}


def dedupe_key(row: dict) -> str:
    title = re.sub(r"[^a-z ]", "", row["title"].lower()).strip()
    return f"{row['company'].lower().strip()}|{title}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--min-score", type=int, default=4)
    ap.add_argument("--max-detail", type=int, default=60,
                    help="max job pages fetched per source")
    args = ap.parse_args()

    rows: list[dict] = []
    for name in [s.strip() for s in args.sources.split(",") if s.strip()]:
        fn = SOURCES.get(name)
        if not fn:
            print(f"  unknown source: {name}", file=sys.stderr)
            continue
        try:
            got = fn(args.max_detail)
            rows.extend(got)
            print(f"  {name:16s} -> {len(got):3d}", file=sys.stderr)
        except Exception as exc:
            print(f"  {name:16s} -> ERROR {exc}", file=sys.stderr)

    if not rows:
        print("No rows from any board source.")
        return 1

    # Same filters as hunt.py, applied to plain dicts.
    kept, seen_keys = [], set()
    for r in rows:
        if not r["title"] or not TITLE_OK.search(r["title"]) or TITLE_BAD.search(r["title"]):
            continue
        loc = r.get("location", "")
        if NON_EU.search(loc):
            continue
        if not (EU_HINT.search(loc) or r.get("is_remote")):
            continue
        k = dedupe_key(r)
        if k in seen_keys:
            continue
        seen_keys.add(k)
        r["dedupe_key"] = k
        pts, why = score(r)
        r["fit"], r["why"] = pts, "; ".join(why)
        if pts >= args.min_score:
            kept.append(r)

    kept.sort(key=lambda r: r["fit"], reverse=True)

    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    for r in kept:
        r["is_new"] = r["dedupe_key"] not in seen
    SEEN.write_text(json.dumps(sorted(seen | {r["dedupe_key"] for r in kept})))

    OUT.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    csv_path = OUT / f"boards_{stamp}.csv"
    cols = ["is_new", "fit", "why", "title", "company", "location", "is_remote",
            "date_posted", "min_amount", "max_amount", "currency", "site",
            "job_url", "search_term"]
    import csv as _csv
    with csv_path.open("w", newline="") as fh:
        w = _csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(kept)

    print(f"\nraw {len(rows)} -> filtered {len(kept)} "
          f"(new: {sum(1 for r in kept if r['is_new'])})")
    print(f"saved: {csv_path}\n")
    for r in kept[:25]:
        flag = "NEW " if r["is_new"] else "    "
        print(f"{flag}[{r['fit']:>2}] {r['title'][:58]:58s} | {r['company'][:24]:24s} | "
              f"{r['location'][:26]:26s} | {r['why']}")
        print(f"          {r['job_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
