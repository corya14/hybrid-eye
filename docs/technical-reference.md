# HybridEye technical reference

[Overview](../README.md) · [Operator guide](operations.md)

## Request flow

`index.html` contains the UI, styles and JavaScript. `load()` requests the
selected period and schedules the next fetch after the current one completes,
accounting for elapsed time. Switching ranges aborts the previous browser
request; work already underway on the server can still finish. Switching
among usage views re-renders the last usage snapshot without another
usage request. The Basalt tab is the exception to usage polling:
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
server's read-only metrics endpoint. `dashboard.py` opens an
`http.client.HTTPConnection` to the configured host and requests the fixed
path `/metrics`; there is no configurable path. `basalt_host` defaults to
empty, which disables the fetch: `Basalt.read()` answers `200
{"state":"disabled"}` immediately, without opening a connection or using
the cache, and the browser stops polling Basalt until the page reloads.
Configure the host with `--basalt-host`, `HYBRIDEYE_BASALT_HOST` or
`basalt_host` in the config file — a hostname or IP, not a URL — and
`basalt_port` (default 8766) selects the port. See [Configuration](#configuration)
and [Operations](operations.md).

- The read uses a 3-second socket timeout and a 64 KiB body limit.
- Each result — success or failure — is cached for 0.5 seconds and shared
  across concurrent pollers, so polling faster than that returns the same
  body.
- The payload is validated field by field: only the known numeric counters
  and known state strings pass. Connection errors, timeouts, an oversized
  body, a non-200 answer, a malformed shape or an unknown state are all
  treated as unavailable.
- A successful answer forwards the whitelisted fields only: `sampled_at`,
  `state`, `tok_s`, `prefill_tok_s`, `active`, `queued` and up to 12
  `recent[]` entries (`time`, `slot`, `prompt_tokens`, `reused`,
  `output_tokens`, `decode_tok_s`, `duration_s`, `ttft_s`,
  `drafts_offered`, `drafts_accepted`, `draft_len`, `hit_rate`,
  `pcie_share`, `ssd_share`).
- The endpoint is independent of the usage snapshots: it neither reads nor
  modifies period responses, and no Basalt data appears in `/hour`, `/day`
  or `/week`.

### Snapshot fields

Period responses include OpenCode usage, session data and optional batch summaries. Basalt
wrapper metrics never appear in them; they come only from `/basalt`.

| Field | Meaning |
| --- | --- |
| `now` | Snapshot collection start in Unix milliseconds |
| `sessions`, `subagents`, `prompts` | Counts returned by the range stats request |
| `routes` | `local`, `astra`, `other`; each has `input`, `output`, `reasoning`, `read`, `write`, `steps`, `total` |
| `generated` | Output plus reasoning per route for `[now − 60000, now)` |
| `bars` | Ordered intervals with `start`, `end`, inclusive route totals and per-route `reads` |
| `active` | `count`, `rows` and `withoutReads` sorted by the respective totals; each row has `agent`, `route`, inclusive `tokens` and `read`; `null` until the first successful sample or while unavailable |
| `efforts` | `available`, `idleSeconds` and `items` (newest first, at most 100, including the open one); each item has `number`, `start`, `end` in Unix milliseconds, `status` (`active`, `pending` or `complete`), `agents` (`agent`, `route`, `tokens`, `read`, `generated`) and `timeline` (`[startMS, endMS]` pairs); identical for every period |
| `batches` | Ordered four-counter summaries or `null` for unavailable reports |

### Reproducing the dashboard numbers

The API always returns inclusive counters; the response format is
unchanged. The browser permanently subtracts cache reads from displayed
usage without modifying the snapshot; there is no reads-inclusive view
in the UI. To reproduce the dashboard:

| Display | Calculation |
| --- | --- |
| Route volume | `routes[k].total - routes[k].read` for each route `k` |
| Tokens excluding reads | Sum of route volumes, including cache writes |
| Local token share | Local-route volume divided by the sum of all route volumes, both excluding reads |
| Token activity | `bar[k] - bar.reads[k]` per segment; peak is the largest adjusted bar sum |
| Active now | Use `active.withoutReads` and display `tokens - read` per row |
| Efforts | Display `tokens - read` per agent row; `generated` and timeline are unaffected; the selected period is ignored |
| Cache read summary | Sum of route reads divided by the sum of **inclusive** route totals |
| Basalt rows | The prompt-token column is `prompt_tokens - reused`; `reused` is shown separately; the raw `prompt_tokens` total is never displayed |

API clients that want reads-inclusive views can use the inclusive route
and bar totals and `active.rows` with unmodified `tokens`. Both active
lists are ranked **before** the 12-row limit. Never add the two lists
together. `active.count` can exceed the rows shown. If `active` is
`null`, the count is unknown, not zero. The cache summary's percentage,
`generated`, session counts, batch metrics and effort timing are
unaffected by the read exclusion.

## Configuration

`hybrideye_config.py` resolves the settings shared by `dashboard.py` and
`ensure.py`, in this order of precedence:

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
   `basalt_host =` (Basalt disabled), `basalt_port = 8766`,
   `local_providers = basalt,lmstudio`, `astra_model = openai/gpt-6.3-astra`.

`config.example.ini` lists the keys; `local_providers` and `astra_model`
have no CLI flags. The server still binds only to IPv4 loopback. Setup
steps are in [Operations](operations.md).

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
   Active now lists from the same sample. Failed lookups can reduce the
   visible list without changing the count.
4. `Efforts.update()` diffs each session's lifetime counters against the
   previous sample — a zero base for sessions created after it, and no
   backfill for older ones — and attributes each delta to the root
   session reached by following `parentID`. Gaps shorter than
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
request the server makes is the metrics fetch: it reads whitelisted
numeric counters and state strings from the Basalt machine and never sends
or receives prompts, replies or logs. With the default empty host, the
server sends no requests to Basalt. The browser stores its display
preferences in local storage per origin — the refresh interval under
`hybrideye.refresh`, the dark/light mode under `hybrideye.mode` (`dark`
or `light`) and the route color palette under `hybrideye.palette` — never
usage history. Appearance changes are client-side only: they restyle the
current snapshot without a server request or config. The only
server-side state is the effort history
`~/.local/state/HybridEye/efforts-<port>.json`: owner-only (directory
0700, file 0600) and limited to numbers, timestamps, statuses, per-agent
aggregates and activity windows — never session IDs, titles or prompts.
Restoring discards unknown fields and closes every record. The foreground
server writes routine HTTP request logs to stderr; `ensure.py` discards
the detached server's stderr.

Run the offline suite from the project root:

```sh
python3 -B -m unittest discover -v
```

The tests use synthetic inputs, mocks, temporary reports and an ephemeral
loopback port. HTTP 403, 404 and 503 log entries are expected in negative
tests. Basalt fetch behavior — validation, the 3-second timeout, the
64 KiB limit, the shared 0.5-second success/failure cache and the fixed
503 body — is covered in `tests/test_server.py` against a mocked metrics
host. Settings precedence, INI validation and startup error cases are
covered in `tests/test_config.py`.

After changing `index.html`, reload the page. After changing the
server code, [stop and restart the server](operations.md#automatic-startup);
`ensure.py` leaves a running instance untouched.

The Python suite does not exercise the browser. For a manual smoke test:

1. Open a fresh page. Verify the 1-hour range, the fixed
   **Usage excludes cache reads** note and the **Tokens excluding reads**
   total.
2. Select each range and inspect a bar. The historical interval changes;
   live generation remains a rolling minute.
3. With nonzero reads, open the **Token breakdown** tab. The counter
   table has no read row and its totals exclude reads, while the cache
   read summary shows per-route reads and a share of inclusive traffic.
   On Overview, the active bars follow the reads-excluded ranking.
4. Check that a new active session appears after an active-list refresh and
   disappears when it ends. Very short sessions may fall between polls.
5. Open the **Efforts** tab. The range selector hides and the cards come
   from the monitor copy, not the request. Expand a card to inspect agent
   totals, the rate and the timeline windows. Effort token totals exclude
   cache reads; generation and timing are unaffected.
6. Open the **Basalt** tab. The range selector hides and the browser stops
   requesting usage periods. The header shows the sampled local time,
   state, generation and prefill rates and the queue counts; finished rows
   show new prompt tokens (`prompt_tokens - reused`) with reuse in its own
   column and no raw prompt total. With no metrics host configured the tab
   shows the **Not configured** hint, stops polling, and usage views keep
   refreshing. With Basalt configured but unreachable the tab reports
   unavailable and recovers on a later refresh.

When upgrading OpenCode, recheck the stats
envelope, token semantics and session metadata before interpreting changes
in historical totals.
