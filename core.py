"""Shared config, filtering and scoring for the job-hunt pipeline.

Everything that decides "is this role relevant and how relevant" lives here and
is driven by profile.yaml, so tuning the hunt means editing config, not code.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parent
PROFILE_PATH = ROOT / "profile.yaml"
EVIDENCE_PATH = ROOT / "evidence.yaml"

STATUSES = ["new", "shortlisted", "briefed", "applied", "replied",
            "interviewing", "offer", "rejected", "dropped"]


def _require(path: Path, example: str) -> Path:
    """Fail with an actionable message instead of a bare FileNotFoundError."""
    if not path.exists():
        raise SystemExit(
            f"missing {path.name}. This repository ships {example} instead, so your\n"
            f"personal details are never committed. Create your own copy with:\n"
            f"    cp {example} {path.name}\n"
            f"then edit it."
        )
    return path


def load_profile(path: Path | None = None) -> dict:
    p = path or _require(PROFILE_PATH, "profile.example.yaml")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def load_evidence(path: Path | None = None) -> dict:
    p = path or _require(EVIDENCE_PATH, "evidence.example.yaml")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def profile_setup_issues(profile: dict) -> list[str]:
    """Required user choices before a copied template may contact job boards."""
    candidate = profile.get("candidate") or {}
    search = profile.get("search") or {}
    issues = []
    if str(candidate.get("name") or "").strip().lower() in {"", "your name"}:
        issues.append("Set candidate.name in profile.yaml")
    if str(candidate.get("based_in") or "").strip().lower() in {"", "your country"}:
        issues.append("Set candidate.based_in in profile.yaml")
    if not str(candidate.get("work_authorisation") or "").strip():
        issues.append("Set candidate.work_authorisation in profile.yaml")
    if search.get("target_confirmed") is False:
        issues.append("Review search queries and geography, then set search.target_confirmed: true")
    if not search.get("queries") or not search.get("titles_include"):
        issues.append("Set search.queries and search.titles_include in profile.yaml")
    return issues


def require_profile_ready(profile: dict) -> None:
    issues = profile_setup_issues(profile)
    if issues:
        raise SystemExit("Complete profile.yaml before scanning:\n  - " + "\n  - ".join(issues))


def usable_evidence(evidence: dict) -> list[dict]:
    """Candidate claims with an explicit id, statement and proof, not TODOs."""
    return [item for item in evidence.get("evidence", [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
            and str(item.get("claim") or "").strip()
            and str(item.get("proof") or "").strip()
            and not any(str(item.get(key) or "").strip().upper().startswith("TODO")
                        for key in ("claim", "proof"))]


def document_profile_issues(profile: dict) -> list[str]:
    """Personal fields required before a CV, brief or interview pack."""
    candidate_data = candidate(profile)
    issues = []
    if candidate_data["name"].lower() in {"", "your name"}:
        issues.append("Set candidate.name in profile.yaml")
    if candidate_data["email"].lower() in {"", "you@example.com"}:
        issues.append("Set candidate.email in profile.yaml")
    if not candidate_data["summary"] or candidate_data["summary"].upper().startswith("TODO"):
        issues.append("Set candidate.summary in profile.yaml")
    return issues


def require_documents_ready(profile: dict, evidence: dict) -> None:
    issues = document_profile_issues(profile)
    if issues:
        raise SystemExit("Complete candidate details before documents:\n  - " +
                         "\n  - ".join(issues))
    require_evidence_ready(evidence)


def require_evidence_ready(evidence: dict) -> None:
    if not usable_evidence(evidence):
        raise SystemExit("Fill at least one truthful claim and proof in evidence.yaml "
                         "before preparing candidate-specific documents.")


# --- candidate identity -----------------------------------------------------
# Document file names, letter headers and the interview prep pack all need the
# candidate's name and contact details. They live in profile.yaml so that no
# module hardcodes a person, which is what makes this repository shareable.

def candidate(profile: dict | None = None) -> dict:
    c = dict((profile or load_profile()).get("candidate") or {})
    return {
        "name": (c.get("name") or "Your Name").strip(),
        "based_in": (c.get("based_in") or "").strip(),
        "email": (c.get("email") or "").strip(),
        "phone": (c.get("phone") or "").strip(),
        "linkedin": (c.get("linkedin") or "").strip(),
        "work_authorisation": (c.get("work_authorisation") or "").strip(),
        "available_from": (c.get("available_from") or "").strip(),
        "summary": " ".join((c.get("summary") or "").split()),
    }


def candidate_name(profile: dict | None = None) -> str:
    return candidate(profile)["name"]


def cv_filename(label: str, ext: str = "html", profile: dict | None = None) -> str:
    """Naming convention: 'CV <Name>, <Company>.<ext>'. No leading numbers."""
    return f"CV {candidate_name(profile)}, {label}.{ext.lstrip('.')}"


def letter_filename(label: str, ext: str = "html", profile: dict | None = None) -> str:
    return f"Cover letter {candidate_name(profile)}, {label}.{ext.lstrip('.')}"


def contact_lines(profile: dict | None = None) -> list[str]:
    """Non-empty contact fragments, in the order letters print them."""
    c = candidate(profile)
    first = [x for x in (c["based_in"], c["work_authorisation"]) if x]
    second = [x for x in (c["email"], c["phone"], c["linkedin"]) if x]
    return [" | ".join(first), " | ".join(second)]


def _alt(words: list[str]) -> str:
    """Non-capturing alternation. Capturing groups make pandas warn."""
    return "(?:" + "|".join(re.escape(w.strip()) for w in words if w.strip()) + ")"


def build_regexes(profile: dict) -> dict[str, re.Pattern]:
    s, g, i, l = (profile["search"], profile["geography"],
                  profile["industries"], profile["languages"])
    return {
        "title_ok": re.compile(r"\b" + _alt(s["titles_include"]) + r"\b", re.I),
        "title_bad": re.compile(r"\b" + _alt(s["titles_exclude"]) + r"\b", re.I),
        "senior": re.compile(r"\b" + _alt(s["seniority_markers"]) + r"\.?\b", re.I),
        "ai": re.compile(r"\b" + _alt(s["ai_markers"]) + r"\b", re.I),
        "geo_ok": re.compile(r"\b" + _alt(g["include_hints"]) + r"\b", re.I),
        "geo_bad": re.compile(r"\b" + _alt(g["exclude_hints"]) + r"\b", re.I),
        "founding": re.compile(r"\bfounding\b", re.I),
        "head": re.compile(r"\b(?:head of product|director of product|vp product|cpo)\b", re.I),
        "nl": re.compile(r"\b(?:netherlands|nederland|amsterdam|utrecht|rotterdam|"
                         r"den haag|the hague|eindhoven)\b", re.I),
        "b2b": re.compile(r"\b" + _alt(i["bonus"]["b2b_saas"]) + r"\w*", re.I),
        "ag": re.compile(r"\b" + _alt(i["bonus"]["ag_food"]) + r"\w*", re.I),
        "lang_flag": re.compile(r"\b" + _alt(l["flag_if_required"]) + r"\b", re.I),
    }


def _txt(row: dict, key: str, limit: int | None = None) -> str:
    v = row.get(key)
    s = "" if v is None else str(v)
    return s[:limit] if limit else s


def score(row: dict, rx: dict[str, re.Pattern]) -> tuple[int, list[str]]:
    """Fit 0-10 with reasons. Same shape as the original hunt.py scorer."""
    pts, why = 0, []
    title, loc = _txt(row, "title"), _txt(row, "location")
    desc = _txt(row, "description", 4000)

    if rx["founding"].search(title):
        pts += 4; why.append("founding")
    elif rx["head"].search(title):
        pts += 3; why.append("head/director")
    elif rx["senior"].search(title):
        pts += 3; why.append("senior+")
    else:
        why.append("level unclear")

    if rx["ai"].search(title):
        pts += 3; why.append("AI in title")
    elif rx["ai"].search(desc):
        pts += 1; why.append("AI in JD")

    if bool(row.get("is_remote")) or re.search(r"remote", loc, re.I):
        pts += 2; why.append("remote")
    elif re.search(r"hybrid", desc, re.I):
        pts += 2; why.append("hybrid")
    elif rx["nl"].search(loc):
        pts += 2; why.append("NL onsite-ish")

    if rx["b2b"].search(desc):
        pts += 1; why.append("B2B/SaaS")
    if rx["ag"].search(desc):
        pts += 1; why.append("ag/food")

    return min(pts, 10), why


EU_COUNTRIES = frozenset({
    "austria", "belgium", "bulgaria", "croatia", "cyprus", "czech republic",
    "denmark", "estonia", "finland", "france", "germany", "greece",
    "hungary", "ireland", "italy", "latvia", "lithuania", "luxembourg",
    "malta", "netherlands", "poland", "portugal", "romania", "slovakia",
    "slovenia", "spain", "sweden",
})
NON_EU_COUNTRIES = frozenset({
    "japan", "united states", "usa", "u.s.", "us", "united kingdom", "uk",
    "canada", "india", "brazil", "australia", "singapore", "china",
    "argentina", "south africa", "philippines", "mexico", "norway",
    "switzerland", "saudi arabia", "turkey", "korea", "israel",
})


def _names_in(text: str, names: frozenset[str]) -> set[str]:
    return {name for name in names if re.search(r"\b" + re.escape(name) + r"\b", text, re.I)}


def location_decision(row: dict, profile: dict) -> str:
    """Conservative eligibility: eligible, incompatible or unknown.

    A remote flag is not permission to work from every country. Free-text
    geography cannot prove legal eligibility, so ambiguous jobs stay visible
    without automatic shortlisting.
    """
    loc = _txt(row, "location").lower()
    home = str(profile.get("candidate", {}).get("based_in") or "").lower().strip()
    home_country = ("netherlands" if re.search(
        r"\b(?:netherlands|nederland|amsterdam|utrecht|rotterdam|den haag|the hague|eindhoven)\b",
        home) else home)
    remote = bool(row.get("is_remote")) or bool(re.search(r"\bremote\b", loc))
    home_named = bool(home_country and _names_in(loc, frozenset({home_country})))
    nl_named = home_country == "netherlands" and bool(re.search(
        r"\b(?:netherlands|nederland|nl|amsterdam|utrecht|rotterdam|den haag|the hague|eindhoven)\b",
        loc))
    if not remote:
        return "eligible" if home_named or nl_named else "unknown"
    countries = _names_in(loc, EU_COUNTRIES | NON_EU_COUNTRIES)
    restricted = bool(re.search(r"\b(?:only|within|based in|residents of|must live in)\b", loc))
    # A narrower residency rule wins over broad "Europe" or "worldwide" text.
    if restricted and countries:
        return "eligible" if home_named or nl_named else "incompatible"
    if re.search(r"\b(?:worldwide|global|anywhere)\b", loc):
        return "eligible"
    if re.search(r"\b(?:europe|eu|emea|eea|european union)\b", loc):
        return "eligible" if home_country in EU_COUNTRIES else "unknown"
    if restricted:
        return "unknown"
    if home_named or nl_named:
        return "eligible"
    if countries & NON_EU_COUNTRIES and not countries & EU_COUNTRIES:
        return "incompatible"
    return "unknown"


def passes_filters(row: dict, rx: dict[str, re.Pattern],
                   profile: dict | None = None) -> bool:
    title, loc = _txt(row, "title"), _txt(row, "location")
    if not title or not rx["title_ok"].search(title) or rx["title_bad"].search(title):
        return False
    if rx["geo_bad"].search(loc):
        return False
    if profile is not None and location_decision(row, profile) == "incompatible":
        return False
    return bool(rx["geo_ok"].search(loc) or row.get("is_remote"))


def language_flags(row: dict, rx: dict[str, re.Pattern]) -> str:
    """Comma-joined flags. Empty string when nothing needs attention."""
    flags = []
    blob = f"{_txt(row, 'title')} {_txt(row, 'description', 8000)}"
    if rx["lang_flag"].search(blob):
        flags.append("dutch_required")
    return ",".join(flags)


def dedupe_key(row: dict) -> str:
    title = re.sub(r"[^a-z ]", "", _txt(row, "title").lower()).strip()
    company = _txt(row, "company").lower().strip()
    return f"{company}|{title}"


def normalise(row: dict[str, Any], site: str) -> dict:
    """Flatten a collector row into the DB's column names."""
    return {
        "title": _txt(row, "title").strip(),
        "company": _txt(row, "company").strip(),
        "location": _txt(row, "location").strip(),
        "is_remote": 1 if row.get("is_remote") else 0,
        "date_posted": _txt(row, "date_posted")[:10],
        "salary_min": _txt(row, "min_amount") or None,
        "salary_max": _txt(row, "max_amount") or None,
        "currency": _txt(row, "currency") or None,
        "site": _txt(row, "site") or site,
        "url": _txt(row, "job_url"),
        "search_term": _txt(row, "search_term") or site,
        "description": _txt(row, "description", 20000),
    }
