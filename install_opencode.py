"""Register HybridEye's session-start instruction in OpenCode's global config.

The installer adds one managed instruction file, hybrideye-startup.md, to the
OpenCode config directory and lists it under "instructions" in opencode.json.
Running it again updates the file in place; --remove reverses the change.
Unrelated keys, instruction entries and files are preserved, opencode.json
must be strict JSON (JSONC is refused, never rewritten), an unmanaged
hybrideye-startup.md or a link leaving the config directory is a collision to
resolve by hand, files replaced or removed are copied into backups/ first and
every write goes through a same-directory temporary file and os.replace.
"""
import argparse
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

if sys.flags.isolated or getattr(sys.flags, "safe_path", False):
    sys.path.append(str(Path(__file__).resolve().parent))
from hybrideye_config import settings

PROJECT = Path(__file__).resolve().parent
CONFIG_NAME = "opencode.json"
ENTRY = "hybrideye-startup.md"
MARKER = "<!-- hybrideye-startup: managed by HybridEye's install_opencode.py -->"


class InstallError(Exception):
    """A refusal with a fixed, user-facing message."""


def ensure_command(project):
    """A portable launch line; home-relative and quoted when possible."""
    script = project / "ensure.py"
    try:
        relative = script.relative_to(Path.home()).as_posix()
        if not any(c in relative for c in '"\n\r$`\\'):
            return f'python3 -I "$HOME/{relative}"'
    except ValueError:
        pass
    return "python3 -I " + shlex.quote(str(script))


def guidance(port):
    """Startup guidance matching the legacy HybridEye agent paragraph."""
    return f"""{MARKER}

# HybridEye startup

HybridEye: the primary agent runs this once per session — unless the user
opts out, is stopping the dashboard or disallows commands or background
processes:

```sh
{ensure_command(PROJECT)}
```

Respect approvals. If newly started, link [HybridEye](http://127.0.0.1:{port}).
If already running, stay silent. On failure, briefly report it and proceed.
Do not retry, open a browser, change ports or stop other processes.
"""


def resolve_config_dir(cli_value):
    """--config-dir, else $XDG_CONFIG_HOME/opencode, else ~/.config/opencode."""
    if cli_value:
        return Path(cli_value).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    base = Path(xdg).expanduser() if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return base / "opencode"


