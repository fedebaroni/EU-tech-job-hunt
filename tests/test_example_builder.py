"""A copied builder must not write sendable placeholder documents."""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
import core
from tests.test_first_run import sample_evidence, sample_profile

ROOT = Path(__file__).resolve().parents[1]
CV = ROOT / "cv-variants"
sys.path.insert(0, str(CV))
spec = importlib.util.spec_from_file_location("build_example", CV / "build_example.py")
assert spec and spec.loader
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
import build as renderer


class ExampleBuilderTests(unittest.TestCase):
    @staticmethod
    def ready_profile():
        profile = sample_profile()
        profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                    work_authorisation="Allowed to work in Netherlands",
                                    email="ada@example.net")
        profile["search"]["target_confirmed"] = True
        return profile

    @staticmethod
    def real_evidence():
        return {"evidence": [{"id": "shipped", "claim": "Shipped a tested workflow.",
                              "proof": "dated project record"}]}

    def test_template_never_writes_candidate_documents(self):
        with (patch.object(core, "load_profile", return_value=sample_profile()),
              patch.object(core, "load_evidence", return_value=sample_evidence()),
              patch.object(builder.sh, "write", side_effect=AssertionError("CV written")),
              patch.object(builder.letter_shell, "render", side_effect=AssertionError("letter written"))):
            with self.assertRaises(SystemExit):
                builder.main()

    def test_changing_company_alone_is_not_enough(self):
        profile = sample_profile()
        profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                    work_authorisation="Allowed to work in Netherlands")
        profile["search"]["target_confirmed"] = True
        evidence = {"evidence": [{"id": "real", "claim": "Shipped a workflow.",
                                  "proof": "dated project record"}]}
        with (patch.object(builder, "COMPANY", "ExampleCo"),
              patch.object(core, "load_profile", return_value=profile),
              patch.object(core, "load_evidence", return_value=evidence),
              patch.object(builder.sh, "write", side_effect=AssertionError("CV written"))):
            with self.assertRaises(SystemExit) as error:
                builder.main()
        self.assertIn("example", str(error.exception).lower())

    def test_generic_renderer_has_no_candidate_content(self):
        for field in ("ABOUT", "LANGS", "PAGE2_SIDEBAR", "ROLE_CURRENT",
                      "ROLE_PREVIOUS", "ROLE_FOUNDER", "ROLE_EARLY",
                      "LAB_FULL", "LAB_SHORT"):
            self.assertFalse(hasattr(renderer, field), field)
            self.assertFalse(hasattr(builder.sh, field), field)
        profile = self.ready_profile()
        self.assertEqual(renderer.VARIANTS, {})
        arguments = ("CV", "PM", "A summary", "Skills", "A job", "Another job")
        default = renderer.doc(*arguments, profile=profile)
        self.assertNotIn("Your degree or specialisation", default)
        custom = renderer.doc(*arguments, profile=profile,
                              page2_sidebar="<section>My education</section>")
        self.assertIn("My education", custom)

    def test_unfinished_builder_with_real_profile_and_evidence_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with (patch.object(builder, "COMPANY", "ExampleCo"),
                  patch.object(core, "load_profile", return_value=self.ready_profile()),
                  patch.object(core, "load_evidence", return_value=self.real_evidence()),
                  patch.object(builder.sh, "OUT", Path(tmp)),
                  patch.object(builder.letter_shell, "OUT", Path(tmp))):
                with self.assertRaises(SystemExit):
                    builder.main()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_copied_builder_rejects_unbacked_match_pair_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = self.customized_copy(Path(tmp))
            private.PAIR_EVIDENCE_IDS = ["nonexistent"]
            with (patch.object(core, "load_profile", return_value=self.ready_profile()),
                  patch.object(core, "load_evidence", return_value=self.real_evidence()),
                  patch.object(private.sh, "OUT", Path(tmp)),
                  patch.object(private.letter_shell, "OUT", Path(tmp))):
                with self.assertRaises(SystemExit) as error:
                    private.main()
            self.assertIn("evidence id", str(error.exception).lower())
            self.assertEqual([p.name for p in Path(tmp).glob("*.html")], [])

    @staticmethod
    def customized_copy(directory: Path):
        copy = directory / "build_private.py"
        copy.write_text(Path(builder.__file__).read_text() + '''
# Example of edits made ONLY in the private, ignored copy.
COMPANY = "ExampleCo"
ROLE = "Product Manager"
ROLE_LINE = "Product Manager"
ABOUT = "Built and shipped a tested product workflow."
LANGUAGES = '<p class="subhead">Languages</p><ul><li>English</li></ul>'
PAGE2_SIDEBAR = '<section><h2>Education</h2><p>Product studies, 2020</p></section>'
PRODUCT_SKILLS = ["Discovery"]
EXECUTION_SKILLS = ["Delivery"]
ROLE_CURRENT = sh.job("Product Manager | ExampleCo | 2020 to present", ["Shipped a tested workflow."])
ROLE_PREVIOUS = sh.job("Analyst | AnotherCo | 2018 to 2020", ["Measured product adoption."])
ROLE_FOUNDER = sh.job("Founder | Small Venture | 2016 to 2018", ["Tested product demand."])
ROLE_EARLY = sh.job("Assistant | FirstCo | 2014 to 2016", ["Interviewed customers."])
LAB_SHORT = sh.job("Personal product lab | self-directed", ["Built a prototype."])
PAIRS = [("Delivery", "Shipped a tested workflow.")]
PAIR_EVIDENCE_IDS = ["shipped"]
PARAGRAPHS = ["I am applying because this product work aligns with my experience shipping a tested workflow."]
''')
        spec = importlib.util.spec_from_file_location("build_private", copy)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        return module

    def test_customized_private_copy_renders_cv_and_letter(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private = self.customized_copy(directory)
            (directory / "profile.yaml").write_text(yaml.safe_dump(self.ready_profile()))
            (directory / "evidence.yaml").write_text(yaml.safe_dump(self.real_evidence()))
            with (patch.object(core, "PROFILE_PATH", directory / "profile.yaml"),
                  patch.object(core, "EVIDENCE_PATH", directory / "evidence.yaml"),
                  patch.object(private.sh, "OUT", directory),
                  patch.object(private.letter_shell, "OUT", directory)):
                private.main()
            cv = directory / "CV Ada Example, ExampleCo.html"
            letter = directory / "Cover letter Ada Example, ExampleCo.html"
            self.assertTrue(cv.is_file())
            self.assertTrue(letter.is_file())
            self.assertTrue(letter.with_suffix(".md").is_file())
            self.assertIn("Product studies, 2020", cv.read_text())
            self.assertIn("English", cv.read_text())
            self.assertIn("Shipped a tested workflow.", letter.read_text())
            self.assertNotIn("TODO:", cv.read_text() + letter.read_text())

    def test_private_copy_can_omit_roles_candidate_never_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private = self.customized_copy(directory)
            private.PAGE1_ROLES = ["ROLE_CURRENT"]
            private.PAGE2_ROLES = ["ROLE_PREVIOUS"]
            private.ROLE_FOUNDER = "TODO: role never held"
            private.LAB_SHORT = "TODO: no personal lab"
            with (patch.object(core, "load_profile", return_value=self.ready_profile()),
                  patch.object(core, "load_evidence", return_value=self.real_evidence()),
                  patch.object(private.sh, "OUT", directory),
                  patch.object(private.letter_shell, "OUT", directory)):
                private.main()
            cv = (directory / "CV Ada Example, ExampleCo.html").read_text()
            self.assertIn("Product Manager | ExampleCo", cv)
            self.assertNotIn("Founder | Small Venture", cv)
            self.assertNotIn("Personal product lab", cv)

    def test_copied_builder_rejects_untouched_contact_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private = self.customized_copy(directory)
            profile = self.ready_profile()
            profile["candidate"]["email"] = "you@example.com"
            with (patch.object(core, "load_profile", return_value=profile),
                  patch.object(core, "load_evidence", return_value=self.real_evidence()),
                  patch.object(private.sh, "OUT", directory),
                  patch.object(private.letter_shell, "OUT", directory)):
                with self.assertRaises(SystemExit) as error:
                    private.main()
            self.assertIn("email", str(error.exception).lower())
            self.assertEqual(list(directory.glob("*.html")), [])


if __name__ == "__main__":
    unittest.main()
