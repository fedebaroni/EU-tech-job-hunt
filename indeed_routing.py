"""Which Indeed country each profile query is sent to.

Indeed has no Europe-wide site: every Indeed is one country (nl.indeed.com,
de.indeed.com, ...). JobSpy picks the site from `country_indeed`, while
`location` only narrows the search inside that country. Sending a region such
as "Europe" as the location of a Dutch Indeed search returns zero rows every
time, which also looks like a soft block in source health.

Resolution order for one query, first match wins:

1. the query's own `indeed_country`
2. its `location`, when that is itself an Indeed country ("Germany")
3. skip Indeed, when the location is a region ("Europe", "EMEA", "worldwide")
4. `search.indeed_country`, the default (a city such as "Amsterdam" lands here)

Region queries are still sent to LinkedIn, which understands "Europe".
"""
from __future__ import annotations

DEFAULT_COUNTRY = "netherlands"

# Location words that name a region rather than one country. Indeed cannot
# search these, so the query is skipped for Indeed only.
REGIONS = frozenset({
    "europe", "eu", "european union", "emea", "eea", "dach", "benelux",
    "nordics", "scandinavia", "worldwide", "global", "anywhere", "remote",
    "international", "cet", "cet timezone",
})

# Indeed countries supported by python-jobspy 1.4.x, used only when JobSpy is
# not importable (for example when validating config before installing it).
_FALLBACK = frozenset({
    "argentina", "australia", "austria", "bahrain", "belgium", "brazil",
    "canada", "chile", "china", "colombia", "costa rica", "czech republic",
    "denmark", "ecuador", "egypt", "finland", "france", "germany", "greece",
    "hong kong", "hungary", "india", "indonesia", "ireland", "israel", "italy",
    "japan", "kuwait", "luxembourg", "malaysia", "mexico", "morocco",
    "netherlands", "new zealand", "nigeria", "norway", "oman", "pakistan",
    "panama", "peru", "philippines", "poland", "portugal", "qatar", "romania",
    "saudi arabia", "singapore", "south africa", "south korea", "spain",
    "sweden", "switzerland", "taiwan", "thailand", "türkiye", "ukraine",
    "united arab emirates", "uk", "usa", "uruguay", "venezuela", "vietnam",
})


def _norm(value: object) -> str:
    return " ".join(str(value or "").strip().lower().split())


def supported_countries() -> frozenset[str]:
    """Indeed country names JobSpy accepts as `country_indeed`."""
    try:
        from jobspy.model import Country
        return frozenset(c.value for c in Country)
    except Exception:                       # JobSpy missing or reshaped
        return _FALLBACK


def canonical(value: object) -> str | None:
    """Supported country name for `value`, honouring JobSpy aliases, or None."""
    name = _norm(value)
    if not name:
        return None
    try:
        from jobspy.model import Country
        hit = Country(name)                 # _missing_ resolves aliases
        return hit.value if hit else None
    except Exception:
        return name if name in supported_countries() else None


def default_country(profile: dict) -> str:
    return _norm(profile.get("search", {}).get("indeed_country")) or DEFAULT_COUNTRY


def route(query: dict, profile: dict) -> tuple[str | None, str]:
    """(Indeed country or None to skip, human-readable reason)."""
    explicit = query.get("indeed_country")
    if explicit:
        return canonical(explicit), "query indeed_country"
    location = _norm(query.get("location"))
    as_country = canonical(location)
    if as_country:
        return as_country, "location is an Indeed country"
    if location in REGIONS:
        return None, f"region {query.get('location')!r}, Indeed is per-country"
    return canonical(default_country(profile)), "search.indeed_country default"


def validate(profile: dict) -> list[str]:
    """Config problems, empty when every Indeed country is supported."""
    problems: list[str] = []
    default = profile.get("search", {}).get("indeed_country")
    if default and not canonical(default):
        problems.append(f"search.indeed_country {default!r} is not an Indeed country")
    for q in profile.get("search", {}).get("queries", []):
        value = q.get("indeed_country")
        if value and not canonical(value):
            problems.append(f"query {q.get('term')!r}: indeed_country {value!r} "
                            f"is not an Indeed country")
    return problems


def describe(profile: dict) -> list[str]:
    """One line per query: where it goes on Indeed. Used by `jh.py config`."""
    lines = []
    for q in profile.get("search", {}).get("queries", []):
        country, why = route(q, profile)
        target = country or "SKIPPED on Indeed (LinkedIn only)"
        lines.append(f"  {q['term']}@{q.get('location', '')}  ->  {target}  ({why})")
    return lines
