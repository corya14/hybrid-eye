# HybridEye dashboard guide

Open [HybridEye](http://127.0.0.1:8765). If it is not running, see
[Start here](../README.md#start-here) or [Operations](operations.md).

The **Refresh every** control in the Settings panel defaults to one
second. Choose 2, 5, 15, 30 or 60 seconds to slow both usage
and Basalt polling. The browser remembers your choice when local
storage is available. Both streams pause in hidden tabs and
wait for their own outstanding request to finish. Usage polling backs off
to at least five seconds on errors. Overview polls `/basalt` independently
of usage requests. The Basalt tab polls only `/basalt`. Basalt is
unconfigured by default: until you set a metrics host, the Basalt views
show a setup hint and stop polling, and usage is unaffected. See
[Operations](operations.md).

A **Settings** button in the header opens a floating panel; it starts
closed and closes again from the button, the Escape key or a click
outside. The panel holds the two appearance controls, the refresh
interval and the **Time range** buttons. The **dark** toggle is pressed
for dark mode — the default — and off for light. The **Route colors**
selector picks the Astra and local route colors, named Astra first:
Purple & Green (default), Fire & Ice, Gold & Silver, Orange & Blue or
Rose & Teal. Both apply instantly across all tabs without a new
request, and neither changes the refresh interval, time window or data.
Like the refresh choice, they are remembered in browser local storage
per origin (`hybrideye.mode`, `hybrideye.palette`); if storage is
unavailable, they still work until the page reloads. The time range is
the exception: its buttons are hidden for Efforts and Basalt and the
selection is never stored — see
[Time windows and attribution](#time-windows-and-attribution).

At the default cadence, the server refreshes active sessions about every
five seconds and the historical chart about every 15 seconds. Headline
counts and the meter can update every second. Active-session and effort
sampling is server-side: the background monitor refreshes them about every
five seconds even with no browser open.
The live generation meter sums output and reasoning reported in the rolling
last 60 seconds, relative to the highest minute observed since page load,
and lists output and reasoning separately for each route. This measures
recorded usage, not streaming model decode speed. Updates can arrive in
bursts as steps finish.

## Reading the numbers

The page has four tabs: **Overview**, **Efforts**, **Token breakdown** and
**Basalt**. Overview uses a compact layout with tighter spacing between
its panels and no chart: the bottom row gives the Live generation and
Model split panels the full width.

| Tab | Display | What it answers | Scope |
| --- | --- | --- | --- |
| Overview | Tokens excluding reads | How many tokens did OpenCode record across all routes? | Selected window; reads always excluded, writes included |
| Overview | Local token share ring and count | What fraction of recorded traffic went through local providers? | Selected window; numerator and denominator both exclude reads |
| Overview | Steps, sessions, prompts and subagents | How much work occurred in the window? | Counts, independent of token counters |
| Overview | Active now | Which sessions are running, on which route and how much have they used? | Current count and up to 12 per-session bars of lifetime tokens, ranked without reads; Show details / Hide details toggles every session's token mix, hidden on first load |
| Overview | Live generation | How much did the models generate recently? | Last minute, independent of the window; output and reasoning listed per route |
| Overview | Model split | Which route accounted for the traffic? | Selected window, reads excluded |
| Overview | Basalt summary | What is the Basalt server doing right now? | Compact live summary; independent of the window |
| Efforts | Effort cards | Which runs happened, how long did they take and which agents worked? | Observed runs, newest first; independent of the window; expanded agents render a route-shaded segmented mix of input, output, reasoning and cache writes — reads stay excluded |
| Token breakdown | Token breakdown | Which counters explain the volume? | Selected window; reads excluded |
| Token breakdown | Cache read summary | How much input was reused by each route? | Read counts and a share ring against all inclusive traffic in the window |
| Token breakdown | Token activity | When did volume spike — by type or by route? | One chart: **By type** (default) stacks each interval's input, output, reasoning and cache writes in neutral grayscale; **By route** stacks the read-free per-route totals in the palette route colors; both share intervals and the peak scale, and hover, focus or tap shows the interval time and read-free total with a grayscale counter detail by type or a route mix of exact totals and shares by route; reads excluded |
| Basalt | Server state and rates | What is the Basalt server doing now? | Live snapshot; no time window |
| Basalt | Finished requests | How did the most recent requests perform? | Up to 12 newest finished requests; no time window |

The breakdown table, the cache read summary and the single Token activity
chart live together in the Token breakdown tab; the cache summary always
uses inclusive traffic as its denominator. **By type** (default) and
**By route** buttons switch what the stacks show — each interval's
input, output, reasoning and cache-write counts in neutral grayscale, or
the read-free per-route totals in the palette route colors — from the
same cached interval buckets. Both modes share the intervals, the peak
label and the hover, focus or tap detail: the interval time and the
read-free total, plus a mix that follows the mode — grayscale input,
output, reasoning and cache-write counters with no route totals by type,
or a route mix of exact totals and shares with no token type counts by
route. The mode is page state: polling, view switches and range changes
keep it, and every reload returns to By type.
Overview omits its entire title row — no view title, range text or
note — with no replacement. On Efforts and Token breakdown, a note
reads **Usage excludes cache reads**; there is no checkbox.

### Time windows and attribution

The **1 hour / 24 hours / 7 days** buttons live in the Settings panel
and select the rolling window for Overview and Token breakdown; they
are hidden for Efforts and Basalt, whose data does not depend on the
window. The selected button stays pressed in the panel, and the Token
breakdown title row shows the range as plain text — **Last hour**,
**Last 24 hours** or **Last 7 days**. Overview omits its entire title
row, so there the pressed button is its only range indicator. The page
opens on **1 hour** and returns to it on every reload: the selection
is page state, not a stored preference like the appearance and refresh
choices. Changing the window never changes what
is counted: reads are always excluded and writes always included.

| Button | Rolling window | Activity chart bars |
| --- | --- | --- |
| 1 hour | Previous 60 minutes | 5 minutes |
| 24 hours | Previous 24 hours | 1 hour |
| 7 days | Previous 168 hours | 1 day, aligned to UTC |

The Token activity chart uses these intervals in both By type and By route
modes.

Active now lists one bar per active session — its agent, current model route
and lifetime token count. A **Show details** button, which becomes **Hide
details**, toggles the token mix of every session at once; the mixes start
hidden on the initial page load. The Overview summary (all routes), Model
split (per route), Active now (lifetime per session) and expanded Efforts
agent rows all render their token mix as a segmented bar with color-keyed
exact counts for input, output, reasoning and cache write — cache read
stays excluded and is labeled separately where reported, and the live
generation meter's mix covers output and reasoning only. Mix colors follow
the **Route colors** selection: per-route bars and keys use shades of the
chosen route color — the Efforts agent rows take their agent's route color —
while the combined Overview summary keeps shades of a blend of the Astra
and Local colors, not weighted by traffic. The chart's By type stacks and
its interval detail instead use neutral grayscale shades that never
follow the palette, so no segment or key implies route attribution.
By route stacks and its route mix use the palette route colors.
Exact counts remain unchanged. Bars compare usage against the largest
active session, not task progress.
Repeated agent names on the same route are numbered by rank, not permanent ID.
Bars appear and disappear on active-session refreshes; very short runs may
finish between checks.

- The time buttons select a rolling window across all OpenCode projects.
  Hover, focus or tap a chart bar — in either mode — for the interval
  time and the read-free total plus the mode's breakdown: by type,
  grayscale input, output, reasoning and cache-write totals across all
  routes with no per-route split; by route, a mix bar with the exact
  read-free totals and shares of Local, Astra and Other when plotted and
  no token type counts. The first and last intervals can be partial.
  Daily boundaries use UTC; shorter labels use browser time. Closed bars
  may lag late usage updates by up to five minutes.
- Totals always add input, output, reasoning and cache writes, and always
  exclude cache reads. That applies to totals, local token share, model
  split, the Token activity chart in both modes and its interval
  detail, breakdown, active session rankings, expanded effort agent
  counters and effort token counts; there is no toggle. The expanded
  counter details — the chart's By type interval detail and effort agent
  rows — report input, output, reasoning and cache writes; they never
  include reads, and an effort agent's read count, where reported,
  appears separately labeled as excluded. The
  **Cache read summary** in Token breakdown reports reads separately as a
  share ring and always uses **all (inclusive) tokens** as its
  denominator. The **Cache read** row never appears in the counter table.
  Neither view represents dollars or subscription quota. A dash means the
  denominator is zero.
- Local means a provider from the configured `local_providers` list
  (default `basalt` and `lmstudio`), not a guess based on agent name.
  Astra means the configured `astra_model` (default
  `openai/gpt-6.3-astra`). Other models contribute to the total.
  Active sessions show lifetime tokens, not just the selected window.
  Their current model may differ from earlier steps. The 12 highest lifetime
  token counts are shown first.
- An empty **Other** route is left out of route-level displays: Model split
  and Token breakdown omit it while it has no inclusive tokens, Token
  activity omits it while no interval carries read-free volume, Live
  generation omits it while nothing was generated, and an expanded effort
  card omits its Other route split while no Other agent has inclusive
  tokens. Actual session and agent rows are still shown, and the totals,
  shares and rankings are unchanged.
- The Python runner bypasses OpenCode. Its `astra-report.json` supplies final
  counts, not live progress or token usage. Retries = attempts minus items.
  A validation pass does not establish semantic correctness.

### Efforts

The Efforts tab groups observed work into runs. Every ~5 seconds the server
samples active and recent sessions, follows each session's `parentID` chain
to its root, and attributes the session's token growth to that root
family. Separate root sessions become separate efforts; child sessions
never split their root's run.

- A run is **active** while its sessions keep working. When they go quiet
  it turns **pending**, and after an idle gap of at least the configured
  seconds (default 20; see [Operations](operations.md)) it becomes
  **complete**. A resume within that gap merges into the same run; a longer
  gap closes it and the next activity opens a new numbered run.
- Elapsed time excludes the final idle wait but includes internal pauses
  shorter than the threshold. Expand a card for per-route and per-agent
  token totals, generation, an approximate rate and the activity windows.
  Agent rows render input, output, reasoning and cache-write counts as a
  route-shaded segmented token mix like Overview's, in shades of the
  agent's route color; the excluded cache read is labeled separately.
- These are estimates from observed lifetime token deltas only. Sessions
  that already existed when the server started are not backfilled, and very
  short tasks or model changes between samples can be missed. Direct runner
  calls bypass OpenCode and never appear.
- The 100 newest efforts, including the open one, are saved owner-only in
  `~/.local/state/HybridEye/efforts-<port>.json`: numbers, timestamps,
  statuses, agent aggregates and windows — never IDs, titles or prompts.
  Restarting the server closes all previous records as complete. Agents
  recorded by older versions keep their `tokens`, `read` and `generated`
  aggregates; the input, output, reasoning and cache-write counters are
  missing for them, and the UI omits what a record does not have instead
  of showing zeros.
- Token totals exclude cache reads; generation and timing are unaffected.
  If session sampling fails, the tab reports that tracking is
  unavailable and retries on the next sample.

### Basalt server

The **Basalt** tab reports what the Basalt inference server itself is
doing. This is server-side telemetry, separate from OpenCode usage: it
covers **all** Basalt traffic, including the Python runner's direct calls,
and it never changes token totals, shares or the live meter. Overview
shows a compact summary of the same data.

Basalt is **unconfigured by default**. While no metrics host is set,
`GET /basalt` answers `200 {"state":"disabled"}` without any network
request: the tab and the Overview summary show a **Not configured** hint
with setup instructions, the browser stops Basalt polling until you
reload the page, and usage polling is unaffected. Setup and port-migration
steps are in [Operations](operations.md).

- The header shows the fetch time in your local time zone, the server
  state (`generating`, `reading`, `loading`, `idle`, `asleep`, `unloaded`,
  `unavailable`, or **Not configured** while disabled), the generation and
  prefill rates in tokens/s, and the active and queued request counts. The
  generation rate covers the last 2-second aggregate window; the prefill
  rate counts only newly read prompt tokens. A rate reported as null reads
  as zero.
- Below it, up to 12 finished requests — the server's first 12
  `loaded_requests` when it reports them, otherwise its `requests` — newest
  first, with start time, slot, new prompt tokens, reused prompt tokens,
  output tokens, decode rate, duration, time to first token, draft tokens
  offered and accepted, mean draft length, expert-cache hit rate and the
  PCIe and SSD shares of routed expert reads. The duration shown excludes
  queue wait.
- **New input** is `prompt_tokens − reused`. Null values appear as **—**.
  If `reused` is null, **New input** also shows **—**. Reused tokens
  appear separately; the raw prompt total is never shown.
- The tab has no time-range buttons. It polls its own endpoint at the
  refresh interval, independently of usage requests, and while it is shown
  the browser skips usage polling. While Basalt is unconfigured the
  endpoint is not polled again until the page reloads.
- If the configured Basalt host cannot be reached, is slower than the
  3-second read timeout, or returns an oversized or invalid payload, the
  server answers `503 {"state":"unavailable","tok_s":null,"recent":[]}`
  and the tab reports unavailable. Each snapshot — success or failure — is
  cached for 0.5 seconds, so faster polling returns the same body. The tab
  retries on the next refresh.

### Worked example: how the shares differ

Suppose Astra records 10,000 new input, 80,000 cache reads, 2,000 output
and 1,000 reasoning tokens. Basalt records 20,000 new input and 2,000
output tokens. Assume all other counters are zero.

| Calculation | Result |
| --- | ---: |
| All traffic, inclusive | 115,000 tokens |
| Traffic excluding reads | 35,000 tokens |
| Cache read share: 80,000 / 115,000 | 69.6% |
| Local token share: 22,000 / 35,000 | 62.9% |

The cache read summary divides by the inclusive 115,000 while every usage
total and the local token share divide by the read-free 35,000. The read
share is not a cache hit rate per request. Cache reads reflect repeated
context reuse and can dominate usage comparisons; they are not a cost
statement. Nor does the local token share
tell you what percentage of tasks ran locally or how much you saved: one
long context can outweigh many short tasks.
If all of those steps occurred in the latest minute, the live meter would
show 5,000 tokens/min. Its full scale is the largest observed minute since
page load, not the machine's maximum capacity.

Optional batch counts are [available through the JSON API](operations.md#batch-reports-json-api-only),
not as a dashboard card.

## Data sources and privacy

The server uses `opencode api get` for `/api/experimental/session/stats`,
`/api/session/active`, recent session lists and session metadata. No
message history, checkpoint, raw batch file or credentials are needed. Only
allowlisted counts and labels reach the browser. The expanded per-route and
per-counter details reuse those same samples and requests; no additional
calls are made. The Basalt tab separately
fetches the Basalt server's own read-only `/metrics` endpoint on the
configured host (port 1235 by default) — unconfigured by default, so no
request is made until you set one. The native payload can be sensitive,
but only whitelisted numeric counters and state strings are forwarded,
never prompts, replies or logs; an optional bearer key set in
`HYBRIDEYE_BASALT_API_KEY` may ride along over plain HTTP.
Effort history is the one thing the server keeps on disk:
owner-only aggregates without IDs, titles or prompts. Keep the
unauthenticated loopback server private; do not proxy it to a network.

Accounting follows OpenCode v2's usage conversion: input is non-cached
and output excludes reasoning.

If offline, check `opencode service status` and
`opencode api get '/api/experimental/session/stats?tools=none'`.
The stats API is experimental. Run the offline suite from the repo root
with `python3 -B -m unittest discover -v`.
