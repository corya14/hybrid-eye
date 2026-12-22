# Working on HybridEye

These instructions apply to this project. Read [README.md](README.md) first.
Keep changes focused and preserve unrelated work.

## Keep documentation part of the change

For **every modification**, check whether the documentation still describes
what users see and what the code does. Update affected Markdown files in the
same change. If no documentation change is needed, briefly say why in your
handoff. Do not rewrite unrelated guides just to touch every file.

| When changing… | Review and update… |
| --- | --- |
| Features, prerequisites, startup or project layout | [README.md](README.md) |
| Widgets, labels, defaults, time windows or calculations | [Dashboard guide](docs/dashboard.md) |
| Launch commands, ports, refresh options or troubleshooting | [Operations](docs/operations.md) |
| The OpenCode instruction installer, its managed file or the config it edits | [Install the startup instruction](docs/operations.md#install-the-startup-instruction) and [README.md](README.md) |
| API fields, data sources, caching, privacy or tests | [Technical reference](docs/technical-reference.md) |

Check related guides for stale examples, removed features and contradictory
defaults. Verify commands, relative links and heading anchors. Label planned
behavior as such. Update this file when the project conventions change.

## Commit small and often

Commit locally at each tested logical milestone, and before starting a
new revision, so every change stays easy to revert. Stage only the
intended changes, include the related docs and tests in the same commit
and write a descriptive message. Do not push unless the user asks.

## Design and data boundaries

- Keep the dashboard read-only, loopback-only and passwordless unless the
  user explicitly requests a change. Prefer the Python standard library and
  the existing browser-native UI. Avoid new services and build requirements.
- Use OpenCode's aggregate APIs and allowlisted session metadata. Never
  expose prompts, session titles or IDs, credentials, raw batch data or
  exception details. Use synthetic fixtures for tests and examples.
- Token accounting is central. The API returns inclusive totals and stays
  that way. The UI permanently excludes **cache reads** — not writes —
  from totals, shares, chart tooltips, breakdown and agent rankings. The
  cache read summary always uses inclusive traffic as its denominator.
- Keep rolling historical totals, lifetime session usage and last-minute
  generation distinct. Agent bars compare usage, not progress. Token counts
  are not subscription costs. Direct runner calls bypass OpenCode; attached
  validation reports are API-only and do not supply tokens.
- Preserve configurable polling, hidden-tab pauses and protection against
  overlapping refreshes. Avoid extra CLI calls per second when cached data
  or a client-side calculation is sufficient.

## Run and verify

From the project root:

```sh
python3 -B -m unittest discover -v
```

Add focused regression tests for changed behavior. New test modules belong
in the `tests/` package (with its `__init__.py`), where discovery from the
project root picks them up. Expected HTTP errors in negative tests are not
failures. For UI changes, also check the page in a
browser: the Python suite does not render JavaScript. Exercise the relevant
time ranges and the empty, active and unavailable states.
Check narrow layouts and avoid replaying entry animations on every poll.

Use `python3 -I ensure.py` when a dashboard launch is appropriate. It leaves
an existing instance alone. HTML edits need a page reload; Python server
edits need a fresh process. For isolated testing, use an available alternate
port with `python3 dashboard.py --port 8767` (1235 is the default Basalt
metrics port) and stop only your test process.
Do not change global OpenCode settings or restart the user's dashboard just
to test a patch.

In the handoff, summarize behavior changes, documentation updated, checks
actually run and any remaining limitations. Mention if a reload or restart
is needed. Never claim a live check based only on a mock or code review.
