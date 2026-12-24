"""Application brief: deterministic prep for one role.

The script does what a script is good at: pull the posting, match it against the
evidence store, surface the gaps, pick a starting CV variant, flag language.
The CV and letter themselves are written by the agent afterwards, grounded in
the matched evidence and nothing else.
"""
from __future__ import annotations

import re
from pathlib import Path

import core
import db

ROOT = Path(__file__).parent

# Requirement-ish sentences worth checking against the evidence store.
REQ_HINT = re.compile(
    r"\b(?:years?|jaar|ervaring|experience|required|requirement|must have|"
    r"minimaal|verwachten|you have|je hebt|we zoeken|looking for|"
    r"qualification|moet)\b", re.I)

# Theme keywords -> cv-variants file stem. First match wins.
VARIANT_HINTS = [
    (r"\b(?:agri|agro|food|dairy|farm|commodit|fmcg)", "02_commodity_foodtech_PM"),
    (r"\b(?:marketplace|trading|exchange|two-sided|supply and demand)", "01_marketplace_trading_PM"),
    (r"\b(?:founding|first product|pm #?1|zero to one|0-to-1|early stage)", "03_founding_PM"),
    (r"\b(?:head of product|director of product|vp product|cpo)", "06_discovery_landscape_head_product"),
    (r"\b(?:ai|ml|llm|agent|genai)", "04_EWOR_founder_AI_lab"),
    (r"\b(?:public|government|overheid|rijksoverheid|space|owner)", "05_CGI_space_product_owner"),
]


def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")[:60]


def is_todo(entry: dict) -> bool:
    return any(str(entry.get(field) or "").strip().upper().startswith("TODO")
               for field in ("claim", "proof"))


def match_evidence(job: dict, evidence: dict) -> tuple[list[dict], list[dict]]:
    """Return (matched, unused) evidence entries, matched ranked by hits.

    Tags are matched on word boundaries. Plain substring matching is wrong:
    "ai" hits "available", "ag" hits "package", and every entry looks relevant.
    """
    blob = f"{job['title']} {job.get('description') or ''}".lower()
    strength_rank = {"strong": 2, "medium": 1, "weak": 0}
    scored = []
    for e in core.usable_evidence(evidence):
        hits = [t for t in e.get("tags", [])
                if re.search(rf"\b{re.escape(t.lower())}\b", blob)]
        scored.append((len(hits), strength_rank.get(e.get("strength"), 0), hits, e))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    # TODO placeholders are never "evidence to lead with": they are prompts for
    # you, and they surface in their own section.
    matched = [{**e, "hits": hits} for n, _, hits, e in scored
               if n and not is_todo(e)]
    unused = [e for n, _, _, e in scored if not n]
    return matched, unused


def requirement_lines(job: dict, limit: int = 14) -> list[str]:
    """Pull requirement-ish statements out of the posting.

    Board HTML gives tidy bullets; Indeed gives plain text with long
    paragraphs, so fall back to sentence splitting when line splitting finds
    too little. Without the fallback this silently returns nothing on every
    Indeed row, which is most of them.
    """
    desc = (job.get("description") or "").replace("\r", "")
    out: list[str] = []
    seen: set[str] = set()

    def consider(chunks: list[str]) -> None:
        for c in chunks:
            c = re.sub(r"\s+", " ", c).strip(" -*\u2022\t")
            if 25 <= len(c) <= 300 and REQ_HINT.search(c) and c.lower() not in seen:
                seen.add(c.lower())
                out.append(c)
            if len(out) >= limit:
                return

    consider(desc.split("\n"))
    if len(out) < 4:
        consider(re.split(r"(?<=[.!?;])\s+", desc.replace("\n", " ")))
    return out[:limit]


def triggered_gaps(job: dict, evidence: dict) -> list[dict]:
    blob = f"{job['title']} {job.get('description') or ''}".lower()
    triggers = {
        "no-dutch-public-sector": r"overheid|rijksoverheid|uwv|svb|duo|belastingdienst|gemeente|publieke",
        "dutch-language": r"nederlands|dutch|nederlandse taal",
        "no-mobile-depth": r"\bmobile\b|ios|android|cross-platform|app store",
        "no-award-apps": r"award-winning|award winning",
    }
    out = []
    for g in evidence.get("gaps", []):
        pat = triggers.get(g["id"])
        if pat and re.search(pat, blob):
            out.append(g)
    return out


