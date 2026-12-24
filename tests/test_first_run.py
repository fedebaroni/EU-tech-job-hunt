"""A copied template must be configured before network or personal documents."""
from __future__ import annotations

import argparse
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

import core
import db
import jh
import scan

ROOT = Path(__file__).resolve().parents[1]


def sample_profile():
    return yaml.safe_load((ROOT / "profile.example.yaml").read_text())


def sample_evidence():
    return yaml.safe_load((ROOT / "evidence.example.yaml").read_text())


class FirstRunTests(unittest.TestCase):
    def test_sample_profile_requires_confirmation(self):
        issues = core.profile_setup_issues(sample_profile())
        self.assertTrue(issues)
        self.assertTrue(any("name" in issue for issue in issues))

    def test_filled_profile_can_scan_without_evidence(self):
        profile = sample_profile()
        profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                    work_authorisation="Allowed to work in Netherlands")
        profile["search"]["target_confirmed"] = True
        self.assertEqual(core.profile_setup_issues(profile), [])
        self.assertFalse(core.usable_evidence(sample_evidence()))

    def test_init_fails_for_untouched_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            with (patch.object(core, "PROFILE_PATH", ROOT / "profile.example.yaml"),
                  patch.object(core, "EVIDENCE_PATH", ROOT / "evidence.example.yaml"),
                  patch.object(db, "DB_PATH", Path(tmp) / "job_hunt.db"),
                  redirect_stdout(io.StringIO()) as out):
                self.assertEqual(jh.cmd_init(argparse.Namespace()), 1)
            self.assertIn("Set", out.getvalue())

    def test_scan_refuses_untouched_example_before_collecting(self):
        args = argparse.Namespace(weekly=False, hours=None, sites=None,
                                  sources="all", results=40, max_detail=40,
                                  min_score=None, force=False)
        with (patch.object(core, "load_profile", return_value=sample_profile()),
              patch.object(scan, "run", side_effect=AssertionError("network called"))):
            with self.assertRaises(SystemExit):
                jh.cmd_scan(args)

    def test_all_example_claims_are_unusable(self):
        self.assertFalse(core.usable_evidence(sample_evidence()))

    def test_real_claim_permits_document_preflight(self):
        evidence = {"evidence": [{"id": "real", "claim": "Shipped a tested workflow.",
                                  "proof": "dated product record"}]}
        self.assertEqual(core.usable_evidence(evidence)[0]["id"], "real")
        core.require_evidence_ready(evidence)

    def test_todo_only_evidence_blocks_documents(self):
        with self.assertRaises(SystemExit) as error:
            core.require_evidence_ready(sample_evidence())
        self.assertIn("evidence.yaml", str(error.exception))

    def test_brief_and_prep_reject_unfilled_evidence(self):
        import brief
        import interview_prep
        with tempfile.TemporaryDirectory() as tmp:
            with (patch.object(core, "load_profile", return_value=sample_profile()),
                  patch.object(core, "load_evidence", return_value=sample_evidence()),
                  patch.object(db, "DB_PATH", Path(tmp) / "job_hunt.db")):
                con = db.init()
                con.execute("INSERT INTO jobs (id,title,company,status) VALUES (?,?,?,?)",
                            ("acme|product manager", "Product Manager", "Acme", "new"))
                con.commit()
                with self.assertRaises(SystemExit):
                    brief.build("acme|product manager")
                with self.assertRaises(SystemExit):
                    interview_prep.build("acme|product manager", con=con,
                                         evidence=sample_evidence(), profile=sample_profile(),
                                         out_dir=Path(tmp) / "prep")


if __name__ == "__main__":
    unittest.main()
