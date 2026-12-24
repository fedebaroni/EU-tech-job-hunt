from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
import core
import dashboard
from tests.test_first_run import sample_profile, sample_evidence
import db


class DashboardMetricTests(unittest.TestCase):
    def test_activity_metrics_count_new_and_applied_only_for_total(self):
        with tempfile.TemporaryDirectory() as td:
            con = db.init(Path(td) / "jobs.db")
            for idx, status in enumerate(("new", "new", "applied", "briefed", "dropped")):
                con.execute(
                    "INSERT INTO jobs (id,title,status) VALUES (?,?,?)",
                    (str(idx), f"Job {idx}", status),
                )
            con.commit()

            self.assertEqual(db.activity_metrics(con), {"new": 2, "applied": 1, "total": 3})

    def test_unconfigured_dashboard_shows_setup_not_fake_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            profile = root / "profile.yaml"; profile.write_text(yaml.safe_dump(sample_profile()))
            evidence = root / "evidence.yaml"; evidence.write_text(yaml.safe_dump(sample_evidence()))
            with (patch.object(core, "PROFILE_PATH", profile),
                  patch.object(core, "EVIDENCE_PATH", evidence),
                  patch.object(db, "DB_PATH", root / "jobs.db"),
                  patch.object(dashboard, "OUT_PATH", root / "dashboard.html")):
                html = dashboard.render().read_text()
        self.assertIn("Finish setup", html)
        self.assertIn("profile.yaml", html)
        self.assertIn("evidence.yaml", html)
        self.assertNotIn("Your Name", html)

    def test_unknown_eligibility_is_labelled_in_dashboard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            profile = sample_profile()
            profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                        work_authorisation="Allowed to work in Netherlands")
            profile["search"]["target_confirmed"] = True
            (root / "profile.yaml").write_text(yaml.safe_dump(profile))
            (root / "evidence.yaml").write_text(yaml.safe_dump(sample_evidence()))
            con = db.init(root / "jobs.db")
            con.execute("INSERT INTO jobs (id,title,company,location,fit,status,why) "
                        "VALUES (?,?,?,?,?,?,?)",
                        ("acme|senior pm", "Senior Product Manager", "Acme", "Remote", 9,
                         "new", "senior; eligibility unverified"))
            con.commit()
            with (patch.object(core, "PROFILE_PATH", root / "profile.yaml"),
                  patch.object(core, "EVIDENCE_PATH", root / "evidence.yaml"),
                  patch.object(db, "DB_PATH", root / "jobs.db"),
                  patch.object(dashboard, "OUT_PATH", root / "dashboard.html")):
                html = dashboard.render().read_text()
        self.assertIn("Eligibility unverified", html)
        self.assertIn("new", html)
    def test_source_errors_show_reason_without_exposing_markup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            profile = sample_profile()
            profile["candidate"].update(name="Ada Example", based_in="Netherlands",
                                        work_authorisation="Allowed to work in Netherlands")
            profile["search"]["target_confirmed"] = True
            (root / "profile.yaml").write_text(yaml.safe_dump(profile))
            (root / "evidence.yaml").write_text(yaml.safe_dump(sample_evidence()))
            con = db.init(root / "jobs.db")
            db.record_source(con, "workinproduct", 0, "HTTP 403 <blocked>")
            with (patch.object(core, "PROFILE_PATH", root / "profile.yaml"),
                  patch.object(core, "EVIDENCE_PATH", root / "evidence.yaml"),
                  patch.object(db, "DB_PATH", root / "jobs.db"),
                  patch.object(dashboard, "OUT_PATH", root / "dashboard.html")):
                html = dashboard.render().read_text()
        self.assertIn("HTTP 403 &lt;blocked&gt;", html)


if __name__ == "__main__":
    unittest.main()
