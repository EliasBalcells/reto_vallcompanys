import threading
import time
import unittest

from common import brain_cache
from common.brain_cache import cached_brain_api


class Counter:
    """A Brain helper that counts calls and can be slow or failing."""

    def __init__(self, delay=0.0, fail_first=0):
        self.calls = 0
        self.delay = delay
        self.fail_first = fail_first
        self._lock = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self._lock:
            self.calls += 1
            number = self.calls
        time.sleep(self.delay)
        if number <= self.fail_first:
            raise RuntimeError("brain down")
        return {"value": number, "args": list(args), "items": [1, 2]}


def api(read, write=None, ttl=30.0):
    raw = {"read": read}
    if write is not None:
        raw["write"] = write
    return cached_brain_api(raw, reads=("read",), writes=("write",) if write else (), ttl=ttl, enabled=True)


class CacheTests(unittest.TestCase):
    def setUp(self):
        brain_cache.clear()

    def test_second_read_is_cached_and_results_are_independent(self):
        read = Counter()
        wrapped = api(read)
        first = wrapped["read"]("0001")
        first["items"].append(99)  # a caller mutating its copy must not leak
        second = wrapped["read"]("0001")
        self.assertEqual(read.calls, 1)
        self.assertEqual(second["items"], [1, 2])

    def test_different_arguments_are_different_entries(self):
        read = Counter()
        wrapped = api(read)
        wrapped["read"]("0001")
        wrapped["read"]("0002")
        wrapped["read"](limit=5)
        wrapped["read"](limit=10)
        self.assertEqual(read.calls, 4)

    def test_entries_expire(self):
        read = Counter()
        wrapped = api(read, ttl=0.05)
        wrapped["read"]()
        time.sleep(0.08)
        wrapped["read"]()
        self.assertEqual(read.calls, 2)

    def test_a_write_clears_the_cache(self):
        read, write = Counter(), Counter()
        wrapped = api(read, write)
        wrapped["read"]()
        wrapped["write"]()
        wrapped["read"]()
        self.assertEqual(read.calls, 2)

    def test_a_failing_write_still_clears_the_cache(self):
        read, write = Counter(), Counter(fail_first=1)
        wrapped = api(read, write)
        wrapped["read"]()
        with self.assertRaises(RuntimeError):
            wrapped["write"]()
        wrapped["read"]()
        self.assertEqual(read.calls, 2)

    def test_errors_are_not_cached(self):
        read = Counter(fail_first=1)
        wrapped = api(read)
        with self.assertRaises(RuntimeError):
            wrapped["read"]()
        self.assertEqual(wrapped["read"]()["value"], 2)

    def test_two_backends_do_not_share_entries(self):
        first, second = Counter(), Counter()
        self.assertEqual(api(first)["read"]()["value"], 1)
        self.assertEqual(api(second)["read"]()["value"], 1)
        self.assertEqual((first.calls, second.calls), (1, 1))

    def test_unhashable_arguments_skip_the_cache(self):
        read = Counter()
        wrapped = api(read)
        wrapped["read"]([1])
        wrapped["read"]([1])
        self.assertEqual(read.calls, 2)

    def test_disabled_returns_the_original_dict(self):
        raw = {"read": Counter()}
        self.assertIs(cached_brain_api(raw, reads=("read",), enabled=False), raw)
        self.assertEqual(cached_brain_api("not a dict", reads=("read",), enabled=True), "not a dict")

    def test_the_wrapper_is_still_a_dict_with_the_same_keys(self):
        raw = {"read": Counter(), "other": Counter()}
        wrapped = cached_brain_api(raw, reads=("read",), enabled=True)
        self.assertIsInstance(wrapped, dict)
        self.assertEqual(set(wrapped), {"read", "other"})
        self.assertIs(wrapped["other"], raw["other"])


class PrefetchTests(unittest.TestCase):
    def setUp(self):
        brain_cache.clear()

    def test_prefetch_runs_in_the_background_and_is_shared(self):
        read = Counter(delay=0.2)
        wrapped = api(read)
        started = time.monotonic()
        wrapped.prefetch("read", "0001")
        self.assertLess(time.monotonic() - started, 0.1)  # did not wait
        result = wrapped["read"]("0001")  # joins the in-flight request
        self.assertEqual(read.calls, 1)
        self.assertEqual(result["value"], 1)

    def test_prefetch_overlaps_slow_requests(self):
        reads = [Counter(delay=0.3) for _ in range(4)]
        raw = {f"r{i}": reads[i] for i in range(4)}
        wrapped = cached_brain_api(raw, reads=tuple(raw), enabled=True)
        started = time.monotonic()
        for name in raw:
            wrapped.prefetch(name)
        for name in raw:
            wrapped[name]()
        self.assertLess(time.monotonic() - started, 0.8)  # sequential would be 1.2 s

    def test_a_failed_prefetch_is_retried_by_the_caller(self):
        read = Counter(fail_first=1)
        wrapped = api(read)
        wrapped.prefetch("read")
        time.sleep(0.1)
        self.assertEqual(wrapped["read"]()["value"], 2)

    def test_prefetching_an_unknown_helper_is_ignored(self):
        api(Counter()).prefetch("missing", "x")

    def test_prefetch_of_the_same_call_is_not_repeated(self):
        read = Counter(delay=0.05)
        wrapped = api(read)
        wrapped.prefetch("read")
        wrapped.prefetch("read")
        wrapped["read"]()
        self.assertEqual(read.calls, 1)


if __name__ == "__main__":
    unittest.main()
