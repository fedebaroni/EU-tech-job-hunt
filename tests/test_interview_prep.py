from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import db
import interview_prep


POSTING = """
About Northwind
We build mental health software for clinics.

What you will do
- Own the roadmap for the member experience end to end
- Partner with clinicians on care workflows

What you bring
- 5+ years of product management experience in B2B SaaS
- Experience with APIs and integrations is required
- Must have a track record of owning marketplace pricing
"""


class InterviewPrepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.out = self.root / "interview-prep"
        self.con = db.init(self.root / "jobs.db")
        self.con.execute(
            """INSERT INTO jobs (id,title,company,location,url,description,fit,status,status_updated)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("northwind|senior product manager", "Senior Product Manager", "Northwind",
             "Amsterdam, hybrid", "https://example.test/job", POSTING, 9, "applied",
             "2026-11-25T10:00:00"),
        )
        self.con.commit()
        self.evidence = {"evidence": [
            {"id": "generic-b2b", "claim": "Led product work for a B2B marketplace with measurable outcomes.",
             "proof": "Dated product record", "tags": ["b2b", "marketplace", "pricing"], "strength": "strong"},
            {"id": "todo-years", "claim": "TODO: total years in product management.",
             "tags": ["b2b"], "strength": "weak"},
        ], "gaps": []}
        self.profile = {"candidate": {"name": "Template User", "based_in": "", "work_authorisation": "", "email": "template@example.test", "summary": "Evidence-led product work."}}

    def tearDown(self):
        self.con.close()
        self.temp.cleanup()

    def build(self):
        return interview_prep.build("northwind|senior product manager", con=self.con,
                                    evidence=self.evidence, out_dir=self.out, profile=self.profile)

    def test_writes_single_html_with_every_required_section(self):
        path = self.build()
        html = path.read_text(encoding="utf-8")

        self.assertTrue(path.exists())
        self.assertEqual(path.suffix, ".html")
        for heading in ("The role", "The company", "What they are really buying",
                        "How to position yourself", "Likely questions",
                        "Questions to ask them", "ChatGPT master prompt"):
            self.assertIn(heading, html, f"missing section: {heading}")
        self.assertIn("Northwind", html)
        self.assertIn("Senior Product Manager", html)

    def test_surfaces_posting_requirements_and_maps_real_evidence(self):
        html = self.build().read_text(encoding="utf-8")

        self.assertIn("5+ years of product management experience", html)
        self.assertIn("measurable outcomes", html)
        # TODO placeholders are prompts for the user, never offered as evidence.
        self.assertNotIn("TODO: total years", html)

    def test_master_prompt_is_copyable_and_demands_a_feedback_loop(self):
        html = self.build().read_text(encoding="utf-8")
        prompt = interview_prep.master_prompt(
            {"title": "Senior Product Manager", "company": "Northwind",
             "location": "Amsterdam, hybrid", "description": POSTING}, {}, [], self.profile, self.evidence)

        self.assertIn("Northwind", prompt)
        self.assertIn("Senior Product Manager", prompt)
        # Compared against prompt.lower(), so every expectation stays lowercase.
        for expected in ("one question at a time", "score", "star", "do not invent"):
            self.assertIn(expected, prompt.lower(), f"master prompt missing: {expected}")
        self.assertIn("id='copyPrompt'", html)

    def test_flags_pending_research_until_a_research_file_exists(self):
        html = self.build().read_text(encoding="utf-8")
        self.assertIn("Company research not included yet", html)

        research = {"company": {"what_they_do": "Clinic software for mental health teams.",
                                "stage": "Series A", "values": ["Patients first", "Earn trust"],
                                "sources": [{"label": "About page", "url": "https://example.test/about"}]},
                    "questions_to_ask": ["How do clinicians measure a good week?"]}
        self.out.mkdir(parents=True, exist_ok=True)
        interview_prep.research_path("northwind|senior product manager", self.out).write_text(
            json.dumps(research), encoding="utf-8")

        html = self.build().read_text(encoding="utf-8")
        self.assertNotIn("Company research not included yet", html)
        self.assertIn("Patients first", html)
        self.assertIn("How do clinicians measure a good week?", html)
        self.assertIn("https://example.test/about", html)

    def test_pack_and_research_file_share_one_stem(self):
        # The stems only diverge when the stored title carries punctuation that
        # the job id normalised away, so the regression needs that exact shape:
        # title "Product Manager (Senior/Staff)" versus id "...seniorstaff".
        job_id = "sampleco|product manager seniorstaff"
        self.con.execute(
            """INSERT INTO jobs (id,title,company,url,description,status,status_updated)
               VALUES (?,?,?,?,?,?,?)""",
            (job_id, "Product Manager (Senior/Staff)", "SampleCo", "https://example.test/sampleco",
             POSTING, "shortlisted", "2026-11-25T10:00:00"),
        )
        self.con.commit()

        path = interview_prep.build(job_id, con=self.con, evidence=self.evidence, out_dir=self.out, profile=self.profile)
        research = interview_prep.research_path(job_id, self.out)

        self.assertEqual(path.stem, research.name.removesuffix(".research.json"))
        self.assertEqual(path.parent, research.parent)

    def test_job_ids_with_punctuation_produce_a_safe_filename(self):
        self.con.execute(
            """INSERT INTO jobs (id,title,company,url,description,status,status_updated)
               VALUES (?,?,?,?,?,?,?)""",
            ("sampleco|product manager, logistics & trade (ai)", "Product Manager, Logistics & Trade (AI)",
             "SampleCo", "https://example.test/sample", POSTING, "applied", "2027-01-01T10:00:00"),
        )
        self.con.commit()

        path = interview_prep.build("sampleco|product manager, logistics & trade (ai)",
                                    con=self.con, evidence=self.evidence, out_dir=self.out, profile=self.profile)

        self.assertTrue(path.exists())
        self.assertNotIn(" ", path.name)
        for bad in "&(),|":
            self.assertNotIn(bad, path.name)


if __name__ == "__main__":
    unittest.main()
