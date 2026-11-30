"""Read what a JobSpy call actually did, including the errors it swallowed.

Why this exists: a LinkedIn 429 never raises. `jobspy/linkedin/__init__.py:69-77`
catches the error, calls `self.fail(...)` and breaks the page loop, so the call
returns normally with whatever rows it already had. Our old reaction lived in an
`except` block and was therefore dead code for exactly the case it was written
for. See docs/linkedin-integration-research.md F1-F5.

The signal is on the DataFrame: `jobspy/__init__.py:143-146` sets

    jobs_df.attrs = {"errors": {site: error}, "warnings": {site: [...]}}

so a block is readable without parsing logs. Verified empirically with a stubbed
scraper and zero network requests.

Nothing here raises. A missing `attrs`, a missing key, or a site absent from the
map all degrade to "no information", because a future JobSpy release dropping
the convention must not break a scan. `test_jobspy_outcome.py` asserts the
convention still holds so an upgrade fails loudly in tests instead.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Throttling, as opposed to "the query matched nothing" or a real bug.
_RATE_LIMIT_RX = re.compile(
    r"\b429\b|too many requests|rate[\s_-]?limit|ratelimit|throttl"
    r"|temporarily blocked|try again later", re.I)

# LinkedIn's soft-block wording. "unexpected page with no jobs (blocked?)"
# arrives as an error; the "empty page ... throttled" line is a bare log warning
# that never reaches attrs, so treat either as suspicion, not proof.
_SOFT_BLOCK_RX = re.compile(
    r"blocked\?|no jobs|throttled|unexpected page", re.I)


@dataclass(frozen=True)
class QueryOutcome:
    """One scrape_jobs call, classified."""
    rows: list[dict] = field(default_factory=list)
    hard_error: str | None = None      # from attrs["errors"][site]
    warnings: list[str] = field(default_factory=list)
    raised: str | None = None          # exception text, the Indeed-shaped path

    @property
    def problem(self) -> str | None:
        return self.hard_error or self.raised

    @property
    def rate_limited(self) -> bool:
        return bool(self.problem and _RATE_LIMIT_RX.search(self.problem))

    @property
    def soft_blocked(self) -> bool:
        """Looks throttled without a 429: zero rows plus blocked-ish wording."""
        if self.rows:
            return False
        text = " ".join(filter(None, [*self.warnings, self.problem or ""]))
        return bool(text and _SOFT_BLOCK_RX.search(text))

    @property
    def partial(self) -> bool:
        """Rows came back, but the sweep was cut short, so data is incomplete."""
        return bool(self.rows) and bool(self.problem)

    @property
    def clean(self) -> bool:
        return not self.problem


def is_rate_limited(text: object) -> bool:
    """Public classifier, also used for bare exception text."""
    return bool(text and _RATE_LIMIT_RX.search(str(text)))


def _attr_for(df, key: str, site: str):
    try:
        bag = (getattr(df, "attrs", None) or {}).get(key) or {}
        return bag.get(site)
    except Exception:
        return None


def read_outcome(df, site: str, exc: BaseException | None = None) -> QueryOutcome:
    """Classify a JobSpy call. Never raises."""
    rows: list[dict] = []
    if df is not None:
        try:
            if len(df):
                rows = df.to_dict("records")
        except Exception:
            rows = []
    hard = _attr_for(df, "errors", site)
    warns = _attr_for(df, "warnings", site) or []
    if isinstance(warns, str):
        warns = [warns]
    return QueryOutcome(
        rows=rows,
        hard_error=str(hard) if hard else None,
        warnings=[str(w) for w in warns],
        raised=str(exc) if exc is not None else None,
    )
