#!/usr/bin/env python3
"""Per-posting answers for the pre-fill run. EXAMPLE file.

Copy to answers.py and replace the content with your own:

    cp answers.example.py answers.py

answers.py is gitignored, because these are your words about your record.

Each entry: (label_regex, answer, kind)

    kind "fact"  = verifiable from evidence.yaml or public record, just fill it.
    kind "draft" = your wording of something true, you read and edit before sending.
    kind "check" = factual but consequential, you confirm before sending.

Nothing here may invent an employer, a metric or a credential. Every claim must
trace to evidence.yaml. If a posting asks for something your evidence store does
not hold, leave it blank and answer it yourself.
"""

# Reusable long answers. Keep them factual and in your own voice.
SIDE_PROJECTS = (
    "Describe something you actually built or shipped, what you decided, and what "
    "it cost you to learn. Keep it concrete and verifiable."
)

WHY_THIS_ROLE = (
    "Replace with a specific reason tied to this company's product or market. "
    "A generic answer is worse than a short one."
)


# ANSWERS maps a posting key (from targets.yaml) to a list of rules. The regex is
# matched case-insensitively against the field's visible label.
ANSWERS = {
    "acme": [
        (r"why do you want to work|why this role", WHY_THIS_ROLE, "draft"),
        (r"side project|portfolio|something you built", SIDE_PROJECTS, "draft"),
        (r"notice period", "", "check"),
        # Greenhouse Country and City are react-select comboboxes: a plain fill
        # does nothing, so give them explicit facts and the option-picking path
        # runs (click, type, then click the [role=option]).
        (r"^country$", "Netherlands", "fact"),
        (r"^city$", "Amsterdam", "fact"),
    ],
    "globex_growth": [
        (r"why do you want to work|why this role", WHY_THIS_ROLE, "draft"),
    ],
    "initech": [
        (r"why do you want to work|why this role", WHY_THIS_ROLE, "draft"),
    ],
}

# Single-choice and dropdown answers, same matching rules.
CHOICES = {
    "acme": [
        (r"right to work|work authorisation|legally authorized", "Yes", "check"),
        (r"require sponsorship|need a visa", "No", "check"),
    ],
}

# Fields that must stay empty, with the reason shown back in the report.
# A closed question on a form gets a truthful answer; everything consequential,
# demographic or negotiable stays blank for you to decide.
LEAVE_BLANK = {
    r"salary|compensation|expected pay|rate": "you decide the number",
    r"gender|ethnic|race|disability|veteran|sexual orientation":
     "demographic, answer it yourself or not at all",
    r"date of birth|age": "not required, and not ours to volunteer",
    r"consent|agree to|terms|privacy": "you tick your own consent boxes",
    r"start date|available from": "confirm against your notice period",
    r"referral|how did you hear": "answer honestly yourself",
}
