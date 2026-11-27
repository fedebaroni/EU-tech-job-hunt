"""Deprecated compatibility shim for the former generated-document reconciler.

A generated CV is preparation, not proof that an application was sent. Only the
explicit `jh.py log-application` command records a sent application.
"""
from __future__ import annotations

import core


def cv_prefix(profile: dict | None = None) -> str:
    """Generic filename prefix derived from the private profile."""
    return f"CV {core.candidate_name(profile)}, "


def reconcile_generated_applications(con, cv_dir, profile: dict | None = None) -> dict[str, object]:
    """Compatibility no-op: document generation must never mutate application state."""
    return {"labels": [], "marked_applied": 0, "unmatched": [],
            "skipped": "generated files are not submissions"}
