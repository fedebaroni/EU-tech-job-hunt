from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import fitz
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "cv-variants" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


intake, qa, tailor = load("pdf_intake"), load("pdf_qa"), load("tailor_master")


def make_pdf(path: Path, *, pages: int = 2, text: str = "Match summary", image_only: bool = False, edge: bool = False):
    doc = fitz.open()
    pixel = fitz.Pixmap(fitz.csRGB, fitz.Rect(0, 0, 12, 12), False)
    pixel.clear_with(0xABCDEF)
    png = pixel.tobytes("png")
    for number in range(pages):
        page = doc.new_page(width=595.276, height=841.890)
        page.insert_image(fitz.Rect(20, 20, 80, 80), stream=png)
        if not image_only:
            point = (-2, 120) if edge else (72, 120)
            page.insert_text(point, f"{text} page {number + 1}", fontsize=12)
    doc.save(path)
    doc.close()


class CvPdfToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "cv-variants" / "source"
        self.source.mkdir(parents=True)
        self.old_source = intake.SOURCE_ROOT
        intake.SOURCE_ROOT = self.source

    def tearDown(self):
        intake.SOURCE_ROOT = self.old_source
        self.tmp.cleanup()

    def test_intake_two_pages_geometry_renders_and_asset(self):
        pdf = self.source / "original.pdf"; make_pdf(pdf)
        brief = intake.inspect_pdf(pdf, self.source / "intake")
        self.assertEqual(brief["page_count"], 2)
        self.assertTrue(brief["pages"][0]["text_blocks"][0]["bbox"])
        self.assertTrue((self.source / "intake" / "pages" / "page-001.png").is_file())
        self.assertTrue(brief["pages"][0]["images"][0]["asset_path"])
        self.assertTrue((self.source / "intake" / brief["pages"][0]["images"][0]["asset_path"]).is_file())

    def test_intake_failures_scanned_and_safeguards(self):
        out = self.source / "intake"
        with self.assertRaises(SystemExit): intake.inspect_pdf(self.source / "none.pdf", out)
        self.assertFalse(out.exists())
        bad = self.source / "bad.pdf"; bad.write_text("not pdf")
        with self.assertRaises(SystemExit): intake.inspect_pdf(bad, out)
        scanned = self.source / "scanned.pdf"; make_pdf(scanned, image_only=True)
        brief = intake.inspect_pdf(scanned, out)
        self.assertEqual(brief["text_layer_status"], "missing_or_scanned")
        with self.assertRaises(SystemExit): intake.inspect_pdf(scanned, out)
        with self.assertRaises(SystemExit): intake.inspect_pdf(scanned, self.root / "outside")

    def test_qa_expectations_dash_and_clipping_warning(self):
        pdf = self.root / "good.pdf"; make_pdf(pdf)
        report = qa.qa_pdf(pdf, self.root / "qa", expected_pages=2, expected_size=qa.A4, required_markers=["Match summary"])
        self.assertFalse(report["errors"]); self.assertTrue((self.root / "qa" / "report.json").is_file())
        bad = self.root / "bad.pdf"; make_pdf(bad, pages=1, text="bad — and –")
        report = qa.qa_pdf(bad, self.root / "bad-qa", expected_pages=2, expected_size=(500, 500), required_markers=["missing"])
        self.assertTrue(report["errors"])
        edge = self.root / "edge.pdf"; make_pdf(edge, pages=1, text="edge", edge=True)
        report = qa.qa_pdf(edge, self.root / "edge-qa", expected_pages=1, expected_size=qa.A4, required_markers=["edge"])
        self.assertFalse(report["errors"]); self.assertTrue(report["warnings"])

    def test_tailoring_preserves_layout_and_fails_closed(self):
        master = self.root / "master.html"
        master.write_text('<html><style>.x{color:red}</style><body><section data-cv-section="summary">old</section><section data-cv-section="skills">skills</section></body></html>')
        evidence = self.root / "evidence.yaml"; evidence.write_text(yaml.safe_dump({"evidence": [{"id": "proof", "claim": "Shipped a tested workflow.", "proof": "record"}]}))
        spec = self.root / "role.yaml"; spec.write_text(yaml.safe_dump({"replacements": {'[data-cv-section="summary"]': {"html": "new", "evidence_ids": ["proof"]}}, "required_markers": ["new"]}))
        output = self.root / "variant.html"; tailor.tailor(master, spec, evidence, output)
        rendered = output.read_text(); self.assertIn(".x{color:red}", rendered); self.assertIn("new", rendered); self.assertIn("skills", rendered)
        with self.assertRaises(SystemExit): tailor.tailor(master, spec, evidence, master)
        missing = self.root / "missing.yaml"; missing.write_text(yaml.safe_dump({"replacements": {'[data-cv-section="missing"]': {"html": "new", "evidence_ids": ["proof"]}}}))
        with self.assertRaises(SystemExit): tailor.tailor(master, missing, evidence, self.root / "x.html")
        unsupported = self.root / "unsupported.yaml"; unsupported.write_text(yaml.safe_dump({"replacements": {'[data-cv-section="summary"]': {"html": "new", "evidence_ids": ["absent"]}}}))
        with self.assertRaises(SystemExit): tailor.tailor(master, unsupported, evidence, self.root / "y.html")
        ambiguous = self.root / "ambiguous.html"; ambiguous.write_text('<div data-cv-section="summary">a</div><div data-cv-section="summary">b</div>')
        with self.assertRaises(SystemExit): tailor.tailor(ambiguous, spec, evidence, self.root / "z.html")

    def test_tailoring_rejects_empty_or_todo_evidence(self):
        master = self.root / "master.html"
        master.write_text('<section data-cv-section="summary">Original</section>')
        spec = self.root / "role.yaml"
        output = self.root / "variant.html"
        for ids in ([], ["unfinished"]):
            spec.write_text(yaml.safe_dump({"replacements": {
                '[data-cv-section="summary"]': {"html": "Invented result",
                                                 "evidence_ids": ids}}}))
            evidence = self.root / "evidence.yaml"
            evidence.write_text(yaml.safe_dump({"evidence": [{
                "id": "unfinished", "claim": "TODO: fill from your record",
                "proof": "TODO: real source"}]}))
            with self.assertRaises(SystemExit):
                tailor.tailor(master, spec, evidence, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
