import importlib.util
from pathlib import Path
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("backend", Path(__file__).with_name("backend.py"))
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)


class BackendTests(unittest.TestCase):
    def test_known_models(self):
        for key, spec in backend.MODELS.items():
            self.assertEqual(backend.identify({"data": [{"id": spec["id"], "owned_by": "strata"}]}), key)

    def test_untrusted_markup_never_becomes_a_label_or_command(self):
        for name in ['<img src="https://example.invalid/tracker">', "<b>qwen</b>", "../../strata", "qwen; touch /tmp/no"]:
            self.assertEqual(backend.identify({"data": [{"id": name, "owned_by": "strata"}]}), "")
            self.assertNotIn(name, backend.MODELS)

    def test_foreign_or_ambiguous_server(self):
        row = {"id": backend.MODELS["qwen"]["id"], "owned_by": "other"}
        self.assertEqual(backend.identify({"data": [row]}), "")
        self.assertEqual(backend.identify({"data": [row, row]}), "")
        for value in [None, [], {"data": None}, {"data": [None]}]:
            self.assertEqual(backend.identify(value), "")

    def test_phase_expires(self):
        self.assertEqual(backend.active_phase({"phase": "starting", "time": time.time()}), "starting")
        self.assertEqual(backend.active_phase({"phase": "starting", "time": time.time() - 4000}), "")
        self.assertEqual(backend.active_phase({"phase": "idle", "time": time.time()}), "")
        self.assertEqual(backend.active_phase({}), "")

    def test_confirmation_before_switch(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend, "STATE", Path(directory)), \
                 patch.object(backend, "server", return_value={"ready": True, "occupied": True, "model": "qwen"}), \
                 patch.object(backend.subprocess, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "confirmation"):
                    backend.apply("start", "inkling", False)
                run.assert_not_called()

    def test_foreign_server_not_stopped(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend, "STATE", Path(directory)), \
                 patch.object(backend, "server", return_value={"ready": False, "occupied": True, "model": ""}), \
                 patch.object(backend.subprocess, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "nothing stopped"):
                    backend.apply("stop", None, True)
                run.assert_not_called()

    def test_redirect_never_leaves_loopback(self):
        """A 302 from port 8080 must not be followed to another host."""
        handler = backend._NoRedirect()
        req = urllib.request.Request("http://127.0.0.1:8080/v1/models")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            handler.redirect_request(req, None, 302, "Found",
                                     {"Location": "http://evil.example/steal"}, "http://evil.example/steal")
        ctx.exception.close()

    def test_plain_text_sinks(self):
        import re
        qml = Path(__file__).with_name("BarWidget.qml").read_text()
        blocks = re.findall(r"\bText\s*\{([^}]+)", qml)
        self.assertTrue(blocks)
        self.assertTrue(all("textFormat: Text.PlainText" in block for block in blocks))
        # The shared tooltip never receives output from files or the server.
        self.assertEqual(re.findall(r"tooltipText:\s*([^\n]+)", qml), ['strings.t("tooltip")'])

    def test_theme_color_validation(self):
        """Only strict hex colors may be substituted into cached Python."""
        spec = importlib.util.spec_from_file_location(
            "monitor_theme", Path(__file__).with_name("monitor_theme.py"))
        mt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mt)
        # Valid colors pass through
        self.assertEqual(mt._safe_color("#a6e3a1", "#000000"), "#a6e3a1")
        self.assertEqual(mt._safe_color("#ABC", "#000000"), "#ABC")
        # Injection attempts are rejected
        for evil in ['"; import os; os.system("id") #', "red", "#gggggg",
                     "#12345", "#1234567", "", "rgb(1,2,3)", "#fff\nimport os"]:
            self.assertEqual(mt._safe_color(evil, "#fallback"), "#fallback")


if __name__ == "__main__":
    unittest.main()
