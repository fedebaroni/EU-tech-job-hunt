from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import quote

import core
import dashboard
import dashboard_server
import db
import interview_prep
import research


def profile():
    return {"candidate":{"name":"Template User","available_from":"2027-01-01","based_in":"Example City","email":"user@example.test","phone":"","linkedin":"","work_authorisation":"","summary":"Evidence-led product work."}, "cadence":{"preferred_time":"09:00","scans_per_day":1,"lookback_hours":24,"jobspy_sites":[]}, "search":{"titles_include":["product manager"],"titles_exclude":["intern"],"seniority_markers":["senior"],"ai_markers":["ai"],"queries":[]}, "geography":{"include_hints":["remote"],"exclude_hints":[]}, "industries":{"preferred":[],"bonus":{"b2b_saas":[],"ag_food":[]}}, "languages":{"dutch_level":"none","flag_if_required":[]}, "scoring":{"min_score":1,"shortlist_score":2}, "outputs":{"cv_variants_dir":"cv-variants","applications_dir":"applications"}, "guardrails":{"auto_submit":False,"create_accounts":False,"claims_source":"evidence.yaml","require_human_approval":[]}, "research":{"enabled":False,"api_key_env":"DO_NOT_USE"}}


def evidence(): return {"evidence":[{"id":"proof","claim":"Built a tested workflow.","tags":["product"],"strength":"strong","proof":"record"}], "gaps":[]}


class LocalServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        (self.root / "profile.yaml").write_text(__import__('yaml').safe_dump(profile()))
        (self.root / "evidence.yaml").write_text(__import__('yaml').safe_dump(evidence()))
        self.con = db.init(self.root / "job_hunt.db")
        self.job_id = "example|product manager seniorstaff"
        self.con.execute("INSERT INTO jobs (id,title,company,location,url,description,fit,status,status_updated,last_seen,site,why,lang_flags) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (self.job_id,"Product Manager (Senior/Staff)","Example Works","Remote","https://example.test/job","Product management experience required.",8,"briefed","2027-01-01","2027-01-01","fixture","fit","")); self.con.commit(); self.con.close()
        self.patches = [patch.object(core,"PROFILE_PATH",self.root/"profile.yaml"), patch.object(core,"EVIDENCE_PATH",self.root/"evidence.yaml"), patch.object(db,"DB_PATH",self.root/"job_hunt.db"), patch.object(dashboard,"OUT_PATH",self.root/"dashboard.html"), patch.object(dashboard_server,"ROOT",self.root), patch.object(dashboard_server,"LOG_PATH",self.root/"output"/"scan.log"), patch.object(interview_prep,"OUT_DIR",self.root/"interview-prep")]
        for item in self.patches: item.start()
        dashboard_server.STATE = dashboard_server.ScanState(); dashboard_server.PREP = dashboard_server.PrepState()
        dashboard.render(); self.server = dashboard_server.make_server(0); self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start(); self.base = f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(2)
        for item in reversed(self.patches): item.stop()
        self.tmp.cleanup()
    def request(self, path, data=None, headers=None):
        req = Request(self.base+path, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
        try:
            with urlopen(req, timeout=4) as r: return r.status, r.read()
        except HTTPError as e: return e.code, e.read()
    def token_headers(self):
        status, body = self.request("/session"); self.assertEqual(status, 200)
        return {"Host":f"127.0.0.1:{self.server.server_port}","Origin":self.base,"X-Local-Token":json.loads(body)["token"],"Content-Type":"application/json"}
    def test_allowlist_auth_and_prep_lifecycle(self):
        self.assertEqual(self.request("/")[0], 200)
        for path in ("/profile.yaml","/evidence.yaml","/job_hunt.db","/dashboard_server.py","/.hidden","/output/scan.log"):
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/run-scan", b"{}", {"Host":f"127.0.0.1:{self.server.server_port}"})[0], 403)
        self.assertEqual(self.request("/prep-meeting", b"x"*20000, self.token_headers())[0], 413)
        self.assertEqual(self.request("/prep-meeting", b"{", self.token_headers())[0], 400)
        self.assertEqual(self.request("/prep-meeting", json.dumps({"job_id":self.job_id}).encode(), self.token_headers())[0], 202)
        for _ in range(40):
            state = json.loads(self.request("/prep-status?job_id="+quote(self.job_id, safe=""))[1])
            if state["state"] != "running": break
            time.sleep(.05)
        self.assertEqual(state["state"], "done"); self.assertFalse(state["researched"])
        self.assertIn("research.enabled is false", state["reason"]); self.assertTrue(state["url"].endswith(".html"))
        self.assertEqual(self.request(state["url"])[0], 200)

    def test_missing_evidence_reports_prep_error(self):
        with patch.object(core, "load_evidence", return_value={"evidence": []}):
            dashboard_server.run_prep(self.job_id)
        state = dashboard_server.PREP.snapshot(self.job_id)
        self.assertEqual(state["state"], "error")
        self.assertIn("evidence.yaml", state["error"])


class GitPrivacyTests(unittest.TestCase):
    def test_git_add_does_not_stage_private_files(self):
        private_paths = (
            "cv-variants/build_acme.py",
            "cv-variants/assets/profile-photo.png",
            "cv-variants/source/original.pdf",
            "cv-variants/master_cv.html",
            "profile.yaml",
            "evidence.yaml",
            "job_hunt.db",
            "dashboard.html",
            "output/scan.log",
            "prefill/answers.py",
        )
        public_paths = ("cv-variants/build_example.py", "cv-variants/build.py", "core.py")
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            shutil.copyfile(Path(__file__).resolve().parents[1] / ".gitignore", repo / ".gitignore")
            for path in (*private_paths, *public_paths):
                target = repo / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("fixture")
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True, env=env)
            staged = set(subprocess.run(
                ["git", "-C", str(repo), "ls-files", "--cached", "-z"],
                check=True, capture_output=True, env=env,
            ).stdout.decode().strip("\0").split("\0"))
            self.assertFalse(staged.intersection(private_paths), f"Private files staged: {staged.intersection(private_paths)}")
            for path in public_paths:
                self.assertIn(path, staged)


class SafetyUnitTests(unittest.TestCase):
    def test_url_allowlist(self):
        self.assertIsNone(dashboard.safe_external_url("javascript:alert(1)")); self.assertIsNone(dashboard.safe_external_url("data:text/html,x")); self.assertIsNone(dashboard.safe_external_url("/relative"))
        self.assertEqual(dashboard.safe_external_url("https://example.test/a"), "https://example.test/a")
        self.assertNotIn("href=", dashboard.external_link("javascript:alert(1)", "bad"))
    def test_research_disabled_never_calls_model(self):
        with patch.object(research, "call_model", side_effect=AssertionError("network")):
            self.assertFalse(research.status({"research":{"enabled":False}})["available"])
            with self.assertRaises(research.ResearchUnavailable): research.run({}, Path(tempfile.gettempdir())/"unused.json", {"research":{"enabled":False}})
    def test_missing_config_is_actionable(self):
        with tempfile.TemporaryDirectory() as d, patch.object(core, "PROFILE_PATH", Path(d)/"profile.yaml"):
            with self.assertRaises(SystemExit) as got: core.load_profile()
        self.assertIn("cp profile.example.yaml profile.yaml", str(got.exception))


if __name__ == "__main__": unittest.main()
