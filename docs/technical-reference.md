# HybridEye technical reference

[Overview](../README.md) · [Operator guide](operations.md)

## Request flow

`index.html` contains the UI, styles and JavaScript. `load()` requests the
selected period and schedules the next fetch after the current one completes,
accounting for elapsed time. Switching ranges aborts the previous browser
request; work already underway on the server can still finish. The
range buttons live in the Settings panel, are hidden for the Efforts
and Basalt tabs and reset to `hour` on every page load, and the
selected button stays pressed in the panel. The Token breakdown title
row shows the selected range as plain text; Overview omits its entire
title row (view title, range text and the cache-read note) with no
replacement. Switching among usage views re-renders the last usage
snapshot without another usage request. The Basalt tab is the
exception to usage polling:
Overview and the Basalt tab both poll `/basalt` at the same refresh
interval, independently of usage requests, and while that tab is shown
the browser skips usage requests; leaving it resumes them.

`dashboard.py` uses Python's `ThreadingHTTPServer` on IPv4 loopback.
`Handler` validates the host, serves the HTML or builds a usage snapshot
under `POLL_LOCK`. The lock serializes usage data requests — the Basalt
metrics fetch runs outside it — so simultaneous tabs cannot all start the
same cold chart build. The client gets JSON, not CLI output.
A background monitor thread samples active and recent sessions about every
five seconds — independent of requests — updates effort history and
replaces `server.activity` with a detached copy. `Handler` merges that copy
into every period response, so HTTP requests never trigger session
sampling. There is no application database, push stream or listener on the
LAN.

### Local HTTP interface

| GET path | Result | Time buckets |
| --- | --- | --- |
| `/` | HTML read from disk | — |
| `/hour` | Rolling 60-minute snapshot | 5 minutes |
| `/day` | Rolling 24-hour snapshot | 1 hour |
| `/week` | Rolling 7-day snapshot | 1 UTC day |
| `/basalt` | Basalt server metrics snapshot, fetched on demand; `200 {"state":"disabled"}` while unconfigured | — |

Paths are exact; arbitrary query strings are not supported. Unknown paths
return 404, invalid hosts return 403, and a failed stats collection can
return 503. `/basalt` returns 503 with the fixed body
`{"state":"unavailable","tok_s":null,"recent":[]}` whenever the Basalt
snapshot cannot be read or validated, and `200 {"state":"disabled"}` while
no metrics host is configured. Active-session failure alone does not
invalidate usage totals. Responses use `Cache-Control: no-store`; the
server's bounded in-memory caches are separate from browser HTTP caching
and model prompt caching.

### Basalt metrics fetch

