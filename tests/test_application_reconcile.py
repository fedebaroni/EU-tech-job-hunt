from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import application_reconcile
import db


class GeneratedDocumentsAreNotApplicationsTests(unittest.TestCase):
    def test_generated_file_never_changes_status_or_records_application(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); con = db.init(root / "jobs.db")
            con.execute("INSERT INTO jobs (id,title,company,status,status_updated) VALUES (?,?,?,?,?)", ("sample|product-manager","Product Manager","Sample","briefed","2027-01-01")); con.commit()
            result = application_reconcile.reconcile_generated_applications(con, root)
            self.assertEqual(result["marked_applied"], 0)
            self.assertEqual(con.execute("SELECT status FROM jobs").fetchone()[0], "briefed")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 0)
            con.close()

    def test_prefix_uses_runtime_identity(self):
        self.assertEqual(application_reconcile.cv_prefix({"candidate":{"name":"Template User"}}), "CV Template User, ")


if __name__ == "__main__": unittest.main()
