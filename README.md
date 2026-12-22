# HybridEye

HybridEye is a local, read-only dashboard for an OpenCode v2 setup. It shows
which models and routes consume tokens, how much context is reused, which
sessions are active and how work groups into efforts. An optional tab
reports what a Basalt inference server is doing. Usage always excludes cache
reads; cache writes count. HybridEye does not run agents, change routing or
send prompts to models.

- Python standard library only; no login, package install or frontend build.
- Loopback-only: the server binds to `127.0.0.1` and checks the `Host`
  header of every request.
- The OpenCode CLI manages its own endpoint; HybridEye only calls
  `opencode api get` and stores no OpenCode credentials.

## Start here

Requirements: Python 3.9+ and the OpenCode v2 CLI on your `PATH`. From the
clone root, start the foreground server:

```sh
python3 dashboard.py
```

Open **[HybridEye](http://127.0.0.1:8765)** and stop the server with
`Ctrl+C`. On POSIX systems you can instead start the server only when it is
not already running:

```sh
python3 -I ensure.py
```

The helper checks the local page without requesting usage data, launches a
detached server only if HybridEye is absent and leaves any existing
instance alone. See [Automatic startup](docs/operations.md#automatic-startup).

OpenCode v2 reads instruction files listed under `instructions` in the
global `opencode.json`. To have the primary agent run the helper once at
session start, register the managed instruction:

```sh
python3 install_opencode.py
```

The installer edits only `hybrideye-startup.md` and its one `instructions`
entry inside the OpenCode config directory (`--config-dir`,
`$XDG_CONFIG_HOME/opencode` or `~/.config/opencode`), preserves unrelated
keys and entries, supports `--dry-run` and `--remove`, backs up files before
replacing them and embeds the configured dashboard port. See
[Install the startup instruction](docs/operations.md#install-the-startup-instruction).

## Optional configuration

HybridEye runs on built-in defaults. To customize it, copy the example
config once and edit it to your liking:

```sh
mkdir -p ~/.config/HybridEye
[ -f ~/.config/HybridEye/config.ini ] ||
  cp config.example.ini ~/.config/HybridEye/config.ini
```

Settings resolve in order: command-line flags, then `HYBRIDEYE_*`
environment variables, then the optional INI file, then defaults. The
server reads them at startup, so restart it after any change. For example,
with a Basalt server exposing its `/metrics` endpoint on the same machine
(default port 1235):

```sh
HYBRIDEYE_BASALT_HOST=127.0.0.1 python3 dashboard.py
```

See [Operations](docs/operations.md) for keys and flags. The config file
and the effort history under `~/.local/state/HybridEye/` belong to one
machine: after `git pull`, restart the server and reload the browser page,
and never copy another machine's config or history over your own.

## Features

- **Overview** — a summary across all routes, a local token share ring,
  per-session Active now bars with a Show details / Hide details toggle
  for the token mixes, the live generation meter (last 60 seconds of
  output and reasoning, shown per route) and the model split by route —
  no chart, so the two side-by-side panels take the full width;
  route-level views hide an empty Other route.
- **Efforts** — observed runs grouped from session activity; a run completes
  after an idle gap (20 seconds by default). Expanded cards break each agent
  into input, output, reasoning and cache writes as a route-shaded segmented
  token mix, with cache reads labeled separately and excluded; agents from
  older history omit counters they never recorded. Server-side sampling
  continues with the browser closed.
- **Token breakdown** — counter table excluding cache reads, a cache read
  share ring measured against all inclusive traffic and the single Token
  activity chart with **By type** (default) and **By route** buttons:
  type stacks each interval's input, output, reasoning and cache writes
  in neutral grayscale shades, route stacks the read-free per-route
  totals in the palette route colors. Hover, focus or tap shows the
  interval time and read-free total in both modes: a grayscale counter
  detail by type, a route mix of exact totals and shares by route. The
  mode survives polling and view or range changes and resets to By type
  on reload.
- **Basalt (optional)** — the inference server's own state, rates, queued
  requests and recent finished requests, fetched from the server's native
  read-only `/metrics` endpoint on a configured host (port `1235` by
  default); an empty `basalt_host` disables it. The fetch is plain HTTP:
  keep it on a trusted network or tunnel, optionally authenticated with a
  bearer key from the `HYBRIDEYE_BASALT_API_KEY` environment variable.
- **Batch reports (optional)** — validation summaries from attached output
  directories, exposed through the JSON API only via repeatable
  `--batch DIR`.
- **Model routes** — local (`basalt`, `lmstudio` providers), Astra
  (`openai/gpt-6.3-astra`) and everything else; the route definitions are
  configurable in the INI file.
- **Settings panel** — a **Settings** button in the header opens a
  floating panel with a dark toggle (pressed = dark, the default; off =
  light), a **Route colors** selector for the Astra and local route
  colors, the **Refresh every** interval and **Time range** buttons
  (**1 hour / 24 hours / 7 days**). The panel starts closed and closes
  again from the button, the Escape key or a click outside. Appearance
  and refresh choices apply instantly in every tab and are remembered
  per browser origin; no server setting is involved. The time range
  applies to Overview and Token breakdown only — the buttons are hidden
  for Efforts and Basalt — and the Token breakdown title row shows the
  current range as plain text. Overview omits its entire title row
  (title, range text and the cache-read note) with no replacement, so
  the pressed button in the panel is its only range indicator. Unlike
  the other choices, the selected window is not remembered: every
  reload starts again at 1 hour.

Token counts are not subscription costs; no dollar amount is ever inferred.

## Documentation

| Guide | Use it to |
| --- | --- |
| [Dashboard guide](docs/dashboard.md) | Interpret the tabs, token counts, cache share, the activity chart and Basalt state |
| [Operations](docs/operations.md) | Start, configure, register the startup instruction, attach batch reports, tune polling and troubleshoot |
| [Technical reference](docs/technical-reference.md) | Trace endpoints, data flow, caching, privacy boundaries and tests |
| [AGENTS.md](AGENTS.md) | Conventions for agents working on this repository |

## Project files

```text
HybridEye/
├── AGENTS.md            Conventions for agents working on the project
├── README.md
├── config.example.ini   Optional settings template
├── dashboard.py         Python server and data collectors
├── ensure.py            Start the local dashboard only if absent (POSIX)
├── hybrideye_config.py  Settings precedence: flags, env, INI, defaults
├── index.html           Dashboard layout, styles and browser logic
├── install_opencode.py  Register the startup instruction in OpenCode's config
├── tests/               Offline unittest suite
│   ├── __init__.py      Package marker so root discovery finds the tests
│   ├── test_config.py   Settings parsing, precedence and validation tests
│   ├── test_dashboard.py  Accounting, routing, caching and report tests
│   ├── test_efforts.py  Effort tracking, merging and persistence tests
│   ├── test_install_opencode.py  Installer idempotency, safety and removal tests
│   ├── test_overview.py Overview UI test via local Chrome (skipped when absent)
│   └── test_server.py   HTTP, meter, active-session and Basalt tests
└── docs/                Guides and technical reference
```

Run the offline test suite from the clone root:

```sh
python3 -B -m unittest discover -v
```
