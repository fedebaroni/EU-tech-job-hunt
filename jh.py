#!/usr/bin/env python
"""jh: the job-hunt pipeline CLI. One entrypoint for every operation.

    ./.venv/bin/python jh.py init                 # create DB, check config
    ./.venv/bin/python jh.py scan                 # one full scan + dashboard
    ./.venv/bin/python jh.py scan --weekly        # 168h lookback, + linkedin
    ./.venv/bin/python jh.py status               # terminal digest
    ./.venv/bin/python jh.py brief <job_id>       # application brief for a role
    ./.venv/bin/python jh.py brief --shortlist    # briefs for the whole shortlist
    ./.venv/bin/python jh.py set-status <id> applied -n "sent via Greenhouse"
    ./.venv/bin/python jh.py log-application <id> --channel greenhouse --cv acme_pm
    ./.venv/bin/python jh.py prep <job_id> --research   # interview prep pack
    ./.venv/bin/python jh.py dashboard --open           # serves on 127.0.0.1:8765

Job ids contain a space and a pipe ("company|normalised title"), so always quote
them.

The dashboard SERVES by default, because its Run scan and Prep meeting buttons
call a local HTTP service. Use --static for a read-only dashboard.html snapshot,
where both buttons are deliberately inert.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import core
import db

ROOT = Path(__file__).parent


def _digest(rows, limit=25) -> None:
    for r in rows[:limit]:
        flag = " [NL]" if r.get("lang_flags") else ""
        print(f"[{r['fit']:>2}] {r['title'][:56]:56s} | {str(r['company'])[:22]:22s} | "
              f"{str(r['location'])[:24]:24s} | {r['why']}{flag}")
        print(f"      {r['id']}")
        print(f"      {r['url']}")


def cmd_init(args) -> int:
    profile = core.load_profile()
    evidence = core.load_evidence()
    con = db.init()
    import brief
    todo = [x for x in evidence["evidence"] if brief.is_todo(x)]
    print(f"db:        {db.DB_PATH}")
    print(f"profile:   {core.PROFILE_PATH.name}  "
          f"({len(profile['search']['queries'])} queries, "
          f"min_score {profile['scoring']['min_score']}, "
          f"shortlist {profile['scoring']['shortlist_score']})")
    print(f"evidence:  {len(evidence['evidence'])} entries, {len(todo)} TODO, "
          f"{len(evidence.get('gaps', []))} declared gaps")
    print(f"guardrails: auto_submit={profile['guardrails']['auto_submit']}, "
          f"create_accounts={profile['guardrails']['create_accounts']}")
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    print(f"tables:    {', '.join(tables)}")
    issues = core.profile_setup_issues(profile)
    if issues:
        print("\nComplete profile.yaml before the first scan:")
        for issue in issues:
            print(f"  - {issue}")
    if not core.usable_evidence(evidence):
        print("evidence:  no usable candidate claims yet; scanning is allowed once "
              "profile.yaml is ready, but personalized documents are blocked")
    import indeed_routing
    problems = indeed_routing.validate(profile)
    if problems:
        print("\nindeed_country problems (fix profile.yaml, nothing was scanned):")
        for line in problems:
            print(f"  - {line}")
        print("supported: " + ", ".join(sorted(indeed_routing.supported_countries())))
        return 1
    skipped = [q for q in profile["search"]["queries"]
               if indeed_routing.route(q, profile)[0] is None]
    if skipped:
        print(f"indeed:    {len(skipped)} region queries skipped on Indeed "
              f"(LinkedIn only), see `jh.py config`")
    if todo:
        print("\nTODO evidence entries (fill these, they are asked for by name):")
        for t in todo:
            print(f"  - {t['id']}: {t['claim'][:90]}")
    return 1 if issues else 0


def cmd_scan(args) -> int:
    import dashboard
    import scan


    profile = core.load_profile()
    core.require_profile_ready(profile)
    lookback = 168 if args.weekly else args.hours
    sites = ["indeed", "linkedin"] if args.weekly else (
        args.sites.split(",") if args.sites else profile["cadence"]["jobspy_sites"])
    if args.sources == "jobspy" and not sites:
        print("No JobSpy sites configured. Set cadence.jobspy_sites or use --sources boards.")
        return 2
    print(f"scan: lookback {lookback}h, jobspy sites {sites}, sources {args.sources}",
          file=sys.stderr)
    res = scan.run(lookback=lookback, sites=sites, results=args.results,
                   max_detail=args.max_detail, sources=args.sources,
                   min_score=args.min_score, force=args.force)
    print(f"\nraw {res['raw']} -> kept {res['kept']} (new: {res['new']})")
    print(f"csv:  {res['csv']}")
    _digest(res["rows"])
    if res["errors"]:
        print("\npartial scan: some sources reported errors" if res["raw"] else
              "\nscan incomplete: no rows and one or more source errors")
        print("errors:")
        for e in res["errors"]:
            print(f"  {e}")
    path = dashboard.render()
    print(f"\ndashboard: {path}")
    if res["new_ids"]:
        print(f"new ids:\n  " + "\n  ".join(res["new_ids"]))
    return 2 if res["errors"] and not res["raw"] else 0


def cmd_status(args) -> int:
    con = db.init()
    st = db.stats(con)
    last = st["last_scan"]
    print(f"roles tracked: {st['total']}   scans: {st['scans']}   "
          f"applications: {st['applications']}")
    if last:
        print(f"last scan:     {last['finished_at']} "
              f"({last['raw_rows']} raw -> {last['kept_rows']} kept, {last['new_rows']} new)")
    print(f"pipeline:      " + ", ".join(f"{k}={v}" for k, v in st["by_status"].items()))
    print("sources:")
    for s in st["sources"]:
        state = "ERROR" if s["last_error"] else ("zero rows" if not s["last_rows"] else "ok")
        print(f"  {s['source']:16s} {str(s['last_rows']):>4} rows  "
              f"last ok {s['last_ok'] or 'never'}  {state}")
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM jobs WHERE status IN ('new','shortlisted','briefed') "
        "ORDER BY fit DESC LIMIT ?", (args.limit,))]
    print(f"\ntop {len(rows)} open roles:")
    _digest(rows, args.limit)
    return 0


def cmd_brief(args) -> int:
    import brief as brief_mod

    con = db.init()
    if args.shortlist:
        ids = [r["id"] for r in con.execute(
            "SELECT id FROM jobs WHERE status='shortlisted' ORDER BY fit DESC")]
    else:
        ids = args.job_id
    if not ids:
        print("nothing to brief (no shortlisted roles, or pass a job id)")
        return 1
    for jid in ids:
        try:
            p = brief_mod.build(jid)
            print(f"brief: {p}")
        except KeyError as exc:
            print(f"skip {jid}: {exc}")
    return 0


def cmd_set_status(args) -> int:
    if args.status not in core.STATUSES:
        print(f"status must be one of: {', '.join(core.STATUSES)}")
        return 1
    con = db.init()
    db.set_status(con, args.job_id, args.status, args.note)
    print(f"{args.job_id} -> {args.status}")
    return 0


def cmd_log_application(args) -> int:
    con = db.init()
    job = con.execute("SELECT * FROM jobs WHERE id=?", (args.job_id,)).fetchone()
    if not job:
        print(f"no job {args.job_id!r}")
        return 1
    db.record_application(con, args.job_id, args.channel, args.cv,
                          args.letter, args.brief, args.note)
    db.set_status(con, args.job_id, "applied", f"channel={args.channel}")
    print(f"logged application: {job['title']} @ {job['company']} via {args.channel}")
    return 0


def cmd_prep(args) -> int:
    """Step 3: build the interview prep pack for a role already in the DB."""
    import interview_prep
    import research as research_mod

    con = db.init()
    profile = core.load_profile()
    evidence = core.load_evidence()
    core.require_evidence_ready(evidence)

    for jid in args.job_id:
        try:
            _, sidecar = interview_prep.paths(jid, con)
        except KeyError as exc:
            print(f"skip {jid}: {exc}")
            continue

        if args.research:
            st = research_mod.status(profile)
            if not st["available"]:
                print(f"  research unavailable: {st['reason']}")
            else:
                print(f"  researching the company via {st['model']}…")
                row = con.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
                try:
                    research_mod.run(
                        dict(row), sidecar, profile,
                        candidate_summary=interview_prep.candidate_brief(profile, evidence),
                        force=args.force)
                    print(f"  wrote {sidecar.name}")
                except Exception as exc:
                    print(f"  research failed, building from the posting only: {exc}")

        path = interview_prep.build(jid, con=con, evidence=evidence, profile=profile)
        print(path)
        if not sidecar.exists():
            print("  no company research yet. Add a provider under research: in "
                  "profile.yaml and rerun with --research.")
        if args.open:
            subprocess.run(["open", str(path)], check=False)
    return 0


def cmd_dashboard(args) -> int:
    # Static render is opt-in: the buttons need the local service, so serving is
    # the default path.
    if args.static:
        import dashboard
        p = dashboard.render()
        print(p)
        print("static render: Run scan and Prep meeting are inert on file://")
        if args.open:
            subprocess.run(["open", str(p)], check=False)
        return 0

    import dashboard_server
    dashboard_server.serve(args.port, args.open)
    return 0


def cmd_config(args) -> int:
    import indeed_routing
    profile = core.load_profile()
    config = {**profile,
              "indeed_routing": indeed_routing.describe(profile),
              "indeed_country_problems": indeed_routing.validate(profile)}
    print(json.dumps(config, indent=2, ensure_ascii=False, default=str))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="jh", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init").set_defaults(fn=cmd_init)

    s = sub.add_parser("scan")
    s.add_argument("--hours", type=int, default=None)
    s.add_argument("--weekly", action="store_true", help="168h lookback + linkedin")
    s.add_argument("--sites", default=None, help="jobspy sites, comma separated")
    s.add_argument("--sources", default="all", choices=["all", "jobspy", "boards"])
    s.add_argument("--force", action="store_true",
                   help="ignore per-source rate-limit cooldowns (use sparingly)")
    s.add_argument("--results", type=int, default=40)
    s.add_argument("--max-detail", type=int, default=40)
    s.add_argument("--min-score", type=int, default=None)
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("status")
    s.add_argument("--limit", type=int, default=12)
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("brief")
    s.add_argument("job_id", nargs="*")
    s.add_argument("--shortlist", action="store_true")
    s.set_defaults(fn=cmd_brief)

    s = sub.add_parser("set-status")
    s.add_argument("job_id")
    s.add_argument("status")
    s.add_argument("-n", "--note", default="")
    s.set_defaults(fn=cmd_set_status)

    s = sub.add_parser("log-application")
    s.add_argument("job_id")
    s.add_argument("--channel", required=True)
    s.add_argument("--cv", default="")
    s.add_argument("--letter", default="")
    s.add_argument("--brief", default="")
    s.add_argument("--note", default="")
    s.set_defaults(fn=cmd_log_application)

    s = sub.add_parser("prep", help="step 3: interview prep pack for a role")
    s.add_argument("job_id", nargs="+")
    s.add_argument("--open", action="store_true")
    s.add_argument("--research", action="store_true",
                   help="research the company first, needs a provider under research: in profile.yaml")
    s.add_argument("--force", action="store_true",
                   help="with --research, ignore a cached sidecar and research again")
    s.set_defaults(fn=cmd_prep)

    s = sub.add_parser("dashboard", help="serve the dashboard, with working buttons")
    s.add_argument("--open", action="store_true", help="open a browser at the dashboard")
    s.add_argument("--port", type=int, default=8765, help="localhost port")
    # The buttons call a local HTTP service, so serving is the default. A file://
    # dashboard cannot run a scan or build a prep pack: the page detects that and
    # disables both buttons, which is the single most common "the buttons do
    # nothing" report. --static is kept for a shareable read-only snapshot.
    s.add_argument("--static", action="store_true",
                   help="only render dashboard.html and exit, buttons will be inert")
    s.set_defaults(fn=cmd_dashboard)

    sub.add_parser("config").set_defaults(fn=cmd_config)

    args = ap.parse_args()
    # scan's default hours comes from profile.yaml, not argparse
    if args.cmd == "scan" and args.hours is None and not args.weekly:
        args.hours = core.load_profile()["cadence"]["lookback_hours"]
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
