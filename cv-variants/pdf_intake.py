#!/usr/bin/env python3
"""Offline PDF inspection for private CV source material."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

import fitz

ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = ROOT / "cv-variants" / "source"


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def validate_input_pdf(path: Path) -> None:
    if not path.exists():
        raise SystemExit(f"Input PDF does not exist: {path}")
    if path.is_dir():
        raise SystemExit(f"Input PDF is a directory: {path}")
    if not path.is_file() or not path.stat().st_size:
        raise SystemExit(f"Input PDF is not a readable, non-empty file: {path}")
    try:
        with fitz.open(path) as doc:
            if doc.needs_pass:
                raise SystemExit(f"Input PDF is encrypted and cannot be inspected: {path}")
            if not doc.page_count:
                raise SystemExit(f"Input PDF has zero pages: {path}")
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"Input is not a readable PDF ({path}): {exc}") from exc


def _prepare_output(output_dir: Path, overwrite: bool) -> None:
    if not _inside(output_dir, SOURCE_ROOT):
        raise SystemExit(f"Output directory must be beneath private source directory: {SOURCE_ROOT}")
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise SystemExit(f"Output directory is not empty; pass --overwrite: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "pages").mkdir(exist_ok=True)
    (output_dir / "assets").mkdir(exist_ok=True)


def inspect_pdf(input_pdf: Path, output_dir: Path, *, dpi: int = 144, overwrite: bool = False) -> dict:
    """Render and describe a local PDF. Outputs must remain in private source/."""
    if dpi <= 0:
        raise SystemExit("DPI must be positive")
    validate_input_pdf(input_pdf)
    _prepare_output(output_dir, overwrite)
    pages, seen_images = [], set()
    with fitz.open(input_pdf) as doc:
        for index, page in enumerate(doc, start=1):
            render = output_dir / "pages" / f"page-{index:03d}.png"
            page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False).save(render)
            blocks = []
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type") != 0:
                    continue
                spans = [span for line in block.get("lines", []) for span in line.get("spans", [])]
                text = "".join(span.get("text", "") for span in spans).strip()
                if text:
                    blocks.append({"bbox": list(block["bbox"]), "text": text,
                                   "spans": [{"text": s.get("text", ""), "font": s.get("font"),
                                              "size": s.get("size"), "flags": s.get("flags"),
                                              "color": s.get("color"), "bbox": list(s.get("bbox", ())) }
                                             for s in spans]})
            images = []
            for image in page.get_images(full=True):
                xref = image[0]
                rects = page.get_image_rects(xref)
                rel = None
                if xref not in seen_images:
                    seen_images.add(xref)
                    try:
                        extracted = doc.extract_image(xref)
                        ext = extracted.get("ext", "bin")
                        rel = Path("assets") / f"image-{xref}.{ext}"
                        (output_dir / rel).write_bytes(extracted["image"])
                    except Exception:
                        rel = None
                else:
                    # Refer to the deterministically named unique asset when available.
                    matches = list((output_dir / "assets").glob(f"image-{xref}.*"))
                    if matches:
                        rel = matches[0].relative_to(output_dir)
                for rect in rects:
                    images.append({"xref": xref, "bbox": list(rect),
                                   "asset_path": str(rel) if rel else None})
            pages.append({"index": index, "width_points": page.rect.width, "height_points": page.rect.height,
                          "rotation": page.rotation, "render_path": str(render.relative_to(output_dir)),
                          "text_blocks": blocks, "images": images})
    has_text = any(p["text_blocks"] for p in pages)
    brief = {"page_count": len(pages), "dpi": dpi, "pages": pages,
             "text_layer_status": "present" if has_text else "missing_or_scanned",
             "extraction_notes": "Geometry, embedded images, and raster page renders were extracted locally.",
             "limitations": "This inspection does not OCR, transcribe, or recreate the design. A human must confirm scanned or uncertain text."}
    if not has_text:
        brief["warning"] = "No meaningful text layer was extracted; choose manual transcription or OCR separately."
    (output_dir / "design-brief.json").write_text(json.dumps(brief, indent=2), encoding="utf-8")
    return brief


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect a private local CV PDF without network access.")
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="render pages and write a design brief")
    inspect.add_argument("--input", type=Path, required=True)
    inspect.add_argument("--output-dir", type=Path, required=True)
    inspect.add_argument("--dpi", type=int, default=144)
    inspect.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    inspect_pdf(args.input, args.output_dir, dpi=args.dpi, overwrite=args.overwrite)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
