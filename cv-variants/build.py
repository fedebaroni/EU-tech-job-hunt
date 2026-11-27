#!/usr/bin/env python3
"""A4 CV shell: rendering machinery plus EXAMPLE content.

Two things live in this file:

  1. The renderer. `CSS`, `li`, `page`, `job` and `doc` produce a two-page A4 CV
     and are generic. Leave them alone unless you want a different layout.

  2. Your content. `ABOUT`, `SKILLS_*`, `LANGS`, `PAGE2_SIDEBAR` and the
     `ROLE_*` blocks below are PLACEHOLDERS. Replace them with your own history.

Identity (name, location, contact) is NOT hardcoded here: it comes from
profile.yaml via core, so the repository carries no personal data.

Honesty guardrails, worth keeping:
  - Every number in a bullet should be one you can evidence in an interview.
  - Drop a legacy claim you can no longer verify rather than rounding it.
  - Side projects are a personal product lab, never presented as employment.

A portrait is optional. Drop a square image at cv-variants/assets/profile-photo.png
and it is used automatically; without it the CV renders with a neutral frame.

Run a variant builder (see build_example.py) from this directory:
    ../.venv/bin/python build_example.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core  # noqa: E402

OUT = Path(__file__).parent
PHOTO = OUT / "assets" / "profile-photo.png"

CSS = """
    :root{--page-w:210mm;--page-h:297mm;--sidebar-w:98mm;--black:#030303;--ink:#111;--muted:#505050;--purple:#5b34d6;--paper:#fff;--font:Arial,Helvetica,sans-serif}
    *{box-sizing:border-box}
    html{background:#ececec}
    body{margin:0;font-family:var(--font);color:var(--ink);background:#ececec;-webkit-font-smoothing:antialiased;font-size:10px;line-height:1.28}
    .cv{width:var(--page-w);margin:24px auto}
    .page{width:var(--page-w);min-height:var(--page-h);background:var(--paper);position:relative;overflow:hidden;display:grid;grid-template-columns:var(--sidebar-w) 1fr;box-shadow:0 12px 40px rgba(0,0,0,.18);page-break-after:always}
    .page + .page{margin-top:24px}
    .sidebar{background:var(--black);color:#fff;padding:42px 22px 24px 42px;min-height:var(--page-h);height:100%}
    .main{padding:34px 22px 26px 22px;background:#fff}
    .identity{display:grid;grid-template-columns:74px 1fr;align-items:center;column-gap:12px;margin:-16px 0 30px -30px;width:252px}
    .portrait-frame{width:86px;height:86px;border-radius:999px;overflow:hidden;border:4px solid #fff;background:#ddd;z-index:2}
    .portrait-frame img{width:100%;height:100%;object-fit:cover;display:block}
    .name-card{margin-left:-4px;background:var(--purple);color:#fff;border-radius:3px;padding:9px 10px 12px 16px;min-height:56px;display:flex;flex-direction:column;justify-content:center}
    .name-card h1{margin:0;font-size:12px;line-height:1.05;font-weight:700;color:#fff;white-space:nowrap}
    .location{margin-top:4px;font-size:8px;color:#fff}
    .role{margin-top:3px;font-size:8.2px;color:rgba(255,255,255,.95);font-weight:600;line-height:1.15}
    h2{margin:0 0 9px;font-size:14px;line-height:1;text-transform:uppercase;letter-spacing:.2px;font-weight:700}
    .sidebar h2{color:#fff;border-bottom:1px solid #777;padding-bottom:7px;margin-top:0}
    .sidebar section{margin-bottom:21px}
    .sidebar p{margin:0;color:#fff;font-size:9.6px;line-height:1.33}
    .sidebar .subhead{font-weight:700;margin:0 0 7px;font-size:10.5px}
    .sidebar ul{margin:0 0 12px 15px;padding:0}
    .sidebar li{margin:0 0 3px;padding-left:2px;font-size:9.4px;line-height:1.22}
    .sidebar a{color:#fff;text-decoration:none}
    .contact-list{list-style:none;margin:0!important;padding:0!important}
    .contact-list li{display:grid;grid-template-columns:22px 1fr;align-items:start;margin-bottom:11px;font-size:9.8px}
    .icon{width:13px;height:13px;border-radius:50%;display:inline-grid;place-items:center;font-size:8px;color:var(--black);background:#fff;font-weight:700;margin-top:1px}
    .main h2{font-size:15px;text-transform:none;letter-spacing:0;margin-bottom:14px}
    .job{margin-bottom:12px}
    .job-title{margin:0 0 7px;font-size:11px;line-height:1.2;font-weight:700}
    .job ul{margin:0 0 0 17px;padding:0}
    .job li{margin:0 0 5px;padding-left:1px;font-size:10.1px;line-height:1.26}
    .page-2 .sidebar{background:#fff;color:var(--ink);padding:19px 32px 24px 32px}
    .page-2 .sidebar h2{color:var(--ink);border:0;padding:0;text-transform:none;font-size:16px;margin:0 0 10px}
    .page-2 .sidebar p,.page-2 .sidebar li{color:var(--ink);font-size:10.4px;line-height:1.28}
    .page-2 .sidebar section{margin-bottom:17px}
    .page-2 .main{padding-top:12px}
    .entry{margin:0 0 9px}
    @media print{html,body{background:#fff}.cv{margin:0;width:var(--page-w)}.page{box-shadow:none;margin:0;break-after:page;page-break-after:always}.page + .page{margin-top:0}@page{size:A4;margin:0}}
"""


def contact_block(profile: dict | None = None) -> str:
    """Sidebar contact list, built from profile.yaml."""
    c = core.candidate(profile)
    rows = []
    if c["email"]:
        rows.append(f'<li><span class="icon">@</span>'
                    f'<a href="mailto:{c["email"]}">{c["email"]}</a></li>')
    if c["phone"]:
        rows.append(f'<li><span class="icon">&#9742;</span>'
                    f'<a href="tel:{c["phone"].replace(" ", "")}">{c["phone"]}</a></li>')
    if c["linkedin"]:
        label = c["linkedin"].replace("https://", "").replace("http://", "").rstrip("/")
        rows.append(f'<li><span class="icon">in</span><span>{label}</span></li>')
    tail = " &#183; ".join(x for x in (c["based_in"], c["work_authorisation"]) if x)
    if tail:
        rows.append(f'<li><span class="icon">&#9679;</span><span>{tail}</span></li>')
    return ('<ul class="contact-list">\n            '
            + "\n            ".join(rows) + "\n          </ul>")


# ----------------------------------------------------------------- EXAMPLE content
# Replace everything from here down with your own material.

ABOUT = ("One short paragraph in your own voice: the kind of product work you do, the "
         "domains you know, and the outcome you are proud of. Keep it concrete.")

LANGS = """<p class="subhead">Languages</p>
          <ul><li>English (C2)</li><li>Another language (B1)</li></ul>"""

PAGE2_SIDEBAR = """<section>
          <h2>Education</h2>
          <p class="entry"><strong>Your degree or specialisation</strong><br/>Institution &#183; Year</p>
        </section>
        <section>
          <h2>Licenses &amp; Certifications</h2>
          <p class="entry"><strong>A certification</strong>, Issuer &#183; Year</p>
        </section>
        <section>
          <h2>Honors &amp; awards</h2>
          <p class="entry">An award or a talk you gave &#183; Year</p>
        </section>"""


def li(items):
    return "\n".join(f"            <li>{x}</li>" for x in items)


def page(sidebar, main, cls=""):
    return f"""    <article class="page {cls}">
      <aside class="sidebar">
{sidebar}
      </aside>
      <section class="main">
{main}
      </section>
    </article>"""


def job(title, bullets):
    return f"""        <section class="job">
          <p class="job-title">{title}</p>
          <ul>
{li(bullets)}
          </ul>
        </section>"""


def doc(title, role_line, about, skills, p1_main, p2_main,
        profile: dict | None = None):
    profile = profile or core.load_profile()
    c = core.candidate(profile)
    name = c["name"]
    p1_main = "        <h2>Relevant experience</h2>\n" + p1_main
    portrait = (f'<img src="assets/profile-photo.png" alt="{name}"/>'
                if PHOTO.exists() else "")
    sidebar1 = f"""        <header class="identity">
          <div class="portrait-frame">{portrait}</div>
          <div class="name-card">
            <h1>{name}</h1>
            <div class="location">{c["based_in"]}</div>
            <div class="role">{role_line}</div>
          </div>
        </header>
        <section><h2>About me</h2><p>{about}</p></section>
        <section><h2>Contact</h2>{contact_block(profile)}</section>
        <section><h2>Skills</h2>{skills}</section>"""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title}</title>
<style>{CSS}</style>
</head>
<body>
  <main class="cv" aria-label="{name} CV">
{page(sidebar1, p1_main)}
{page(PAGE2_SIDEBAR, p2_main, "page-2")}
  </main>
</body>
</html>
"""


# ------------------------------------------------------------- EXAMPLE roles
# One block per position. Keep bullets outcome-first: what you decided, what
# changed, and the number you can defend.

ROLE_CURRENT = job(
    "Senior Product Manager | Current Company | 2024 to present | City (B2B SaaS)",
    ["Owned a product area end to end, from discovery through delivery and adoption.",
     "Moved a headline metric from X to Y by naming the bottleneck and shipping against it.",
     "Replace these bullets with your own, and keep every number evidenced."],
)

ROLE_PREVIOUS = job(
    "Product Manager, a named domain | Previous Company | 2022 to 2024 | City (B2B SaaS)",
    ["Owned the full product lifecycle for one domain of a platform used by enterprise customers.",
     "Ran discovery with real users, then cut scope to the slice that carried the outcome.",
     "Worked with engineering and commercial teams to resolve conflicting priorities."],
)

ROLE_FOUNDER = job(
    "Co-founder and Product Lead | A Venture | 2020 to 2022 | City (two-sided marketplace)",
    ["Took a marketplace from zero to its first cohort of users on both sides.",
     "Chose what not to build, and killed a feature after the evidence came back flat."],
)

ROLE_EARLY = job(
    "An earlier commercial or product role | Company | 2018 to 2020 | City",
    ["The transferable outcome from this role, stated plainly.",
     "A second bullet only if it earns its place on the page."],
)

LAB_FULL = job(
    "Personal product lab | self-directed | ongoing",
    ["Design, build and ship small production products solo, including the infrastructure.",
     "Presented as a product lab, never as employment.",
     "Useful here because it evidences hands-on technical judgment."],
)

LAB_SHORT = job(
    "Personal product lab | self-directed | ongoing",
    ["Ships small production products solo, infrastructure included."],
)

VARIANTS: dict[str, str] = {}
