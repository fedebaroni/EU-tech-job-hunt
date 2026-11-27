"""Dedicated Chromium HTTP smoke; no personal browser, collectors, or models."""
from __future__ import annotations

import time
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from tests.test_local_security import LocalServerTests
import dashboard_server


class ChromiumDashboardSmoke(LocalServerTests):
    def test_buttons_work_over_http_with_isolated_fixture(self):
        def fake_scan():
            with dashboard_server.STATE.lock:
                dashboard_server.STATE.running = False
                dashboard_server.STATE.finished = True
                dashboard_server.STATE.exit_code = 0
        with patch.object(dashboard_server, "run_scan", fake_scan), sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(self.base + "/", wait_until="networkidle")
            self.assertIn("Run scan", page.content())
            page.get_by_role("button", name="Run scan").click()
            page.wait_for_timeout(250)
            self.assertIn("Scan complete", page.locator("#runNote").inner_text())
            # The production UI deliberately refreshes after a successful scan.
            page.wait_for_timeout(1100)
            with page.expect_popup() as popup:
                page.get_by_role("button", name="Prep meeting").click()
            pack = popup.value
            pack.wait_for_url("**/interview-prep/*.html", timeout=10_000)
            pack.wait_for_load_state("domcontentloaded")
            self.assertIn("Company research not included yet", pack.content())
            self.assertIn("example-product-manager-seniorstaff", pack.url)
            browser.close()
