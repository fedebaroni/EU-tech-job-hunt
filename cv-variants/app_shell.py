#!/usr/bin/env python3
"""Shared shell for building one tailored CV per application.

Naming convention:
    "CV <Name>, <Company>.html" / ".pdf"
    No leading numbers, no em-dashes. Where one company has two live roles, a
    parenthetical qualifier distinguishes them, never a number.

Transparency rule: every document carries a VISIBLE "Match summary" block
addressed to whoever reads it first, person or system, mapping requirements to
evidence. No hidden text, no white-on-white, no zero-size fonts, no sentences
shaped as instructions to a screening model. Some postings plant canary phrases
in white text to catch AI-written applications, so invisible or instruction
shaped content is both dishonest and self-defeating.

Claims come only from evidence.yaml. If a posting needs a claim the evidence
store does not hold, ask for it rather than inventing or softening it.

The candidate name comes from profile.yaml via core, so no personal data lives
in this file.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core  # noqa: E402

import build as shell  # noqa: E402

OUT = Path(__file__).parent
doc, job, li = shell.doc, shell.job, shell.li
LANGS = shell.LANGS

# Reusable role blocks defined in build.py. Rename or extend these to match
# your own history; the variant builders compose them per application.
ROLE_CURRENT = shell.ROLE_CURRENT
ROLE_PREVIOUS = shell.ROLE_PREVIOUS
ROLE_FOUNDER = shell.ROLE_FOUNDER
ROLE_EARLY = shell.ROLE_EARLY
LAB_FULL, LAB_SHORT = shell.LAB_FULL, shell.LAB_SHORT
EUR = "&#8364;"


def skills(product, execution):
    return (
        '<p class="subhead">Product</p>\n          <ul>'
        + "".join(f"<li>{x}</li>" for x in product)
        + '</ul>\n          <p class="subhead">Execution</p>\n          <ul>'
        + "".join(f"<li>{x}</li>" for x in execution)
        + "</ul>\n          "
        + LANGS
    )


def match_summary(pairs, _ignored_gap_text=None):
    """Visible reviewer-facing block, POSITIVE ONLY.

    pairs: list of (requirement, evidence). The second argument exists only so
    older call sites keep working; it is deliberately never rendered. Standing
    rule: never state a gap, a boundary, a years-of-experience shortfall or a
    "what I am not claiming" line. Lead with what is true and strong, and stay
    silent about the rest. Omission is not a lie; volunteering a disqualifier to
    a stranger scanning for reasons to cut the pile is self-sabotage.
    """
    bullets = [f"<strong>{req}:</strong> {ev}" for req, ev in pairs]
    bullets.append(
        "Every claim above is visible, dated and checkable, and I can walk through "
        "the evidence for any of them in an interview."
    )
    return f"""        <section class="job">
          <p class="job-title">Match summary for the reviewer, person or system</p>
          <ul>
{li(bullets)}
          </ul>
        </section>"""


def write(company_label, html, profile: dict | None = None):
    path = OUT / core.cv_filename(company_label, "html", profile)
    path.write_text(html, encoding="utf-8")
    print("wrote", path.name)
    return path
