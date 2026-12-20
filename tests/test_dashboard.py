"""Unit tests for dashboard (route, counts, bucket cache, summarize, batches).

The summarize(stats) contract under test:
    stats = {
        'models': [{'model': {'providerID': str, 'id': str, 'variant': str},
                    'steps': int,
                    'tokens': {'input': int, 'output': int, 'reasoning': int,
                               'cache': {'read': int, 'write': int}}}],
        'sessions': int, 'subagents': int, 'prompts': int,
    }

    summarize(stats) -> {
        'routes': {
            'astra': {'input', 'output', 'reasoning', 'read', 'write',
                      'total', 'steps'},
            'local': {...},
            'other': {...},
        },
        'sessions': int, 'subagents': int, 'prompts': int,
    }

Routing rules: openai/gpt-6.3-astra -> astra; providers basalt and lmstudio -> local;
everything else -> other. All five token fields are summed per route,
variants are combined, and total is the sum of the five token fields.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Keep direct execution working from outside the repository.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dashboard  # noqa: E402
from dashboard import batches, bucket, counts, route, summarize  # noqa: E402

ROUTE_KEYS = {'input', 'output', 'reasoning', 'read', 'write', 'total', 'steps'}
TOKEN_FIELDS = ('input', 'output', 'reasoning', 'read', 'write')
# Keys that must never surface in the summary (input-only bookkeeping fields).
FORBIDDEN_KEYS = {'model', 'providerID', 'provider', 'variant', 'cache',
                  'tokens', 'id'}


def make_entry(provider_id, model_id, variant, steps, tokens):
    """Synthetic stats entry. tokens is (input, output, reasoning, read, write)."""
    return {
        'model': {'providerID': provider_id, 'id': model_id, 'variant': variant},
        'steps': steps,
        'tokens': {
            'input': tokens[0],
            'output': tokens[1],
            'reasoning': tokens[2],
            'cache': {'read': tokens[3], 'write': tokens[4]},
        },
    }


def make_stats(models, sessions=0, subagents=0, prompts=0):
    return {'models': models, 'sessions': sessions,
            'subagents': subagents, 'prompts': prompts}


class SummarizeRouting(unittest.TestCase):
    def test_routes_sums_variants_and_passthrough(self):
        stats = make_stats([
            # Astra: two variants of the same model must be combined.
            make_entry('openai', 'gpt-6.3-astra', 'medium', 2,
                       (100, 50, 20, 30, 10)),
            make_entry('openai', 'gpt-6.3-astra', 'high', 1,
                       (40, 10, 5, 0, 5)),
            # Local: any lmstudio model routes to local.
            make_entry('lmstudio', 'qwen4-35b-a3b', 'none', 3,
                       (200, 80, 0, 60, 0)),
            # Other: non-astra provider.
            make_entry('anthropic', 'claude-sonnet-4.5', '', 1,
                       (7, 8, 0, 0, 0)),
            # Other: openai provider but not the Astra model id.
            make_entry('openai', 'gpt-5', 'low', 1,
                       (1, 2, 0, 0, 0)),
        ], sessions=5, subagents=2, prompts=11)

        result = summarize(stats)

        self.assertEqual(set(result), {'routes', 'sessions', 'subagents', 'prompts'})
        self.assertEqual(result['sessions'], 5)
        self.assertEqual(result['subagents'], 2)
        self.assertEqual(result['prompts'], 11)

        self.assertEqual(set(result['routes']), {'astra', 'local', 'other'})

        astra = result['routes']['astra']
        self.assertEqual(astra['input'], 140)   # 100 + 40
        self.assertEqual(astra['output'], 60)   # 50 + 10
        self.assertEqual(astra['reasoning'], 25)  # 20 + 5
        self.assertEqual(astra['read'], 30)     # 30 + 0
        self.assertEqual(astra['write'], 15)    # 10 + 5
        self.assertEqual(astra['steps'], 3)     # 2 + 1
        self.assertEqual(astra['total'], 140 + 60 + 25 + 30 + 15)

        local = result['routes']['local']
        self.assertEqual(local['input'], 200)
        self.assertEqual(local['output'], 80)
        self.assertEqual(local['reasoning'], 0)
        self.assertEqual(local['read'], 60)
        self.assertEqual(local['write'], 0)
        self.assertEqual(local['steps'], 3)
        self.assertEqual(local['total'], 200 + 80 + 0 + 60 + 0)

        other = result['routes']['other']
        self.assertEqual(other['input'], 8)     # 7 + 1
        self.assertEqual(other['output'], 10)   # 8 + 2
        self.assertEqual(other['reasoning'], 0)
        self.assertEqual(other['read'], 0)
        self.assertEqual(other['write'], 0)
        self.assertEqual(other['steps'], 2)     # 1 + 1
        self.assertEqual(other['total'], 8 + 10 + 0 + 0 + 0)

    def test_total_equals_sum_of_five_token_fields_for_every_route(self):
        stats = make_stats([
            make_entry('openai', 'gpt-6.3-astra', 'medium', 1,
                       (11, 22, 33, 44, 55)),
            make_entry('lmstudio', 'qwen4-35b-a3b', 'high', 2,
                       (1, 2, 3, 4, 5)),
            make_entry('ollama', 'llama-7', 'none', 1,
                       (6, 7, 8, 9, 10)),
        ])

        result = summarize(stats)
        for name, route in result['routes'].items():
            with self.subTest(route=name):
                self.assertEqual(route['total'],
                                 sum(route[field] for field in TOKEN_FIELDS))

    def test_zero_models(self):
        result = summarize(make_stats([], sessions=0, subagents=0, prompts=0))

        self.assertEqual(set(result), {'routes', 'sessions', 'subagents', 'prompts'})
        self.assertEqual(result['sessions'], 0)
        self.assertEqual(result['subagents'], 0)
        self.assertEqual(result['prompts'], 0)
        self.assertEqual(set(result['routes']), {'astra', 'local', 'other'})
        for name, route in result['routes'].items():
            with self.subTest(route=name):
                self.assertEqual(set(route), ROUTE_KEYS)
                for field in ROUTE_KEYS:
                    self.assertEqual(route[field], 0)

    def test_no_leakage_of_extraneous_fields(self):
        stats = make_stats([
            make_entry('openai', 'gpt-6.3-astra', 'medium', 1,
                       (1, 2, 3, 4, 5)),
            make_entry('lmstudio', 'qwen4-35b-a3b', 'none', 1,
                       (6, 7, 8, 9, 10)),
        ], sessions=3, subagents=1, prompts=4)

        result = summarize(stats)

        self.assertEqual(set(result['routes']), {'astra', 'local', 'other'})
        for name, route in result['routes'].items():
            with self.subTest(route=name):
                # Exactly the documented keys, nothing else.
                self.assertEqual(set(route), ROUTE_KEYS)

        def walk(node, path=''):
            if isinstance(node, dict):
                for key, value in node.items():
                    self.assertNotIn(key, FORBIDDEN_KEYS,
                                     f'leaked key {key!r} at {path}')
                    walk(value, f'{path}/{key}')

        walk(result)


class BatchReports(unittest.TestCase):
    def test_incomplete_and_completed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            self.assertEqual(batches([path]), [None])
            report = path / 'astra-report.json'
            report.write_text('{')
            self.assertEqual(batches([path]), [None])
            counts = dict(items=20, attempts=23, accepted=19, escalated=1)
            report.write_text(json.dumps(dict(metrics=counts, exceptions=['private'])))
            self.assertEqual(batches([path]), [counts])


class RouteContract(unittest.TestCase):
    """route() maps model descriptors to buckets and rejects bad input."""

    def test_basalt_is_local_by_provider_not_model_name(self):
        self.assertEqual(route({'providerID': 'basalt', 'id': 'qwen4'}), 'local')
        self.assertEqual(route({'providerID': 'remote', 'id': 'qwen4'}), 'other')

    def test_lmstudio_is_local_even_with_astra_model_id(self):
        # Provider takes precedence over the Astra model id.
        self.assertEqual(route({'providerID': 'lmstudio', 'id': 'gpt-6.3-astra'}),
                         'local')

    def test_bad_model_raises_value_error(self):
        with self.assertRaises(ValueError):
            route('bad')


class CountsContract(unittest.TestCase):
    """counts() must reject negative token values."""

    def test_negative_values_rejected_with_value_error(self):
        base = {'input': 1, 'output': 2, 'reasoning': 3,
                'cache': {'read': 4, 'write': 5}}
        for field in ('input', 'output', 'reasoning'):
            with self.subTest(field=field):
                bad = dict(base, **{field: -1})
                with self.assertRaises(ValueError):
                    counts(bad)
        for field in ('read', 'write'):
            with self.subTest(field=field):
                bad = dict(base, cache=dict(base['cache'], **{field: -1}))
                with self.assertRaises(ValueError):
                    counts(bad)


class BucketCache(unittest.TestCase):
    """bucket(start, end, refresh) caches per (start, end, refresh) key."""

    ROUTES = {'astra': dict(total=10, read=8, input=2, output=0, reasoning=0, write=0),
              'local': dict(total=20, read=1, input=10, output=5, reasoning=3, write=1),
              'other': dict(total=30, read=0, input=20, output=5, reasoning=1, write=4)}

    def setUp(self):
        bucket.cache_clear()

    def tearDown(self):
        bucket.cache_clear()

    def test_same_arguments_reuse_cached_result(self):
        with mock.patch.object(dashboard, 'stats',
                               return_value={'routes': self.ROUTES}) as fake:
            first = bucket(1000, 2000, 0)
            second = bucket(1000, 2000, 0)
        self.assertEqual(first, {'astra': 10, 'local': 20, 'other': 30,
                                 'detail': dict(input=32, output=10, reasoning=4, write=5),
                                 'reads': {'astra': 8, 'local': 1, 'other': 0}})
        self.assertEqual(second, first)
        # Identical key: the underlying fetch happens only once.
        self.assertEqual(fake.call_count, 1)
        self.assertEqual(bucket.cache_info().hits, 1)
        self.assertEqual(bucket.cache_info().misses, 1)

    def test_changed_refresh_expires_cache_entry(self):
        with mock.patch.object(dashboard, 'stats',
                               return_value={'routes': self.ROUTES}) as fake:
            bucket(1000, 2000, 0)
            # A new refresh epoch is a distinct cache key: re-fetch, not reuse.
            bucket(1000, 2000, 1)
            bucket(1000, 2000, 1)  # same key as previous call: cache hit
        self.assertEqual(fake.call_count, 2)
        self.assertEqual(bucket.cache_info().hits, 1)
        self.assertEqual(bucket.cache_info().misses, 2)


if __name__ == '__main__':
    unittest.main()
