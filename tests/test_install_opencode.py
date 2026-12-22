"""Installer checks always use a disposable home and temporary config directories."""
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

import install_opencode
from install_opencode import CONFIG_NAME, ENTRY, MARKER


class InstallOpencode(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        env = patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.config_dir = self.home / ".config/opencode"

    def config_path(self, directory=None):
        return (directory or self.config_dir) / "opencode.json"

    def entry_path(self, directory=None):
        return (directory or self.config_dir) / ENTRY

    def run_main(self, *flags):
        out, errors = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["install_opencode.py", *flags]), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            try:
                install_opencode.main()
            except SystemExit as exit_:
                # sys.exit(str) carries its message in the code; argparse prints separately.
                code = exit_.code
                return out.getvalue(), errors.getvalue() + (str(code) if code is not None else ""), code
        return out.getvalue(), errors.getvalue(), None

    def install(self, *flags):
        out, errors, code = self.run_main(*flags)
        self.assertIsNone(code, errors)
        return out

    def failure(self, *flags, message=None):
        out, errors, code = self.run_main(*flags)
        self.assertIsNotNone(code)
        self.assertIn("install_opencode", errors)
        if message is not None:
            self.assertIn(message, errors)
        return errors

    def config(self, directory=None):
        return json.loads(self.config_path(directory).read_text(encoding="utf-8"))


class Install(InstallOpencode):
    def test_fresh_install(self):
        out = self.install()
        self.assertIn("opencode.json: created", out)
        self.assertIn("hybrideye-startup.md: written", out)
        self.assertEqual(self.config(), {"instructions": [ENTRY]})
        text = self.entry_path().read_text(encoding="utf-8")
        self.assertTrue(text.startswith(MARKER))
        self.assertIn("python3 -I", text)
        self.assertIn("ensure.py", text)
        self.assertIn("http://127.0.0.1:8765", text)
        self.assertIn("once per session", text)
        self.assertFalse((self.config_dir / "backups").exists())

    def test_existing_config_preserves_unrelated_keys_and_entries(self):
        self.config_dir.mkdir(parents=True)
        original = {"$schema": "https://opencode.ai/config.json", "model": "openai/gpt-6.3-astra",
                    "instructions": ["agents/hybrid.md", "notes/custom.md"],
                    "provider": {"openai": {"options": {"timeout": 30}}}}
        self.config_path().write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")
        self.install()
        config = self.config()
        self.assertEqual(list(config), list(original))
        self.assertEqual(config["instructions"], ["agents/hybrid.md", "notes/custom.md", ENTRY])
        self.assertEqual({key: value for key, value in config.items() if key != "instructions"},
                         {key: value for key, value in original.items() if key != "instructions"})
        backups = [path.name for path in (self.config_dir / "backups").iterdir()]
        self.assertTrue(any(name.startswith("opencode.json.pre-hybrideye-") for name in backups))

    def test_idempotent_rerun(self):
        self.install()
        before = (self.config_path().read_bytes(), self.entry_path().read_bytes())
        out = self.install()
        self.assertIn("unchanged", out)
        self.assertNotIn("backup", out)
        self.assertEqual(before, (self.config_path().read_bytes(), self.entry_path().read_bytes()))
        self.assertEqual(self.config()["instructions"].count(ENTRY), 1)
        self.assertFalse((self.config_dir / "backups").exists())

    def test_update_on_port_change_backs_up_file_only(self):
        self.install()
        os.environ["HYBRIDEYE_PORT"] = "8811"
        out = self.install()
        self.assertIn("updated", out)
        self.assertIn("http://127.0.0.1:8811", self.entry_path().read_text(encoding="utf-8"))
        backups = sorted(path.name for path in (self.config_dir / "backups").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0].startswith(ENTRY + ".pre-hybrideye-"))
        old = (self.config_dir / "backups" / backups[0]).read_text(encoding="utf-8")
        self.assertIn("8765", old)
        self.assertNotIn("8811", old)

    def test_port_precedence(self):
        ini = self.home / ".config/HybridEye/config.ini"
        ini.parent.mkdir(parents=True)
        ini.write_text("[hybrideye]\nport=8812\n", encoding="utf-8")
        self.install()
        self.assertIn("8812", self.entry_path().read_text(encoding="utf-8"))
        os.environ["HYBRIDEYE_PORT"] = "8813"
        self.install()
        self.assertIn("8813", self.entry_path().read_text(encoding="utf-8"))
        self.install("--port", "8814")
        self.assertIn("8814", self.entry_path().read_text(encoding="utf-8"))

    def test_xdg_default(self):
        os.environ["XDG_CONFIG_HOME"] = str(self.home / "xdg")
        self.install()
        self.assertTrue(self.entry_path(self.home / "xdg/opencode").exists())
        self.assertTrue(self.config_path(self.home / "xdg/opencode").exists())
        self.assertFalse(self.config_dir.exists())

    def test_relative_xdg_falls_back_to_home(self):
        os.environ["XDG_CONFIG_HOME"] = "relative"
        self.install()
        self.assertTrue(self.entry_path().exists())

    def test_config_dir_flag_and_tilde(self):
        target = self.home / "elsewhere/opencode"
        self.install("--config-dir", str(target))
        self.assertTrue(self.entry_path(target).exists())
        self.install("--config-dir", "~/custom-opencode")
        self.assertTrue(self.entry_path(self.home / "custom-opencode").exists())
        self.assertFalse(self.config_dir.exists())

    def test_dry_run_writes_nothing(self):
        out = self.install("--dry-run")
        self.assertIn("would hybrideye-startup.md: written", out)
        self.assertIn("would opencode.json: created", out)
        self.assertFalse(self.config_dir.exists())
        self.install()
        self.assertTrue(self.entry_path().exists())
        self.assertEqual(self.config(), {"instructions": [ENTRY]})

    def test_dry_run_remove(self):
        self.install()
        out = self.install("--dry-run", "--remove")
        self.assertIn(f"would {CONFIG_NAME}: removed {ENTRY!r} from instructions", out)
        self.assertTrue(self.entry_path().exists())
        self.assertEqual(self.config()["instructions"], [ENTRY])
        self.install("--remove")
        self.assertFalse(self.entry_path().exists())
        self.assertEqual(self.config()["instructions"], [])


