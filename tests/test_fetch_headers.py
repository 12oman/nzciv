"""core.fetch: request headers (API keys) reach the request but never the manifest or the log."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pipeline.core import fetch
from pipeline.core.source import Source, SourceInfo

SECRET = "sk-very-secret-0123456789"


class KeyedSource(Source):
    info = SourceInfo("keyed", "Keyed", "Test", "https://example.org", "CC BY 4.0", "test")


class FetchHeadersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raw = Path(self.tmp.name)
        for p in (mock.patch.object(fetch, "RAW", self.raw), mock.patch.object(fetch, "BACKOFF", 0.0),
                  mock.patch.object(fetch, "OFFLINE", False)):
            p.start()
            self.addCleanup(p.stop)

    def test_redact(self):
        self.assertEqual(fetch.redact(f"failed with key {SECRET}!", {"X-Key": SECRET}), "failed with key ***!")
        self.assertEqual(fetch.redact("nothing here", None), "nothing here")
        self.assertEqual(fetch.redact("abc", {"A": "", "B": None}), "abc")

    def test_user_agent(self):
        self.assertTrue(fetch.USER_AGENT.startswith("nzciv/"))
        req = fetch._request("https://example.org/x", headers={"Ocp-Apim-Subscription-Key": SECRET})
        self.assertEqual(req.get_header("User-agent"), fetch.USER_AGENT)
        self.assertEqual(req.get_header("Ocp-apim-subscription-key"), SECRET)

    def test_source_download_passes_headers_and_hides_them(self):
        seen, calls = [], []

        def fake_fetch_to(url, tmp, timeout, headers, expect_binary):
            seen.append(dict(headers or {}))
            calls.append(1)
            if len(calls) == 1:  # a transient failure whose message happens to echo the key
                raise ConnectionError(f"reset while sending Ocp-Apim-Subscription-Key: {SECRET}")
            tmp.write_bytes(b"a,b\n1,2\n")
            return "0" * 64, 8

        out = io.StringIO()
        with mock.patch.object(fetch, "_fetch_to", fake_fetch_to), redirect_stdout(out):
            dest = KeyedSource().download("https://api.example.org/data.csv", "data.csv",
                                          headers={"Ocp-Apim-Subscription-Key": SECRET})
        self.assertEqual(dest.read_bytes(), b"a,b\n1,2\n")
        self.assertEqual(seen, [{"Ocp-Apim-Subscription-Key": SECRET}] * 2)
        log = out.getvalue()
        self.assertIn("attempt 1 failed", log)
        self.assertIn("***", log)
        self.assertNotIn(SECRET, log)
        manifest_text = (self.raw / "keyed" / "manifest.json").read_text()
        self.assertNotIn(SECRET, manifest_text)
        self.assertNotIn("Ocp-Apim", manifest_text)
        self.assertEqual(json.loads(manifest_text)["data.csv"]["url"], "https://api.example.org/data.csv")


if __name__ == "__main__":
    unittest.main()
