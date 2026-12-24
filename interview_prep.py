"""Step 3 of the hunt: one HTML prep pack per interview.

Steps 1 and 2 are `jh.py scan` (find roles) and the cv-variants builders (CV plus
cover letter). This module closes the loop: for a role already in the database it
assembles the role brief, the company picture, the positioning argument grounded
in evidence.yaml, likely questions, questions to ask back, and a master prompt to
paste into ChatGPT for a simulated interview with feedback loops.

Everything the posting and the evidence store can answer is generated
deterministically. Facts that need live research (funding, stage, values,
leadership, process) come from an optional sidecar file:

    interview-prep/<slug>.research.json

Until that file exists the document says so in plain sight rather than inventing
a company narrative. Writing it is the agent's job, see the interview-prep-pack
skill for the schema and the research checklist.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import brief
import core
import db

ROOT = Path(__file__).parent
OUT_DIR = ROOT / "interview-prep"

VALUE_HINTS = [
    "mission", "values", "we believe", "our culture", "ownership", "autonomy",
    "customer", "impact", "transparen", "sustainab", "trust", "craft", "speed",
    "bias for action", "remote-first", "async",
]

# Questions that come up for every senior product role, plus the ones this
# posting earns by naming a specific signal.
BASE_QUESTIONS = [
    "Walk me through a product you owned end to end, and the number you moved.",
    "Tell me about a decision you made with incomplete data, and how you de-risked it.",
    "Describe something you killed or stopped, and what the evidence was.",
    "How do you decide what not to build when everyone wants everything?",
    "Tell me about a time user behaviour contradicted what stakeholders believed.",
    "How do you work with engineers when you disagree on scope or feasibility?",
]

SIGNAL_QUESTIONS = [
    (r"pricing|margin|monetis|monetiz|revenue|take rate",
     "How would you approach pricing or margin in a market you do not yet know?"),
    (r"\bapi\b|integration|platform|developer",
     "How do you judge whether an API or platform surface is good enough to ship?"),
    (r"marketplace|two-sided|supply|demand|liquidity",
     "How do you balance supply and demand sides when they want opposite things?"),
    (r"\bai\b|agent|llm|genai|machine learning",
     "Where does AI belong in this product, and where would you deliberately keep a human?"),
    (r"growth|retention|activation|funnel|churn",
     "How do you tell a durable retention gain from a short-lived activity spike?"),
    (r"compliance|gdpr|regulat|risk|audit",
     "How do you treat a compliance requirement as a product constraint rather than a gate?"),
    (r"team|coach|mentor|hire|manage|report",
     "How have you made a product team stronger as a whole, not just shipped more?"),
    (r"discovery|research|interview|customer visit|field",
     "How do you run discovery when customers cannot articulate the problem?"),
    (r"founding|first product|0 to 1|zero to one|early stage",
     "What would you do in your first 30 days with no roadmap and no process?"),
]

ASK_THEM = [
    "What does a strong first six months look like, concretely?",
    "Which decision is currently stuck, and what is blocking it?",
    "How is this product area measured today, and who owns the number?",
    "Where does the roadmap come from right now, and what would you want me to change about that?",
    "What has been tried here before and did not work?",
    "How do product, engineering and commercial resolve a disagreement about priority?",
]


def slug(text: str) -> str:
    return brief.slug(text)


def job_slug(job: dict) -> str:
    return slug(f"{job.get('company') or ''} {job.get('title') or ''}") or "role"


def pack_stem(job_id: str) -> str:
    """The ONE filename stem for a role: both the pack and its sidecar use it.

    Deriving the two names from different sources is how research silently goes
    missing. The sidecar gets written under one stem and read under another, and
    every pack then claims research is pending forever. The job_id is the stable
    identity ("company|normalised title"), so both names derive from it and the
    invariant holds by construction rather than by coincidence.
    """
    return slug(job_id.replace("|", " ")) or "role"


def research_path(job_id: str, out_dir: Path | None = None, job: dict | None = None) -> Path:
    """Sidecar file holding researched facts for this role.

    `job` is accepted so older call sites keep working and is not needed: the
    stem comes from the job_id.
    """
    return (out_dir or OUT_DIR) / f"{pack_stem(job_id)}.research.json"


def pack_path(job_id: str, out_dir: Path | None = None) -> Path:
    return (out_dir or OUT_DIR) / f"{pack_stem(job_id)}.html"


def paths(job_id: str, con=None, out_dir: Path | None = None) -> tuple[Path, Path]:
    """(pack html, research sidecar) for a role. Raises KeyError when unknown."""
    con = con or db.init()
    if not con.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone():
        raise KeyError(f"no job with id {job_id!r}")
    out = out_dir or OUT_DIR
    return pack_path(job_id, out), research_path(job_id, out)


def load_research(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def value_lines(job: dict, limit: int = 8) -> list[str]:
    """Sentences from the posting that reveal what the company says it cares about."""
    desc = (job.get("description") or "").replace("\r", "")
    chunks = re.split(r"(?<=[.!?])\s+|\n", desc)
    out: list[str] = []
    seen: set[str] = set()
    for c in chunks:
        c = re.sub(r"\s+", " ", c).strip(" -*\u2022\t")
        low = c.lower()
        if 30 <= len(c) <= 260 and any(h in low for h in VALUE_HINTS) and low not in seen:
            seen.add(low)
            out.append(c)
        if len(out) >= limit:
            break
    return out


def likely_questions(job: dict) -> list[str]:
    blob = f"{job.get('title') or ''} {job.get('description') or ''}".lower()
    extra = [q for pat, q in SIGNAL_QUESTIONS if re.search(pat, blob)]
    return extra + BASE_QUESTIONS


def positioning(job: dict, evidence: dict) -> list[tuple[str, str]]:
    """Pair each posting requirement with the strongest real evidence entry."""
    matched, _ = brief.match_evidence(job, evidence)
    reqs = brief.requirement_lines(job, limit=10)
    pairs: list[tuple[str, str]] = []
    used: set[str] = set()
    for req in reqs:
        low = req.lower()
        best = None
        for e in matched:
            if any(re.search(rf"\b{re.escape(t.lower())}\b", low) for t in e.get("tags", [])):
                best = e
                break
        if best is None:
            best = next((e for e in matched if e["id"] not in used), matched[0] if matched else None)
        if best is None:
            continue
        used.add(best["id"])
        pairs.append((req, best["claim"]))
    if not pairs:
        pairs = [("Read the posting and pick the three requirements that matter", e["claim"])
                 for e in matched[:3]]
    return pairs


def candidate_brief(profile: dict | None = None, evidence: dict | None = None) -> str:
    """Candidate paragraph for the simulation prompt, built from config.

    Comes from profile.yaml `candidate` plus the strongest evidence entries, so
    this module hardcodes nobody. TODO entries are excluded: they are prompts to
    the user, not claims.
    """
    c = core.candidate(profile)
    bits = [f"CANDIDATE: {c['name']}"]
    where = ", ".join(x for x in (c["based_in"], c["work_authorisation"]) if x)
    if where:
        bits.append(f"based in {where}")
    head = ", ".join(bits) + "."
    lines = [head]
    if c["summary"]:
        lines.append(c["summary"])
    if evidence:
        strong = [e for e in evidence.get("evidence", [])
                  if e.get("strength") == "strong" and not brief.is_todo(e)]
        if strong:
            lines.append("Verified claims the candidate can evidence:")
            lines += [f"- {e['claim']}" for e in strong[:6]]
    return "\n".join(lines)


def master_prompt(job: dict, research: dict, pairs: list[tuple[str, str]],
                  profile: dict | None = None, evidence: dict | None = None) -> str:
    company = job.get("company") or "the company"
    title = job.get("title") or "the role"
    location = job.get("location") or "not stated"
    comp_note = (research.get("company", {}) or {}).get("what_they_do", "")
    posting = re.sub(r"\s+", " ", (job.get("description") or ""))[:2500]
    material = "\n".join(f"- {req} -> {ev}" for req, ev in pairs[:8]) or "- (fill from your CV)"
    return f"""You are running a realistic job interview simulation with me.

