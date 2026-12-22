import http.client
import json
import threading
import unittest
from unittest.mock import patch

import dashboard as app
import ensure


def metrics():
    row = dict(time=100, slot=0, prompt_tokens=96, reused=89, output_tokens=1720,
               decode_tok_s=119.6, duration_s=15.2, ttft_s=0.11, drafts_offered=640,
               drafts_accepted=418, draft_len=2.9, hit_rate=0.897, pcie_share=0, ssd_share=None)
    return dict(sampled_at=120.5, state="generating", tok_s=412.6, prefill_tok_s=0.0,
                active=3, queued=1, recent=[row])


def native(**live):
    return dict(live={"state": "generating", "tok_s": 412.6, "prefill_tok_s_mean": None,
                      "slots": {"active": 3}, "queued": 1, "queue": [{"prompt": "private"}], **live},
                requests=[dict(metrics()["recent"][0], id="private", path="private")],
                engine={"model": "private"}, sampled_at=1)


class Server(unittest.TestCase):
    def setUp(self):
        self.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.server.paths = ()
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(app.snapshot.cache_clear)

    def get(self, path, **headers):
        client = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        self.addCleanup(client.close)
        client.request("GET", path, headers=headers)
        return client.getresponse().status

    def test_access(self):
        with patch.object(app, "api") as api:
            self.assertTrue(ensure.running(self.server.server_port))
            self.assertEqual(self.get("/hour", Host="example.com"), 403)
            self.assertEqual(self.get("/unknown"), 404)
            self.assertEqual(self.get("/"), 200)
            api.assert_not_called()

    def test_basalt_route(self):
        self.server.basalt = app.Basalt("metrics.test", 1235)
        # Stub the collector, not the dashboard HTTP client.
        with patch.object(self.server.basalt, "read", return_value=(200, metrics())) as read:
            self.assertEqual(self.get("/basalt", Host="example.com"), 403)
            self.assertEqual(self.get("/basalt?host=example.com"), 404)
            read.assert_not_called()
            client = http.client.HTTPConnection(*self.server.server_address, timeout=2)
            self.addCleanup(client.close)
            client.request("GET", "/basalt")
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(json.load(response), metrics())
            read.return_value = (503, dict(state="unavailable", tok_s=None, recent=[]))
            self.assertEqual(self.get("/basalt"), 503)

    def test_bad_model(self):
        with patch.object(app, "api", return_value={"models": [{"model": "invalid"}]}):
            self.assertEqual(self.get("/hour"), 503)

    def test_efforts_are_added_without_mutating_cached_stats(self):
        self.server.activity = None, dict(available=True, idleSeconds=20, items=[])
        data = {"sessions": 3}
        with patch.object(app, "snapshot", return_value=data):
            client = http.client.HTTPConnection(*self.server.server_address, timeout=2)
            self.addCleanup(client.close)
            client.request("GET", "/hour")
            response = json.load(client.getresponse())
        self.assertEqual(response["efforts"], self.server.activity[1])
        self.assertEqual(data, {"sessions": 3})

    def test_meter(self):
        sample = {"routes": {"local": {"output": 15, "reasoning": 4, "input": 500}}}
        with patch.object(app, "stats", return_value=sample) as stats, patch.object(app, "chart"):
            data = app.snapshot("hour", (), 1)
            self.assertEqual(data["generated"], {"local": 19})
            self.assertEqual(data["generationDetail"], {"local": {"output": 15, "reasoning": 4}})
            stats.assert_called_with(data["now"] - 60000, data["now"])

    def test_top_sessions(self):
        sessions = {f"ses_{n}": {} for n in range(15)}
        rows = [dict(id=sid, tokens=dict(input=i, output=0, reasoning=0,
                     cache=dict(read=100 if i == 0 else 0, write=0))) for i, sid in enumerate(sessions)]
        with patch.object(app, "api", side_effect=[sessions, rows]):
            result = app.ranking(*app.observe())
            self.assertEqual(result["count"], 15)
            self.assertEqual(result["rows"][0]["tokens"], 100)
            self.assertEqual(result["rows"][0]["read"], 100)
            self.assertEqual(result["withoutReads"][0],
                             dict(agent="other", route="other", tokens=14, input=14,
                                  output=0, reasoning=0, read=0, write=0))
            self.assertEqual([r["tokens"] for r in result["withoutReads"]], list(range(14, 2, -1)))