def load_config(path):
    """Strict JSON only: no JSONC comments, no trailing commas, no BOM."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeError:
        raise InstallError(f"{path.name} is not valid UTF-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise InstallError(
            f"{path.name} must be strict JSON — JSONC comments, trailing commas and BOMs are not accepted")


def instructions_of(config, path):
    if not isinstance(config, dict):
        raise InstallError(f"{path.name}: top level must be a JSON object")
    instructions = config.get("instructions", [])
    if not isinstance(instructions, list) or any(not isinstance(item, str) for item in instructions):
        raise InstallError(f"{path.name}: 'instructions' must be a list of strings")
    return instructions


def dumps_config(config):
    return (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def is_managed(path):
    """A managed file carries the marker on its first line."""
    try:
        first = path.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
    except OSError:
        return False
    return first.strip() == MARKER


def check_link(path, directory):
    """Refuse a managed file that is a link leaving the config directory."""
    if path.is_symlink():
        target = Path(os.path.realpath(path))
        if not target.is_relative_to(directory):
            raise InstallError(f"{path.name} is a link to {target} outside the config directory; "
                               "move the file inside or delete it")


def file_mode(path):
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return None


def backup_destination(path, stamp):
    """The backups/ destination name for a file, avoiding collisions."""
    folder = path.parent / "backups"
    target = folder / f"{path.name}.pre-hybrideye-{stamp}"
    counter = 0
    while target.exists() or target.is_symlink():
        counter += 1
        target = folder / f"{path.name}.pre-hybrideye-{stamp}-{counter}"
    return target


def atomic_write(path, data, mode=None):
    """Write through a same-directory temporary file, then rename into place."""
    handle, temporary = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def apply(directory, port, *, remove, dry_run):
    """Perform the install, update or removal; return the report lines."""
    directory = Path(directory)
    report = [f"config dir: {directory}"]

    def line(text):
        return "would " + text if dry_run else text

    missing = not directory.exists()
    if missing:
        if remove:
            return report + [line("nothing to remove: no config directory")]
        if not dry_run:
            directory.mkdir(parents=True, exist_ok=True)
    elif not directory.is_dir():
        raise InstallError(f"config path is not a directory: {directory}")
    resolved = Path(os.path.realpath(directory))
    config_path = directory / CONFIG_NAME
    file_path = directory / ENTRY
    if (directory / "opencode.jsonc").exists():
        raise InstallError("opencode.jsonc detected; convert to strict JSON before installing")
    for protected in (config_path, directory / "backups"):
        if protected.is_symlink():
            raise InstallError(f"Refusing symlink: {protected.name}")
    config_existed = config_path.exists()
    file_present = file_path.is_symlink() or file_path.exists()
    if file_present:
        check_link(file_path, resolved)
    managed = is_managed(file_path) if file_present else False
    config = {}
    instructions = []
    if config_existed:
        config = load_config(config_path)
        instructions = instructions_of(config, config_path)
    listed = ENTRY in instructions
    stamp = time.strftime("%Y%m%d-%H%M%S")
    changes = []
    backups = []

    def back_up_before(path):
        target = backup_destination(path, stamp)
        backups.append(line(f"backup: backups/{target.name}"))
        if not dry_run:
            target.parent.mkdir(mode=0o700, exist_ok=True)
            shutil.copy2(path, target)

    if remove:
        if not listed and not (file_present and managed):
            return report + [line("nothing to remove: hybrideye-startup.md is not installed")]
        if listed:
            changes.append(line(f"{CONFIG_NAME}: removed {ENTRY!r} from instructions"))
        if file_present:
            changes.append(line(f"{ENTRY}: removed" if managed
                                else f"{ENTRY}: left in place (unmanaged)"))
        if not dry_run:
            if file_present and managed:
                back_up_before(file_path)
            if listed:
                back_up_before(config_path)
                config["instructions"] = [item for item in instructions if item != ENTRY]
                atomic_write(config_path, dumps_config(config), file_mode(config_path))
            if file_present and managed:
                file_path.unlink()
        return report + changes + backups

    if file_present and not managed:
        if listed:
            raise InstallError(f"{ENTRY} is listed in instructions but the file is not managed "
                               "(no marker); run --remove to drop the entry or move the file aside")
        raise InstallError(f"{ENTRY} exists but is not managed (no marker); "
                           "move it aside or delete it, then install again")
    content = guidance(port).encode("utf-8")
    if not listed:
        verb = "created" if not config_existed else f"added {ENTRY!r} to instructions"
        changes.append(line(f"{CONFIG_NAME}: {verb}"))
    if not file_present:
        changes.append(line(f"{ENTRY}: written"))
        rewrite_file = True
    elif file_path.read_bytes() != content:
        changes.append(line(f"{ENTRY}: updated"))
        rewrite_file = True
    else:
        changes.append(line(f"{ENTRY}: unchanged"))
        rewrite_file = False
    if not dry_run:
        if not listed and config_existed:
            back_up_before(config_path)
        if rewrite_file:
            if file_present:
                back_up_before(file_path)
            atomic_write(file_path, content, file_mode(file_path) if file_present else None)
        if not listed:
            config["instructions"] = [*instructions, ENTRY]
            atomic_write(config_path, dumps_config(config), file_mode(config_path) if config_existed else None)
    return report + changes + backups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", metavar="DIR",
                        help="OpenCode config directory (default: $XDG_CONFIG_HOME/opencode or ~/.config/opencode)")
    parser.add_argument("--dry-run", action="store_true", help="Report planned changes without writing")
    parser.add_argument("--remove", action="store_true", help="Remove the instruction entry and the managed file")
    args = settings(parser, helper=True)
    directory = Path(os.path.realpath(resolve_config_dir(args.config_dir)))
    try:
        for text in apply(directory, args.port, remove=args.remove, dry_run=args.dry_run):
            print(text)
    except InstallError as error:
        sys.exit(f"install_opencode: {error}")
    except OSError as error:
        sys.exit(f"install_opencode: {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
