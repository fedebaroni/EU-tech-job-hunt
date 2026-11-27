#!/usr/bin/env python3
"""Example: one tailored CV plus its cover letter for a single application.

Copy this file per application batch (build_batch_a.py, build_batch_b.py, ...)
and edit the content. Run it from this directory:

    ../.venv/bin/python build_example.py

It writes, into this folder:
    CV <Your Name>, Acme.html
    Cover letter <Your Name>, Acme.html / .md

Export to PDF with headless Chrome. Note that macOS has no `timeout` binary, and
that each invocation needs a FRESH --user-data-dir or repeat calls hang:

    CHROME='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    "$CHROME" --headless=new --disable-gpu --no-first-run --no-default-browser-check \\
      --user-data-dir="$TMPDIR/chromepdf_1" --no-pdf-header-footer \\
      --print-to-pdf="$PWD/out.pdf" "file://$PWD/in.html"

Before sending anything, verify: CV is 2 pages, letter is 1, all 595x842, zero
em-dashes and en-dashes in the extracted text, and the match summary is present.
"""
from __future__ import annotations

import app_shell as sh
import letter_shell

COMPANY = "Acme"
ROLE = "Senior Product Manager"

# Requirement -> evidence. Every entry must trace to evidence.yaml.
PAIRS = [
    ("Owns a product area end to end",
     "Sole PM for a named product area, reporting to the CPO."),
    ("Evidence-led decisions",
     "Ran discovery that reversed a planned roadmap item before build."),
    ("Works closely with engineering",
     "Shipped against a shared bottleneck with engineering rather than a feature list."),
]


def main() -> None:
    html = sh.doc(
        title=f"CV, {ROLE}, {COMPANY}",
        role_line="Senior Product Manager",
        about=sh.shell.ABOUT,
        skills=sh.skills(
            product=["Discovery", "Positioning", "Roadmap trade-offs"],
            execution=["Delivery with engineering", "Analytics", "Stakeholder alignment"],
        ),
        # Page one: the roles that matter for THIS posting, most relevant first.
        p1_main="\n".join([sh.ROLE_CURRENT, sh.ROLE_PREVIOUS, sh.ROLE_FOUNDER]),
        # Page two: the remainder plus the visible match summary.
        p2_main="\n".join([sh.ROLE_EARLY, sh.LAB_SHORT, sh.match_summary(PAIRS)]),
    )
    sh.write(COMPANY, html)

    letter_shell.render(
        company=COMPANY,
        role=ROLE,
        salutation="Dear hiring team,",
        paragraphs=[
            "Opening paragraph: why this company and this role, specifically. Name "
            "something true about their product or market that you actually noticed.",
            "Second paragraph: the closest thing you have done, with the outcome and "
            "the mechanism behind it.",
            "Third paragraph: how you work, shown through one concrete example rather "
            "than a list of adjectives.",
            "Fourth paragraph: what you would look at first in this role.",
            "Closing paragraph: a warm, direct statement of interest.",
        ],
        summary=PAIRS,
    )


if __name__ == "__main__":
    main()
