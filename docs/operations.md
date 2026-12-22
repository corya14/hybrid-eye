# HybridEye operations

[Overview](../README.md) · [Dashboard guide](dashboard.md) · [Technical reference](technical-reference.md)

## Settings

Settings resolve in this order — the first source that sets a value wins:

1. Command-line flags.
2. Environment variables named `HYBRIDEYE_` plus the uppercased key.
3. The optional INI file, `[hybrideye]` section.
4. Built-in defaults.

### INI keys

The file is optional and lives at `~/.config/HybridEye/config.ini`; create
it once from `config.example.ini` (see the [README](../README.md)).

| Key | Default | Meaning |
| --- | --- | --- |
| `port` | `8765` | Loopback port for the dashboard |
| `basalt_host` | *(empty)* | Hostname or IP of the Basalt server; empty disables the fetch |
| `basalt_port` | `1235` | HTTP port of the Basalt server's `/metrics` endpoint |
| `idle_seconds` | `20` | Quiet gap that completes an effort |
| `local_providers` | `basalt,lmstudio` | Comma-separated provider IDs mapped to the local route |
| `astra_model` | `openai/gpt-6.3-astra` | `provider/model` ID mapped to the Astra route |

### Environment and flags

- Environment: `HYBRIDEYE_PORT=8767`, `HYBRIDEYE_IDLE_SECONDS=30` and so on.
  `HYBRIDEYE_CONFIG` is special: it points to an alternative config file
  path instead of setting a key.
