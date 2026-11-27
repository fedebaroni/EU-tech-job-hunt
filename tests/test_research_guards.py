from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import core
import research


class MissingConfigGuardTests(unittest.TestCase):
    def test_missing_profile_is_actionable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.yaml"
            with patch.object(core, "PROFILE_PATH", path):
                with self.assertRaises(SystemExit) as got:
                    core.load_profile()
        self.assertIn("cp profile.example.yaml profile.yaml", str(got.exception))

    def test_missing_evidence_is_actionable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.yaml"
            with patch.object(core, "EVIDENCE_PATH", path):
                with self.assertRaises(SystemExit) as got:
                    core.load_evidence()
        self.assertIn("cp evidence.example.yaml evidence.yaml", str(got.exception))


class ResearchValidationTests(unittest.TestCase):
    def test_extract_json_rejects_empty_and_malformed_responses(self):
        for response in ("", "not json", "{broken"):
            with self.subTest(response=response):
                with self.assertRaises((ValueError, ValueError)):
                    research.extract_json(response)

    def test_normalise_coerces_content_and_drops_invalid_source_urls(self):
        cfg = {"model": "test-model", "provider": "openai"}
        raw = {
            "company": {
                "what_they_do": "  Useful\n product  ",
                "values": "Customer focus",
                "sources": [
                    {"label": "Good", "url": "https://example.test/source"},
                    {"label": "Bad", "url": "javascript:alert(1)"},
                    {"url": "file:///private/path"},
                    {"url": "https:///missing-host"},
                ],
            },
            "role": {"process": [{"text": "screen"}], "reports_to": 42},
            "angles": [{"text": "  Specific angle "}],
            "risks": "unknown",
            "questions_to_ask": [None, "  A useful question  "],
        }

        got = research.normalise(raw, cfg)

        self.assertEqual(got["company"]["what_they_do"], "Useful product")
        self.assertEqual(got["company"]["values"], ["Customer focus"])
        self.assertEqual(got["company"]["sources"], [{"url": "https://example.test/source", "label": "Good"}])
        self.assertEqual(got["role"]["reports_to"], "42")
        self.assertEqual(got["role"]["process"], ["screen"])
        self.assertEqual(got["angles"], ["Specific angle"])
        self.assertEqual(got["risks"], [])
        self.assertEqual(got["questions_to_ask"], ["A useful question"])

    def test_normalise_rejects_non_object_or_empty_usable_response(self):
        cfg = {"model": "test-model", "provider": "openai"}
        with self.assertRaisesRegex(ValueError, "not an object"):
            research.normalise(cast(Any, []), cfg)
        with self.assertRaisesRegex(ValueError, "no usable content"):
            research.normalise({"company": {"what_they_do": "unknown"}}, cfg)

    def test_enabled_research_without_key_falls_back_without_network(self):
        profile = {"research": {"enabled": True, "api_key_env": "TEST_MISSING_RESEARCH_KEY"}}
        with patch.dict(os.environ, {"TEST_MISSING_RESEARCH_KEY": ""}, clear=False), \
             patch.object(research, "call_model", side_effect=AssertionError("network called")):
            self.assertFalse(research.available(profile))
            self.assertEqual(research.status(profile)["reason"], "no API key in $TEST_MISSING_RESEARCH_KEY")
            with self.assertRaises(research.ResearchUnavailable):
                research.run({}, Path("unused.research.json"), profile)


if __name__ == "__main__":
    unittest.main()
