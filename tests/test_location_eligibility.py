"""Remote eligibility is distinct from a high relevance score."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import core
import db
import scan
from tests.test_first_run import sample_profile


def row(company: str, location: str, remote: bool = True) -> dict:
    return {"company": company, "title": "Senior AI Product Manager",
            "location": location, "is_remote": remote,
            "description": "B2B SaaS platform for professional customers",
            "job_url": f"https://example.test/{company.lower()}",
            "date_posted": "2026-12-21"}


class LocationDecisionTests(unittest.TestCase):
    def setUp(self):
        self.profile = sample_profile()
        self.profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                         work_authorisation="Allowed to work in Netherlands")
        self.profile["search"]["target_confirmed"] = True

    def test_clear_restrictions_and_unknown_remote(self):
        cases = [(row("JP", "Remote, Japan"), "incompatible"),
                 (row("DE", "Remote within Germany"), "incompatible"),
                 (row("EU", "Remote, Europe"), "eligible"),
                 (row("Narrow", "Remote, Europe; must be based in Germany"), "incompatible"),
                 (row("World", "Global remote; US residents only"), "incompatible"),
                 (row("NL", "Amsterdam, Netherlands", False), "eligible"),
                 (row("Unknown", "Remote"), "unknown")]
        for job, expected in cases:
            with self.subTest(job=job["company"]):
                self.assertEqual(core.location_decision(job, self.profile), expected)
        rx = core.build_regexes(self.profile)
        self.assertFalse(core.passes_filters(row("JP", "Remote, Japan"), rx,
                                              self.profile))

    def test_scan_does_not_recommend_unverified_remote(self):
        jobs = [row("JP", "Remote, Japan"),
                row("DE", "Remote within Germany"),
                row("EU", "Remote, Europe"),
                row("Unknown", "Remote")]
        with tempfile.TemporaryDirectory() as temp:
            with (patch.object(core, "load_profile", return_value=self.profile),
                  patch.object(db, "DB_PATH", Path(temp) / "jobs.db"),
                  patch.object(scan, "OUT", Path(temp) / "output"),
                  patch.object(scan, "collect_jobspy", return_value=jobs)):
                scan.run(sites=["indeed"], sources="jobspy")
                con = db.init()
                got = {r["company"]: dict(r) for r in con.execute(
                    "SELECT company,status,fit,why FROM jobs")}
        self.assertEqual(set(got), {"EU", "Unknown"})
        self.assertEqual(got["EU"]["status"], "shortlisted")
        self.assertEqual(got["Unknown"]["status"], "new")
        self.assertIn("eligibility unverified", got["Unknown"]["why"])

    def test_existing_shortlist_is_demoted_when_new_location_is_incompatible(self):
        with tempfile.TemporaryDirectory() as temp:
            current = [row("Acme", "Remote, Europe")]
            with (patch.object(core, "load_profile", return_value=self.profile),
                  patch.object(db, "DB_PATH", Path(temp) / "jobs.db"),
                  patch.object(scan, "OUT", Path(temp) / "output"),
                  patch.object(scan, "collect_jobspy", side_effect=lambda *a, **k: current)):
                scan.run(sites=["indeed"], sources="jobspy")
                con = db.init()
                before = con.execute("SELECT status FROM jobs WHERE company='Acme'").fetchone()
                self.assertEqual(before["status"], "shortlisted")
                current = [row("Acme", "Remote, Europe; must be based in Germany")]
                scan.run(sites=["indeed"], sources="jobspy")
                after = con.execute("SELECT status,why FROM jobs WHERE company='Acme'").fetchone()
                events = [dict(e) for e in con.execute(
                    "SELECT to_status,note FROM job_events WHERE job_id='acme|senior ai product manager'")]
        self.assertEqual(after["status"], "new")
        self.assertIn("location incompatible", after["why"])
        self.assertTrue(any(e["to_status"] == "new" for e in events))


if __name__ == "__main__":
    unittest.main()
