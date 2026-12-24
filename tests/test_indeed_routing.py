"""Indeed country routing. No network: scrape_jobs is stubbed."""
from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import db  # noqa: E402
import indeed_routing as ir  # noqa: E402
import scan  # noqa: E402


def profile(queries, default=None):
    search = {"queries": queries}
    if default is not None:
        search["indeed_country"] = default
    return {"search": search, "rate_limits": {"indeed": {
        "min_interval_hours": 0, "request_spacing_seconds": 0},
        "linkedin": {"hours_window": [0, 24], "spacing_seconds": [0, 0]}}}


Q_NL = {"term": "senior pm", "location": "Netherlands", "remote": False}
Q_EU = {"term": "senior pm remote", "location": "Europe", "remote": True}
Q_DE = {"term": "senior pm", "location": "Germany", "remote": True}
Q_CITY = {"term": "senior pm", "location": "Amsterdam", "remote": False}
Q_PIN = {"term": "senior pm", "location": "Berlin", "indeed_country": "germany"}


class RouteTests(unittest.TestCase):
    def test_location_country(self):
        self.assertEqual(ir.route(Q_NL, profile([]))[0], "netherlands")
        self.assertEqual(ir.route(Q_DE, profile([]))[0], "germany")

    def test_region_is_skipped(self):
        for loc in ("Europe", "EU", "EMEA", "worldwide", " europe "):
            self.assertIsNone(ir.route({**Q_EU, "location": loc}, profile([]))[0], loc)

    def test_city_uses_default(self):
        self.assertEqual(ir.route(Q_CITY, profile([]))[0], "netherlands")
        self.assertEqual(ir.route(Q_CITY, profile([], default="Belgium"))[0], "belgium")

    def test_explicit_wins(self):
        self.assertEqual(ir.route(Q_PIN, profile([]))[0], "germany")
        eu_pinned = {**Q_EU, "indeed_country": "spain"}
        self.assertEqual(ir.route(eu_pinned, profile([]))[0], "spain")

    def test_validate(self):
        self.assertEqual(ir.validate(profile([Q_NL, Q_EU, Q_PIN])), [])
        bad = profile([{**Q_NL, "indeed_country": "deutschland"}], default="europe")
        problems = ir.validate(bad)
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("deutschland" in p for p in problems))

    def test_describe_marks_skips(self):
        lines = ir.describe(profile([Q_NL, Q_EU]))
        self.assertIn("netherlands", lines[0])
        self.assertIn("SKIPPED on Indeed", lines[1])


class ScanWiringTests(unittest.TestCase):
    """The Indeed call gets the routed country; region queries never leave."""

    def setUp(self):
        self.calls = []

        class EmptyDF:
            attrs: dict = {}

            def __len__(self):
                return 0

            def to_dict(self, *a, **k):
                return []

            def iterrows(self):
                return iter(())

        def fake(**kw):
            self.calls.append(kw)
            return EmptyDF()

        self._saved = sys.modules.get("jobspy")
        sys.modules["jobspy"] = types.SimpleNamespace(scrape_jobs=fake)
        self.con = db.init(Path(tempfile.mkdtemp(prefix="jh_ir_")) / "t.db")

    def tearDown(self):
        if self._saved is not None:
            sys.modules["jobspy"] = self._saved
        else:
            sys.modules.pop("jobspy", None)

    def _run(self, site, queries):
        errors: list[str] = []
        scan.collect_jobspy(profile(queries), 24, [site], 10, errors, self.con)
        return errors

    def test_indeed_routes_and_skips(self):
        errors = self._run("indeed", [Q_NL, Q_EU, Q_PIN])
        sent = [(c["search_term"], c["location"], c["country_indeed"]) for c in self.calls]
        self.assertEqual(sent, [("senior pm", "Netherlands", "netherlands"),
                                ("senior pm", "Berlin", "germany")])
        self.assertFalse(any("Europe" in e for e in errors), errors)

    def test_linkedin_still_gets_region_queries(self):
        self._run("linkedin", [Q_EU])
        self.assertEqual([c["location"] for c in self.calls], ["Europe"])

    def test_region_only_indeed_reports_no_runnable_query(self):
        errors = self._run("indeed", [Q_EU])
        self.assertEqual(self.calls, [])
        self.assertTrue(any("region-only" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