`/basalt` is served from a separate, on-demand fetch of the Basalt
server's own read-only `/metrics` endpoint. `dashboard.py` opens an
`http.client.HTTPConnection` to the configured host and requests the fixed
path `/metrics` with `Accept: application/json`, adding
`Authorization: Bearer <key>` when `HYBRIDEYE_BASALT_API_KEY` is set in
the environment; there is no configurable path. `basalt_host` defaults to
empty, which disables the fetch: `Basalt.read()` answers `200
{"state":"disabled"}` immediately, without opening a connection or using
the cache, and the browser stops polling Basalt until the page reloads.
Configure the host with `--basalt-host`, `HYBRIDEYE_BASALT_HOST` or
`basalt_host` in the config file — a hostname or IP, not a URL — and
`basalt_port` (default 1235, the native Basalt metrics port) selects the
port. See [Configuration](#configuration) and [Operations](operations.md).

- The read uses a 3-second socket timeout and a 4 MiB body limit.
- Each result — success or failure — is cached for 0.5 seconds and shared
  across concurrent pollers, so polling faster than that returns the same
  body.
- The native payload is mapped field by field: `live.state` → `state`,
  `live.tok_s` → `tok_s`, `live.prefill_tok_s_mean` → `prefill_tok_s`,
  `live.slots.active` → `active` and `live.queued` → `queued`, with a
  null rate recorded as zero. `sampled_at` is stamped with the local
  fetch time instead of being read from the payload. The finished-request
  list holds up to the first 12 entries of `loaded_requests` when
  present, otherwise of `requests`.
- Only the known numeric counters and known state strings pass. Connection
  errors, timeouts, an oversized body, a non-200 answer, a malformed shape
  or an unknown state are all treated as unavailable.
- A successful answer forwards the same whitelisted fields only:
  `sampled_at`, `state`, `tok_s`, `prefill_tok_s`, `active`, `queued` and
  up to 12 `recent[]` entries (`time`, `slot`, `prompt_tokens`, `reused`,
  `output_tokens`, `decode_tok_s`, `duration_s`, `ttft_s`,
  `drafts_offered`, `drafts_accepted`, `draft_len`, `hit_rate`,
  `pcie_share`, `ssd_share`). The native payload can carry sensitive
  request data; it is never exposed — nothing beyond these fields is
  forwarded.
- The endpoint is independent of the usage snapshots: it neither reads nor
  modifies period responses, and no Basalt data appears in `/hour`, `/day`
  or `/week`.

### Snapshot fields

Period responses include OpenCode usage, session data and optional batch summaries. Basalt
server metrics never appear in them; they come only from `/basalt`.

| Field | Meaning |
| --- | --- |
| `now` | Snapshot collection start in Unix milliseconds |
| `sessions`, `subagents`, `prompts` | Counts returned by the range stats request |
| `routes` | `local`, `astra`, `other`; each has `input`, `output`, `reasoning`, `read`, `write`, `steps`, `total` |
| `generated` | Output plus reasoning per route for `[now − 60000, now)` |
| `generationDetail` | `output` and `reasoning` per route for the same last-minute window; `generated[k] = generationDetail[k].output + generationDetail[k].reasoning` |
| `bars` | Ordered intervals with `start`, `end`, inclusive route totals, per-route `reads` and a `detail` object with `input`, `output`, `reasoning` and `write` summed across routes for the interval |
| `active` | `count`, `rows` and `withoutReads` sorted by the respective totals; each row has `agent`, `route`, inclusive `tokens`, `read` and the session's lifetime `input`, `output`, `reasoning` and `write`; `null` until the first successful sample or while unavailable |
| `efforts` | `available`, `idleSeconds` and `items` (newest first, at most 100, including the open one); each item has `number`, `start`, `end` in Unix milliseconds, `status` (`active`, `pending` or `complete`), `agents` (`agent`, `route`, `tokens`, `read`, `generated`; newly recorded agents also carry `input`, `output`, `reasoning` and `write`, while agents restored from older history keep only the counters they were recorded with — missing ones are omitted, never zero-filled) and `timeline` (`[startMS, endMS]` pairs); identical for every period |
| `batches` | Ordered four-counter summaries or `null` for unavailable reports |

These additions are additive: they reuse the cached interval buckets, the
last-minute stats request that feeds `generated` and the background session
sample, so no extra CLI calls are made.

### Reproducing the dashboard numbers

The API always returns inclusive counters. The browser permanently
subtracts cache reads from displayed usage without modifying the snapshot;
there is no reads-inclusive view in the UI. To reproduce the dashboard:

| Display | Calculation |
| --- | --- |
| Route volume | `routes[k].total - routes[k].read` for each route `k` |
| Tokens excluding reads | Sum of route volumes, including cache writes |
| Local token share | Local-route volume divided by the sum of all route volumes, both excluding reads |
| Token activity, By route | Stack `bar[k] - bar.reads[k]` per plotted route in the palette route colors; the detail is a route mix bar of each route's exact read-free total and its share of the interval total; the peak is the largest read-free interval sum |
| Token activity, By type | Stack each interval's `detail` counters — `input`, `output`, `reasoning` and `write` — in neutral grayscale shades that never follow the palette; the counters never include reads |
| Interval detail, both modes | The interval time and the read-free total, then the mode's mix: grayscale `detail` counters with no route totals by type, or exact read-free per-route totals with shares of the interval and no token type counts by route; reads never appear |
| Live generation by route | `generationDetail[k].output` and `generationDetail[k].reasoning`; the meter total sums both over all routes |
| Active now | Use `active.withoutReads` and display `tokens - read` per row; only `tokens` is inclusive — the row's `input`, `output`, `reasoning` and `write` sum to `tokens - read` |
| Efforts | Display `tokens - read` per agent row as a route-shaded segmented mix; `generated` and timeline are unaffected; the selected period is ignored. Per-agent `input`, `output`, `reasoning` and `write` exist only on newly recorded agents; they sum to `tokens - read`, and only `tokens` is inclusive |
| Cache read summary and share ring | Sum of route reads divided by the sum of **inclusive** route totals |
| Basalt rows | The prompt-token column is `prompt_tokens - reused`; `reused` is shown separately; the raw `prompt_tokens` total is never displayed |

API clients that want reads-inclusive views can use the inclusive route
and bar totals and `active.rows` with unmodified `tokens`. Both active
lists are ranked **before** the 12-row limit. Never add the two lists
together. `active.count` can exceed the rows shown. If `active` is
`null`, the count is unknown, not zero. The cache summary's percentage,
`generated`, session counts, batch metrics and effort timing are
unaffected by the read exclusion.

The presentation layer is client-side rendering only. On Overview: the
local token share ring, the segmented token mix bars with color-keyed
exact counts (the combined summary keeps blended Astra/Local shades), the
Active now **Show details** / **Hide details** toggle (page state that
starts hidden on every load, not a stored preference) and the omission of
an empty **Other** route from Model split, Token breakdown, Live
generation, the Token activity chart and effort route splits. Overview
carries no chart; Live generation and Model split take the full bottom
row. The expanded Efforts agent rows reuse the same segmented mix
component, shaded with the agent's route color, with the excluded cache
read labeled separately. On Token breakdown: the cache read share ring
against inclusive traffic and the single Token activity chart. Its
**By type** (default) and **By route** buttons are page state that
survives polling and view or range changes, resets to By type on every
load and never triggers a request. By type stacks each interval's
`detail` counters in neutral grayscale shades that never follow the
palette — no segment implies route attribution — and By route stacks the
read-free per-route totals in the palette route colors. Both modes share
the intervals, the peak scaling and the hover, focus and tap detail: the
interval time plus the read-free total. Only the mix differs — By type
reports the grayscale `detail` counters and no route totals, while By
route reports a route mix bar of exact read-free totals and shares of the
interval and no token type counts. None of it changes a snapshot field,
a total, a share or a ranking; actual session and agent rows are always
shown, and the API stays inclusive.

## Configuration

`hybrideye_config.py` resolves the settings shared by `dashboard.py`,
`ensure.py` and `install_opencode.py`, in this order of precedence:

1. Command-line flags — `--port`, `--basalt-host`, `--basalt-port` and
   `--idle-seconds` (`ensure.py` accepts only `--port`).
2. Environment variables named `HYBRIDEYE_` plus the uppercase key, e.g.
   `HYBRIDEYE_BASALT_HOST`.
3. An optional INI file — `~/.config/HybridEye/config.ini` by default, or
   the path given in `HYBRIDEYE_CONFIG` — containing a single `[hybrideye]`
   section. Unknown keys, extra sections or a non-empty `[DEFAULT]`
   section are startup errors; a missing default file is fine, but a
   missing `HYBRIDEYE_CONFIG` file is an error.
4. Built-in defaults: `port = 8765`, `idle_seconds = 20`,
   `basalt_host =` (Basalt disabled), `basalt_port = 1235`,
   `local_providers = basalt,lmstudio`, `astra_model = openai/gpt-6.3-astra`.

`config.example.ini` lists the keys; `local_providers` and `astra_model`
have no CLI flags. One variable bypasses the resolver:
`HYBRIDEYE_BASALT_API_KEY`, read directly from the server's environment by
the Basalt fetch as an optional bearer token, with no CLI flag and no INI
key. The server still binds only to IPv4 loopback. Setup steps are in
[Operations](operations.md).

`install_opencode.py` reuses the same resolution for the port it embeds in
the generated startup instruction (see
[Operations](operations.md#install-the-startup-instruction)). Beyond that,
the installer touches only the OpenCode config directory: strict JSON
`opencode.json`, one managed instruction file, backups under `backups/`
and atomic writes.

## Collection and accounting

The OpenCode v2 API is accessed via `opencode api get`. The CLI manages
its own connection. `api()` passes arguments without a shell, uses a
five-second timeout per invocation and unwraps the `data` envelope. The
dashboard does not query the OpenCode database, request message content
or contact Basalt's inference API; the only Basalt contact is the
read-only `/metrics` fetch described above, and only when a metrics host
is configured.

1. `stats()` calls `/api/experimental/session/stats` using inclusive `from`
   and exclusive `to` in Unix milliseconds, with `tools=none`. It does not
   apply a project filter. `summarize()` combines variants by provider and
   model ID. Providers listed in `local_providers` (default `basalt` and
   `lmstudio`) map to the local route, and the configured `astra_model`
   (default `openai/gpt-6.3-astra`) maps to the astra route. Unrecognized
   combinations remain visible in `other`.
2. `counts()` flattens `cache.read` and `cache.write`. Negative values,
   booleans and non-integer counters are rejected. OpenCode v2.6.4 maps
   `nonCachedInputTokens` to input and visible output to output, so cache
   and reasoning are separate. See [the formulas and example](dashboard.md).
3. The monitor's `observe()` samples `/api/session/active` and
   `/api/session?limit=100` about every five seconds, looking up active
   IDs missing from the recent list individually. It retains only
   allowlisted fields in memory — known agent names or `other`, route,
   lifetime counters, `created`/`busy`/`idle` timestamps and `parentID` —
   and session IDs never leave the process. `ranking()` derives the
   Active now lists from the same sample, and each row carries the
   session's lifetime input, output, reasoning, read and write counters.
   Failed lookups can reduce the visible list without changing the count.
4. `Efforts.update()` diffs each session's lifetime counters against the
   previous sample — a zero base for sessions created after it, and no
   backfill for older ones — and attributes each delta to the root
   session reached by following `parentID`. Each recorded agent
   accumulates the input, output, reasoning, read and write deltas
   alongside its inclusive total and `generated`; agents restored from
   pre-change history keep only `tokens`, `read` and `generated`, and
   missing counters stay omitted. Gaps shorter than
   `idleSeconds` merge into the open effort; gaps at or above the
   threshold complete it and the next activity opens a new numbered
   effort. `Efforts.save()` atomically rewrites at most the 100 newest
   aggregates to `~/.local/state/HybridEye/efforts-<port>.json` when they
   change. Restoring rebuilds only known fields and closes every record
   as `complete`.
5. `batches()` opens only `astra-report.json` in each configured output
   directory. It extracts `metrics.items`, `accepted`, `escalated` and
   `attempts`. The JSON parser loads the report locally, but the exception
   list and any other fields are not transmitted. API clients can derive retries
   as `attempts − items`.

### Freshness and scale

Active and effort data come from the background monitor, not from
requests: the server samples them about every five seconds regardless of
polling, hidden tabs or whether a browser is open, and every period
response carries the latest published copy. Until the first successful
sample, `active` is `null` and `efforts.available` is `false`. Usage
totals, charts and the live meter remain demand-driven: nothing is
collected for them without a request. Refresh keys are wall-clock buckets,
not exact delays from the previous request. Slow browser settings can make
every panel update less frequently.

| Cache | Key includes | Maximum entries |
| --- | --- | ---: |
| `snapshot` | Period, report paths, current second | 3 |
| `chart` | Period and 15-second interval | 3 |
| `bucket` | Exact start and end, 5-minute refresh interval | 96 |
| `basalt` | Latest fetch result, 0.5-second age; unused while disabled | 1 |

Intervals align to epoch boundaries. For example, a rolling hour ending at
10:03 spans two partial five-minute bars and eleven complete bars. The
edge bars change as time advances. Bar height is relative to the largest
combined interval in view, not a fixed capacity. The live meter has its
own page-local peak and is unaffected by the range selector.

## Privacy and maintenance

There is no dashboard login. Other local processes can request the metrics.
The host allowlist, loopback bind, same-origin requests and framing
restriction are not a substitute for user authentication on a shared host.
Do not publish the port. When Basalt is configured, the only outbound
request the server makes is the metrics fetch. The raw response may
include sensitive details, but only whitelisted numeric counters and
state strings are kept: the sanitized result is what gets cached and
sent to the browser, never prompts, replies or logs. An optional
bearer key may ride in `HYBRIDEYE_BASALT_API_KEY` over plain HTTP, so
keep the endpoint on a trusted network or tunnel. With the default empty
host, the server sends no requests to Basalt. The browser stores its display
preferences in local storage per origin — the refresh interval under
`hybrideye.refresh`, the dark/light mode under `hybrideye.mode` (`dark`
or `light`) and the route color palette under `hybrideye.palette` —
never usage history. The selected time window is deliberately not
stored: every page load starts at 1 hour. Appearance changes are
client-side only: they restyle the current snapshot without a server
request or config. The only
server-side state is the effort history
`~/.local/state/HybridEye/efforts-<port>.json`: owner-only (directory
0700, file 0600) and limited to numbers, timestamps, statuses, per-agent
aggregates and activity windows — never session IDs, titles or prompts.
Restoring discards unknown fields, omits counters that older records never
recorded, and closes every record. The foreground server writes routine
HTTP request logs to stderr; `ensure.py` discards the detached server's
stderr.

Run the offline suite from the project root:

```sh
python3 -B -m unittest discover -v
```

The tests use synthetic inputs, mocks, temporary reports and an ephemeral
loopback port. HTTP 403, 404 and 503 log entries are expected in negative
tests. Basalt fetch behavior — the field mapping, validation, the
3-second timeout, the 4 MiB limit, the shared 0.5-second success/failure
cache and the fixed 503 body — is covered in `tests/test_server.py`
against a mocked metrics host. Settings precedence, INI validation and
startup error cases are covered in `tests/test_config.py`. Installer
behavior — idempotent install
and update, `--remove`, JSONC and shape refusals, unmanaged collisions,
escaping links, backups, port and path resolution — is covered in
`tests/test_install_opencode.py` against temporary config directories; no
test touches the live OpenCode config. `tests/test_overview.py` optionally
drives the Overview page in a locally installed Chrome with synthetic
fixtures and skips itself when Chrome is absent.

After changing `index.html`, reload the page. After changing the
server code, [stop and restart the server](operations.md#automatic-startup);
`ensure.py` leaves a running instance untouched.

The optional browser test uses synthetic data. For a manual smoke test with live data:

1. Open a fresh page. Verify Overview shows no title row at all — no
   view title, range text or note — no activity chart — and starts with
   the **Tokens excluding reads** total and the local share ring, with
   Live generation and Model split side by side across the full width.
   Active now starts collapsed: **Show details** reveals every session's
   token mix and **Hide details** hides it again.
2. Open Settings, select each range button. The selected button shows
   pressed in the panel — Overview has no range text to update. The live
   generation card stays a rolling minute regardless of the window and
   shows output and reasoning per route.
3. With nonzero reads, open the **Token breakdown** tab. Its title row
   keeps the view title, the range text and the fixed **Usage excludes
   cache reads** note. The counter table has no read row and its totals
   exclude reads, while the cache read summary shows per-route reads and
   a share ring against inclusive traffic. Below them, the single Token
   activity chart starts on **By type** and stacks each interval's
   input, output, reasoning and cache-write counts in neutral grayscale
   on the selected range's intervals; switch to **By route** and the
   bars restack the read-free per-route totals in the palette route
   colors while the intervals and peak stay the same. Hover, focus or
   tap a bar in either mode for the interval time and the read-free
   total plus the mode's detail — grayscale input, output, reasoning and
   cache-write totals with no route split by type, or a route mix bar
   with the exact read-free totals and shares of Local, Astra and Other
   when plotted and no token type counts, by route. Changing the palette
   leaves the grayscale type shades unchanged. Change the range or
   switch views and back and the mode persists; reload the page and it
   is back on By type.
   On Overview, the active bars follow the reads-excluded ranking. With
   **Other** empty, the route-level views leave it out while actual
   session and agent rows still appear.
4. Check that a new active session appears after an active-list refresh and
   disappears when it ends. Very short sessions may fall between polls.
5. Open the **Efforts** tab. The time range buttons and the range text
   hide, and the cards come from the monitor copy, not the request.
   Expand a card to inspect agent totals, the rate and the timeline
   windows. Effort token totals exclude cache reads; generation and
   timing are unaffected. Newly recorded agents render input, output,
   reasoning and cache writes as a route-shaded segmented mix with the
   excluded read labeled separately; agents from older history omit the
   counters they never recorded.
6. Open the **Basalt** tab. The time range buttons and the range text
   hide and the browser stops requesting usage periods. The header
   shows the fetch time in the local time zone, state, generation and
   prefill rates and the queue counts; finished rows
   show new prompt tokens (`prompt_tokens - reused`) with reuse in its own
   column and no raw prompt total. With no metrics host configured the tab
   shows the **Not configured** hint, stops polling, and usage views keep
   refreshing. With Basalt configured but unreachable the tab reports
   unavailable and recovers on a later refresh.

When upgrading OpenCode, recheck the stats
envelope, token semantics and session metadata before interpreting changes
in historical totals.
