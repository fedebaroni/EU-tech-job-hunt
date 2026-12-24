#!/usr/bin/env python3
"""Private CV and letter builder template. Copy to ignored build_<company>.py.

Edit ONLY the copied file for each application. build.py and app_shell.py are
shared renderers, not places for personal history. Run the copy from this folder:

    ../.venv/bin/python build_<company>.py

The copy writes CV <Name>, <Company>.html and Cover letter <Name>,
<Company>.html/.md into this folder. Export the HTML with headless Chrome and
check the PDF page count and visible match summary before sending.
"""
from __future__ import annotations

import app_shell as sh
import core
import letter_shell

# Edit every TODO in your private copy. Keep each claim backed by evidence.yaml.
COMPANY = "Acme"
ROLE = "TODO: role title"
ROLE_LINE = "TODO: CV headline"
ABOUT = "TODO: a concrete summary in your own voice"
PRODUCT_SKILLS = ["TODO: relevant product skill"]
EXECUTION_SKILLS = ["TODO: relevant execution skill"]
LANGUAGES = '<p class="subhead">Languages</p><ul><li>TODO: languages and proficiency</li></ul>'
PAGE2_SIDEBAR = """<section>
  <h2>Education</h2><p>TODO: degree, institution and year</p>
</section>
<section>
  <h2>Certifications and awards</h2><p>TODO: genuine credentials, or remove this section</p>
</section>"""

# Compose roles in relevance order. Remove roles you do not have from the page
# lists below rather than implying employment that did not happen.
ROLE_CURRENT = sh.job("TODO: current role | company | dates", ["TODO: evidenced outcome"])
ROLE_PREVIOUS = sh.job("TODO: previous role | company | dates", ["TODO: evidenced outcome"])
ROLE_FOUNDER = sh.job("TODO: venture role | venture | dates", ["TODO: evidenced outcome"])
ROLE_EARLY = sh.job("TODO: earlier role | company | dates", ["TODO: evidenced outcome"])
LAB_SHORT = sh.job("TODO: personal product lab (not employment)", ["TODO: real project"])
PAGE1_ROLES = ["ROLE_CURRENT", "ROLE_PREVIOUS", "ROLE_FOUNDER"]
PAGE2_ROLES = ["ROLE_EARLY", "LAB_SHORT"]

# Requirement -> truthful evidence statement; IDs must refer to usable entries
# in evidence.yaml in the same order. The renderer still receives pairs of two.
PAIRS = [("TODO: job requirement", "TODO: supported outcome")]
PAIR_EVIDENCE_IDS = ["TODO: evidence ID"]
PARAGRAPHS = ["TODO: why this role and company, with a concrete example"]
SALUTATION = "Dear hiring team,"


def main() -> None:
    # Preflight all content before any of the three output files are written.
    profile = core.load_profile()
    core.require_profile_ready(profile)
    if core.candidate(profile)["email"].strip().lower() == "you@example.com":
        raise SystemExit("Replace the example email in profile.yaml before generating documents.")
    evidence = core.load_evidence()
    core.require_evidence_ready(evidence)
    roles = {"ROLE_CURRENT": ROLE_CURRENT, "ROLE_PREVIOUS": ROLE_PREVIOUS,
             "ROLE_FOUNDER": ROLE_FOUNDER, "ROLE_EARLY": ROLE_EARLY,
             "LAB_SHORT": LAB_SHORT}
    if (not PAGE1_ROLES or any(name not in roles for name in
                               [*PAGE1_ROLES, *PAGE2_ROLES])):
        raise SystemExit("Select at least one valid page-one role in the private builder.")
    fields = {
        "COMPANY": COMPANY, "ROLE": ROLE, "ROLE_LINE": ROLE_LINE,
        "ABOUT": ABOUT, "PRODUCT_SKILLS": PRODUCT_SKILLS,
        "EXECUTION_SKILLS": EXECUTION_SKILLS, "LANGUAGES": LANGUAGES,
        "PAGE2_SIDEBAR": PAGE2_SIDEBAR,
        "PAIRS": PAIRS, "PAIR_EVIDENCE_IDS": PAIR_EVIDENCE_IDS,
        "PARAGRAPHS": PARAGRAPHS, "SALUTATION": SALUTATION,
    }
    fields.update({name: roles[name] for name in [*PAGE1_ROLES, *PAGE2_ROLES]})
    unfinished = [name for name, value in fields.items()
                  if not value or "TODO:" in str(value).upper()]
    if COMPANY.strip().lower() == "acme" or unfinished:
        raise SystemExit("Replace the example content in your private builder before "
                         "generating documents: " + ", ".join(unfinished or ["COMPANY"]))
    if not PAIRS or len(PAIRS) != len(PAIR_EVIDENCE_IDS) or any(
            len(pair) != 2 or not all(str(part).strip() for part in pair)
            for pair in PAIRS):
        raise SystemExit("Supply one evidence ID per nonempty match pair.")
    usable_ids = {item["id"] for item in core.usable_evidence(evidence)}
    if any(identifier not in usable_ids for identifier in PAIR_EVIDENCE_IDS):
        raise SystemExit("Each match pair needs a usable evidence ID in evidence.yaml.")

    html = sh.doc(
        title=f"CV, {ROLE}, {COMPANY}",
        role_line=ROLE_LINE,
        about=ABOUT,
        skills=sh.skills(PRODUCT_SKILLS, EXECUTION_SKILLS, languages=LANGUAGES),
        p1_main="\n".join(roles[name] for name in PAGE1_ROLES),
        p2_main="\n".join([*(roles[name] for name in PAGE2_ROLES),
                           sh.match_summary(PAIRS)]),
        profile=profile,
        page2_sidebar=PAGE2_SIDEBAR,
    )
    sh.write(COMPANY, html, profile=profile)
    letter_shell.render(
        company=COMPANY,
        role=ROLE,
        salutation=SALUTATION,
        paragraphs=PARAGRAPHS,
        summary=PAIRS,
        profile=profile,
    )


if __name__ == "__main__":
    main()