ROLE: {title}
COMPANY: {company}
LOCATION: {location}
{f"COMPANY CONTEXT: {comp_note}" if comp_note else ""}

{candidate_brief(profile, evidence)}

MY MATERIAL FOR THIS ROLE (requirement -> evidence):
{material}

THE POSTING (abridged):
{posting}

HOW TO RUN THE SIMULATION
1. Act as the hiring manager for this specific role. Stay in character.
2. Ask one question at a time. Never ask the next question until I have answered
   and you have given me feedback on the answer.
3. Start with a 60 second introduction prompt, then move through: ownership and
   outcomes, the hardest requirement in this posting, a technical or domain
   probe, stakeholder conflict, a failure or killed idea, and close with my
   questions for you.
4. After each of my answers, reply in exactly this shape:
   SCORE: x/10
   WHAT LANDED: one or two lines
   WHAT WEAKENED IT: one or two lines
   STRONGER VERSION: a rewritten answer in my voice, using only facts I gave you
   FOLLOW UP: the probing question a real interviewer would now ask
5. Push on vagueness. If I give a number without a mechanism, ask how. If I claim
   an outcome, ask what I personally decided versus what the team did.
6. Hold me to STAR shape when the question is behavioural: situation, task,
   action, result, and make the action specific to me rather than to the team.
