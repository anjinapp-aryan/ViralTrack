"""Thread-safe bounded LRU cache for mapped historical observations only.

Stores strictly validated `ObservationSeries` domain objects (or explicit miss
markers) keyed by `(provider_id, origin_value, content_id, metric, window_days)`
so cross-provider, cross-origin, cross-metric, and cross-window leakage cannot
occur. Raw upstream JSON dictionaries are rejected on write, and no error-caching
method exists because transient failures must never be cached as misses.
"""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from viraltrack.domain import DataOrigin, ObservationSeries

OBSERVATIONS_CACHE_MAX_ENTRIES = 2000
OBSERVATIONS_TTL_SECONDS = 600
OBSERVATIONS_MISS_TTL_SECONDS = 120

CacheKey = tuple[str, str, str, str, int]

__all__ = [
    "OBSERVATIONS_CACHE_MAX_ENTRIES",
    "OBSERVATIONS_MISS_TTL_SECONDS",
    "OBSERVATIONS_TTL_SECONDS",
    "CacheKey",
    "CachedObservation",
    "ObservationCache",
    "make_cache_key",
]


def _validate_positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _validate_non_negative_seconds(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite non-negative number")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{name} must be a finite non-negative number")
    return result


def _normalize_utc(value: datetime | None, name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime or None, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware (UTC)")
    return value.astimezone(timezone.utc)


def make_cache_key(
    provider_id: str,
    origin: str,
    content_id: str,
    metric: str,
    window_days: int,
) -> CacheKey:
    """Build an isolated cache key: (provider_id, origin_value, content_id, metric, window_days)."""
    origin_value = origin.value if isinstance(origin, DataOrigin) else origin
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise ValueError("provider_id must be a non-empty string")
    if not isinstance(origin_value, str) or not origin_value.strip():
        raise ValueError("origin must be a non-empty string")
    if not isinstance(content_id, str) or not content_id.strip():
        raise ValueError("content_id must be a non-empty string")
    if not isinstance(metric, str) or not metric.strip():
        raise ValueError("metric must be a non-empty string")
    _validate_positive_int(window_days, "window_days")
    return (provider_id, origin_value, content_id, metric, window_days)


@dataclass(frozen=True)
class CachedObservation:
    """Immutable cache entry holding either a mapped `ObservationSeries` or a miss marker."""

    series: ObservationSeries | None
    published_at: datetime | None
    fetched_limit: int | None
    truncated: bool
    is_miss: bool
    expires_at: float

    def __post_init__(self) -> None:
        if not isinstance(self.is_miss, bool):
            raise ValueError("is_miss must be a boolean")
        if not isinstance(self.truncated, bool):
            raise ValueError("truncated must be a boolean")
        if isinstance(self.expires_at, bool) or not isinstance(self.expires_at, (int, float)):
            raise ValueError("expires_at must be a finite number")
        if not math.isfinite(self.expires_at):
            raise ValueError("expires_at must be a finite number")
        if self.fetched_limit is not None:
            _validate_positive_int(self.fetched_limit, "fetched_limit")

        if self.is_miss:
            if self.series is not None:
                raise ValueError("miss entry must have series=None")
            if self.published_at is not None:
                raise ValueError("miss entry must have published_at=None")
            if self.truncated:
                raise ValueError("miss entry cannot be truncated")
            if self.fetched_limit is not None:
                raise ValueError("miss entry must have fetched_limit=None")
        else:
            if not isinstance(self.series, ObservationSeries):
                raise TypeError(
                    f"hit entry series must be an ObservationSeries, got {type(self.series).__name__}"
                )
            normalized = _normalize_utc(self.published_at, "published_at")
            object.__setattr__(self, "published_at", normalized)


class ObservationCache:
    """Thread-safe bounded LRU cache with monotonic TTLs for mapped observations.

    Transient provider errors are intentionally never cached; there is no `put_error` API.
    """

    def __init__(
        self,
        *,
        max_entries: int = OBSERVATIONS_CACHE_MAX_ENTRIES,
        hit_ttl_seconds: float = OBSERVATIONS_TTL_SECONDS,
        miss_ttl_seconds: float = OBSERVATIONS_MISS_TTL_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_entries = _validate_positive_int(max_entries, "max_entries")
        self._hit_ttl_seconds = _validate_non_negative_seconds(hit_ttl_seconds, "hit_ttl_seconds")
        self._miss_ttl_seconds = _validate_non_negative_seconds(miss_ttl_seconds, "miss_ttl_seconds")
        self._monotonic = monotonic
        self._entries: OrderedDict[CacheKey, CachedObservation] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def max_entries(self) -> int:
        return self._max_entries

    @property
    def hit_ttl_seconds(self) -> float:
        return self._hit_ttl_seconds

    @property
    def miss_ttl_seconds(self) -> float:
        return self._miss_ttl_seconds

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def get(
        self,
        key: CacheKey,
        *,
        required_limit: int | None = None,
        require_untruncated: bool = False,
    ) -> CachedObservation | None:
        """Return a fresh cache entry, or `None` on miss, expiry, or insufficient truncated limit."""
        if required_limit is not None:
            _validate_positive_int(required_limit, "required_limit")
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= self._monotonic():
                del self._entries[key]
                return None
            if not entry.is_miss and entry.truncated:
                if (
                    require_untruncated
                    or required_limit is None
                    or entry.fetched_limit is None
                    or required_limit > entry.fetched_limit
                ):
                    return None
            self._entries.move_to_end(key)
            return entry

    def put_hit(
        self,
        key: CacheKey,
        *,
        series: ObservationSeries,
        published_at: datetime | None,
        fetched_limit: int | None,
        truncated: bool,
    ) -> None:
        """Store a mapped `ObservationSeries` hit entry. Rejects raw upstream dicts."""
        if not isinstance(series, ObservationSeries):
            raise TypeError(f"series must be an ObservationSeries, got {type(series).__name__}")
        normalized_published_at = _normalize_utc(published_at, "published_at")
        if fetched_limit is not None:
            _validate_positive_int(fetched_limit, "fetched_limit")
        if not isinstance(truncated, bool):
            raise ValueError("truncated must be a boolean")

        with self._lock:
            if self._hit_ttl_seconds <= 0:
                self._entries.pop(key, None)
                return
            expires_at = self._monotonic() + self._hit_ttl_seconds
            entry = CachedObservation(
                series=series,
                published_at=normalized_published_at,
                fetched_limit=fetched_limit,
                truncated=truncated,
                is_miss=False,
                expires_at=expires_at,
            )
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def put_miss(self, key: CacheKey) -> None:
        """Store a negative-cache miss marker for a confirmed absent item."""
        with self._lock:
            if self._miss_ttl_seconds <= 0:
                self._entries.pop(key, None)
                return
            expires_at = self._monotonic() + self._miss_ttl_seconds
            entry = CachedObservation(
                series=None,
                published_at=None,
                fetched_limit=None,
                truncated=False,
                is_miss=True,
                expires_at=expires_at,
            )
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def invalidate(self, content_ids: Sequence[str] | None = None) -> int:
        """Remove all entries, or only entries whose `content_id` is in `content_ids`."""
        with self._lock:
            if content_ids is None:
                removed = len(self._entries)
                self._entries.clear()
                return removed
            targets = set(content_ids)
            if not targets:
                return 0
            to_remove = [key for key in self._entries if key[2] in targets]
            for key in to_remove:
                del self._entries[key]
            return len(to_remove)
