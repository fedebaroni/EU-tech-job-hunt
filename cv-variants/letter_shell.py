#!/usr/bin/env python3
"""Cover-letter renderer.

Conventions baked in here:
  - File naming: "Cover letter <Name>, <Company>.md" / ".html" / ".pdf".
  - No em-dashes anywhere. Warm, motivated voice, concrete over abstract.
  - Every letter ends with a VISIBLE match summary addressed to whoever reads it
    first, person or system. No hidden text, no white-on-white, no instructions
    aimed at a screening model. Some postings plant canaries for AI-written
    applications, so invisible content is both dishonest and self-defeating.
  - Claims come only from evidence.yaml.

The candidate name and contact block come from profile.yaml via core, so this
renderer carries no personal data.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core  # noqa: E402

OUT = Path(__file__).parent


def contact_text(profile: dict | None = None) -> str:
    return "\n".join(x for x in core.contact_lines(profile) if x)


CSS = """
:root{--ink:#111;--muted:#505050;--purple:#5b34d6}
*{box-sizing:border-box}
html{background:#ececec}
body{margin:0;font-family:Arial,Helvetica,sans-serif;color:var(--ink);background:#ececec;font-size:11px;line-height:1.5}
.sheet{width:210mm;min-height:297mm;background:#fff;margin:24px auto;padding:24mm 22mm;box-shadow:0 12px 40px rgba(0,0,0,.18)}
.head{border-bottom:3px solid var(--purple);padding-bottom:10px;margin-bottom:18px}
.head h1{margin:0;font-size:17px;letter-spacing:.2px}
.head .meta{margin-top:5px;font-size:10px;color:var(--muted);line-height:1.45}
.subject{font-weight:700;font-size:12px;margin:0 0 14px}
p{margin:0 0 10px}
.sig{margin-top:16px}
.summary{margin-top:22px;border-top:1px solid #ccc;padding-top:12px}
.summary h2{font-size:12px;margin:0 0 8px}
.summary ul{margin:0 0 0 16px;padding:0}
.summary li{margin:0 0 5px;font-size:10.3px;line-height:1.4}
.note{margin-top:10px;font-size:10px;color:var(--muted)}
@media print{html,body{background:#fff}.sheet{margin:0;box-shadow:none;width:210mm;min-height:0;padding:18mm 20mm 12mm}.summary{margin-top:16px;padding-top:10px}@page{size:A4;margin:0}}
"""

NOTE = ("Everything above is visible and checkable, and I am happy to evidence any of it "
        "in conversation.")


def render(company, role, salutation, paragraphs, summary,
           _ignored_gap_text=None, profile: dict | None = None, date=None):
    """Write the .md and .html for one letter. Returns the html path.

    Positive-only by design. The `_ignored_gap_text` argument exists so older
    call sites keep working and is deliberately never rendered: letters state no
    gaps, no boundaries and no shortfalls. Lead by positive affirmation.
    """
    profile = profile or core.load_profile()
    name = core.candidate_name(profile)
    contact = contact_text(profile)
    when = (date or dt.date.today()).strftime("%d %B %Y").lstrip("0")

    md = [f"# {name}", "", contact, "", when, "",
          f"**Application: {role}, {company}**", "", salutation, ""]
    md += [p + "\n" for p in paragraphs]
    md += ["Warm regards,", "", name, "",
           "---", "", "**Match summary for whoever reads this first, person or system**", ""]
    md += [f"- **{k}:** {v}" for k, v in summary]
    md += ["", f"_{NOTE}_", ""]
    md_text = "\n".join(md)
    (OUT / core.letter_filename(company, "md", profile)).write_text(md_text, encoding="utf-8")

    body = "\n".join(f"      <p>{p}</p>" for p in paragraphs)
    items = "\n".join(f"          <li><strong>{k}:</strong> {v}</li>" for k, v in summary)
    meta = "<br/>\n      ".join(
        x for x in core.contact_lines(profile) + [when] if x)
    title = f"Cover letter {name}, {company}"
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{title}</title>
<style>{CSS}</style>
</head>
<body>
  <main class="sheet">
    <header class="head">
      <h1>{name}</h1>
      <div class="meta">{meta}</div>
    </header>
    <p class="subject">Application: {role}, {company}</p>
    <section>
      <p>{salutation}</p>
{body}
      <p class="sig">Warm regards,<br/>{name}</p>
    </section>
    <section class="summary">
      <h2>Match summary for whoever reads this first, person or system</h2>
      <ul>
{items}
      </ul>
      <p class="note">{NOTE}</p>
    </section>
  </main>
</body>
</html>
"""
    p = OUT / core.letter_filename(company, "html", profile)
    p.write_text(html, encoding="utf-8")
    print("wrote", p.name)
    return p