7. Do not invent facts about me, my employers or my metrics. If an answer needs a
   fact I have not given you, say which fact is missing and ask me for it.
8. Keep difficulty calibrated to a senior or lead product hire. Be demanding but
   fair, not theatrical.
9. After six questions, stop and give me a hiring verdict: strong yes, yes, no,
   with the two things I should fix before the real interview, and three
   sentences I should memorise.

Begin by confirming the role you are interviewing me for in one line, then ask
your first question. Do not summarise these instructions back to me."""


def _esc(v) -> str:
    return html.escape("" if v is None else str(v))


def _external_link(url, label) -> str:
    p = urlparse(str(url or ""))
    if p.scheme not in {"http", "https"} or not p.netloc:
        return _esc(label)
    return (f"<a href='{_esc(url)}' target='_blank' rel='noopener noreferrer'>"
            f"{_esc(label)}</a>")


def _ul(items) -> str:
    if not items:
        return "<p class='muted'>Nothing extracted. Read the posting directly.</p>"
    return "<ul>" + "".join(f"<li>{_esc(i)}</li>" for i in items) + "</ul>"


CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--mut:#6e6e73;--line:#e3e3e6;
--accent:#0071e3;--warn:#b25000;--ok:#1d8a4e;--radius:14px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.65 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Arial,sans-serif;
-webkit-font-smoothing:antialiased}
.wrap{max-width:860px;margin:0 auto;padding:44px 24px 96px}
h1{font-size:30px;letter-spacing:-.5px;margin:0 0 6px;font-weight:600}
.sub{color:var(--mut);font-size:14px;margin-bottom:8px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--mut);
font-weight:600;margin:34px 0 12px}
section{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);
padding:20px 24px;margin-bottom:18px}
ul{margin:0;padding-left:20px} li{margin:6px 0}
.muted{color:var(--mut);font-size:14px}
.pill{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;
font-weight:600;background:#eef0f3;color:var(--mut);margin-right:6px}
.pill.ok{background:#e6f4ec;color:var(--ok)}
.pill.warn{background:#fdf0e3;color:var(--warn)}
.pair{border-left:3px solid var(--accent);padding:2px 0 2px 14px;margin:14px 0}
.pair .req{font-weight:600}
.pair .ev{color:var(--mut);font-size:14px;margin-top:3px}
pre{background:#1d1d1f;color:#f5f5f7;padding:18px;border-radius:12px;overflow:auto;
font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap}
button{border:0;border-radius:999px;background:var(--ink);color:#fff;padding:10px 16px;
font:600 13px/1 inherit;cursor:pointer}
button:hover{opacity:.9}
a{color:var(--accent)} a:hover{text-decoration:underline}
.banner{background:#fdf0e3;border:1px solid #f0d9bd;color:#7a3b00;border-radius:var(--radius);
padding:14px 18px;font-size:14px;margin-bottom:18px}
@media print{body{background:#fff}section{break-inside:avoid}}
"""


