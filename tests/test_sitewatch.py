"""Offline tests: a local HTTP server stands in for real websites."""

import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from sitewatch import report
from sitewatch.checker import DOWN, UP, WARN, check_site
from sitewatch.notify import build_message


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(0.3)
        code = {"/error": 500, "/throttled": 429}.get(self.path, 200)
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h1>Hello SiteWatch</h1>")

    def log_message(self, *args):
        pass


class CheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def check(self, path, **extra):
        return check_site({"url": self.base + path, **extra}, {"retries": 0, "timeout_s": 5})

    def test_up(self):
        r = self.check("/")
        self.assertEqual((r["status"], r["code"]), (UP, 200))

    def test_http_error_is_down(self):
        r = self.check("/error")
        self.assertEqual((r["status"], r["reason"]), (DOWN, "HTTP 500"))

    def test_keyword_found_and_missing(self):
        self.assertEqual(self.check("/", keyword="Hello")["status"], UP)
        self.assertEqual(self.check("/", keyword="Goodbye")["status"], DOWN)

    def test_slow_is_warning(self):
        r = self.check("/slow", slow_ms=100)
        self.assertEqual(r["status"], WARN)
        self.assertIn("slow", r["reason"])

    def test_unreachable_is_down(self):
        r = check_site({"url": "http://127.0.0.1:1/"}, {"retries": 0, "timeout_s": 2})
        self.assertEqual(r["status"], DOWN)

    def test_check_url_and_exact_keyword(self):
        r = check_site({"url": "https://shown.test", "check_url": self.base + "/",
                        "keyword": "Hello SiteWatch", "keyword_exact": True}, {"retries": 0})
        self.assertEqual((r["status"], r["url"]), (DOWN, "https://shown.test"))  # body has <h1> tags
        r = check_site({"url": "https://shown.test", "check_url": self.base + "/",
                        "keyword": "<h1>Hello SiteWatch</h1>", "keyword_exact": True}, {"retries": 0})
        self.assertEqual(r["status"], UP)

    def test_rate_limited_is_warning_not_down(self):
        self.assertEqual(self.check("/throttled")["status"], WARN)

    def test_custom_expected_status(self):
        r = self.check("/error", expect_status=[500, 500])
        self.assertEqual(r["status"], UP)


def result(name, status, reason="", ms=100):
    return {"name": name, "url": f"https://{name}.test", "status": status, "code": 200,
            "ms": ms, "reason": reason, "ssl_days": 90}


class MessageTests(unittest.TestCase):
    def test_all_ok_sends_nothing_by_default(self):
        self.assertIsNone(build_message([result("a", UP)], {}))
        self.assertIsNotNone(build_message([result("a", UP)], {}, notify_all_ok=True))

    def test_down_is_urgent_and_listed(self):
        title, body, priority, _ = build_message(
            [result("a", DOWN, "timed out"), result("b", WARN, "slow"), result("c", UP)], {})
        self.assertEqual(priority, 5)
        self.assertIn("1 down", title)
        self.assertIn("timed out", body)
        self.assertNotIn("c.test", body)

    def test_recovery_reported(self):
        title, _, priority, _ = build_message([result("a", UP)], {"https://a.test": DOWN})
        self.assertIn("1 recovered", title)
        self.assertEqual(priority, 3)


class SendTests(unittest.TestCase):
    def test_empty_server_falls_back_to_ntfy_sh(self):
        from unittest import mock
        from sitewatch import notify

        seen = {}

        class Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): pass

        def fake_urlopen(req, timeout):
            seen["url"] = req.full_url
            return Resp()

        env = {"NTFY_TOPIC": "my-topic", "NTFY_SERVER": "", "NTFY_TOKEN": ""}
        with mock.patch.dict("os.environ", env), mock.patch.object(notify.urllib.request, "urlopen", fake_urlopen):
            self.assertTrue(notify.send_ntfy("t", "b", 3, "x"))
        self.assertEqual(seen["url"], "https://ntfy.sh/my-topic")


class WakerTests(unittest.TestCase):
    site = {"name": "app", "url": "https://app.test", "wake": "streamlit"}

    def run_wake(self, status, visit, recheck_status=UP):
        from sitewatch.waker import keep_awake
        visited = []

        def fake_visit(url):
            visited.append(url)
            return visit(url) if callable(visit) else visit

        recheck = lambda site, d: result("app", recheck_status)
        res = keep_awake([result("app", status)], [self.site], visit=fake_visit,
                         recheck=recheck, wait_s=1, every_s=0)
        return res[0], visited

    def test_up_app_is_visited_and_unchanged(self):
        r, visited = self.run_wake(UP, "visited")
        self.assertEqual((r["status"], visited), (UP, ["https://app.test"]))

    def test_asleep_app_woken_is_quiet_warning(self):
        r, _ = self.run_wake(DOWN, "woke", recheck_status=UP)
        self.assertEqual(r["status"], WARN)
        self.assertTrue(r["woken"])
        self.assertEqual(build_message([r], {})[2], 2)  # low priority

    def test_wake_fails_stays_down(self):
        r, _ = self.run_wake(DOWN, "woke", recheck_status=DOWN)
        self.assertEqual(r["status"], DOWN)
        self.assertIn("did not wake", r["reason"])

    def test_without_playwright_adds_note(self):
        def no_playwright(url):
            raise ImportError("no playwright")
        r, _ = self.run_wake(DOWN, no_playwright)
        self.assertEqual(r["status"], DOWN)
        self.assertIn("needs Playwright", r["reason"])

    def test_non_wake_sites_untouched(self):
        from sitewatch.waker import keep_awake
        res = keep_awake([result("other", DOWN)], [{"url": "https://other.test"}],
                         visit=lambda u: self.fail("should not visit"))
        self.assertEqual(res[0]["status"], DOWN)


class ReportTests(unittest.TestCase):
    def test_roundtrip_and_readme(self):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            results = [result("a", DOWN, "HTTP 503")]
            report.save_latest(tmp / "latest.json", "now", results)
            self.assertEqual(report.load_previous(tmp / "latest.json"), {"https://a.test": DOWN})
            report.append_history(tmp / "h.csv", "now", results)
            report.append_history(tmp / "h.csv", "later", results)
            self.assertEqual(len((tmp / "h.csv").read_text(encoding="utf-8").splitlines()), 3)
            readme = tmp / "README.md"
            readme.write_text(f"top\n{report.START}\nold\n{report.END}\nbottom\n", encoding="utf-8")
            self.assertTrue(report.update_readme(readme, report.render_table("now", results)))
            text = readme.read_text(encoding="utf-8")
            self.assertIn("HTTP 503", text)
            self.assertNotIn("old", text)
            self.assertTrue(text.endswith("bottom\n"))


if __name__ == "__main__":
    unittest.main()