def suggest_variant(job: dict) -> str:
    blob = f"{job['title']} {job.get('description') or ''}".lower()
    for pat, stem in VARIANT_HINTS:
        if re.search(pat, blob):
            p = ROOT / "cv-variants" / f"{stem}.html"
            return f"{stem} ({'exists' if p.exists() else 'MISSING, build it'})"
    return "none matched, write a fresh variant"


def build(job_id: str, open_status: bool = True) -> Path:
    profile, evidence = core.load_profile(), core.load_evidence()
    core.require_documents_ready(profile, evidence)
    con = db.init()
    job = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        raise KeyError(f"no job with id {job_id!r}")
    job = dict(job)

    matched, _ = match_evidence(job, evidence)
    gaps = triggered_gaps(job, evidence)
    reqs = requirement_lines(job)
    todo = [e for e in evidence["evidence"]
            if str(e.get("claim", "")).startswith("TODO")]

    out_dir = ROOT / profile["outputs"]["applications_dir"] / slug(
        f"{job['company']}-{job['title']}")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "brief.md"

    L: list[str] = []
    L.append(f"# Application brief: {job['title']}")
    L.append("")
    L.append(f"- Company: {job['company']}")
    L.append(f"- Location: {job['location']}  (remote: {'yes' if job['is_remote'] else 'no'})")
    L.append(f"- Posted: {job['date_posted'] or 'unknown'}   Source: {job['site']}")
    L.append(f"- Fit: {job['fit']}/10  ({job['why']})")
    L.append(f"- URL: {job['url']}")
    if job["salary_min"] or job["salary_max"]:
        L.append(f"- Salary: {job['salary_min']} - {job['salary_max']} {job['currency'] or ''}")
    if job["lang_flags"]:
        L.append(f"- LANGUAGE FLAG: {job['lang_flags']} "
                 f"(dutch_level in profile.yaml: {profile['languages']['dutch_level']})")
    L.append("")
    L.append(f"Suggested CV variant: {suggest_variant(job)}")
    L.append("")

    L.append("## Evidence to lead with")
    L.append("")
    if matched:
        for e in matched[:8]:
            L.append(f"- [{e['strength']}] {e['claim']}")
            L.append(f"  - matched on: {', '.join(e['hits'])}")
            L.append(f"  - proof: {e['proof']}")
    else:
        L.append("- Nothing in the evidence store matched this posting's language.")
        L.append("  Either the role is a poor fit or the store needs a new entry.")
    L.append("")

    L.append("## Gaps to handle, not hide")
    L.append("")
    if gaps:
        for g in gaps:
            L.append(f"- {g.get('text') or g.get('statement') or g.get('id', 'declared gap')}")
            L.append(f"  - handling: {g.get('mitigation') or 'address honestly; do not invent a claim.'}")
    else:
        L.append("- No known gap is triggered by this posting.")
    if todo:
        L.append("")
        L.append("Unfilled evidence entries that this kind of role tends to ask for:")
        for e in todo:
            L.append(f"- {e['id']}: {e['claim']}")
    L.append("")

    L.append("## Stated requirements, verbatim")
    L.append("")
    if reqs:
        for r in reqs:
            L.append(f"- {r}")
    else:
        L.append("- Could not extract requirement lines; read the posting directly.")
    L.append("")

    L.append("## Checklist before sending")
    L.append("")
    L.append("- [ ] Every claim in CV and letter traces to an evidence.yaml entry")
    L.append("- [ ] Posting re-opened and confirmed still live")
    L.append("- [ ] Language matches the posting")
    L.append("- [ ] CV filename contains first and last name")
    L.append("- [ ] Gaps addressed honestly, no invented depth")
    L.append("- [ ] Human (you) pressed send. The agent never submits.")
    L.append("")
    path.write_text("\n".join(L), encoding="utf-8")

    if open_status and job["status"] in ("new", "shortlisted"):
        db.set_status(con, job_id, "briefed", f"brief at {path}")
    return path
