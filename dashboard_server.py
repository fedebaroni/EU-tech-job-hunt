"""Safe localhost HTTP wrapper for the interactive dashboard."""
from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import threading
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import dashboard

ROOT = Path(__file__).parent
LOG_PATH = ROOT / "output" / "dashboard_scan.log"
MAX_BODY = 16_384
TOKEN = secrets.token_urlsafe(32)


class ScanState:
    def __init__(self):
        self.lock, self.running, self.finished, self.exit_code = threading.Lock(), False, False, None
    def snapshot(self):
        with self.lock:
            return {"running": self.running, "finished": self.finished, "exit_code": self.exit_code}
    def start(self):
        with self.lock:
            if self.running: return False
            self.running, self.finished, self.exit_code = True, False, None
            return True


class PrepState:
    def __init__(self): self.lock, self.jobs = threading.Lock(), {}
    def snapshot(self, job_id):
        with self.lock: return dict(self.jobs.get(job_id) or {"state": "idle"})
    def start(self, job_id):
        with self.lock:
            if self.jobs.get(job_id, {}).get("state") == "running": return False
            self.jobs[job_id] = {"state": "running", "step": "starting"}; return True
    def set(self, job_id, **fields):
        with self.lock: self.jobs.setdefault(job_id, {}).update(fields)


STATE, PREP = ScanState(), PrepState()


def run_scan():
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("w", encoding="utf-8") as log:
        proc = subprocess.run([sys.executable, str(ROOT / "jh.py"), "scan"], cwd=ROOT,
                              stdout=log, stderr=subprocess.STDOUT, text=True)
    with STATE.lock: STATE.running, STATE.finished, STATE.exit_code = False, True, proc.returncode


def run_prep(job_id, force=False):
    import core, db, interview_prep, research
    try:
        con = db.init(); profile = core.load_profile(); evidence = core.load_evidence()
        _, sidecar = interview_prep.paths(job_id, con)
        researched, reason = False, ""
        st = research.status(profile)
        if not st["available"]: reason = st["reason"]
        else:
            PREP.set(job_id, step="researching the company")
            row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            try:
                research.run(dict(row), sidecar, profile, interview_prep.candidate_brief(profile, evidence), force)
                researched = True
            except Exception as exc: reason = f"research failed: {exc}"
        PREP.set(job_id, step="building the pack")
        path = interview_prep.build(job_id, con=con, evidence=evidence, profile=profile)
        PREP.set(job_id, state="done", step="", url="/" + path.relative_to(ROOT).as_posix(),
                 path=str(path), researched=researched, reason=reason, research_file=sidecar.name)
    except KeyError: PREP.set(job_id, state="error", step="", error="unknown job_id")
    except (Exception, SystemExit) as exc:
        traceback.print_exc(); PREP.set(job_id, state="error", step="", error=str(exc))


class Handler(BaseHTTPRequestHandler):
    server_version = "JobHuntLocal/1"

    def _json(self, payload, code=HTTPStatus.OK):
        body = json.dumps(payload).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def _same_host(self):
        host = self.headers.get("Host", "")
        return host in {f"127.0.0.1:{self.server.server_port}", "127.0.0.1"}

    def _authorised_post(self):
        if not self._same_host(): self._json({"error": "invalid Host"}, HTTPStatus.FORBIDDEN); return False
        origin = self.headers.get("Origin", "")
        expected = f"http://127.0.0.1:{self.server.server_port}"
        if origin != expected: self._json({"error": "same-origin request required"}, HTTPStatus.FORBIDDEN); return False
        if not secrets.compare_digest(self.headers.get("X-Local-Token", ""), TOKEN):
            self._json({"error": "invalid local token"}, HTTPStatus.FORBIDDEN); return False
        return True

    def _read_json(self):
        try: length = int(self.headers.get("Content-Length", "0"))
        except ValueError: self._json({"error": "invalid Content-Length"}, HTTPStatus.BAD_REQUEST); return None
        if length < 0 or length > MAX_BODY: self._json({"error": "request body too large"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE); return None
        if not length: return {}
        try:
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict): raise ValueError
            return data
        except (ValueError, UnicodeDecodeError): self._json({"error": "malformed JSON"}, HTTPStatus.BAD_REQUEST); return None

    def _serve_file(self, path):
        # Explicit allowlist: dashboard plus generated prep HTML, never config/source/state.
        rel = path.lstrip("/")
        if rel == "dashboard.html": target = dashboard.OUT_PATH
        elif rel.startswith("interview-prep/") and rel.endswith(".html") and "/" not in rel[len("interview-prep/"):]: target = ROOT / rel
        else: self.send_error(HTTPStatus.NOT_FOUND); return
        try: target = target.resolve(); root = ROOT.resolve()
        except OSError: self.send_error(HTTPStatus.NOT_FOUND); return
        if not target.is_file() or root not in target.parents: self.send_error(HTTPStatus.NOT_FOUND); return
        body = target.read_bytes()
        self.send_response(HTTPStatus.OK); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path
        if not self._same_host(): return self._json({"error": "invalid Host"}, HTTPStatus.FORBIDDEN)
        if path == "/scan-status": return self._json(STATE.snapshot())
        if path == "/prep-status":
            job_id = (parse_qs(parsed.query).get("job_id") or [""])[0]
            return self._json(PREP.snapshot(job_id) if job_id else {"error":"job_id required"}, HTTPStatus.OK if job_id else HTTPStatus.BAD_REQUEST)
        if path == "/research-status":
            import core, research
            try: return self._json(research.status(core.load_profile()))
            except Exception as exc: return self._json({"available": False, "reason": str(exc)})
        if path == "/session": return self._json({"token": TOKEN})
        return self._serve_file("/dashboard.html" if path == "/" else path)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in {"/run-scan", "/prep-meeting"}: return self.send_error(HTTPStatus.NOT_FOUND)
        if not self._authorised_post(): return
        payload = self._read_json()
        if payload is None: return
        if path == "/run-scan":
            if not STATE.start(): return self._json({"started":False,"reason":"already running"}, HTTPStatus.CONFLICT)
            threading.Thread(target=run_scan, daemon=True).start(); return self._json({"started":True}, HTTPStatus.ACCEPTED)
        job_id = str(payload.get("job_id") or "")
        if not job_id: return self._json({"error":"job_id required"}, HTTPStatus.BAD_REQUEST)
        if not PREP.start(job_id): return self._json({"started":False,"reason":"already running"}, HTTPStatus.CONFLICT)
        threading.Thread(target=run_prep, args=(job_id, bool(payload.get("force"))), daemon=True).start()
        return self._json({"started":True}, HTTPStatus.ACCEPTED)

    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith(("GET /prep-status", "GET /scan-status")): return
        super().log_message(fmt, *args)


def make_server(port=0): return ThreadingHTTPServer(("127.0.0.1", port), Handler)

def serve(port=8765, open_browser=False):
    dashboard.render(); server = make_server(port); url = f"http://127.0.0.1:{server.server_port}/"
    print(f"dashboard: {url}"); print("Run scan and Prep meeting are live on this URL. Ctrl+C to stop.")
    if open_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve the local job-hunt dashboard")
    parser.add_argument("--port", type=int, default=8765); parser.add_argument("--open", action="store_true")
    serve(**vars(parser.parse_args()))
