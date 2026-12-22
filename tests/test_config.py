"""Configuration checks always use a disposable home, never the user's settings."""
import argparse
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import dashboard
from hybrideye_config import settings


class Configuration(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.ini = self.home / ".config/HybridEye/config.ini"
        self.ini.parent.mkdir(parents=True)
        env = patch.dict(os.environ, {"HOME": directory.name, "USERPROFILE": directory.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def parse(self, *flags, helper=False):
        with patch.object(sys, "argv", ["app", *flags]):
            return settings(argparse.ArgumentParser(), helper=helper)

    def test_defaults_and_example_match(self):
        defaults = self.parse()
        self.assertEqual(self.parse(helper=True).port, defaults.port)
        self.assertEqual(defaults.port, 8765)
        self.assertEqual(defaults.basalt_port, 1235)
        self.assertFalse(defaults.basalt_host)
        with patch("dashboard.http.client.HTTPConnection") as conn:
            self.assertEqual(dashboard.Basalt(defaults.basalt_host, defaults.basalt_port).read(),
                             (200, {"state": "disabled"}))
            conn.assert_not_called()
        os.environ["HYBRIDEYE_CONFIG"] = str(Path(__file__).resolve().parents[1] / "config.example.ini")
        self.assertEqual(self.parse(), defaults)

    def test_precedence_and_routing(self):
        self.ini.write_text("[hybrideye]\nport=8811\nbasalt_host=example.test\nbasalt_port=8812\n"
                            "idle_seconds=35\nlocal_providers=one, two\nastra_model=provider/model\n")
        file_args = self.parse()
        self.assertEqual(self.parse(helper=True).port, 8811)
        self.assertEqual((file_args.basalt_host, file_args.basalt_port, file_args.idle_seconds),
                         ("example.test", 8812, 35))
        with patch.object(dashboard, "LOCAL_PROVIDERS", file_args.local_providers), \
             patch.object(dashboard, "ASTRA_MODEL", file_args.astra_model):
            self.assertEqual(dashboard.route({"providerID": "two"}), "local")
            self.assertEqual(dashboard.route({"providerID": "provider", "id": "model"}), "astra")
            self.assertEqual(dashboard.route({"providerID": "basalt"}), "other")
        os.environ.update(HYBRIDEYE_PORT="8813", HYBRIDEYE_BASALT_HOST="", HYBRIDEYE_BASALT_PORT="8814")
        self.assertEqual(self.parse(helper=True).port, 8813)
        self.assertEqual(self.parse().basalt_host, "")
        self.assertEqual(self.parse().basalt_port, 8814)
        for helper in (True, False):
            self.assertEqual(self.parse("--port", "8815", helper=helper).port, 8815)
        self.assertEqual(self.parse("--basalt-host", "localhost").basalt_host, "localhost")

    def test_reject_bad_settings(self):
        for flags in (("--port", "0"), ("--basalt-port", "65536"), ("--idle-seconds", "-1"),
                      ("--basalt-host", "http://example.test"), ("--basalt-host", "example.test:80")):
            with self.subTest(flags=flags), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.parse(*flags)
        for text in ("[hybrideye]\nunknown=private", "private", "[wrong]\nport=8000"):
            self.ini.write_text(text)
            with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
                self.parse()
            self.assertNotIn("private", errors.getvalue())
        os.environ["HYBRIDEYE_CONFIG"] = str(self.home / "missing.ini")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.parse()

    def test_helper_validates_detached_server_settings(self):
        for key, value in (("basalt_host", "http://example.test"), ("basalt_port", "bad"),
                           ("idle_seconds", "0"), ("astra_model", "incomplete")):
            self.ini.write_text(f"[hybrideye]\n{key}={value}\n")
            with self.subTest(key=key), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.parse(helper=True)
