#!/usr/bin/env python3
"""Offline PDF checks and renders for private CV variants."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

import fitz

A4 = (595.276, 841.890)
NEAR_EDGE_POINTS = 6.0


def _size_ok(rect: fitz.Rect, expected: tuple[float, float]) -> bool:
    return abs(rect.width - expected[0]) <= 3 and abs(rect.height - expected[1]) <= 3


def qa_pdf(pdf_path: Path, output_dir: Path, *, expected_pages: int | None,
           expected_size: tuple[float, float] | None, required_markers: Sequence[str]) -> dict:
    """Write a local report and PNG renders. Explicit expectation failures are errors."""
    report = {"pdf": str(pdf_path), "readable": False, "errors": [], "warnings": [], "pages": [],
              "required_markers": list(required_markers),
              "limitations": "Text-block geometry and page renders are heuristics; they do not prove visual correctness. Review renders manually."}
    output_dir.mkdir(parents=True, exist_ok=True)
    if not pdf_path.is_file() or not pdf_path.stat().st_size:
        report["errors"].append("PDF is missing, unreadable, or empty.")
    else:
        try:
            with fitz.open(pdf_path) as doc:
                if doc.needs_pass:
                    raise RuntimeError("PDF is encrypted")
                report["readable"] = True
                report["page_count"] = doc.page_count
                if expected_pages is not None and doc.page_count != expected_pages:
                    report["errors"].append(f"Expected {expected_pages} pages, found {doc.page_count}.")
                full_text = []
                for n, page in enumerate(doc, start=1):
                    render = output_dir / f"page-{n:03d}.png"
                    page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).save(render)
                    text = page.get_text("text")
                    full_text.append(text)
                    dims = (page.rect.width, page.rect.height)
                    page_info = {"index": n, "width_points": dims[0], "height_points": dims[1],
                                 "text": text, "render_path": str(render.relative_to(output_dir)), "dash_occurrences": []}
                    if expected_size and not _size_ok(page.rect, expected_size):
                        report["errors"].append(f"Page {n} dimensions {dims!r} do not match expected {expected_size!r}.")
                    for dash in ("—", "–"):
                        start = 0
                        while (at := text.find(dash, start)) >= 0:
                            context = text[max(0, at - 30):at + 31].replace("\n", " ")
                            item = {"character": dash, "context": context}
                            page_info["dash_occurrences"].append(item)
                            report["errors"].append(f"Page {n} contains {dash!r}: {context!r}")
                            start = at + 1
                    for block in page.get_text("blocks"):
                        x0, y0, x1, y1 = block[:4]
                        if x0 < 0 or y0 < 0 or x1 > page.rect.width or y1 > page.rect.height:
                            report["warnings"].append(f"Page {n} text block extends outside page bounds: {(x0, y0, x1, y1)!r}")
                        elif min(x0, y0, page.rect.width - x1, page.rect.height - y1) <= NEAR_EDGE_POINTS:
                            report["warnings"].append(f"Page {n} text block is within {NEAR_EDGE_POINTS}pt of an edge: {(x0, y0, x1, y1)!r}")
                    report["pages"].append(page_info)
                text = "\n".join(full_text)
                report["missing_markers"] = [m for m in required_markers if m not in text]
                for marker in report["missing_markers"]:
                    report["errors"].append(f"Required marker is absent: {marker!r}")
        except Exception as exc:
            report["errors"].append(f"Could not open PDF: {exc}")
    (output_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _parse_size(value: str) -> tuple[float, float]:
    if value.lower() == "a4":
        return A4
    try:
        width, height = (float(x) for x in value.lower().split("x", 1))
        return width, height
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected-size must be 'a4' or WIDTHxHEIGHT in points") from exc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run local PDF QA without launching a browser.")
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--expected-pages", type=int)
    parser.add_argument("--expected-size", type=_parse_size)
    parser.add_argument("--require-marker", action="append", default=[])
    args = parser.parse_args(argv)
    report = qa_pdf(args.pdf, args.output_dir, expected_pages=args.expected_pages,
                    expected_size=args.expected_size, required_markers=args.require_marker)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
