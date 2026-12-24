"""Generate dashboard.html: the read-only view of the hunt.

Regenerated on every scan. The UI never writes: config changes go through
profile.yaml / evidence.yaml, status changes through jh.py.
"""
from __future__ import annotations

import datetime as dt
import html
from pathlib import Path
from urllib.parse import urlparse

import brief
import core
import db

ROOT = Path(__file__).parent
OUT_PATH = ROOT / "dashboard.html"

CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--mut:#6e6e73;--line:#e3e3e6;
--accent:#0071e3;--ok:#1d8a4e;--warn:#b25000;--bad:#c4302b;--radius:14px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",Arial,sans-serif;
-webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:40px 24px 72px}
.head{display:flex;gap:20px;align-items:flex-start;justify-content:space-between}
.head-copy{min-width:0}
.actions{display:flex;align-items:center;gap:10px;padding-top:2px}
button{border:0;border-radius:999px;background:var(--ink);color:#fff;padding:10px 15px;font:600 13px/1 inherit;cursor:pointer;transition:transform .15s ease,opacity .15s ease}
button:hover{transform:translateY(-1px)} button:disabled{cursor:not-allowed;opacity:.45;transform:none}
.run-note{color:var(--mut);font-size:12px;max-width:205px}
button.ghost{background:#fff;color:var(--ink);border:1px solid var(--line);padding:6px 11px;font-size:12px}
button.ghost:hover{background:#fafafa}
.prep-note{display:block;color:var(--mut);font-size:11px;margin-top:4px}
button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
h1{font-size:28px;letter-spacing:-.4px;margin:0 0 4px;font-weight:600}
.sub{color:var(--mut);font-size:13px;margin-bottom:28px}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.7px;color:var(--mut);
font-weight:600;margin:0 0 12px}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));margin-bottom:28px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:18px 20px}
.kpi{font-size:26px;font-weight:600;letter-spacing:-.5px}
.kpi.sm{font-size:17px}
.lbl{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.6px;margin-bottom:6px}
.note{color:var(--mut);font-size:12px;margin-top:4px}
section{margin-bottom:32px}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--line);border-radius:var(--radius);overflow:hidden}
th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.6px;
color:var(--mut);font-weight:600;padding:10px 14px;border-bottom:1px solid var(--line);background:#fafafa}
td{padding:11px 14px;border-bottom:1px solid var(--line);vertical-align:top;font-size:14px}
tr:last-child td{border-bottom:none}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.budget{display:flex;flex-direction:column;gap:18px}
.budget-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}
.budget-row{display:flex;flex-direction:column;gap:7px}
.budget-meta{display:flex;align-items:baseline;justify-content:space-between;gap:12px}
.budget-label{font-size:13px;font-weight:600;color:var(--ink)}
.budget-count{font-variant-numeric:tabular-nums;font-size:22px;font-weight:650;letter-spacing:-.02em;color:var(--ink)}
.budget-count .of{font-size:13px;font-weight:500;color:var(--mut)}
.track{height:7px;border-radius:999px;background:var(--line);overflow:hidden}
.fill{height:100%;border-radius:999px;background:var(--accent);transition:width .5s cubic-bezier(.22,.61,.36,1)}
.fill.warn{background:var(--warn)}
.fill.bad{background:var(--bad)}
.segs{display:flex;gap:3px;flex-wrap:wrap}
.seg{width:14px;height:4px;border-radius:2px;background:var(--line)}
.seg.spent{background:var(--mut)}
.budget-foot{display:flex;flex-wrap:wrap;gap:6px 18px;padding-top:4px;border-top:1px solid var(--line);font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;color:var(--mut)}
.budget-foot b{color:var(--ink);font-weight:600}
@media (max-width:520px){.budget-head{flex-direction:column}.segs{display:none}}
@media (prefers-reduced-motion:reduce){.fill{transition:none}}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;
font-weight:600;letter-spacing:.3px;background:#eef0f3;color:var(--mut)}
.pill.ok{background:#e6f4ec;color:var(--ok)}
.pill.warn{background:#fdf0e3;color:var(--warn)}
.pill.bad{background:#fbeae9;color:var(--bad)}
.pill.accent{background:#e7f1fd;color:var(--accent)}
.fit{font-variant-numeric:tabular-nums;font-weight:600}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--mut)}
.chips span{display:inline-block;background:#eef0f3;color:var(--mut);border-radius:6px;
padding:3px 8px;margin:0 5px 5px 0;font-size:12px}
.two{display:grid;gap:16px;grid-template-columns:1fr 1fr}
@media(max-width:820px){.two{grid-template-columns:1fr}}
.empty{color:var(--mut);font-size:13px;padding:14px;background:var(--card);
border:1px solid var(--line);border-radius:var(--radius)}
.guard{background:#fbfbfd;border:1px dashed var(--line);border-radius:var(--radius);
padding:14px 18px;color:var(--mut);font-size:13px}
"""

STATUS_PILL = {"new": "", "shortlisted": "accent", "briefed": "accent",
               "applied": "ok", "replied": "ok", "interviewing": "ok",
               "offer": "ok", "rejected": "bad", "dropped": ""}


def eu(ts: str | None, with_time: bool = True) -> str:
    if not ts:
        return "never"
    try:
        d = dt.datetime.fromisoformat(str(ts))
    except ValueError:
        return str(ts)
    return d.strftime("%d-%m-%Y %H:%M" if with_time else "%d-%m-%Y")


def ago(ts: str | None) -> str:
    if not ts:
        return ""
    try:
        d = dt.datetime.fromisoformat(str(ts))
    except ValueError:
        return ""
    secs = (dt.datetime.now() - d).total_seconds()
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    return f"{int(secs // 86400)} d ago"


def next_scan(profile: dict) -> dt.datetime:
    hh, mm = (int(x) for x in str(profile["cadence"]["preferred_time"]).split(":"))
    per_day = max(1, int(profile["cadence"]["scans_per_day"]))
    now = dt.datetime.now()
    slots = [now.replace(hour=hh, minute=mm, second=0, microsecond=0)
             + dt.timedelta(hours=i * (24 / per_day)) for i in range(per_day)]
    future = [s for s in slots if s > now]
    return future[0] if future else slots[0] + dt.timedelta(days=1)


def e(v) -> str:
    return html.escape("" if v is None else str(v))


def safe_external_url(value) -> str | None:
    """Allow only absolute web links; escaping alone does not make a URL safe."""
    try:
        parsed = urlparse(str(value or ""))
    except ValueError:
        return None
    return str(value) if parsed.scheme in {"https", "http"} and parsed.netloc else None


def external_link(url, label) -> str:
    safe = safe_external_url(url)
    text = e(label)
    if not safe:
        return text
    return (f"<a href='{e(safe)}' target='_blank' rel='noopener noreferrer'>"
            f"{text}</a>")


def prep_button(job_id: str) -> str:
    """Per-role 'Prep meeting' action. Inert on file://, live when served."""
    return (f"<button class='ghost prep' type='button' data-job=\"{e(job_id)}\">"
            "Prep meeting</button><span class='prep-note'></span>")


def render() -> Path:
    profile, evidence = core.load_profile(), core.load_evidence()
    con = db.init()
    st = db.stats(con)
    metrics = db.activity_metrics(con)
    last = st["last_scan"]
    nxt = next_scan(profile)

    jobs = con.execute(
        """SELECT * FROM jobs WHERE status IN ('new','shortlisted','briefed')
           ORDER BY CASE status WHEN 'new' THEN 0 WHEN 'shortlisted' THEN 1 ELSE 2 END,
                    last_seen DESC, fit DESC LIMIT 60""").fetchall()
    archived = con.execute(
        """SELECT * FROM jobs WHERE status IN ('applied','replied','interviewing','offer','rejected')
           ORDER BY status_updated DESC, last_seen DESC LIMIT 60""").fetchall()
    scans = con.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 8").fetchall()

    by = st["by_status"]
    active_pipeline = ["new", "shortlisted", "briefed"]
    pipeline_order = [s for s in active_pipeline if by.get(s)]
    todo_ev = [x for x in evidence["evidence"] if brief.is_todo(x)]
    strong = [x for x in core.usable_evidence(evidence) if x.get("strength") == "strong"]
    setup_issues = core.profile_setup_issues(profile)
    evidence_ready = bool(core.usable_evidence(evidence))

    P: list[str] = []
    P.append(f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>Job hunt</title><style>{CSS}</style></head><body><div class='wrap'>")
    identity = e(profile['candidate']['name']) if not setup_issues else "Setup needed"
    available = profile['candidate'].get('available_from')
    availability = f" &middot; available {eu(available, False)}" if available else ""
    P.append(f"<div class='head'><div class='head-copy'><h1>Job hunt</h1>"
             f"<div class='sub'>{identity}{availability} "
             f"&middot; dashboard generated {eu(db.now())}</div></div>"
             f"<div class='actions'><button id='runScan' type='button'"
             f"{' data-setup=required disabled' if setup_issues else ''}"
             f"{' data-evidence=missing' if not evidence_ready else ''}>Run scan</button>"
             "<span class='run-note' id='runNote'></span></div></div>")
    if setup_issues:
        P.append("<section class='card'><h2>Finish setup before scanning</h2><ol>"
                 + "".join(f"<li>{e(issue)}</li>" for issue in setup_issues)
                 + "</ol><p>Update <code>profile.yaml</code>, then run "
                   "<code>.venv/bin/python jh.py init</code>.</p></section>")
    elif not evidence_ready:
        P.append("<section class='card'><h2>Evidence needed for documents</h2>"
                 "<p>You can scan now. Add truthful claims and proof to "
                 "<code>evidence.yaml</code> before making briefs, prep packs or CVs.</p>"
                 "</section>")

    # Success metrics
    P.append("<div class='grid'>")
    P.append(f"<div class='card'><div class='lbl'>Applied</div>"
             f"<div class='kpi'>{metrics['applied']}</div>"
             "<div class='note'>sent applications, held in Archive</div></div>")
    P.append(f"<div class='card'><div class='lbl'>Total</div>"
             f"<div class='kpi'>{metrics['total']}</div>"
             f"<div class='note'>{metrics['new']} new + {metrics['applied']} applied</div></div>")
    P.append(f"<div class='card'><div class='lbl'>New positions</div>"
             f"<div class='kpi'>{metrics['new']}</div>"
             "<div class='note'>new opportunities, shown first below</div></div>")
    if last:
        errs = bool(last['errors'] and last['errors'] != '[]')
        error_badge = ' &middot; <span class="pill bad">errors</span>' if errs else ''
        P.append(f"<div class='card'><div class='lbl'>Last scan</div>"
                 f"<div class='kpi sm'>{eu(last['finished_at'])}</div>"
                 f"<div class='note'>{ago(last['finished_at'])} &middot; "
                 f"{last['raw_rows']} raw &rarr; {last['kept_rows']} kept &middot; "
                 f"{last['new_rows']} new"
                 f"{error_badge}"
                 f"</div></div>")
    else:
        P.append("<div class='card'><div class='lbl'>Last scan</div>"
                 "<div class='kpi sm'>never</div><div class='note'>run a scan</div></div>")
    P.append("</div>")

    # LinkedIn request budget. Only this source is budgeted: boards and ATS JSON are free.
    import budget
    bpol = budget.policy(profile)
    b = budget.state(con, bpol)
    day_pct = 0 if not b["day_cap"] else round(b["day_used"] / b["day_cap"] * 100)
    week_pct = 0 if not b["week_cap"] else round(b["week_used"] / b["week_cap"] * 100)
    tone = "ok" if b["spendable"] else "warn"
    if b["day_left"] == 0 or b["week_left"] == 0:
        tone = "bad"
    head_pill = (f"<span class='pill ok'>{b['day_left']} left today</span>"
                 if b["spendable"] else f"<span class='pill {tone}'>{e(b['blocker'])}</span>")
    renews = (f"renews {eu(b['renews'].isoformat(timespec='seconds'))}"
              if b["renews"] else "fully available")
    last_req = (ago(b["last_request"].isoformat(timespec="seconds"))
                if b["last_request"] else "never")
    P.append("<section><h2>LinkedIn request budget</h2>")
    P.append(f"<div class='card budget'><div class='budget-head'><div>"
             f"<div class='lbl'>Guest search requests &middot; rolling windows</div>"
             f"<div class='note'>discovery only. Enrichment hits employer ATS, which is not budgeted.</div>"
             f"</div>{head_pill}</div>")
    for label, used, cap, pct, left, when in (
        ("Today", b["day_used"], b["day_cap"], day_pct, b["day_left"], b["day_renews"]),
        ("This week", b["week_used"], b["week_cap"], week_pct, b["week_left"], b["week_renews"]),
    ):
        seg = "".join(f"<span class='seg{' spent' if i < used else ''}'></span>" for i in range(cap)) if cap <= 40 else ""
        P.append(f"<div class='budget-row'><div class='budget-meta'><span class='budget-label'>{label}</span>"
                 f"<span class='budget-count'>{used}<span class='of'>/{cap}</span></span></div>"
                 f"<div class='track'><div class='fill {tone}' style='width:{min(pct,100)}%'></div></div>"
                 f"<div class='segs'>{seg}</div><div class='note'>{left} remaining"
                 f"{' &middot; next slot ' + eu(when.isoformat(timespec='seconds')) if when else ''}</div></div>")
    hw = b["hours_window"]
    P.append(f"<div class='budget-foot'><span>window <b>{hw[0]:02d}:00&ndash;{hw[1]:02d}:00</b></span>"
             f"<span>pacing <b>{bpol['spacing_seconds'][0]}&ndash;{bpol['spacing_seconds'][1]}s</b> jittered</span>"
             f"<span>last request <b>{last_req}</b></span><span>{renews}</span></div></div></section>")

    # Pipeline
    P.append("<section><h2>Pipeline</h2><div class='grid'>")
    if pipeline_order:
        for s in pipeline_order:
            P.append(f"<div class='card'><div class='lbl'>{e(s)}</div>"
                     f"<div class='kpi'>{by[s]}</div></div>")
    else:
        P.append("<div class='empty'>Nothing tracked yet.</div>")
    P.append("</div></section>")

    # Active roles, deliberately with newly found positions first.
    P.append("<section><h2>Open positions, new first</h2>")
    if jobs:
        P.append("<table><tr><th>Fit</th><th>Role</th><th>Company</th><th>Location</th>"
                 "<th>Status</th><th>Why</th><th>Seen</th><th>Prep</th></tr>")
        for j in jobs:
            flag = (" <span class='pill warn'>NL</span>"
                    if (j["lang_flags"] or "").find("dutch") >= 0 else "")
            eligibility = (" <span class='pill warn'>Eligibility unverified</span>"
                           if "eligibility unverified" in (j["why"] or "") else "")
            P.append(
                f"<tr><td class='fit'>{j['fit']}</td>"
                f"<td>{external_link(j['url'], j['title'])}{flag}{eligibility}"
                f"<div class='mono'>{e(j['site'])}</div></td>"
                f"<td>{e(j['company'])}</td><td>{e(j['location'])}</td>"
                f"<td><span class='pill {STATUS_PILL.get(j['status'], '')}'>{e(j['status'])}</span></td>"
                f"<td class='mono'>{e(j['why'])}</td>"
                f"<td class='mono'>{ago(j['last_seen'])}</td>"
                f"<td>{prep_button(j['id'])}</td></tr>")
        P.append("</table>")
    else:
        P.append("<div class='empty'>No roles above the score floor yet.</div>")
    P.append("</section>")

    # Archive: applications leave the active queue but retain their application status.
    P.append("<section><h2>Archive</h2>")
    if archived:
        P.append("<table><tr><th>Applied</th><th>Role</th><th>Company</th><th>Location</th>"
                 "<th>Status</th><th>Fit</th><th>Notes</th><th>Prep</th></tr>")
        for j in archived:
            P.append(f"<tr><td class='mono'>{eu(j['status_updated'], False)}</td>"
                     f"<td>{external_link(j['url'], j['title'])}"
                     f"<div class='mono'>{e(j['site'])}</div></td>"
                     f"<td>{e(j['company'])}</td><td>{e(j['location'])}</td>"
                     f"<td><span class='pill {STATUS_PILL.get(j['status'], '')}'>{e(j['status'])}</span></td>"
                     f"<td class='fit'>{e(j['fit'])}</td><td class='mono'>{e(j['notes'])}</td>"
                     f"<td>{prep_button(j['id'])}</td></tr>")
        P.append("</table>")
    else:
        P.append("<div class='empty'>No applications archived yet.</div>")
    P.append("</section>")

    # Sources + conditions
    P.append("<section class='two'>")
    P.append("<div><h2>Job sources</h2>")
    if st["sources"]:
        P.append("<table><tr><th>Source</th><th>Rows</th><th>Last OK</th><th>State</th></tr>")
        for s in st["sources"]:
            if s["last_error"]:
                pill = "<span class='pill bad'>error</span>"
            elif (s["last_rows"] or 0) == 0:
                pill = "<span class='pill warn'>zero rows</span>"
            else:
                pill = "<span class='pill ok'>ok</span>"
            detail = (f"<div class='mono'>{e(s['last_error'])}</div>"
                      if s["last_error"] else "")
            P.append(f"<tr><td>{e(s['source'])}</td><td>{s['last_rows']}</td>"
                     f"<td class='mono'>{eu(s['last_ok'])}</td><td>{pill}{detail}</td></tr>")
        P.append("</table>")
    else:
        P.append("<div class='empty'>No source has run yet.</div>")
    P.append("</div>")

    P.append("<div><h2>Search conditions</h2><div class='card'>")
    P.append("<div class='lbl'>Titles</div><div class='chips'>"
             + "".join(f"<span>{e(t)}</span>" for t in profile["search"]["titles_include"])
             + "</div>")
    P.append("<div class='lbl' style='margin-top:10px'>Geography</div><div class='chips'>"
             + f"<span>Based in {e(profile['candidate'].get('based_in') or 'not set')}</span>"
             + "".join(f"<span>{e(t)}</span>" for t in
                       profile['geography']['include_hints'][:8])
             + "</div><div class='note'>Remote eligibility is checked separately; "
               "unclear roles need manual review.</div>")
    P.append(f"<div class='lbl' style='margin-top:10px'>Thresholds</div>"
             f"<div class='note'>surface at fit &ge; {profile['scoring']['min_score']}, "
             f"auto-shortlist at &ge; {profile['scoring']['shortlist_score']} &middot; "
             f"Dutch level: {e(profile['languages']['dutch_level'])}</div>")
    P.append("</div></div></section>")

    # Evidence + guardrails
    P.append("<section class='two'>")
    P.append(f"<div><h2>Applicant evidence store</h2><div class='card'>"
             f"<div class='lbl'>Entries</div><div class='kpi sm'>"
             f"{len(evidence['evidence'])} total &middot; {len(strong)} strong</div>"
             f"<div class='note'>{len(todo_ev)} unfilled TODO, "
             f"{len(evidence.get('gaps', []))} declared gaps</div>")
    if todo_ev:
        P.append("<div class='lbl' style='margin-top:12px'>Needs your input</div><div class='chips'>"
                 + "".join(f"<span>{e(x['id'])}</span>" for x in todo_ev) + "</div>")
    P.append("</div></div>")
    g = profile["guardrails"]
    P.append("<div><h2>Guardrails</h2><div class='guard'>"
             f"auto-submit: <b>{str(g['auto_submit']).lower()}</b> &middot; "
             f"account creation: <b>{str(g['create_accounts']).lower()}</b><br>"
             f"claims restricted to <span class='mono'>{e(g['claims_source'])}</span><br>"
             f"human approval required for: {e(', '.join(g['require_human_approval']))}"
             "</div></div>")
    P.append("</section>")

    # Scan history
    P.append("<section><h2>Scan history</h2>")
    if scans:
        P.append("<table><tr><th>When</th><th>Sources</th><th>Lookback</th>"
                 "<th>Raw</th><th>Kept</th><th>New</th><th>Errors</th></tr>")
        for s in scans:
            errtxt = "" if s["errors"] in (None, "[]") else "yes"
            error_cell = '<span class="pill bad">yes</span>' if errtxt else ''
            P.append(f"<tr><td class='mono'>{eu(s['finished_at'])}</td>"
                     f"<td>{e(s['sources'])}</td><td>{s['lookback_hours']}h</td>"
                     f"<td>{s['raw_rows']}</td><td>{s['kept_rows']}</td>"
                     f"<td>{s['new_rows']}</td>"
                     f"<td>{error_cell}</td></tr>")
        P.append("</table>")
    else:
        P.append("<div class='empty'>No scans logged.</div>")
    P.append("</section>")

    P.append("""<script>
(() => {
  const button = document.getElementById('runScan');
  const note = document.getElementById('runNote');
  const prepButtons = Array.from(document.querySelectorAll('button.prep'));
  let localToken = '';
  const postHeaders = async () => {
    if (!localToken) localToken = (await (await fetch('/session')).json()).token;
    return {'Content-Type': 'application/json', 'X-Local-Token': localToken};
  };

  // A dashboard opened straight off disk has no server to call, so both actions
  // are inert. Say exactly how to get them back rather than failing silently.
  if (location.protocol === 'file:') {
    button.disabled = true;
    note.innerHTML = "Read-only file view. Run <code>jh.py dashboard</code> " +
                     "to get Run scan and Prep meeting.";
    prepButtons.forEach(b => {
      b.disabled = true;
      b.title = 'Serve the dashboard (jh.py dashboard) to use this.';
    });
    return;
  }

  if (button.dataset.evidence === 'missing') {
    prepButtons.forEach(b => {
      b.disabled = true;
      b.title = 'Add truthful claims and proof to evidence.yaml first.';
    });
  }
  if (button.dataset.setup === 'required') {
    button.disabled = true;
    note.textContent = 'Complete profile.yaml and run jh.py init first.';
    return;
  }

  // --- Prep meeting ---------------------------------------------------------
  // Research can take a minute, so the POST only starts a worker and we poll.
  // The result tab is opened HERE, inside the click handler, because a
  // window.open() after an await has lost its user activation and gets blocked.
  prepButtons.forEach(b => {
    const rowNote = b.nextElementSibling;
    const say = (html) => { rowNote.innerHTML = html; };

    b.addEventListener('click', async () => {
      const tab = window.open('', '_blank');   // synchronous: survives the popup blocker
      if (tab) {
        tab.document.write('<title>Building prep pack</title>' +
          '<p style="font:15px -apple-system,sans-serif;padding:40px">' +
          'Researching the company and building the prep pack. This tab updates itself.</p>');
        tab.document.close();
      }
      b.disabled = true; say('Starting…');

      const fail = (msg) => {
        say(msg);
        if (tab) tab.close();
        b.disabled = false;
        setTimeout(() => say(''), 10000);
      };

      let res;
      try {
        res = await fetch('/prep-meeting', {
          method: 'POST',
          headers: await postHeaders(),
          body: JSON.stringify({job_id: b.dataset.job})
        });
      } catch (e) { return fail('No local service. Restart jh.py dashboard.'); }

      if (res.status === 409) return fail('Already building.');
      if (!res.ok) return fail('Could not start. See the terminal.');

      const url = '/prep-status?job_id=' + encodeURIComponent(b.dataset.job);
      const poll = async () => {
        let s;
        try { s = await (await fetch(url)).json(); }
        catch (e) { return fail('Lost the local service.'); }

        if (s.state === 'running') {
          say((s.step || 'working') + '…');
          return setTimeout(poll, 1200);
        }
        if (s.state === 'error') return fail('Failed: ' + (s.error || 'unknown'));
        if (s.state === 'done') {
          if (tab) { tab.location = s.url; } else { window.open(s.url, '_blank'); }
          say(s.researched ? 'Researched and opened.'
                           : 'Opened, posting only. ' + (s.reason || ''));
          b.disabled = false;
          setTimeout(() => say(''), 12000);
          return;
        }
        return setTimeout(poll, 1200);
      };
      poll();
    });
  });

  // Tell the user up front whether research will actually happen.
  fetch('/research-status').then(r => r.json()).then(s => {
    if (!s.available && prepButtons.length) {
      prepButtons.forEach(b => {
        b.title = 'Builds from the posting only: ' + (s.reason || 'no model provider');
      });
    }
  }).catch(() => {});

  // --- Run scan -------------------------------------------------------------
  const refresh = async () => {
    const state = await fetch('/scan-status').then(r => r.json());
    if (state.running) {
      button.disabled = true;
      note.textContent = 'Scan in progress…';
      setTimeout(refresh, 1800);
      return;
    }
    button.disabled = false;
    if (state.finished) {
      note.textContent = state.exit_code === 0
        ? 'Scan complete. Refreshing…'
        : 'Scan failed. Check output/dashboard_scan.log.';
      if (state.exit_code === 0 && !sessionStorage.getItem('jhScanReloaded')) {
        sessionStorage.setItem('jhScanReloaded', '1');
        setTimeout(() => location.reload(), 800);
      }
    }
  };
  button.addEventListener('click', async () => {
    button.disabled = true; note.textContent = 'Starting scan…';
    sessionStorage.removeItem('jhScanReloaded');
    try {
      const response = await fetch('/run-scan', {method: 'POST', headers: await postHeaders()});
      if (!response.ok && response.status !== 409) {
        button.disabled = false; note.textContent = 'Could not start scan.'; return;
      }
    } catch (e) {
      button.disabled = false; note.textContent = 'No local service.'; return;
    }
    refresh();
  });
  refresh().catch(() => {
    button.disabled = true;
    note.textContent = 'Local scan service unavailable.';
  });
})();
</script></div></body></html>""")
    # Force UTF-8: boards omit charset in Content-Type, so accented company
    # names arrive as real unicode and must not depend on the locale here.
    OUT_PATH.write_text("".join(P), encoding="utf-8")
    return OUT_PATH