class Remove(InstallOpencode):
    def test_remove_drops_entry_and_file(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_text(json.dumps(
            {"model": "m", "instructions": ["keep.md", ENTRY], "extra": 1}), encoding="utf-8")
        self.install()
        out = self.install("--remove")
        self.assertIn("removed", out)
        self.assertEqual(self.config(), {"model": "m", "instructions": ["keep.md"], "extra": 1})
        self.assertFalse(self.entry_path().exists())
        names = sorted(path.name for path in (self.config_dir / "backups").iterdir())
        self.assertEqual(len(names), 2)
        self.assertTrue(any(name.startswith("opencode.json.pre-hybrideye-") for name in names))
        self.assertTrue(any(name.startswith(ENTRY + ".pre-hybrideye-") for name in names))

    def test_remove_twice_is_quiet(self):
        self.install()
        self.install("--remove")
        out = self.install("--remove")
        self.assertIn("not installed", out)
        self.assertEqual(self.config()["instructions"], [])

    def test_remove_without_anything(self):
        out = self.install("--remove")
        self.assertIn("nothing to remove", out)
        self.assertFalse(self.config_dir.exists())

    def test_remove_leaves_unmanaged_file(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_text(json.dumps({"instructions": [ENTRY]}), encoding="utf-8")
        self.entry_path().write_text("# mine\n", encoding="utf-8")
        out = self.install("--remove")
        self.assertIn("left in place", out)
        self.assertEqual(self.config()["instructions"], [])
        self.assertEqual(self.entry_path().read_text(encoding="utf-8"), "# mine\n")
        names = [path.name for path in (self.config_dir / "backups").iterdir()]
        self.assertTrue(any(name.startswith("opencode.json.") for name in names))


class Safety(InstallOpencode):
    def test_jsonc_refused(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_text('{\n  // startup\n  "instructions": []\n}\n', encoding="utf-8")
        self.failure(message="strict JSON")
        self.config_path().write_text('{"instructions": [],}', encoding="utf-8")
        self.failure(message="strict JSON")
        self.failure("--remove", message="strict JSON")
        self.assertEqual(self.config_path().read_text(encoding="utf-8"), '{"instructions": [],}')

    def test_standalone_jsonc_refused(self):
        self.config_dir.mkdir(parents=True)
        jsonc = self.config_dir / "opencode.jsonc"
        text = '{\n  // startup\n  "instructions": []\n}\n'
        jsonc.write_text(text, encoding="utf-8")
        # A standalone opencode.jsonc is refused before anything is created.
        self.failure(message="opencode.jsonc")
        self.assertFalse(self.config_path().exists())
        self.assertFalse(self.entry_path().exists())
        self.assertFalse((self.config_dir / "backups").exists())
        self.assertEqual(jsonc.read_text(encoding="utf-8"), text)
        # Coexisting files are ambiguous; refuse rather than choosing one.
        self.config_path().write_text(json.dumps({"instructions": ["other.md"]}), encoding="utf-8")
        self.failure(message="opencode.jsonc")
        self.assertEqual(self.config()["instructions"], ["other.md"])
        self.assertFalse(self.entry_path().exists())
        self.assertEqual(jsonc.read_text(encoding="utf-8"), text)

    def test_invalid_utf8_refused(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_bytes(b'{"instructions": ["\xff\xfe"]}')
        self.failure(message="UTF-8")

    def test_shape_refusals(self):
        self.config_dir.mkdir(parents=True)
        for text, message in (("[1, 2]", "JSON object"),
                              ('{"instructions": "hybrideye-startup.md"}', "list of strings"),
                              ('{"instructions": ["ok", 3]}', "list of strings"),
                              ('{"instructions": null}', "list of strings")):
            with self.subTest(text=text):
                self.config_path().write_text(text, encoding="utf-8")
                self.failure(message=message)
        self.assertFalse(self.entry_path().exists())

    def test_unmanaged_file_collides(self):
        self.config_dir.mkdir(parents=True)
        self.entry_path().write_text("# mine\n", encoding="utf-8")
        self.failure(message="not managed")
        self.assertEqual(self.entry_path().read_text(encoding="utf-8"), "# mine\n")
        self.assertFalse(self.config_path().exists())
        # A listed entry pointing at an unmanaged file is refused too.
        self.config_path().write_text(json.dumps({"instructions": [ENTRY]}), encoding="utf-8")
        self.failure(message="not managed")
        self.install("--remove")
        self.assertEqual(self.config()["instructions"], [])
        self.assertEqual(self.entry_path().read_text(encoding="utf-8"), "# mine\n")

    def test_escaping_symlink_refused(self):
        self.config_dir.mkdir(parents=True)
        outside = self.home / "outside.md"
        outside.write_text("# outside\n", encoding="utf-8")
        os.symlink(outside, self.entry_path())
        self.failure(message="link")
        self.assertEqual(outside.read_text(encoding="utf-8"), "# outside\n")
        self.assertFalse(self.config_path().exists())

    def test_symlinked_opencode_json_refused(self):
        self.config_dir.mkdir(parents=True)
        outside = self.home / "outside.json"
        outside.write_text(json.dumps({"instructions": ["other.md"]}), encoding="utf-8")
        os.symlink(outside, self.config_path())
        self.failure(message="link")
        # The link, its target and the directory are untouched; nothing was created.
        self.assertTrue(self.config_path().is_symlink())
        self.assertEqual(json.loads(outside.read_text(encoding="utf-8")), {"instructions": ["other.md"]})
        self.assertFalse(self.entry_path().exists())
        self.assertFalse((self.config_dir / "backups").exists())

    def test_symlinked_backups_directory_refused(self):
        self.install()
        os.environ["HYBRIDEYE_PORT"] = "8811"
        outside = self.home / "outside-backups"
        outside.mkdir()
        os.symlink(outside, self.config_dir / "backups")
        before_file = self.entry_path().read_bytes()
        before_config = self.config_path().read_bytes()
        # An update needs a backup; the symlinked backups directory is
        # refused before any file is touched.
        self.failure(message="link")
        self.assertTrue((self.config_dir / "backups").is_symlink())
        self.assertEqual(sorted(path.name for path in outside.iterdir()), [])
        self.assertEqual(self.entry_path().read_bytes(), before_file)
        self.assertEqual(self.config_path().read_bytes(), before_config)
        self.assertEqual(sorted(path.name for path in self.config_dir.iterdir()),
                         ["backups", "hybrideye-startup.md", "opencode.json"])

    def test_link_inside_directory_is_followed_and_replaced(self):
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "notes.md").write_text(MARKER + "\nstale body\n", encoding="utf-8")
        os.symlink("notes.md", self.entry_path())
        self.install()
        self.assertFalse(self.entry_path().is_symlink())
        self.assertIn("once per session", self.entry_path().read_text(encoding="utf-8"))

    def test_adopt_managed_file_without_entry(self):
        self.config_dir.mkdir(parents=True)
        self.entry_path().write_text(MARKER + "\nstale body\n", encoding="utf-8")
        out = self.install()
        self.assertIn("updated", out)
        self.assertEqual(self.config(), {"instructions": [ENTRY]})
        self.assertIn("once per session", self.entry_path().read_text(encoding="utf-8"))

    def test_repair_entry_without_file(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_text(json.dumps({"instructions": [ENTRY]}), encoding="utf-8")
        out = self.install()
        self.assertIn("written", out)
        self.assertTrue(self.entry_path().exists())
        self.assertFalse((self.config_dir / "backups").exists())

    def test_config_mode_preserved(self):
        self.config_dir.mkdir(parents=True)
        self.config_path().write_text("{}", encoding="utf-8")
        os.chmod(self.config_path(), 0o600)
        self.install()
        self.assertEqual(stat.S_IMODE(self.config_path().stat().st_mode), 0o600)
        self.assertEqual(self.config(), {"instructions": [ENTRY]})


class EnsureCommand(InstallOpencode):
    def test_home_relative_is_quoted_for_the_shell(self):
        self.assertEqual(install_opencode.ensure_command(self.home / "projects/HybridEye"),
                         'python3 -I "$HOME/projects/HybridEye/ensure.py"')

    def test_space_stays_home_relative(self):
        self.assertEqual(install_opencode.ensure_command(self.home / "a b"),
                         'python3 -I "$HOME/a b/ensure.py"')

    def test_outside_home_uses_absolute_path(self):
        self.assertEqual(install_opencode.ensure_command(Path("/opt/HybridEye")),
                         "python3 -I /opt/HybridEye/ensure.py")

    def test_quote_in_relative_path_falls_back_to_quoting(self):
        project = self.home / 'a"b'
        self.assertEqual(install_opencode.ensure_command(project),
                         "python3 -I " + shlex.quote(str(project / "ensure.py")))

    def test_command_substitution_falls_back_to_quoting(self):
        # $() and backticks execute even inside double quotes, so a home-relative
        # path carrying them must fall back to the quoted absolute path.
        for name in ("sub$(id)", "tick`id`"):
            with self.subTest(name=name):
                project = self.home / name
                self.assertEqual(install_opencode.ensure_command(project),
                                 "python3 -I " + shlex.quote(str(project / "ensure.py")))


if __name__ == "__main__":
    unittest.main()
