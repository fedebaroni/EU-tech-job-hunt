"""Company research for the interview prep pack.

This is the producer of `interview-prep/<slug>.research.json`, the sidecar that
`interview_prep.build()` reads. Without it every pack renders from the posting
alone and says so.

Design, deliberately boring:

  - Deterministic facts (the posting, requirement lines, evidence matching) stay
    outside the model. This module only fetches what the posting cannot answer:
    what the company does, stage, funding, customers, business model, stated
    values, likely interview process, angles and risks.
  - It is called server-side only. The API key is read from the environment, the
    name of the variable comes from profile.yaml, and the key itself is never
    written to disk, never logged and never sent to the browser.
  - No key or no provider means NO failure: `available()` returns False and the
    caller renders the deterministic pack with a visible notice.
  - The output is validated and coerced into a known shape before it is written,
    so a malformed model response cannot corrupt a pack.

Providers: `openai`, `anthropic`, or `openai_compatible` for OpenRouter, Groq,
Together, a local server, anything speaking the OpenAI chat API. Only the stdlib
is used, so there is no SDK to install and no version to pin.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path
from typing import Any

import core

# Keys the pack renders. Anything else the model returns is dropped.
TEXT_FIELDS = ("what_they_do", "stage", "funding", "customers", "scale", "business_model")
LIST_FIELDS = ("values", "angles", "risks", "questions_to_ask", "process")

SCHEMA_HINT = """Return ONLY a JSON object, no prose and no code fence, shaped exactly like this:

{
  "company": {
    "what_they_do": "one or two sentences, plain language",
    "stage": "e.g. Series B, bootstrapped, listed, unknown",
    "funding": "most recent round, amount, lead investor, date, or unknown",
    "customers": "who pays them, named if public",
    "scale": "headcount, users, revenue or volume if public",
    "business_model": "how the money actually works",
    "values": ["stated value or cultural signal, with the source in mind"],
    "sources": [{"label": "short label", "url": "https://..."}]
  },
  "role": {
    "why_open": "why this role likely exists now",
    "reports_to": "title if discoverable",
    "team": "team shape if discoverable",
    "process": ["interview stage 1", "stage 2"]
  },
  "angles": ["a specific, non-obvious thing the candidate should raise"],
  "risks": ["where the interviewer will push hardest on THIS candidate"],
  "questions_to_ask": ["a sharp question that shows the candidate did the work"]
}

Rules:
- Use "unknown" for anything you cannot support. Never guess a funding round,
  a headcount or an investor.
- Every entry in company.sources must be a real URL you actually used.
- angles and risks must be specific to this company and this posting, not
  generic interview advice.
- Keep each string under 320 characters."""


class ResearchUnavailable(RuntimeError):
    """No provider configured, or no API key present."""


def settings(profile: dict | None = None) -> dict:
    p = profile or core.load_profile()
    r = dict(p.get("research") or {})
    return {
        "enabled": bool(r.get("enabled", False)),
        "provider": (r.get("provider") or "openai").strip(),
        "model": (r.get("model") or "gpt-4o-mini").strip(),
        "api_key_env": (r.get("api_key_env") or "JOBHUNT_API_KEY").strip(),
        "base_url": (r.get("base_url") or "").strip().rstrip("/"),
        "web_search": bool(r.get("web_search", True)),
        "timeout": int(r.get("timeout_seconds") or 120),
        "cache_days": int(r.get("cache_days") or 0),
    }


def api_key(cfg: dict) -> str:
    return (os.environ.get(cfg["api_key_env"]) or "").strip()


def available(profile: dict | None = None) -> bool:
    """True when a research run could actually happen. Never raises."""
    try:
        cfg = settings(profile)
    except Exception:
        return False
    return bool(cfg["enabled"] and api_key(cfg))


def status(profile: dict | None = None) -> dict:
    """Why research is or is not available, for the UI to show plainly."""
    cfg = settings(profile)
    if not cfg["enabled"]:
        return {"available": False,
                "reason": "research.enabled is false in profile.yaml"}
    if not api_key(cfg):
        return {"available": False,
                "reason": f"no API key in ${cfg['api_key_env']}"}
    return {"available": True, "reason": "", "model": cfg["model"],
            "provider": cfg["provider"]}


def is_fresh(path: Path, cache_days: int) -> bool:
    """A sidecar younger than cache_days is reused instead of regenerated."""
    if not path.exists():
        return False
    if cache_days <= 0:
        return True
    age = dt.datetime.now() - dt.datetime.fromtimestamp(path.stat().st_mtime)
    return age.days < cache_days


# --- prompt -----------------------------------------------------------------

def build_prompt(job: dict, candidate_summary: str = "") -> str:
    posting = re.sub(r"\s+", " ", (job.get("description") or ""))[:6000]
    return f"""Research this company and role for a candidate preparing an interview.

COMPANY: {job.get('company') or 'unknown'}
ROLE: {job.get('title') or 'unknown'}
LOCATION: {job.get('location') or 'not stated'}
POSTING URL: {job.get('url') or 'not available'}

THE POSTING:
{posting or '(no description was captured, work from the company name and title)'}

THE CANDIDATE, so that angles and risks are specific rather than generic:
{candidate_summary or '(not provided)'}

