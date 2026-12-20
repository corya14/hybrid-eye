import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dashboard as app


def row(live, amount, parent=None, busy=0, idle=0, created=0):
    return dict(parent=parent, live=live, created=created, busy=busy, idle=idle,
                agent="worker" if parent else "hybrid", route="local" if parent else "astra",
                usage=dict(input=amount, output=amount, reasoning=amount, read=amount, write=amount))


class Tracking(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.history = app.Efforts(Path(tmp.name) / "history.json")

    def test_gap_exact_boundary_and_no_lifetime_backfill(self):
        h = self.history
        h.update(1000, {"root": row(True, 90)})
        h.update(6000, {"root": row(False, 92, idle=5000)})
        item = h.items[0]
        self.assertEqual((item["status"], item["end"]), ("pending", 5000))
        h.update(26000, {"root": row(True, 93, busy=24999)})
        self.assertEqual(item["timeline"], [[1000, 5000], [24999, 26000]])
        self.assertEqual(item["agents"][0]["tokens"], 15)
        h.update(30000, {"root": row(False, 93, idle=28000)})
        h.update(49000, {"root": row(True, 94, busy=48000)})
        self.assertEqual(item["status"], "complete")
        self.assertEqual(len(h.items), 2)
        self.assertEqual(h.items[0]["agents"][0]["tokens"], 5)

    def test_overlapping_families_and_nested_child(self):
        h = self.history
        h.update(1000, {"a": row(True, 1), "b": row(True, 10)})
        h.update(6000, {"a": row(False, 2, idle=3000), "b": row(True, 12),
                        "c": row(False, 5, "a", 2000, 4000, 2000),
                        "d": row(True, 7, "c", 3500, created=3500)})
        b, a = h.items
        self.assertEqual(a["timeline"], [[1000, 6000]])
        self.assertEqual(b["agents"][0]["tokens"], 10)
        self.assertEqual(a["agents"][1], dict(agent="worker", route="local", tokens=60,
                                              input=12, output=12, reasoning=12, write=12,
                                              read=12, generated=24))
        h.update(26000, {})
        self.assertEqual([x["status"] for x in h.items], ["complete", "complete"])
        self.assertEqual(a["end"], 6000)

    def test_short_task_and_custom_timeout(self):
        h = app.Efforts(self.history.path, 8)
        h.update(1000, {})
        h.update(6000, {"s": row(False, 3, busy=2000, idle=4000, created=1500)})
        self.assertEqual(h.items[0]["timeline"], [[2000, 4000]])
        h.update(12000, {})
        self.assertEqual(h.items[0]["status"], "complete")

    def test_detail_round_trip_and_legacy_history(self):
        h = self.history
        h.update(1000, {"s": row(True, 10)})
        current = row(True, 10)
        current["usage"].update(input=15, output=14, reasoning=13, read=12, write=11)
        h.update(2000, {"s": current})
        h.save()
        item = app.Efforts(h.path).items[0]
        agent = item["agents"][0]
        self.assertEqual(agent, dict(agent="hybrid", route="astra", tokens=15, generated=7,
                                     input=5, output=4, reasoning=3, read=2, write=1))
        legacy = dict(agent="hybrid", route="astra", tokens=15, generated=7, read=2)
        item["agents"] = [dict(legacy, title="private")]
        self.assertEqual(app.restored(item)["agents"], [legacy])

    def test_lookup_gap_and_partial_history_recovery(self):
        h = self.history
        h.update(1000, {"s": row(True, 100)})
        h.update(6000, {})
        h.update(11000, {"s": row(True, 103)})
        self.assertEqual(h.items[0]["agents"][0]["tokens"], 15)
        h.path.write_text(json.dumps([{}, *h.items, None]))
        recovered = app.Efforts(h.path)
        self.assertEqual(len(recovered.items), 1)
        self.assertEqual(recovered.items[0]["agents"][0]["tokens"], 15)

    def test_history_limit_and_counter_reset(self):
        h = self.history
        h.update(1000, {"s": row(True, 10)})
        h.update(2000, {"s": row(True, 1)})
        self.assertEqual(h.items[0]["agents"][0]["tokens"], 0)
        for n in range(1, 105):
            now = 30000 * n
            h.update(now, {"s": row(False, n, busy=now-1000, idle=now-500)})
        self.assertEqual(len(h.items), 100)
        self.assertEqual(h.items[0]["number"], 105)
        self.assertEqual(h.items[-1]["number"], 6)

    def test_private_aggregate_restart(self):
        h = self.history
        s = dict(id="ses_private", agent="secret", title="secret", model={"providerID": "basalt"},
                 tokens=dict(input=1, output=2, reasoning=3, cache=dict(read=4, write=5)))
        with patch.object(app, "api", side_effect=[{"ses_private": {}}, [s]]):
            _, sample = app.observe()
        h.update(1000, sample)
        h.save()
        text = h.path.read_text()
        self.assertNotIn("secret", text)
        self.assertNotIn("ses_private", text)
        # Windows mode bits do not represent access control lists.
        if os.name == "posix":
            self.assertEqual(h.path.stat().st_mode & 0o777, 0o600)
        data = json.loads(text)
        data[0]["title"] = "secret"
        h.path.write_text(json.dumps(data))
        resumed = app.Efforts(h.path)
        self.assertEqual(resumed.items[0]["status"], "complete")
        self.assertNotIn("secret", str(resumed.items))
        resumed.update(2000, sample)
        self.assertEqual(resumed.items[0]["number"], 2)
