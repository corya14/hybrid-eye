"""Per-machine settings shared by the dashboard and the startup helper."""
import configparser
import os
from pathlib import Path


DEFAULTS = {
    "port": "8765",
    "idle_seconds": "20",
    "basalt_host": "",
    "basalt_port": "8766",
    "local_providers": "basalt,lmstudio",
    "astra_model": "openai/gpt-6.3-astra",
}


def settings(parser, *, helper=False):
    path = Path(os.environ.get("HYBRIDEYE_CONFIG", "~/.config/HybridEye/config.ini")).expanduser()
    ini = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as stream:
            ini.read_file(stream)
    except FileNotFoundError:
        if "HYBRIDEYE_CONFIG" in os.environ:
            parser.error("HYBRIDEYE_CONFIG file not found")
    except (OSError, UnicodeError, configparser.Error):
        parser.error("Cannot read HybridEye configuration; check permissions and INI syntax")
    else:
        if ini.sections() != ["hybrideye"] or ini.defaults() or set(ini["hybrideye"]) - DEFAULTS.keys():
            parser.error("Expected [hybrideye] with keys from config.example.ini")

    values = {key: os.environ.get("HYBRIDEYE_" + key.upper(), ini.get("hybrideye", key, fallback=default)).strip()
              for key, default in DEFAULTS.items()}
    parser.add_argument("--port", type=int, default=values["port"], help="Loopback dashboard port")
    if not helper:
        parser.add_argument("--basalt-host", default=values["basalt_host"],
                            help="Metrics hostname or IP; blank disables Basalt")
        parser.add_argument("--basalt-port", type=int, default=values["basalt_port"], help="Metrics HTTP port")
        parser.add_argument("--idle-seconds", type=int, default=values["idle_seconds"], help="Idle gap between efforts")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if helper:
        # Validate the child's settings here, before its stderr is detached.
        args.basalt_host = values["basalt_host"]
        try:
            args.basalt_port = int(values["basalt_port"])
            args.idle_seconds = int(values["idle_seconds"])
        except ValueError:
            parser.error("basalt_port and idle_seconds must be integers")
    if not 1 <= args.basalt_port <= 65535:
        parser.error("--basalt-port must be between 1 and 65535")
    if args.idle_seconds < 1:
        parser.error("--idle-seconds must be positive")
    host = args.basalt_host.strip()
    if any(c.isspace() or c in "/\\@?#[]" for c in host):
        parser.error("--basalt-host must be a hostname or IP, not a URL")
    if ":" in host:
        from ipaddress import IPv6Address
        try:
            IPv6Address(host)
        except ValueError:
            parser.error("Use --basalt-port separately from --basalt-host")
    args.basalt_host = host
    args.local_providers = tuple(p.strip() for p in values["local_providers"].split(",") if p.strip())
    provider, _, model = values["astra_model"].partition("/")
    if not provider or not model:
        parser.error("astra_model must be provider/model")
    args.astra_model = provider, model
    return args
