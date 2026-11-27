from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