- `HYBRIDEYE_BASALT_API_KEY` is special too: the Basalt fetch reads it
  directly from the server's environment as an optional bearer token. It
  has no flag and no INI key — see
  [Basalt metrics](#basalt-metrics-optional).
- `dashboard.py` flags: `--port`, `--basalt-host`, `--basalt-port`,
  `--idle-seconds`, plus repeatable `--batch DIR`. Flags override the
  environment and file; `--batch` is CLI-only.
- `ensure.py` accepts `--port` only; its default resolves from the
  environment and INI file and is passed to the child as a flag. The
  server it launches inherits the environment — but not your current
  directory: it runs from the project root. `HYBRIDEYE_*` variables and
  the INI file still apply.

Settings are read when the server starts. After changing the file or the
environment, restart the server and reload the browser page.

## Start, verify and stop

From the clone root:

```sh
python3 dashboard.py --help
python3 dashboard.py               # defaults, environment or INI settings
python3 dashboard.py --port 8767   # separate instance for testing
```

The server prints its URL: `--port 8767` (or `port` / `HYBRIDEYE_PORT`)
serves `http://127.0.0.1:8767`. Browser preferences are stored per origin,
so an alternate port starts with the defaults. The server binds to
loopback only and rejects other `Host` values, so it is never reachable
from the network. Stop a foreground server with `Ctrl+C`; stopping it does
not stop OpenCode sessions, Basalt or a running batch.

The OpenCode CLI manages its own endpoint; HybridEye keeps no OpenCode
credentials. Confirm the CLI is reachable:

```sh
python3 --version
opencode --version
opencode api get '/api/experimental/session/stats?tools=none'
```

The final command should return `data` containing `models`, `sessions`,
`subagents` and `prompts`. An empty model list is valid. The statistics API
is experimental and can change independently of the dashboard.

If the port is busy, inspect the listener before starting another server
(for example `lsof -nP -iTCP:8765 -sTCP:LISTEN`). Keep dashboard instances
off the Basalt metrics port (default 1235).

## Automatic startup

`ensure.py` (POSIX only) starts the dashboard only when it is absent —
useful in session-start scripts or agent instructions that must not disturb
a running instance:

```sh
python3 -I ensure.py            # or: python3 -I ensure.py --port 8767
```

- It checks the local HTML title without requesting usage data.
- If absent it launches a detached server, verifies the page and prints
  `started http://127.0.0.1:8765`. An existing HybridEye instance stays
  unchanged, including attached batch reports.
- A different listener on the port is left alone. The helper does not open
  a browser, retry, change ports or open the dashboard automatically.
- It accepts `--port` only; every other setting arrives through the
  inherited environment and INI file, including `port` itself.
- It verifies the page, not OpenCode connectivity: check `/hour` separately
  for usage data.

A detached server can outlive the session. To stop it, find the listener
(`lsof -nP -iTCP:8765 -sTCP:LISTEN`), confirm the command with
`ps -p PID -o command=`, then run `kill -TERM PID` only for the confirmed
HybridEye process.

## Install the startup instruction

OpenCode v2 reads instruction files listed under `instructions` in the
global `opencode.json`. `install_opencode.py` (standard library only,
POSIX) registers one managed instruction file so the primary agent runs
`ensure.py` once at session start:

```sh
python3 install_opencode.py                  # install or update
python3 install_opencode.py --dry-run        # preview; write nothing
python3 install_opencode.py --remove         # revert
```

- **Config directory**: `--config-dir DIR`, otherwise
  `$XDG_CONFIG_HOME/opencode`, otherwise `~/.config/opencode`.
- **What it manages**: exactly `hybrideye-startup.md` in that directory
  and one matching entry in `opencode.json`'s `instructions` list.
  Unrelated keys and entries are preserved; the entry is appended once
  and never duplicated. Re-running the installer updates the file in
  place.
- **Port**: the guidance links the dashboard on the configured port —
  `--port`, then `HYBRIDEYE_PORT`, then the INI `port`, then the default
  `8765`, the same precedence as `ensure.py`. Re-run the installer after
  changing the port.
- **Launch line**: the generated file runs `python3 -I` on `ensure.py`,
  home-relative as `"$HOME/…"` when the clone lives under your home
  directory and quoted-absolute otherwise.
- **Safety**: `opencode.json` must be strict JSON — JSONC comments and
  trailing commas are refused, never rewritten. An existing
  `hybrideye-startup.md` without the managed marker, or a link leaving
  the config directory, is a collision to resolve by hand. Files replaced
  or removed are copied into `backups/` first, and every write is atomic
  (same-directory temporary file plus rename). The original file mode is
  preserved; new files are owner-only.
- **Remove**: `--remove` drops the entry and deletes the managed file. An
  unmanaged file that is listed in `instructions` is left in place and
  reported. Backups are never deleted automatically.

The instruction is agent guidance, not a login service or a guaranteed
startup hook: it asks the primary agent to run the helper once per session,
respect tool approvals, stay silent when the dashboard already runs and
report a failure without retrying, opening a browser or changing ports. A
new session picks the instruction up. If the project moves, re-run the
installer so the embedded path matches.

## Batch reports (JSON API only)

Attach completed validation runs with repeatable `--batch DIR` flags. Pass
output **directories**, not the JSON file itself, and use a separate port
so a default instance can keep running:

```sh
python3 dashboard.py --port 8767 \
  --batch ./runs/example-one \
  --batch ./runs/example-two
```

- The server looks for `astra-report.json` in each directory on every fresh
  snapshot; it can start before a report exists.
- A missing, partially written or malformed report returns `null`.
- The `batches` array follows command-line order and is identical for all
  three time endpoints. Reports never appear on the page.
- Restart with new arguments to change the list; there is no directory
  scan. `--batch` cannot be set via environment or INI.

Each summary carries `items`, `attempts`, `accepted` and `escalated`
counters; retries are `attempts − items`. Read the attached summaries
with, for example:

```sh
curl -fsS http://127.0.0.1:8767/hour |
  python3 -c 'import json, sys; print(json.load(sys.stdin)["batches"])'
```

## Basalt metrics (optional)

When `basalt_host` is set, the server fetches a read-only `/metrics`
snapshot over plain HTTP from `basalt_host:basalt_port` — the Basalt
server's own native metrics endpoint. HybridEye defaults `basalt_port`
to `1235`; this is HybridEye's default, not an upstream Basalt one, so
use the port your Basalt server actually listens on. The setting takes
a hostname or IP only — the request path is always `/metrics`, no full URL
is accepted, and the fetch sends
`Accept: application/json`. An empty `basalt_host` (the default) disables
the fetch: the Basalt view shows a **Not configured** hint and metrics
polling stops until the page is reloaded. To enable it, set a host,
restart the server and reload the page.

- Each snapshot is cached for 0.5 seconds, success or failure, with a
  3-second timeout and a 4 MiB body limit; only whitelisted numeric
  counters and state strings are forwarded.
- If the endpoint requires an API key, set `HYBRIDEYE_BASALT_API_KEY` in
  the server's environment: the fetch sends it as a bearer token. The key
  is environment-only — no flag, no INI key. The fetch is plain HTTP even
  with a key: never expose the endpoint publicly and keep it on a trusted
  network or an encrypted tunnel.
- **Migrating from the metrics wrapper**: port `8766` belonged to the old
  separate wrapper. If you had `basalt_port = 8766` (or relied on the old
  default), point `basalt_host` and `basalt_port` at the Basalt server's
  native metrics port — `1235` is HybridEye's default, not an upstream
  Basalt default — then restart the server and reload the page. Settings
  are read only at startup.

## Resource use

Browser polling defaults to one second (2–60 seconds selectable; the choice
persists in browser storage) and pauses in hidden tabs. Each uncached
usage poll launches local OpenCode CLI processes — not model inference
requests. The background monitor samples sessions about every five seconds
regardless of polling, hidden tabs or whether a browser is open; Basalt
polling never launches CLI processes. Effort history is rewritten to
`~/.local/state/HybridEye/efforts-<port>.json` only when the aggregates
change.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Browser cannot connect | Confirm the server process and URL, including the port. Opening `index.html` as a file does not provide the API. |
| Dashboard reports offline | Run the prerequisite checks above. Check the server's `PATH` and the stats schema. A failed CLI call times out after five seconds. |
| Basalt tab reports unavailable | Confirm `basalt_host`/`basalt_port` (or the flags; HybridEye defaults `basalt_port` to 1235 — use the port your Basalt server actually listens on), that the Basalt server's `/metrics` endpoint runs on a trusted host, is reachable and answers with a JSON body, and that `HYBRIDEYE_BASALT_API_KEY` matches when the endpoint requires a key. Timeouts (3 s), oversized or invalid payloads and connection errors all produce the fixed `unavailable` answer; the tab retries at the next refresh. |
| An effort is missing, split or merged | Sampling is ~5 seconds, so very short tasks can be missed. Resumes within the idle threshold merge into one effort; a longer gap starts a new one. Restarting the server closes open efforts. |
| `null` in the `batches` array | Confirm the output directory, filename, read permission and that the job finished. |
| HTTP 403 | Use `127.0.0.1` or `localhost` with the actual port. Do not expose the dashboard through a public proxy. |

For a quick health check, `curl -fsS http://127.0.0.1:8765/hour` should
return the current aggregate snapshot. Avoid publishing local activity
metrics or diagnostic output without reviewing them first.
