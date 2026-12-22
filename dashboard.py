"""HybridEye: read-only loopback monitor for OpenCode v2."""
import argparse
from contextlib import closing
import functools
import http.client
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if sys.flags.isolated or getattr(sys.flags, "safe_path", False):
    sys.path.append(str(Path(__file__).resolve().parent))
from hybrideye_config import DEFAULTS, settings

LOCAL_PROVIDERS = tuple(DEFAULTS["local_providers"].split(","))
ASTRA_MODEL = tuple(DEFAULTS["astra_model"].split("/", 1))
FIELDS = ("input", "output", "reasoning", "read", "write")
USAGE_FIELDS = tuple(k for k in FIELDS if k != "read")
POLL_LOCK = threading.Lock()
BASALT_BODY_LIMIT = 4 * 1024 * 1024


def counter(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid usage counter")
    return value


def route(model):
    if not isinstance(model, dict):
        raise ValueError("Invalid model")
    if model.get("providerID") in LOCAL_PROVIDERS:
        return "local"
    if (model.get("providerID"), model.get("id")) == ASTRA_MODEL:
        return "astra"
    return "other"


def counts(tokens):
    return {key: counter((tokens["cache"] if key in ("read", "write") else tokens)[key])
            for key in FIELDS}


def summarize(stats):
    routes = {name: dict.fromkeys((*FIELDS, "steps", "total"), 0)
              for name in ("astra", "local", "other")}
    for model in stats["models"]:
        row = routes[route(model["model"])]
        row["steps"] += counter(model["steps"])
        for key, value in counts(model["tokens"]).items():
            row[key] += value
            row["total"] += value
    return dict(routes=routes, sessions=counter(stats["sessions"]),
                subagents=counter(stats["subagents"]), prompts=counter(stats["prompts"]))


def api(path):
    result = subprocess.check_output(["opencode", "api", "get", "/api/" + path],
                                     timeout=5, stderr=subprocess.DEVNULL)
    return json.loads(result)["data"]


def stats(start, end):
    return summarize(api(f"experimental/session/stats?from={start}&to={end}&tools=none"))


@functools.lru_cache(maxsize=96)
def bucket(start, end, refresh):
    routes = stats(start, end)["routes"]
    return dict(reads={k: v["read"] for k, v in routes.items()},
                detail={k: sum(row[k] for row in routes.values()) for k in USAGE_FIELDS},
                **{k: v["total"] for k, v in routes.items()})


AGENTS = ("hybrid", "local", "scout", "worker", "verifier", "other")
ROUTES = ("local", "astra", "other")
FAILURES = (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError)


def observe():
    """Keep identifiers only in the in-memory sample, never in a snapshot."""
    sessions = api("session/active")
    if not isinstance(sessions, dict):
        raise ValueError("Invalid active sessions")
    recent = {s["id"]: s for s in api("session?limit=100") if isinstance(s, dict) and "id" in s}
    for sid in sessions.keys() - recent.keys():
        if re.fullmatch(r"ses_[A-Za-z0-9_-]+", sid):
            try:
                recent[sid] = api("session/" + sid)
            except FAILURES:
                continue
    sample = {}
    for sid, s in recent.items():
        try:
            if not isinstance(s, dict):
                continue
            agent = s.get("agent")
            usage = counts(s["tokens"])
            times = s.get("time") or {}
            if not isinstance(times, dict):
                continue
            sample[sid] = dict(parent=s.get("parentID"), live=sid in sessions,
                               agent=agent if agent in AGENTS else "other",
                               route=route(s.get("model") or {}), usage=usage,
                               **{k: counter(times.get(k) or 0) for k in ("created","busy","idle")})
        except FAILURES:
            continue
    return sessions, sample


def ranking(sessions, sample):
    rows = [dict(agent=s["agent"], route=s["route"], tokens=sum(s["usage"].values()),
                 **{k: s["usage"][k] for k in FIELDS}) for s in sample.values() if s["live"]]
    rows.sort(key=lambda row: row["tokens"], reverse=True)
    without_reads = sorted(rows, key=lambda row: row["tokens"] - row["read"], reverse=True)
    return dict(count=len(sessions), rows=rows[:12], withoutReads=without_reads[:12])


def restored(item):
    """Rebuild only known aggregate fields, closing work interrupted by restart."""
    agents = []
    for row in item["agents"]:
        if row["agent"] not in AGENTS or row["route"] not in ROUTES:
            raise ValueError("Invalid history")
        agents.append(dict(agent=row["agent"], route=row["route"],
                           **{k: counter(row[k]) for k in ("tokens", "read", "generated")},
                           **{k: counter(row[k]) for k in USAGE_FIELDS if k in row}))
    spans = [[counter(a), counter(b)] for a, b in item["timeline"]]
    if not spans or any(a > b for a, b in spans) or item["start"] > item["end"]:
        raise ValueError("Invalid history timeline")
    return dict(number=counter(item["number"]), start=counter(item["start"]),
                end=counter(item["end"]), status="complete", agents=agents,
                timeline=spans)


class Efforts:
    def __init__(self, path, idle_seconds=20):
        self.path, self.idle = path, idle_seconds
        self.open = {}
        self.previous = {}
        self.missing = {}
        self.last = None
        self.saved = None
        try:
            records = json.loads(path.read_text())
        except (OSError, ValueError):
            records = []
        self.items = []
        if isinstance(records, list):
            for item in records[:100]:
                try:
                    self.items.append(restored(item))
                except (ValueError, KeyError, TypeError):
                    continue
        self.number = max((x["number"] for x in self.items), default=0)

    def save(self):
        data = json.dumps(self.items)
        if data == self.saved and self.path.exists():
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", delete=False) as f:
            try:
                f.write(data)
                f.close()
                os.replace(f.name, self.path)
            finally:
                Path(f.name).unlink(missing_ok=True)
        self.saved = data

    def record(self, start, end, root, row, delta):
        item = self.open.get(root)
        if item and start - item["end"] >= self.idle * 1000:
            item["status"] = "complete"
            item = None
        if not item:
            self.number += 1
            item = dict(number=self.number, start=start, end=end, agents=[], timeline=[])
            self.open[root] = item
            self.items.insert(0, item)
        spans = item["timeline"]
        if not spans or start > spans[-1][1]:
            spans.append([start, end])
        else:
            spans[-1][1] = max(spans[-1][1], end)
        item["end"] = max(item["end"], end)
        for agent in item["agents"]:
            if (agent["agent"], agent["route"]) == (row["agent"], row["route"]):
                break
        else:
            agent = dict(agent=row["agent"], route=row["route"], tokens=0, generated=0,
                         **dict.fromkeys(FIELDS, 0))
            item["agents"].append(agent)
        agent["tokens"] += sum(delta.values())
        for key in FIELDS:
            agent[key] += delta[key]
        agent["generated"] += delta["output"] + delta["reasoning"]

    def update(self, now, sample):
        # Work from intervals, not poll order: a child may start before its parent stops.
        events = []
        # A transient lookup failure must not reset the baseline or imply activity.
        self.missing = {sid: pair for sid, pair in self.missing.items()
                        if now - pair[0] < self.idle * 1000}
        for sid in self.previous.keys() - sample.keys():
            self.missing[sid] = (self.last, self.previous[sid])
        for sid, row in sample.items():
            prior, old = self.missing.pop(sid, (self.last, self.previous.get(sid)))
            new = self.last is not None and row["created"] >= self.last
            base = old["usage"] if old else (dict.fromkeys(FIELDS, 0) if new else row["usage"])
            delta = {k: max(0, row["usage"][k] - base[k]) for k in FIELDS}
            continuing = old and old["live"]
            if not (row["live"] or continuing or any(delta.values()) or
                    (self.last is not None and row["busy"] > self.last)):
                continue
            root = sid
            seen = set()
            while root in sample and root not in seen:
                seen.add(root)
                parent = sample[root]["parent"]
                if not isinstance(parent, str) or not parent:
                    break
                root = parent
            start = min(now, max(prior if prior is not None else now, row["busy"]))
            end = now if row["live"] else max(start, min(now, row["idle"] or now))
            events.append((start, end, root, row, delta))
        for event in sorted(events, key=lambda e: e[0]):
            self.record(*event)
        for root, item in list(self.open.items()):
            if now - item["end"] >= self.idle * 1000:
                item["status"] = "complete"
                del self.open[root]
            else:
                item["status"] = "active" if item["end"] == now else "pending"
        self.items = self.items[:100]
        self.previous, self.last = sample, now


def monitor(server, history, stop):
    while not stop.is_set():
        active, available = None, False
        try:
            sessions, sample = observe()
            active = ranking(sessions, sample)
            history.update(int(time.time() * 1000), sample)
            history.save()
            available = True
        except FAILURES:
            pass
        # Publish a detached copy so HTTP requests never see partially updated rows.
        server.activity = active, dict(available=available, idleSeconds=history.idle,
                                       items=json.loads(json.dumps(history.items)))
        stop.wait(5)


def batches(paths):
    result = []
    for path in paths:
        try:
            data = json.loads((path / "astra-report.json").read_text())["metrics"]
            values = {k: data[k] for k in ("items", "accepted", "escalated", "attempts")}
            if not all(type(n) is int and n >= 0 for n in values.values()):
                raise ValueError
            result.append(values)
        except (OSError, KeyError, TypeError, ValueError):
            result.append(None)
    return result


@functools.lru_cache(maxsize=3)
def chart(period, refresh):
    now = int(time.time() * 1000)
    width, size = {"hour": (300000, 12), "day": (3600000, 24),
                   "week": (86400000, 7)}[period]
    start = now - width * size
    bars = []
    left = start
    while left < now:
        right = min(now, (left // width + 1) * width)
        # Cache closed, aligned intervals; periodically pick up delayed accounting.
        bars.append(dict(start=left, end=right, **bucket(left, right, now // 300000)))
        left = right
    return bars


@functools.lru_cache(maxsize=3)
def snapshot(period, paths, second):
    now = int(time.time() * 1000)
    result = stats(now - {"hour": 3600000, "day": 86400000, "week": 604800000}[period], now)
    minute = stats(now - 60000, now)["routes"]
    generated = {key: row["output"] + row["reasoning"] for key, row in minute.items()}
    return dict(**result, bars=chart(period, second // 15), generated=generated,
                generationDetail={key: {k: row[k] for k in ("output", "reasoning")}
                                  for key, row in minute.items()},
                batches=batches(paths), now=now)


def basalt_snapshot(data):
    """Rebuild the public snapshot; never forward arbitrary server fields."""
    def number(n, limit=None):
        if type(n) not in (int, float) or not math.isfinite(n) or n < 0 or (limit and n > limit):
            raise ValueError
        return n

    live = data["live"]
    state = live["state"]
    if state not in ("generating", "reading", "loading", "idle", "asleep", "unloaded"):
        raise ValueError
    # Basalt supplies a combined, newest-first history for multiple loaded models.
    rows = data["loaded_requests"] if "loaded_requests" in data else data["requests"]
    if not isinstance(rows, list):
        raise ValueError
    recent = []
    for row in rows[:12]:
        item = dict(time=number(row["time"]), duration_s=number(row["duration_s"]),
                    prompt_tokens=counter(row["prompt_tokens"]), output_tokens=counter(row["output_tokens"]))
        for key in ("slot", "reused", "drafts_offered", "drafts_accepted"):
            item[key] = None if row[key] is None else counter(row[key])
        for key in ("decode_tok_s", "ttft_s", "draft_len"):
            item[key] = None if row[key] is None else number(row[key])
        for key in ("hit_rate", "pcie_share", "ssd_share"):
            item[key] = None if row[key] is None else number(row[key], 1)
        recent.append(item)
    generation = live["tok_s"]
    prefill = live.get("prefill_tok_s_mean")
    return dict(state=state, sampled_at=time.time(),
                tok_s=0.0 if generation is None else number(generation),
                prefill_tok_s=0.0 if prefill is None else number(prefill),
                active=counter(live["slots"]["active"]), queued=counter(live["queued"]),
                recent=recent)


class Basalt:
    def __init__(self, host, port, api_key=""):
        self.host, self.port = host, port
        self.headers = {"Accept": "application/json"}
        if api_key:
            self.headers["Authorization"] = "Bearer " + api_key
        self.lock = threading.Lock()
        self.expires = 0

    def read(self):
        if not self.host:
            return 200, {"state": "disabled"}
        with self.lock:
            if time.monotonic() < self.expires:
                return self.cached
            try:
                with closing(http.client.HTTPConnection(self.host, self.port, timeout=3)) as conn:
                    conn.request("GET", "/metrics", headers=self.headers)
                    response = conn.getresponse()
                    if response.status != 200:
                        raise ValueError
                    body = response.read(BASALT_BODY_LIMIT + 1)
                if len(body) > BASALT_BODY_LIMIT:
                    raise ValueError
                self.cached = 200, basalt_snapshot(json.loads(body))
            except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError,
                    OverflowError, RecursionError):
                self.cached = 503, dict(state="unavailable", tok_s=None, recent=[])
            self.expires = time.monotonic() + 0.5
            return self.cached


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}",
                                            f"localhost:{self.server.server_port}"):
            return self.send_error(403)
        code = 200
        if self.path == "/":
            content = Path(__file__).with_name("index.html").read_bytes()
            mime = "text/html; charset=utf-8"
        elif self.path == "/basalt":
            mime = "application/json"
            code, data = self.server.basalt.read()
            content = json.dumps(data).encode()
        elif self.path in ("/hour", "/day", "/week"):
            mime = "application/json"
            try:
                with POLL_LOCK:
                    data = snapshot(self.path[1:], self.server.paths, int(time.time()))
                active, efforts = self.server.activity
                content = json.dumps(dict(data, active=active, efforts=efforts)).encode()
            except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
                code, content = 503, b'{"error":"OpenCode stats unavailable"}'
        else:
            return self.send_error(404)
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", action="append", type=Path, default=[])
    args = settings(parser)
    LOCAL_PROVIDERS, ASTRA_MODEL = args.local_providers, args.astra_model
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.paths = tuple(args.batch)
        # Keep the optional metrics credential out of child CLI environments.
        server.basalt = Basalt(args.basalt_host, args.basalt_port,
                               os.environ.pop("HYBRIDEYE_BASALT_API_KEY", ""))
        path = Path.home() / ".local/state/HybridEye" / f"efforts-{server.server_port}.json"
        history = Efforts(path, args.idle_seconds)
        server.activity = None, dict(available=False, idleSeconds=history.idle, items=history.items.copy())
        stop = threading.Event()
        threading.Thread(target=monitor, args=(server, history, stop), daemon=True).start()
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        finally:
            stop.set()