class BasaltTests(unittest.TestCase):
    def setUp(self):
        clock = patch("dashboard.time.time", return_value=120.5)
        clock.start()
        self.addCleanup(clock.stop)

    def test_allowlist_and_healthy_states(self):
        data = native()
        del data["live"]["prefill_tok_s_mean"]
        self.assertEqual(app.basalt_snapshot(data), metrics())
        nullable = metrics()
        for key in ("slot", "reused", "decode_tok_s", "ttft_s", "drafts_offered",
                    "drafts_accepted", "draft_len", "hit_rate", "pcie_share", "ssd_share"):
            nullable["recent"][0][key] = None
        data["requests"] = nullable["recent"]
        self.assertEqual(app.basalt_snapshot(data), nullable)
        for state in ("reading", "loading", "idle", "asleep", "unloaded"):
            rate = 900 if state == "reading" else None
            data = native(state=state, tok_s=None, prefill_tok_s_mean=rate)
            data["requests"] = []
            sample = dict(metrics(), state=state, recent=[], tok_s=0, prefill_tok_s=rate or 0)
            self.assertEqual(app.basalt_snapshot(data), sample)

    def test_combined_history(self):
        data = native()
        data["loaded_requests"] = [dict(data["requests"][0], time=i, model="private")
                                   for i in range(20, 0, -1)]
        result = app.basalt_snapshot(data)
        self.assertEqual([r["time"] for r in result["recent"]], list(range(20, 8, -1)))
        self.assertNotIn("private", json.dumps(result))

    @patch("dashboard.http.client.HTTPConnection")
    def test_authenticated_large_native_response(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(dict(native(), history="x" * 90000)).encode()
        collector = app.Basalt("metrics.test", 1235, "test-key")
        self.assertEqual(collector.read(), (200, metrics()))
        connection.return_value.request.assert_called_once_with(
            "GET", "/metrics", headers={"Accept": "application/json", "Authorization": "Bearer test-key"})
        response.read.assert_called_once_with(app.BASALT_BODY_LIMIT + 1)

    @patch("dashboard.http.client.HTTPConnection")
    def test_cache_and_recovery(self, connection):
        collector = app.Basalt("metrics.test", 1235)
        response = connection.return_value.getresponse.return_value
        response.status = 503
        with patch("dashboard.time.monotonic", return_value=10) as clock:
            self.assertEqual(collector.read(), (503, dict(state="unavailable", tok_s=None, recent=[])))
            connection.assert_called_once_with("metrics.test", 1235, timeout=3)
            connection.return_value.request.assert_called_once_with(
                "GET", "/metrics", headers={"Accept": "application/json"})
            response.status = 200
            response.read.return_value = json.dumps(native()).encode()
            self.assertEqual(collector.read()[0], 503)
            clock.return_value += 0.5
            self.assertEqual(collector.read(), (200, metrics()))
            self.assertEqual(collector.read(), (200, metrics()))
            self.assertEqual(connection.call_count, 2)

    @patch("dashboard.http.client.HTTPConnection")
    def test_invalid_or_unreachable_metrics(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        for field in ("slots", "queued", "tok_s"):
            data = native()
            del data["live"][field]
            response.read.return_value = json.dumps(data).encode()
            self.assertEqual(app.Basalt("metrics.test", 1235).read()[0], 503)
        for body in (b"not JSON", b" " * (app.BASALT_BODY_LIMIT + 1), b"{}", b"null",
                     json.dumps(metrics()), json.dumps(native(state="secret")),
                     json.dumps(dict(native(), loaded_requests=None)), json.dumps(dict(native(), requests=[42])),
                     json.dumps(native(slots={"active": True})), json.dumps(native(tok_s=False)),
                     json.dumps(native(tok_s=float("nan"))), json.dumps(dict(native(), requests={})),
                     json.dumps(dict(native(), requests=[dict(metrics()["recent"][0], hit_rate=2)]))):
            response.read.return_value = body
            self.assertEqual(app.Basalt("metrics.test", 1235).read()[0], 503)
        response.read.side_effect = TimeoutError("private")
        self.assertEqual(app.Basalt("metrics.test", 1235).read(),
                         (503, dict(state="unavailable", tok_s=None, recent=[])))
        connection.side_effect = http.client.InvalidURL("private")
        self.assertEqual(app.Basalt("metrics.test", 1235).read(),
                         (503, dict(state="unavailable", tok_s=None, recent=[])))