def build(job_id: str, con=None, evidence: dict | None = None,
          out_dir: Path | None = None, profile: dict | None = None) -> Path:
    con = con or db.init()
    evidence = evidence or core.load_evidence()
    profile = profile or core.load_profile()
    core.require_documents_ready(profile, evidence)
    out = out_dir or OUT_DIR
    out.mkdir(parents=True, exist_ok=True)

    row = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise KeyError(f"no job with id {job_id!r}")
    job = dict(row)

    research = load_research(research_path(job_id, out, job))
    company = research.get("company", {}) or {}
    role = research.get("role", {}) or {}
    reqs = brief.requirement_lines(job, limit=12)
    pairs = positioning(job, evidence)
    prompt = master_prompt(job, research, pairs, profile, evidence)
    todos = [e["id"] for e in evidence["evidence"] if brief.is_todo(e)]

    P: list[str] = []
    P.append("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
             "<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>Interview prep, {_esc(job['company'])}</title><style>{CSS}</style>"
             "</head><body><div class='wrap'>")
    P.append(f"<h1>Interview prep, {_esc(job['company'])}</h1>"
             f"<div class='sub'>{_esc(job['title'])}"
             f"{' &middot; ' + _esc(job['location']) if job.get('location') else ''}"
             f"{' &middot; fit ' + _esc(job['fit']) if job.get('fit') else ''}</div>"
             f"<div class='sub'>{_external_link(job.get('url'), 'Open the posting')}"
             f" &middot; status {_esc(job.get('status'))}</div>")

    if not research:
        P.append("<div class='banner'><strong>Company research not included yet.</strong> "
                 "Stage, funding, leadership, values and interview process are missing, so the "
                 "sections below come from the posting alone. Configure a model provider under "
                 "<code>research:</code> in profile.yaml and set the API key in your environment, "
                 "then use <strong>Prep meeting</strong> on the dashboard, or run "
                 f"<code>jh.py prep --research \"{_esc(job_id)}\"</code>. That writes "
                 f"<code>{_esc(research_path(job_id, out, job).name)}</code> and rebuilds this page."
                 "</div>")
    elif research.get("_meta", {}).get("generated_at"):
        meta = research["_meta"]
        P.append(f"<div class='sub'>Company research generated {_esc(meta.get('generated_at'))}"
                 f"{' via ' + _esc(meta.get('model')) if meta.get('model') else ''}. "
                 "Treat every fact as a lead to verify, not as gospel.</div>")

    # 1. The role
    P.append("<h2>The role</h2><section>")
    if role:
        P.append(_ul([f"{k.replace('_', ' ').title()}: {v}" for k, v in role.items()
                      if not isinstance(v, (list, dict))]))
        if role.get("process"):
            P.append("<p class='muted'>Interview process</p>" + _ul(role["process"]))
    else:
        P.append(f"<p class='muted'>From the posting only. Title: {_esc(job['title'])}. "
                 f"Location: {_esc(job.get('location') or 'not stated')}.</p>")
    P.append("</section>")

    # 2. The company
    P.append("<h2>The company</h2><section>")
    if company:
        for key in ("what_they_do", "stage", "funding", "customers", "scale", "business_model"):
            if company.get(key):
                P.append(f"<p><span class='pill'>{_esc(key.replace('_', ' '))}</span>"
                         f"{_esc(company[key])}</p>")
        if company.get("values"):
            P.append("<p class='muted'>Stated driving values</p>" + _ul(company["values"]))
        if company.get("sources"):
            P.append("<p class='muted'>Sources</p><ul>" + "".join(
                f"<li>{_external_link(s.get('url'), s.get('label') or s.get('url'))}</li>"
                for s in company["sources"]) + "</ul>")
    else:
        P.append("<p class='muted'>Not researched yet. What the posting itself reveals about "
                 "culture and values:</p>" + _ul(value_lines(job)))
    P.append("</section>")

    # 3. What they are really buying
    P.append("<h2>What they are really buying</h2><section>"
             "<p class='muted'>Requirement lines lifted verbatim from the posting. The ones they "
             "repeat or put first are the ones they will probe.</p>")
    P.append(_ul(reqs))
    if research.get("angles"):
        P.append("<p class='muted'>Researched angles</p>" + _ul(research["angles"]))
    P.append("</section>")

    # 4. Positioning
    P.append("<h2>How to position yourself</h2><section>"
             "<p class='muted'>Each requirement paired with the evidence entry that answers it. "
             "Claims come only from evidence.yaml, so everything here is defensible.</p>")
    for req, ev in pairs:
        P.append(f"<div class='pair'><div class='req'>{_esc(req)}</div>"
                 f"<div class='ev'>{_esc(ev)}</div></div>")
    if research.get("risks"):
        P.append("<p class='muted'>Where they will push hardest</p>" + _ul(research["risks"]))
    if todos:
        P.append("<p class='muted'>Still unarmed, these get asked at senior level and the evidence "
                 "store has no answer yet: " + _esc(", ".join(todos)) + "</p>")
    P.append("</section>")

    # 5. Likely questions
    P.append("<h2>Likely questions</h2><section>"
             "<p class='muted'>The first group is earned by signals in this posting.</p>")
    P.append(_ul(likely_questions(job)))
    P.append("</section>")

    # 6. Questions to ask them
    P.append("<h2>Questions to ask them</h2><section>")
    P.append(_ul((research.get("questions_to_ask") or []) + ASK_THEM))
    P.append("</section>")

    # 7. Master prompt
    P.append("<h2>ChatGPT master prompt</h2><section>"
             "<p class='muted'>Paste this into ChatGPT to run a simulated interview with a scoring "
             "and rewrite loop after every answer.</p>"
             "<p><button id='copyPrompt' type='button'>Copy master prompt</button> "
             "<span id='copyNote' class='muted'></span></p>")
    P.append(f"<pre id='promptText'>{_esc(prompt)}</pre></section>")

    P.append("""<script>
(() => {
  const button = document.getElementById('copyPrompt');
  const note = document.getElementById('copyNote');
  button.addEventListener('click', async () => {
    const text = document.getElementById('promptText').innerText;
    try { await navigator.clipboard.writeText(text); note.textContent = 'Copied.'; }
    catch (e) { note.textContent = 'Copy failed, select the text manually.'; }
    setTimeout(() => { note.textContent = ''; }, 2500);
  });
})();
</script></div></body></html>""")

    path = pack_path(job_id, out)
    path.write_text("".join(P), encoding="utf-8")
    return path
