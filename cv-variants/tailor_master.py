#!/usr/bin/env python3
"""Deterministically tailor a private master CV using explicit evidence IDs."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Sequence

import yaml

SELECTOR = re.compile(r'^\[data-cv-section="([A-Za-z0-9_-]+)"\]$')
TAG = re.compile(r"</?([A-Za-z][\w:-]*)\b[^>]*>", re.I)


def _load(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.suffix in {".yaml", ".yml"} else json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Cannot read structured file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"Structured file must contain an object: {path}")
    return data


def _region(html: str, selector: str) -> tuple[int, int]:
    matched = SELECTOR.fullmatch(selector)
    if not matched:
        raise SystemExit(f"Unrecognised replacement target {selector!r}; only stable data-cv-section selectors are allowed.")
    name = matched.group(1)
    opens = list(re.finditer(rf"<([A-Za-z][\w:-]*)\b[^>]*\bdata-cv-section\s*=\s*['\"]{re.escape(name)}['\"][^>]*>", html, re.I))
    if len(opens) != 1:
        raise SystemExit(f"Selector must match exactly one master section, found {len(opens)}: {selector}")
    opening = opens[0]
    tag = opening.group(1).lower()
    depth = 1
    for token in TAG.finditer(html, opening.end()):
        raw, token_tag = token.group(0), token.group(1).lower()
        if token_tag != tag or raw.endswith("/>"):
            continue
        if raw.startswith("</"):
            depth -= 1
            if not depth:
                return opening.end(), token.start()
        else:
            depth += 1
    raise SystemExit(f"Master has an unclosed section for selector {selector}")


def tailor(master: Path, role_spec: Path, evidence: Path, output: Path) -> Path:
    if master.resolve() == output.resolve():
        raise SystemExit("Output must be distinct from the authoritative master HTML.")
    if not master.is_file():
        raise SystemExit(f"Master HTML does not exist: {master}")
    spec, evidence_data = _load(role_spec), _load(evidence)
    replacements = spec.get("replacements")
    if not isinstance(replacements, dict) or not replacements:
        raise SystemExit("Role spec requires a non-empty replacements mapping.")
    evidence_ids = {str(item["id"]) for item in evidence_data.get("evidence", [])
                    if isinstance(item, dict) and item.get("id")
                    and str(item.get("claim") or "").strip()
                    and str(item.get("proof") or "").strip()
                    and not any(str(item.get(field) or "").strip().upper().startswith("TODO")
                                for field in ("claim", "proof"))}
    html = master.read_text(encoding="utf-8")
    changes = []
    for selector, payload in replacements.items():
        if not isinstance(payload, dict) or set(payload) - {"html", "evidence_ids"} or not isinstance(payload.get("html"), str):
            raise SystemExit(f"Replacement {selector!r} must contain only html and evidence_ids.")
        ids = payload.get("evidence_ids", [])
        if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
            raise SystemExit(f"Replacement {selector!r} evidence_ids must be a list of strings.")
        if not ids:
            raise SystemExit(f"Replacement {selector!r} needs at least one real evidence ID.")
        absent = set(ids) - evidence_ids
        if absent:
            raise SystemExit(f"Replacement {selector!r} references absent evidence IDs: {sorted(absent)!r}")
        start, end = _region(html, selector)
        changes.append((start, end, payload["html"]))
    markers = spec.get("required_markers", [])
    if not isinstance(markers, list) or any(not isinstance(m, str) for m in markers):
        raise SystemExit("required_markers must be a list of strings.")
    for _, _, content in changes:
        pass
    for start, end, content in sorted(changes, reverse=True):
        html = html[:start] + content + html[end:]
    missing = [marker for marker in markers if marker not in html]
    if missing:
        raise SystemExit(f"Required markers absent after tailoring: {missing!r}")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing variant: {output}")
    output.write_text(html, encoding="utf-8")
    return output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create an evidence-validated HTML variant from a private master.")
    parser.add_argument("--master", type=Path, required=True)
    parser.add_argument("--role-spec", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    tailor(args.master, args.role_spec, args.evidence, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
