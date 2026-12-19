# HybridEye dashboard guide

Open [HybridEye](http://127.0.0.1:8765). If it is not running, see
[Start here](../README.md#start-here) or [Operations](operations.md).

**Refresh every** defaults to one second. Choose 2, 5, 15, 30 or 60 seconds
to slow both usage and Basalt polling. The browser remembers your choice
when local storage is available. Both streams pause in hidden tabs and
wait for their own outstanding request to finish. Usage polling backs off
to at least five seconds on errors. Overview polls `/basalt` independently
of usage requests. The Basalt tab polls only `/basalt`. Basalt is
unconfigured by default: until you set a metrics host, the Basalt views
show a setup hint and stop polling, and usage is unaffected. See
[Operations](operations.md).

Two appearance controls sit beside the dashboard views. The **dark** toggle
is pressed for dark mode — the default — and off for light. The **Route
colors** selector picks the Astra and local route colors, named Astra
first: Purple & Green (default), Fire & Ice, Silver & Gold, Blue & Orange
or Rose & Teal. Both apply instantly across all tabs without a new
request, and neither changes the refresh interval, time window or data.
Like the refresh choice, they are remembered in browser local storage per
origin (`hybrideye.mode`, `hybrideye.palette`); if storage is unavailable,
they still work until the page reloads.

At the default cadence, the server refreshes active sessions about every
five seconds and the historical chart about every 15 seconds. Headline
counts and the meter can update every second. Active-session and effort
sampling is server-side: the background monitor refreshes them about every
five seconds even with no browser open.
The live generation meter sums output and reasoning reported in the rolling
last 60 seconds, relative to the highest minute observed since page load.
This measures recorded usage, not streaming model decode speed. Updates can
arrive in bursts as steps finish.

## Reading the numbers

The page has four tabs: **Overview**, **Efforts**, **Token breakdown** and
**Basalt**.

| Tab | Display | What it answers | Scope |
| --- | --- | --- | --- |
| Overview | Tokens excluding reads | How many tokens did OpenCode record? | Selected window; reads always excluded, writes included |
| Overview | Local token share and count | What fraction of recorded traffic went through local providers? | Selected window; numerator and denominator both exclude reads |
| Overview | Steps, sessions, prompts and subagents | How much work occurred in the window? | Counts, independent of token counters |
| Overview | Active now | Which agents are running and how much have they used? | Current count and up to 12 session bars, ranked without reads |
| Overview | Token activity | When did token volume spike? | Stacked bars excluding reads |
| Overview | Live generation | How much did the models generate recently? | Last minute, independent of the window |
| Overview | Model split | Which route accounted for the traffic? | Selected window, reads excluded |
| Overview | Basalt summary | What is the Basalt server doing right now? | Compact live summary; independent of the window |
| Efforts | Effort cards | Which runs happened, how long did they take and which agents worked? | Observed runs, newest first; independent of the window |
| Token breakdown | Token breakdown | Which counters explain the volume? | Selected window; reads excluded |
| Token breakdown | Cache read summary | How much input was reused by each route? | Read counts and share of all traffic in the window |
| Basalt | Server state and rates | What is the Basalt server doing now? | Live snapshot; no time window |
| Basalt | Finished requests | How did the most recent requests perform? | Up to 12 newest finished requests; no time window |

The breakdown table and the cache read summary live together in the Token
breakdown tab; the cache summary always uses inclusive traffic as its
denominator.
On usage views, the note beside the refresh control reads **Usage excludes
cache reads**; there is no checkbox.

### Time windows and attribution

The page opens on **1 hour**. Changing the window never changes what is
counted: reads are always excluded and writes always included. Unlike the
refresh interval, the selected window is not saved as a preference.

| Button | Rolling window | Token activity bars |
| --- | --- | --- |
| 1 hour | Previous 60 minutes | 5 minutes |
| 24 hours | Previous 24 hours | 1 hour |
| 7 days | Previous 168 hours | 1 day, aligned to UTC |

Active now shows each session's agent, current model route and lifetime token
count. Bars compare usage against the largest active session, not task progress.
Repeated agent names on the same route are numbered by rank, not permanent ID.
Bars appear and disappear on active-session refreshes; very short runs may
finish between checks.

- The time buttons select a rolling window across all OpenCode projects.
  They are hidden on the Efforts and Basalt tabs, whose data does not
  depend on the window. Hover, focus or tap a chart bar for its breakdown. The first and
  last intervals can be partial. Daily boundaries use UTC; shorter labels
  use browser time. Closed bars may lag late usage updates by up to five
  minutes.
- Totals always add input, output, reasoning and cache writes, and always
  exclude cache reads. That applies to totals, local token share, model
  split, chart, breakdown, active session rankings and effort token
  counts; there is no toggle. The **Cache read summary** in Token
  breakdown reports reads separately and always uses **all (inclusive)
  tokens** as its denominator. The **Cache read** row never appears in
  the counter table. Neither view represents dollars or subscription
  quota. A dash means the denominator is zero.
- Local means a provider from the configured `local_providers` list
  (default `basalt` and `lmstudio`), not a guess based on agent name.
  Astra means the configured `astra_model` (default
  `openai/gpt-6.3-astra`). Other models contribute to the total.
  Active sessions show lifetime tokens, not just the selected window.
  Their current model may differ from earlier steps. The 12 highest lifetime
  token counts are shown first.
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
- These are estimates from observed lifetime token deltas only. Sessions
  that already existed when the server started are not backfilled, and very
  short tasks or model changes between samples can be missed. Direct runner
  calls bypass OpenCode and never appear.
- The 100 newest efforts, including the open one, are saved owner-only in
  `~/.local/state/HybridEye/efforts-<port>.json`: numbers, timestamps,
  statuses, agent aggregates and windows — never IDs, titles or prompts.
  Restarting the server closes all previous records as complete.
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
reload the page, and usage polling is unaffected. Setup steps are in
[Operations](operations.md).

- The header shows the sample time in your local time zone, the server
  state (`generating`, `reading`, `loading`, `idle`, `asleep`, `unloaded`,
  `unavailable`, or **Not configured** while disabled), the generation and
  prefill rates in tokens/s, and the active and queued request counts. The
  generation rate covers the last 2-second aggregate window; the prefill
  rate counts only newly read prompt tokens.
- Below it, up to 12 finished requests, newest first, with start time,
  slot, new prompt tokens, reused prompt tokens, output tokens, decode
  rate, duration, time to first token, draft tokens offered and accepted,
  mean draft length, expert-cache hit rate and the PCIe and SSD shares of
  routed expert reads. The duration shown excludes queue wait.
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
share is not a cache hit rate per request. Nor does the local token share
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
allowlisted counts and labels reach the browser. The Basalt tab separately
fetches the Basalt server's read-only metrics endpoint on the configured
host — unconfigured by default, so no request is made until you set one;
only numeric counters and state strings are read, never prompts, replies
or logs. Effort history is the one thing the server keeps on disk:
owner-only aggregates without IDs, titles or prompts. Keep the
unauthenticated loopback server private; do not proxy it to a network.

Accounting follows OpenCode v2's usage conversion: input is non-cached
and output excludes reasoning.

If offline, check `opencode service status` and
`opencode api get '/api/experimental/session/stats?tools=none'`.
The stats API is experimental. Run the offline suite from the repo root
with `python3 -B -m unittest discover -v`.
