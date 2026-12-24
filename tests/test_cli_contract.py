"""CLI promises parseable config and unambiguous scan outcomes."""
from __future__ import annotations

import argparse
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import core
import dashboard
import jh
import scan
from tests.test_first_run import sample_profile


def configured():
    p = sample_profile()
    p["candidate"].update(name="Ada Example", based_in="Netherlands",
                          work_authorisation="Allowed to work in Netherlands")
    p["search"]["target_confirmed"] = True
    return p


class CliContractTests(unittest.TestCase):
    def test_config_is_one_json_document_with_routing(self):
        with patch.object(core, "load_profile", return_value=configured()):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(jh.cmd_config(argparse.Namespace()), 0)
        config = json.loads(out.getvalue())
        self.assertIn("search", config)
        self.assertIn("indeed_routing", config)

    def _scan(self, result):
        args = argparse.Namespace(weekly=False, hours=None, sites=None,
                                  sources="all", results=40, max_detail=40,
                                  min_score=None, force=False)
        with (patch.object(core, "load_profile", return_value=configured()),
              patch.object(scan, "run", return_value=result),
              patch.object(dashboard, "render", return_value="dashboard.html"),
              redirect_stdout(io.StringIO()) as out):
            code = jh.cmd_scan(args)
        return code, out.getvalue()

    def test_all_sources_unavailable_returns_nonzero(self):
        result = {"raw": 0, "kept": 0, "new": 0, "new_ids": [],
                  "rows": [], "errors": ["indeed failed", "all boards failed"],
                  "csv": "output/scan.csv"}
        code, output = self._scan(result)
        self.assertNotEqual(code, 0)
        self.assertIn("indeed failed", output)

    def test_partial_scan_keeps_data_and_reports_partial(self):
        result = {"raw": 5, "kept": 0, "new": 0, "new_ids": [],
                  "rows": [], "errors": ["one board failed"],
                  "csv": "output/scan.csv"}
        code, output = self._scan(result)
        self.assertEqual(code, 0)
        self.assertIn("partial", output.lower())

    def test_clean_zero_results_is_not_a_network_failure(self):
        result = {"raw": 0, "kept": 0, "new": 0, "new_ids": [],
                  "rows": [], "errors": [], "csv": "output/scan.csv"}
        self.assertEqual(self._scan(result)[0], 0)

    def test_no_jobspy_site_is_configured(self):
        profile = configured()
        profile["cadence"]["jobspy_sites"] = []
        args = argparse.Namespace(weekly=False, hours=None, sites=None,
                                  sources="jobspy", results=40, max_detail=40,
                                  min_score=None, force=False)
        with (patch.object(core, "load_profile", return_value=profile),
              patch.object(scan, "run", side_effect=AssertionError("collector called")),
              redirect_stdout(io.StringIO()) as out):
            self.assertNotEqual(jh.cmd_scan(args), 0)
        self.assertIn("No JobSpy", out.getvalue())


if __name__ == "__main__":
    unittest.main()
