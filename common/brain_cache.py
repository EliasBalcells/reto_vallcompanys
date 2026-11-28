"""Short-lived cache and background prefetch for read-only Brain calls.

Brain answers in ~0.4 s per request, and the LLM call takes ~3 s. Prefetching
the data an agent will need while the LLM thinks hides most of that latency,
and the cache avoids repeating the same read on every turn of a conversation.

Writes (create/cancel) clear the cache, so a read never returns data older
than the last change made by this backend.
"""
import copy
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

DEFAULT_TTL_SECONDS = 30.0


def enabled_by_default():
    """On, unless BRAIN_PREFETCH=0 (the test suites of the agents turn it off:
    they assume every read hits the fake Brain at the moment it is needed)."""
    return os.environ.get("BRAIN_PREFETCH", "1") != "0"

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="brain-prefetch")
_LOCK = threading.Lock()
_ENTRIES = {}  # (function, args, kwargs) -> (expires_at, Future)


def clear():
    """Drop every cached entry."""
    with _LOCK:
        _ENTRIES.clear()


def _make_key(fn, args, kwargs):
    key = (fn, args, tuple(sorted(kwargs.items())))
    hash(key)  # unhashable arguments raise TypeError: the caller skips the cache
    return key


def _claim(key, ttl):
    """Return (future, owner). The owner must fill the future."""
    with _LOCK:
        now = time.monotonic()
        entry = _ENTRIES.get(key)
        if entry is not None and entry[0] > now:
            return entry[1], False
        for stale in [k for k, (expires, _) in _ENTRIES.items() if expires <= now]:
            del _ENTRIES[stale]
        future = Future()
        _ENTRIES[key] = (now + ttl, future)
        return future, True


def _evict(key, future):
    with _LOCK:
        entry = _ENTRIES.get(key)
        if entry is not None and entry[1] is future:
            del _ENTRIES[key]


def _fill(future, key, fn, args, kwargs):
    """Run `fn` and publish the result. Returns the value or raises."""
    try:
        value = fn(*args, **kwargs)
    except BaseException as error:
        future.set_exception(error)
        _evict(key, future)  # failures are never cached
        raise
    future.set_result(copy.deepcopy(value))
    return value


def cached_call(fn, ttl, args, kwargs):
    try:
        key = _make_key(fn, args, kwargs)
    except TypeError:
        return fn(*args, **kwargs)

    future, owner = _claim(key, ttl)
    if owner:
        return _fill(future, key, fn, args, kwargs)
    try:
        return copy.deepcopy(future.result())
    except Exception:
        # The shared attempt failed: retry here so the error surfaces as usual.
        return fn(*args, **kwargs)


def prefetch(fn, ttl, args, kwargs):
    """Start `fn` in the background; a later cached call shares its result."""
    try:
        key = _make_key(fn, args, kwargs)
    except TypeError:
        return
    future, owner = _claim(key, ttl)
    if not owner:
        return

    def run():
        try:
            _fill(future, key, fn, args, kwargs)
        except BaseException:
            pass  # the caller that needs the data will retry and see the error

    _POOL.submit(run)


class CachedBrainApi(dict):
    """The usual dict of Brain helpers, with cached reads and prefetch."""

    def __init__(self, raw, ttl):
        super().__init__(raw)
        self._raw = dict(raw)
        self._ttl = ttl

    def prefetch(self, name, *args, **kwargs):
        fn = self._raw.get(name)
        if callable(fn):
            prefetch(fn, self._ttl, args, kwargs)


def cached_brain_api(brain_api, reads, writes=(), ttl=DEFAULT_TTL_SECONDS, enabled=None):
    """Wrap the helpers named in `reads` (cached) and `writes` (clear the cache).

    Returns `brain_api` untouched when disabled or when it is not a dict.
    """
    if enabled is None:
        enabled = enabled_by_default()
    if not enabled or not isinstance(brain_api, dict):
        return brain_api

    api = CachedBrainApi(brain_api, ttl)
    for name in reads:
        fn = brain_api.get(name)
        if callable(fn):
            api[name] = _wrap_read(fn, ttl)
    for name in writes:
        fn = brain_api.get(name)
        if callable(fn):
            api[name] = _wrap_write(fn)
    return api


def _wrap_read(fn, ttl):
    def read(*args, **kwargs):
        return cached_call(fn, ttl, args, kwargs)

    return read


def _wrap_write(fn):
    def write(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            clear()

    return write