{SCHEMA_HINT}"""


# --- providers --------------------------------------------------------------

def _post(url: str, payload: dict, headers: dict, timeout: int) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"{exc.code} from provider: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"could not reach provider: {exc.reason}") from None


def _call_openai(prompt: str, cfg: dict, key: str) -> str:
    base = cfg["base_url"] or "https://api.openai.com/v1"
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "messages": [
            {"role": "system",
             "content": "You are a diligent company researcher. You never invent "
                        "facts and you say unknown when a fact is not supported."},
            {"role": "user", "content": prompt},
        ],
    }
    # Only the official endpoint reliably supports this, and it is a hint anyway.
    if cfg["provider"] == "openai":
        payload["response_format"] = {"type": "json_object"}
    data = _post(f"{base}/chat/completions", payload,
                 {"Authorization": f"Bearer {key}"}, cfg["timeout"])
    return data["choices"][0]["message"]["content"]


def _call_anthropic(prompt: str, cfg: dict, key: str) -> str:
    base = cfg["base_url"] or "https://api.anthropic.com/v1"
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "max_tokens": 4096,
        "system": "You are a diligent company researcher. You never invent facts "
                  "and you say unknown when a fact is not supported.",
        "messages": [{"role": "user", "content": prompt}],
    }
    if cfg["web_search"]:
        payload["tools"] = [{"type": "web_search_20250305",
                             "name": "web_search", "max_uses": 6}]
    data = _post(f"{base}/messages", payload,
                 {"x-api-key": key, "anthropic-version": "2023-06-01"}, cfg["timeout"])
    # With tools enabled the reply is a list of blocks; keep the text ones.
    return "".join(b.get("text", "") for b in data.get("content", [])
                   if b.get("type") == "text")


def call_model(prompt: str, cfg: dict, key: str) -> str:
    if cfg["provider"] == "anthropic":
        return _call_anthropic(prompt, cfg, key)
    if cfg["provider"] in ("openai", "openai_compatible"):
        return _call_openai(prompt, cfg, key)
    raise RuntimeError(f"unknown research.provider {cfg['provider']!r}; use "
                       "openai, anthropic or openai_compatible")


# --- parsing and validation -------------------------------------------------

def extract_json(text: str) -> dict:
    """Tolerate a code fence or stray prose around the object."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty response from the model")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError("no JSON object in the model response")


def _clean_text(v: Any) -> str:
    return " ".join(str(v).split())[:400] if v not in (None, "") else ""


def _clean_list(v: Any, limit: int = 10) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    out = []
    for item in v:
        if isinstance(item, dict):
            item = item.get("text") or item.get("value") or json.dumps(item)
        s = _clean_text(item)
        if s and s.lower() not in ("unknown", "n/a", "none"):
            out.append(s)
    return out[:limit]


def _clean_sources(v: Any, limit: int = 10) -> list[dict]:
    if not isinstance(v, list):
        return []
    out = []
    for item in v:
        if isinstance(item, str):
            item = {"url": item}
        if not isinstance(item, dict):
            continue
        url = _clean_text(item.get("url"))
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        out.append({"url": url, "label": _clean_text(item.get("label")) or url})
    return out[:limit]


def normalise(raw: dict, cfg: dict) -> dict:
    """Coerce a model response into exactly the shape the pack renders."""
    if not isinstance(raw, dict):
        raise ValueError("research response was not an object")
    company_in = raw.get("company") if isinstance(raw.get("company"), dict) else {}
    role_in = raw.get("role") if isinstance(raw.get("role"), dict) else {}

    company: dict[str, Any] = {}
    for f in TEXT_FIELDS:
        val = _clean_text(company_in.get(f))
        if val and val.lower() not in ("unknown", "n/a", "none"):
            company[f] = val
    values = _clean_list(company_in.get("values"))
    if values:
        company["values"] = values
    sources = _clean_sources(company_in.get("sources"))
    if sources:
        company["sources"] = sources

    role: dict[str, Any] = {}
    for key, val in role_in.items():
        if key == "process":
            continue
        clean = _clean_text(val)
        if clean and clean.lower() not in ("unknown", "n/a", "none"):
            role[key] = clean
    process = _clean_list(role_in.get("process"))
    if process:
        role["process"] = process

    out: dict[str, Any] = {
        "company": company,
        "role": role,
        "angles": _clean_list(raw.get("angles")),
        "risks": _clean_list(raw.get("risks")),
        "questions_to_ask": _clean_list(raw.get("questions_to_ask")),
        "_meta": {
            "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "model": cfg["model"],
            "provider": cfg["provider"],
        },
    }
    if not (company or role or out["angles"] or out["risks"]):
        raise ValueError("research response had no usable content")
    return out


# --- entry point ------------------------------------------------------------

def run(job: dict, out_path: Path, profile: dict | None = None,
        candidate_summary: str = "", force: bool = False) -> dict:
    """Research one role and write the sidecar. Returns the written dict.

    Raises ResearchUnavailable when nothing is configured, so the caller can
    fall back to the deterministic pack instead of showing an error.
    """
    cfg = settings(profile)
    if not cfg["enabled"]:
        raise ResearchUnavailable("research.enabled is false in profile.yaml")
    key = api_key(cfg)
    if not key:
        raise ResearchUnavailable(
            f"no API key found in ${cfg['api_key_env']}. Export it, or set "
            "research.enabled to false to silence this.")

    if not force and is_fresh(out_path, cfg["cache_days"]):
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        if existing:
            return existing

    raw = extract_json(call_model(build_prompt(job, candidate_summary), cfg, key))
    data = normalise(raw, cfg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data
