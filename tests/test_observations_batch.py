"""Phase 3B-2: Comprehensive offline tests for the Batch Historical Observation Engine.

Covers provider contract & validation, bounded LRU ObservationCache, FoundationClient
read-only POST resilience & 429 cooldowns, strict allow-list history mapping, and
public API boundary regression checks.

Every test uses synthetic IDs (`VTsynth0001`..`VTsynth0550`, `UCVTsynth...`),
deterministic clocks/timers, and `httpx.MockTransport` only. Zero live network,
zero database, zero YouTube quota.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from viraltrack.api import create_app
from viraltrack.api.settings import load_api_settings
from viraltrack.config import load_settings
from viraltrack.domain import (
    Capability,
    CapabilityInfo,
    DataOrigin,
    Exposure,
    MetricKind,
    ObservationPoint,
    ObservationSeries,
    ObservationStatus,
    Platform,
    PlatformCapabilities,
    ProviderAuthFailed,
    ProviderError,
    ProviderTimeout,
    QuotaExhausted,
    RateLimited,
    RestrictedMetric,
    TimestampSemantics,
    UnsupportedCapability,
)
from viraltrack.intelligence.momentum import (
    MOMENTUM_METHOD_VERSION,
    clean_observations,
    compute_video_momentum,
)
from viraltrack.providers import ObservationBatchResult, PlatformProvider
from viraltrack.providers.youtube import YouTubeProvider, mapping
from viraltrack.providers.youtube.cache import (
    CachedObservation,
    ObservationCache,
    make_cache_key,
)
from viraltrack.providers.youtube.client import (
    MAX_RETRY_AFTER_SECONDS,
    PROVIDER_ID,
    READ_POST_ROUTES,
    READ_RETRY_BACKOFF_SECONDS,
    WRITE_ROUTES,
    FoundationClient,
    _retry_after,
)
from viraltrack.providers.youtube.metric_policy import youtube_metric_policy
from viraltrack.providers.youtube.provider import (
    OBSERVATIONS_BATCH_MAX_CHUNK,
    OBSERVATIONS_BATCH_MAX_IDS,
    OBSERVATIONS_CACHE_MAX_ENTRIES,
    OBSERVATIONS_MISS_TTL_SECONDS,
    OBSERVATIONS_TTL_SECONDS,
    READ_COOLDOWN_DEFAULT_SECONDS,
)

NOW = datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc)
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "niche_finder" / "videos_history.json"
VID_PREFIX = "VTsynth"
CID_BASE = "UCVTsynth000000000000001"


def synth_id(n: int) -> str:
    return f"{VID_PREFIX}{n:04d}"


def make_ctx(origin: DataOrigin = DataOrigin.TEST, now: datetime = NOW) -> mapping.MappingContext:
    return mapping.MappingContext(
        origin=origin,
        policy=youtube_metric_policy(()),
        retrieved_at=now,
    )


def make_history_video(
    vid: str,
    *,
    published_at: str | None = "2026-11-05T00:00:00Z",
    points: list[dict[str, Any]] | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    if points is None:
        points = [
            {
                "capturedAt": (NOW - timedelta(hours=48)).isoformat(),
                "timestampSemantics": "batch_write_utc",
                "viewCount": 1000,
            },
            {
                "capturedAt": (NOW - timedelta(hours=24)).isoformat(),
                "timestampSemantics": "batch_write_utc",
                "viewCount": 1600,
            },
            {
                "capturedAt": NOW.isoformat(),
                "timestampSemantics": "batch_write_utc",
                "viewCount": 2200,
            },
        ]
    return {
        "videoId": vid,
        "publishedAt": published_at,
        "points": points,
        "truncated": truncated,
    }


def make_provider(
    handler,
    origin: str = "test",
    *,
    clock=None,
    monotonic=None,
    sleep=None,
    jitter=None,
    retry_backoff_seconds: float = READ_RETRY_BACKOFF_SECONDS,
    **env,
) -> YouTubeProvider:
    settings = load_settings(
        {"VT_YOUTUBE_FOUNDATION_URL": "http://nf.test", "VT_YOUTUBE_DATA_ORIGIN": origin, **env}
    )
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return YouTubeProvider(
        settings.youtube,
        http_client=http,
        clock=clock or (lambda: NOW),
        monotonic=monotonic or (lambda: 0.0),
        sleep=sleep or (lambda _secs: None),
        jitter=jitter or (lambda: 0.0),
        retry_backoff_seconds=retry_backoff_seconds,
    )


def make_client(
    handler,
    *,
    clock=None,
    sleep=None,
    jitter=None,
    timeout_seconds: float = 20.0,
    collect_timeout_seconds: float = 120.0,
    retry_backoff_seconds: float = READ_RETRY_BACKOFF_SECONDS,
) -> FoundationClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return FoundationClient(
        "http://nf.test",
        timeout_seconds=timeout_seconds,
        collect_timeout_seconds=collect_timeout_seconds,
        http_client=http,
        sleep=sleep or (lambda _secs: None),
        jitter=jitter or (lambda: 0.0),
        clock=clock or (lambda: NOW),
        retry_backoff_seconds=retry_backoff_seconds,
    )


def make_series(
    content_id: str,
    *,
    origin: DataOrigin = DataOrigin.TEST,
    points: tuple[ObservationPoint, ...] = (),
    retention_window_days: int = 30,
) -> ObservationSeries:
    return ObservationSeries(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name="views",
        origin=origin,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        retention_window_days=retention_window_days,
        points=points,
    )


# ---- 1. Provider contract & input validation -------------------------------------------------------


def test_default_provider_batch_raises_unsupported():
    class MinimalProvider(PlatformProvider):
        provider_id = "minimal"
        platform = Platform.YOUTUBE

        def capabilities(self):
            return PlatformCapabilities({Capability.CONTENT_HISTORY: CapabilityInfo(False, "nope")})

    with pytest.raises(UnsupportedCapability):
        MinimalProvider().get_content_observations_batch([synth_id(1)])


def test_observation_batch_result_export_and_default_isolation():
    r1 = ObservationBatchResult(series={})
    r2 = ObservationBatchResult(series={})
    assert r1.failed is not r2.failed
    assert r1.published_at is not r2.published_at
    r1.failed["VTsynth0001"] = "provider_error"
    r1.published_at["VTsynth0001"] = NOW
    assert r2.failed == {}
    assert r2.published_at == {}
    assert r1.missing == ()
    assert r1.truncated == ()
    assert r1.notes == ()


@pytest.mark.parametrize(
    "bad_ids",
    [
        [],
        "VTsynth0001",
        b"VTsynth0001",
        bytearray(b"VTsynth0001"),
        [""],
        ["   "],
        ["VTsynth,001"],
        ["."],
        [".."],
        ["VTsynth\x001"],
        ["VTsynth\n1"],
        ["V" * 129],
        [synth_id(1), "bad,id"],
        [synth_id(1), synth_id(2), ".."],
        [synth_id(i) for i in range(1, OBSERVATIONS_BATCH_MAX_IDS + 2)],
    ],
)
def test_batch_invalid_ids_fail_closed_before_http(bad_ids):
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request):
        calls.append(req)
        return httpx.Response(200, json={"videos": [], "missing": []})

    provider = make_provider(handler)
    with pytest.raises(ValueError):
        provider.get_content_observations_batch(bad_ids)
    assert calls == []


def test_batch_invalid_real_origin_id_fails_closed_before_http():
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request):
        calls.append(req)
        return httpx.Response(200, json={"videos": [], "missing": []})

    provider = make_provider(handler, origin="real")
    for bad in ("short", "too_long_video_id_123", "bad$char001"):
        with pytest.raises(ValueError):
            provider.get_content_observations_batch([bad])
    assert calls == []


@pytest.mark.parametrize(
    ("kwargs", "expected_exc"),
    [
        ({"metric": "outlier_score"}, RestrictedMetric),
        ({"metric": "acceleration"}, RestrictedMetric),
        ({"metric": "likes"}, ValueError),
        ({"window_days": 0}, ValueError),
        ({"window_days": -1}, ValueError),
        ({"window_days": 31}, ValueError),
        ({"window_days": True}, ValueError),
        ({"window_days": False}, ValueError),
        ({"limit_per_video": 0}, ValueError),
        ({"limit_per_video": -1}, ValueError),
        ({"limit_per_video": 501}, ValueError),
        ({"limit_per_video": True}, ValueError),
        ({"limit_per_video": False}, ValueError),
        ({"now": datetime(2026, 11, 15, 12, 0, 0)}, ValueError),
    ],
)
def test_batch_invalid_params_fail_closed_before_http(kwargs, expected_exc):
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request):
        calls.append(req)
        return httpx.Response(200, json={"videos": [], "missing": []})

    provider = make_provider(handler)
    with pytest.raises(expected_exc):
        provider.get_content_observations_batch([synth_id(1)], **kwargs)
    assert calls == []


def test_batch_deduplicates_preserving_first_seen_order_and_rejects_invalid_duplicate():
    sent_ids: list[list[str]] = []

    def handler(req: httpx.Request):
        payload = json.loads(req.content)
        sent_ids.append(payload["ids"])
        return httpx.Response(
            200,
            json={
                "videos": [make_history_video(vid) for vid in payload["ids"]],
                "missing": [],
            },
        )

    provider = make_provider(handler)
    ids = [synth_id(3), synth_id(1), synth_id(3), synth_id(2), synth_id(1)]
    res = provider.get_content_observations_batch(ids)
    assert sent_ids == [[synth_id(3), synth_id(1), synth_id(2)]]
    assert list(res.series.keys()) == [synth_id(3), synth_id(1), synth_id(2)]

    with pytest.raises(ValueError):
        provider.get_content_observations_batch([synth_id(1), synth_id(1), "bad,dup"])
    assert len(sent_ids) == 1


@pytest.mark.parametrize(
    ("count", "expected_chunks"),
    [
        (1, [1]),
        (3, [3]),
        (OBSERVATIONS_BATCH_MAX_CHUNK, [100]),
        (250, [100, 100, 50]),
        (OBSERVATIONS_BATCH_MAX_IDS, [100, 100, 100, 100, 100]),
    ],
)
def test_batch_chunking_sizes(count, expected_chunks):
    chunk_sizes: list[int] = []

    def handler(req: httpx.Request):
        payload = json.loads(req.content)
        ids = payload["ids"]
        chunk_sizes.append(len(ids))
        return httpx.Response(
            200,
            json={"videos": [make_history_video(vid) for vid in ids], "missing": []},
        )

    provider = make_provider(handler)
    requested = [synth_id(i) for i in range(1, count + 1)]
    res = provider.get_content_observations_batch(requested)
    assert chunk_sizes == expected_chunks
    assert len(res.series) == count
    assert res.missing == ()
    assert res.failed == {}


def test_batch_fixture_end_to_end():
    fixture_data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    requested = [synth_id(1), synth_id(2), synth_id(3), synth_id(4), synth_id(5)]

    def handler(req: httpx.Request):
        assert req.url.path == "/api/videos/history"
        return httpx.Response(200, json=fixture_data)

    provider = make_provider(handler)
    res = provider.get_content_observations_batch(requested)

    # Normal video VTsynth0001: engagement counts ignored, 4 points preserved
    s1 = res.series[synth_id(1)]
    assert res.published_at[synth_id(1)] == datetime(2026, 11, 5, 0, 0, 0, tzinfo=timezone.utc)
    assert [p.value for p in s1.points] == [1000, 1500, 2200, 3000]
    assert s1.timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC

    # Null publishedAt VTsynth0002: valid history preserved
    s2 = res.series[synth_id(2)]
    assert res.published_at[synth_id(2)] is None
    assert [p.value for p in s2.points] == [400, 900]

    # Mixed offsets, null, zero, derived/text fields VTsynth0003: cleaned keeps 0 and 1200 in UTC order
    s3 = res.series[synth_id(3)]
    assert [p.value for p in s3.points] == [0, 1200]
    assert s3.points[0].status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
    assert s3.points[1].observed_at == datetime(2026, 11, 14, 12, 0, 0, tzinfo=timezone.utc)
    all_notes = " ".join(s3.notes)
    series_repr = repr(s3)
    for banned in ("baselineMedianViews", "expected", "marks", "likeCount", "commentCount", "Sensitive"):
        assert banned not in all_notes
        assert banned not in series_repr

    # Truncated video VTsynth0004
    assert synth_id(4) in res.truncated
    assert any("truncated" in n for n in res.series[synth_id(4)].notes)

    # Missing video VTsynth0005
    assert res.missing == (synth_id(5),)
    assert synth_id(5) not in res.series
    assert synth_id(5) not in res.failed


def test_batch_missing_unexpected_duplicate_and_malformed_entry_handling():
    v1, v2, v3, v4, v5 = (synth_id(i) for i in range(1, 6))
    unsolicited = synth_id(550)

    def handler(req: httpx.Request):
        return httpx.Response(
            200,
            json={
                "videos": [
                    make_history_video(v1),
                    # duplicate videoId with different viewCount; first must win
                    make_history_video(
                        v1,
                        points=[
                            {
                                "capturedAt": NOW.isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 99999,
                            }
                        ],
                    ),
                    # unexpected unsolicited videoId
                    make_history_video(unsolicited),
                    # malformed entry for v2 (points is not a list)
                    {"videoId": v2, "publishedAt": None, "points": "not-a-list"},
                    # non-dict entry in videos
                    "corrupt-entry",
                    # valid v3
                    make_history_video(v3),
                ],
                # v4 listed in missing[], v5 absent from both videos[] and missing[]
                "missing": [v4],
            },
        )

    provider = make_provider(handler)
    res = provider.get_content_observations_batch([v1, v2, v3, v4, v5])
    assert set(res.series.keys()) == {v1, v3}
    assert [p.value for p in res.series[v1].points] == [1000, 1600, 2200]
    assert res.failed == {v2: "invalid_response"}
    assert res.missing == (v4, v5)
    assert unsolicited not in res.series
    assert unsolicited not in res.missing
    assert unsolicited not in res.failed
    joined = " ".join(res.notes)
    assert unsolicited not in joined
    assert "unexpected video entry ignored" in joined
    assert "duplicate videoId entry ignored" in joined
    assert "malformed video entry ignored" in joined


@pytest.mark.parametrize(
    ("second_chunk_response", "expected_code", "expected_attempts"),
    [
        (lambda _req: httpx.Response(503, text="<html>SECRET_BACKEND_TOKEN</html>"), "provider_error", 2),
        (lambda _req: httpx.Response(500, json={"detail": "SECRET_DB_DSN"}), "provider_error", 1),
        (lambda _req: httpx.Response(200, text="not-json-SECRET"), "provider_error", 1),
        (lambda _req: httpx.Response(200, json={"videos": "oops"}), "invalid_response", 1),
        (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("SECRET_TIMEOUT", request=req)),
         "provider_timeout", 1),
    ],
)
def test_batch_partial_chunk_failure_isolates_and_sanitizes(
    second_chunk_response, expected_code, expected_attempts
):
    attempt_count = 0

    def handler(req: httpx.Request):
        nonlocal attempt_count
        payload = json.loads(req.content)
        ids = payload["ids"]
        if ids[0] == synth_id(1):
            return httpx.Response(
                200, json={"videos": [make_history_video(vid) for vid in ids], "missing": []}
            )
        attempt_count += 1
        return second_chunk_response(req)

    provider = make_provider(handler, sleep=lambda _s: None, jitter=lambda: 0.0)
    ids = [synth_id(i) for i in range(1, 151)]
    res = provider.get_content_observations_batch(ids)
    assert len(res.series) == 100
    assert len(res.failed) == 50
    assert set(res.failed.values()) == {expected_code}
    for text in (*res.failed.values(), *res.notes):
        assert "SECRET" not in text
        assert "<html" not in text
    assert attempt_count == expected_attempts


@pytest.mark.parametrize(
    ("error_response", "expected_exc"),
    [
        (lambda _req: httpx.Response(503, json={"detail": "down"}), ProviderError),
        (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=req)), ProviderTimeout),
        (lambda _req: httpx.Response(429, headers={"Retry-After": "10"}), RateLimited),
    ],
)
def test_batch_total_outage_raises(error_response, expected_exc):
    provider = make_provider(error_response)
    with pytest.raises(expected_exc):
        provider.get_content_observations_batch([synth_id(1), synth_id(2)])


def test_single_and_batch_produce_identical_series_and_momentum():
    vid = synth_id(1)
    t1 = NOW - timedelta(hours=72)
    t2 = NOW - timedelta(hours=48)
    t3 = NOW - timedelta(hours=24)
    t4 = NOW
    pub = "2026-11-05T00:00:00Z"

    def handler(req: httpx.Request):
        if req.url.path == "/api/videos/trajectory":
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "videoId": vid,
                            "channelId": CID_BASE,
                            "publishedAt": pub,
                            "points": [
                                {"t": t1.isoformat(), "views": 1000},
                                {"t": t2.isoformat(), "views": 1500},
                                {"t": t3.isoformat(), "views": 2100},
                                {"t": t4.isoformat(), "views": 2800},
                            ],
                        }
                    ],
                    "missing": [],
                },
            )
        if req.url.path == "/api/videos/history":
            return httpx.Response(
                200,
                json={
                    "videos": [
                        make_history_video(
                            vid,
                            published_at=pub,
                            points=[
                                {
                                    "capturedAt": t1.isoformat(),
                                    "timestampSemantics": "batch_write_utc",
                                    "viewCount": 1000,
                                },
                                {
                                    "capturedAt": t2.isoformat(),
                                    "timestampSemantics": "batch_write_utc",
                                    "viewCount": 1500,
                                },
                                {
                                    "capturedAt": t3.isoformat(),
                                    "timestampSemantics": "batch_write_utc",
                                    "viewCount": 2100,
                                },
                                {
                                    "capturedAt": t4.isoformat(),
                                    "timestampSemantics": "batch_write_utc",
                                    "viewCount": 2800,
                                },
                            ],
                        )
                    ],
                    "missing": [],
                },
            )
        return httpx.Response(404)

    # Separate providers so each path actually hits its own endpoint without shared cache hit.
    single_series, single_pub = make_provider(handler).get_content_observations_with_meta(
        vid, metric="views", window_days=30, limit=100, now=NOW
    )
    batch_res = make_provider(handler).get_content_observations_batch(
        [vid], metric="views", window_days=30, limit_per_video=100, now=NOW
    )
    batch_series = batch_res.series[vid]
    assert batch_series == single_series
    assert batch_res.published_at[vid] == single_pub

    m_single = compute_video_momentum(single_series.points, now=NOW, published_at=single_pub)
    m_batch = compute_video_momentum(batch_series.points, now=NOW, published_at=batch_res.published_at[vid])
    assert m_batch == m_single


def test_batch_request_payload_headers_and_no_refresh_flags():
    captured: list[httpx.Request] = []

    def handler(req: httpx.Request):
        captured.append(req)
        payload = json.loads(req.content)
        return httpx.Response(
            200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
        )

    provider = make_provider(handler)
    provider.get_content_observations_batch([synth_id(1)], window_days=14, limit_per_video=75, now=NOW)
    assert len(captured) == 1
    req = captured[0]
    assert req.method == "POST"
    assert req.url.path == "/api/videos/history"
    assert req.headers["X-NF-Client"] == "viraltrack"
    assert req.headers["X-NF-Locale"] == "en"
    assert req.headers["Accept"] == "application/json"
    body = json.loads(req.content)
    assert body["since"] == (NOW - timedelta(days=14)).isoformat()
    assert body["until"] == NOW.isoformat()
    assert body["limitPerVideo"] == 75
    assert "fetch" not in body
    assert "refresh" not in body


def test_read_post_routes_disjoint_from_write_routes_and_enforced():
    assert READ_POST_ROUTES == frozenset({"/api/videos/history"})
    assert READ_POST_ROUTES.isdisjoint(WRITE_ROUTES)
    client = make_client(lambda _req: httpx.Response(200, json={}))
    for write_route in WRITE_ROUTES:
        with pytest.raises(ValueError):
            client.post_read(write_route, {})
    with pytest.raises(ValueError):
        client.post("/api/videos/history", {})


# ---- 2. Cache --------------------------------------------------------------------------------------


def test_cache_reused_across_batch_and_single_calls():
    calls: list[str] = []

    def handler(req: httpx.Request):
        calls.append(req.url.path)
        if req.url.path == "/api/videos/history":
            payload = json.loads(req.content)
            return httpx.Response(
                200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
            )
        raise AssertionError(f"unexpected path {req.url.path}")

    provider = make_provider(handler, monotonic=lambda: 100.0)
    v1 = synth_id(1)
    first = provider.get_content_observations_batch([v1])
    second = provider.get_content_observations_batch([v1])
    single = provider.get_content_observations(v1)
    assert calls == ["/api/videos/history"]
    assert second.series[v1] == first.series[v1]
    assert single == first.series[v1]


def test_cache_miss_ttl_and_hit_ttl_exact_boundaries():
    mono = [10.0]
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        payload = json.loads(req.content)
        return httpx.Response(200, json={"videos": [], "missing": payload["ids"]})

    provider = make_provider(handler, monotonic=lambda: mono[0])
    v1 = synth_id(1)
    r1 = provider.get_content_observations_batch([v1])
    assert r1.missing == (v1,)
    assert calls == 1

    # Just before miss TTL expiry (120s) -> cached miss
    mono[0] = 10.0 + OBSERVATIONS_MISS_TTL_SECONDS - 0.001
    r2 = provider.get_content_observations_batch([v1])
    assert r2.missing == (v1,)
    assert calls == 1

    # Exact expiry boundary -> refetches
    mono[0] = 10.0 + OBSERVATIONS_MISS_TTL_SECONDS
    provider.get_content_observations_batch([v1])
    assert calls == 2

    # Unit-test hit TTL exact boundary directly
    c_mono = [50.0]
    cache = ObservationCache(hit_ttl_seconds=OBSERVATIONS_TTL_SECONDS, monotonic=lambda: c_mono[0])
    key = make_cache_key(PROVIDER_ID, DataOrigin.TEST, v1, "views", 30)
    cache.put_hit(key, series=make_series(v1), published_at=NOW, fetched_limit=100, truncated=False)
    c_mono[0] = 50.0 + OBSERVATIONS_TTL_SECONDS - 0.001
    assert cache.get(key) is not None
    c_mono[0] = 50.0 + OBSERVATIONS_TTL_SECONDS
    assert cache.get(key) is None


def test_cache_lru_eviction_small_and_provider_max_2000():
    cache = ObservationCache(max_entries=3, monotonic=lambda: 0.0)
    k1, k2, k3, k4 = (
        make_cache_key(PROVIDER_ID, DataOrigin.TEST, synth_id(i), "views", 30) for i in range(1, 5)
    )
    for k, cid in ((k1, synth_id(1)), (k2, synth_id(2)), (k3, synth_id(3))):
        cache.put_hit(k, series=make_series(cid), published_at=None, fetched_limit=100, truncated=False)
    # Touch k1 so k2 becomes least-recently-used
    assert cache.get(k1) is not None
    cache.put_hit(k4, series=make_series(synth_id(4)), published_at=None, fetched_limit=100, truncated=False)
    assert len(cache) == 3
    assert cache.get(k2) is None
    assert cache.get(k1) is not None
    assert cache.get(k3) is not None
    assert cache.get(k4) is not None

    # Verify YouTubeProvider cache max is 2000 and evicts 5 LRU entries on 2005 insertions
    provider = make_provider(lambda _req: httpx.Response(200, json={"videos": []}), monotonic=lambda: 0.0)
    assert provider._observations_cache.max_entries == 2000
    assert OBSERVATIONS_CACHE_MAX_ENTRIES == 2000
    keys = [
        make_cache_key(PROVIDER_ID, DataOrigin.TEST, f"VTsynth{i:04d}", "views", 30)
        for i in range(1, 2006)
    ]
    for idx, key in enumerate(keys[:2000], start=1):
        provider._observations_cache.put_hit(
            key,
            series=make_series(f"VTsynth{idx:04d}"),
            published_at=None,
            fetched_limit=100,
            truncated=False,
        )
    # Touch entry 1 so entries 2..6 become the 5 least-recently-used
    assert provider._observations_cache.get(keys[0]) is not None
    for idx, key in enumerate(keys[2000:], start=2001):
        provider._observations_cache.put_hit(
            key,
            series=make_series(f"VTsynth{idx:04d}"),
            published_at=None,
            fetched_limit=100,
            truncated=False,
        )
    assert len(provider._observations_cache) == 2000
    assert provider._observations_cache.get(keys[0]) is not None
    for evicted_key in keys[1:6]:
        assert provider._observations_cache.get(evicted_key) is None
    for kept_key in keys[2000:]:
        assert provider._observations_cache.get(kept_key) is not None


def test_cache_key_isolation():
    cache = ObservationCache(monotonic=lambda: 0.0)
    vid = synth_id(1)
    k_base = make_cache_key("youtube", DataOrigin.TEST, vid, "views", 30)
    cache.put_hit(k_base, series=make_series(vid), published_at=NOW, fetched_limit=100, truncated=False)
    assert cache.get(make_cache_key("other", DataOrigin.TEST, vid, "views", 30)) is None
    assert cache.get(make_cache_key("youtube", DataOrigin.DEMO, vid, "views", 30)) is None
    assert cache.get(make_cache_key("youtube", DataOrigin.TEST, vid, "likes", 30)) is None
    assert cache.get(make_cache_key("youtube", DataOrigin.TEST, vid, "views", 14)) is None
    assert cache.get(k_base) is not None


def test_cache_truncated_limit_rules_and_none_required_limit():
    cache = ObservationCache(max_entries=2, monotonic=lambda: 0.0)
    k1 = make_cache_key(PROVIDER_ID, DataOrigin.TEST, synth_id(1), "views", 30)
    k2 = make_cache_key(PROVIDER_ID, DataOrigin.TEST, synth_id(2), "views", 30)
    k3 = make_cache_key(PROVIDER_ID, DataOrigin.TEST, synth_id(3), "views", 30)
    cache.put_hit(k1, series=make_series(synth_id(1)), published_at=NOW, fetched_limit=50, truncated=True)
    cache.put_hit(k2, series=make_series(synth_id(2)), published_at=NOW, fetched_limit=50, truncated=False)

    assert cache.get(k1, required_limit=50) is not None
    assert cache.get(k1, required_limit=40) is not None
    assert cache.get(k1, required_limit=51) is None

    # Make k1 LRU by touching k2; then required_limit=None must reject k1 without deleting or bumping it
    assert cache.get(k2) is not None
    assert cache.get(k1, required_limit=None) is None
    assert len(cache) == 2  # not deleted
    cache.put_hit(k3, series=make_series(synth_id(3)), published_at=NOW, fetched_limit=50, truncated=False)
    assert len(cache) == 2
    assert cache.get(k1, required_limit=50) is None  # k1 was evicted because it wasn't bumped
    assert cache.get(k2) is not None


def test_cache_rejects_raw_dicts_and_has_no_put_error():
    cache = ObservationCache(monotonic=lambda: 0.0)
    key = make_cache_key(PROVIDER_ID, DataOrigin.TEST, synth_id(1), "views", 30)
    assert not hasattr(cache, "put_error")
    with pytest.raises(TypeError):
        cache.put_hit(
            key,
            series={"videos": []},  # type: ignore[arg-type]
            published_at=None,
            fetched_limit=10,
            truncated=False,
        )
    with pytest.raises(TypeError):
        CachedObservation(
            series={"raw": True},  # type: ignore[arg-type]
            published_at=None,
            fetched_limit=10,
            truncated=False,
            is_miss=False,
            expires_at=100.0,
        )

    # Transient failures (503, timeout, malformed) are NOT cached as misses
    mode = ["503"]

    def flaky(req: httpx.Request):
        if mode[0] == "503":
            return httpx.Response(503, json={"detail": "temp"})
        if mode[0] == "timeout":
            raise httpx.ReadTimeout("timeout", request=req)
        if mode[0] == "bad_json":
            return httpx.Response(200, text="bad-json")
        payload = json.loads(req.content)
        return httpx.Response(
            200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
        )

    provider = make_provider(flaky, monotonic=lambda: 0.0)
    for err_mode in ("503", "timeout", "bad_json"):
        mode[0] = err_mode
        with pytest.raises(ProviderError):
            provider.get_content_observations_batch([synth_id(1)])
        assert len(provider._observations_cache) == 0
    mode[0] = "ok"
    res = provider.get_content_observations_batch([synth_id(1)])
    assert synth_id(1) in res.series


def test_cache_clock_advance_past_30_days_rebinds_expired_within_ttl():
    wall = [NOW]
    mono = [0.0]
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        payload = json.loads(req.content)
        return httpx.Response(
            200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
        )

    provider = make_provider(handler, clock=lambda: wall[0], monotonic=lambda: mono[0])
    v1 = synth_id(1)
    r1 = provider.get_content_observations_batch([v1])
    assert len(r1.series[v1].points) == 3
    assert calls == 1

    # Advance wall clock past 30 days while monotonic stays well inside 600s hit TTL
    wall[0] = NOW + timedelta(days=35)
    mono[0] = 10.0
    r2 = provider.get_content_observations_batch([v1])
    assert calls == 1
    assert r2.series[v1].points == ()

    # Direct rebind check verifies cached points rebind to EXPIRED status at read time
    cached_entry = provider._observations_cache.get(
        make_cache_key(PROVIDER_ID, DataOrigin.TEST, v1, "views", 30)
    )
    assert cached_entry is not None and cached_entry.series is not None
    rebound = mapping.rebind_series_window(cached_entry.series, now=wall[0], retention_window_days=30)
    assert all(p.status is ObservationStatus.EXPIRED for p in rebound.points)
    assert clean_observations(rebound.points, now=wall[0]).counts.expired_excluded == 3


def test_cache_invalidation_selective_and_full():
    provider = make_provider(
        lambda req: httpx.Response(
            200,
            json={
                "videos": [make_history_video(v) for v in json.loads(req.content)["ids"]],
                "missing": [],
            },
        ),
        monotonic=lambda: 0.0,
    )
    v1, v2, v3 = synth_id(1), synth_id(2), synth_id(3)
    provider.get_content_observations_batch([v1, v2, v3])
    assert provider.invalidate_observations([v1]) == 1
    assert len(provider._observations_cache) == 2
    assert provider.invalidate_observations([]) == 0
    assert provider.invalidate_observations(None) == 2
    assert len(provider._observations_cache) == 0


# ---- 3. Resilience ---------------------------------------------------------------------------------


def test_post_read_retries_503_once_with_backoff_and_succeeds():
    attempts = 0
    sleeps: list[float] = []

    def handler(_req: httpx.Request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"detail": "busy"})
        return httpx.Response(200, json={"videos": []})

    client = make_client(handler, sleep=sleeps.append, jitter=lambda: 0.4)
    assert client.post_read("/api/videos/history", {"ids": [synth_id(1)]}) == {"videos": []}
    assert attempts == 2
    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(0.5 * (1.0 + 0.4))


def test_post_read_persistent_503_stops_after_2_attempts():
    attempts = 0

    def handler(_req: httpx.Request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, json={"detail": "still busy"})

    client = make_client(handler, sleep=lambda _s: None, jitter=lambda: 0.0)
    with pytest.raises(ProviderError) as exc_info:
        client.post_read("/api/videos/history", {"ids": [synth_id(1)]})
    assert exc_info.value.status == 503
    assert attempts == 2


def test_post_read_connect_timeout_retries_once_then_stops():
    attempts = 0

    def flaky(req: httpx.Request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectTimeout("connect fail", request=req)
        return httpx.Response(200, json={"videos": []})

    client = make_client(flaky, sleep=lambda _s: None, jitter=lambda: 0.0)
    assert client.post_read("/api/videos/history", {"ids": [synth_id(1)]}) == {"videos": []}
    assert attempts == 2

    always_attempts = 0

    def always_timeout(req: httpx.Request):
        nonlocal always_attempts
        always_attempts += 1
        raise httpx.ConnectTimeout("connect fail", request=req)

    client2 = make_client(always_timeout, sleep=lambda _s: None, jitter=lambda: 0.0)
    with pytest.raises(ProviderTimeout):
        client2.post_read("/api/videos/history", {"ids": [synth_id(1)]})
    assert always_attempts == 2


@pytest.mark.parametrize(
    "behavior",
    [
        lambda _req: httpx.Response(400),
        lambda _req: httpx.Response(401),
        lambda _req: httpx.Response(403),
        lambda _req: httpx.Response(404),
        lambda _req: httpx.Response(422),
        lambda _req: httpx.Response(429, headers={"Retry-After": "5"}),
        lambda _req: httpx.Response(500),
        lambda _req: httpx.Response(502),
        lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("read", request=req)),
        lambda req: (_ for _ in ()).throw(httpx.WriteTimeout("write", request=req)),
        lambda req: (_ for _ in ()).throw(httpx.PoolTimeout("pool", request=req)),
        lambda req: (_ for _ in ()).throw(httpx.ConnectError("transport", request=req)),
    ],
)
def test_post_read_non_retried_matrix(behavior):
    attempts = 0

    def handler(req: httpx.Request):
        nonlocal attempts
        attempts += 1
        return behavior(req)

    client = make_client(handler, sleep=lambda _s: None, jitter=lambda: 0.0)
    with pytest.raises(ProviderError):
        client.post_read("/api/videos/history", {"ids": [synth_id(1)]})
    assert attempts == 1


def test_post_write_never_retries_503_or_connect_timeout():
    attempts_503 = 0

    def handler_503(_req: httpx.Request):
        nonlocal attempts_503
        attempts_503 += 1
        return httpx.Response(503)

    with pytest.raises(ProviderError):
        make_client(handler_503).post("/api/refresh", {"scope": "recent"})
    assert attempts_503 == 1

    attempts_ct = 0

    def handler_ct(req: httpx.Request):
        nonlocal attempts_ct
        attempts_ct += 1
        raise httpx.ConnectTimeout("timeout", request=req)

    with pytest.raises(ProviderTimeout):
        make_client(handler_ct).post("/api/refresh", {"scope": "recent"})
    assert attempts_ct == 1


def test_429_cooldown_halts_batch_and_fails_fast_until_elapsed():
    wall = [NOW]
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        payload = json.loads(req.content)
        if calls == 1:
            return httpx.Response(
                200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
            )
        if calls == 2:
            return httpx.Response(429, headers={"Retry-After": "45"})
        return httpx.Response(
            200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
        )

    provider = make_provider(handler, clock=lambda: wall[0], monotonic=lambda: 0.0)
    ids = [synth_id(i) for i in range(1, 251)]
    res = provider.get_content_observations_batch(ids)
    assert len(res.series) == 100
    assert len(res.failed) == 150
    assert set(res.failed.values()) == {"rate_limited"}
    assert calls == 2  # chunk 3 skipped

    # Subsequent call during cooldown fails fast without HTTP
    wall[0] = NOW + timedelta(seconds=20)
    with pytest.raises(RateLimited) as exc_info:
        provider.get_content_observations_batch([synth_id(300)])
    assert exc_info.value.retry_after == 25
    assert calls == 2

    # After cooldown expires -> succeeds
    wall[0] = NOW + timedelta(seconds=45)
    ok = provider.get_content_observations_batch([synth_id(300)])
    assert synth_id(300) in ok.series
    assert calls == 3


def test_429_retry_after_http_date_variants():
    future_hdr = format_datetime(NOW + timedelta(seconds=120), usegmt=True)
    past_hdr = format_datetime(NOW - timedelta(seconds=60), usegmt=True)
    naive_gmt_hdr = (NOW + timedelta(seconds=75)).strftime("%a, %d %b %Y %H:%M:%S")
    far_future_hdr = format_datetime(NOW + timedelta(seconds=10_000), usegmt=True)

    for hdr, expected in (
        (future_hdr, 120),
        (past_hdr, 0),
        (naive_gmt_hdr, 75),
        (far_future_hdr, MAX_RETRY_AFTER_SECONDS),
    ):
        client = make_client(
            lambda _req, h=hdr: httpx.Response(429, headers={"Retry-After": h}),
            clock=lambda: NOW,
        )
        with pytest.raises(RateLimited) as exc_info:
            client.post_read("/api/videos/history", {"ids": [synth_id(1)]})
        assert exc_info.value.retry_after == expected


@pytest.mark.parametrize("bad_header", ["soon", "-5", "1.5", ""])
def test_429_malformed_retry_after_uses_default_cooldown(bad_header):
    wall = [NOW]
    calls = 0

    def handler(_req: httpx.Request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": bad_header})

    provider = make_provider(handler, clock=lambda: wall[0])
    with pytest.raises(RateLimited) as exc_info:
        provider.get_content_observations_batch([synth_id(1)])
    assert exc_info.value.retry_after is None
    assert calls == 1

    # Provider recorded READ_COOLDOWN_DEFAULT_SECONDS (30s)
    wall[0] = NOW + timedelta(seconds=READ_COOLDOWN_DEFAULT_SECONDS - 1)
    with pytest.raises(RateLimited) as exc_info2:
        provider.get_content_observations_batch([synth_id(1)])
    assert exc_info2.value.retry_after == 1
    assert calls == 1


def test_429_retry_after_zero_does_not_lock_out_reads():
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(
            200,
            json={"videos": [make_history_video(json.loads(req.content)["ids"][0])], "missing": []},
        )

    provider = make_provider(handler)
    with pytest.raises(RateLimited) as exc_info:
        provider.get_content_observations_batch([synth_id(1)])
    assert exc_info.value.retry_after == 0

    res = provider.get_content_observations_batch([synth_id(1)])
    assert synth_id(1) in res.series
    assert calls == 2


def test_429_quota_exceeded_raises_quota_exhausted():
    client = make_client(
        lambda _req: httpx.Response(429, json={"error": "QuotaExceeded", "detail": "daily limit"})
    )
    with pytest.raises(QuotaExhausted):
        client.post_read("/api/videos/history", {"ids": [synth_id(1)]})


def test_post_read_uses_timeout_seconds_not_collect_timeout():
    seen_timeouts: list[float] = []

    def handler(req: httpx.Request):
        timeout_ext = req.extensions.get("timeout", {})
        seen_timeouts.append(timeout_ext.get("read"))
        return httpx.Response(200, json={"videos": []})

    client = make_client(handler, timeout_seconds=17.5, collect_timeout_seconds=120.0)
    client.post_read("/api/videos/history", {"ids": [synth_id(1)]})
    assert seen_timeouts == [17.5]


@pytest.mark.parametrize("status", [401, 403])
def test_auth_failure_halts_remaining_chunks_without_retry_storm(status):
    calls = 0

    def handler(req: httpx.Request):
        nonlocal calls
        calls += 1
        payload = json.loads(req.content)
        if calls == 1:
            return httpx.Response(
                200, json={"videos": [make_history_video(v) for v in payload["ids"]], "missing": []}
            )
        return httpx.Response(status, json={"error": "Unauthorized"})

    provider = make_provider(handler)
    ids = [synth_id(i) for i in range(1, 251)]
    res = provider.get_content_observations_batch(ids)
    assert len(res.series) == 100
    assert len(res.failed) == 150
    assert set(res.failed.values()) == {"provider_auth_failed"}
    assert calls == 2

    # When chunk 1 fails auth, raises ProviderAuthFailed directly
    auth_calls = 0

    def always_fail(_req: httpx.Request):
        nonlocal auth_calls
        auth_calls += 1
        return httpx.Response(status, json={"error": "Unauthorized"})

    with pytest.raises(ProviderAuthFailed):
        make_provider(always_fail).get_content_observations_batch([synth_id(1)])
    assert auth_calls == 1


# ---- 4. Mapper & data integrity --------------------------------------------------------------------


def test_mapper_sorts_mixed_offset_timestamps_ascending_utc():
    vid = synth_id(1)
    entry = {
        "videoId": vid,
        "publishedAt": "2026-11-01T00:00:00Z",
        "points": [
            {"capturedAt": "2026-11-15T12:00:00+00:00", "timestampSemantics": "batch_write_utc",
             "viewCount": 400},
            {"capturedAt": "2026-11-14T08:00:00-04:00", "timestampSemantics": "batch_write_utc",
             "viewCount": 200},  # 12:00Z
            {"capturedAt": "2026-11-14T23:30:00+05:30", "timestampSemantics": "batch_write_utc",
             "viewCount": 300},  # 18:00Z
            {"capturedAt": "2026-11-13T12:00:00Z", "timestampSemantics": "batch_write_utc",
             "viewCount": 100},
        ],
    }
    series, pub, truncated = mapping.map_history_entry(entry, vid, make_ctx(), now=NOW)
    assert truncated is False
    assert pub == datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert [p.value for p in series.points] == [100, 200, 300, 400]
    assert [p.observed_at for p in series.points] == [
        datetime(2026, 11, 13, 12, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 11, 14, 12, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 11, 14, 18, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc),
    ]


def test_mapper_truncated_flag_preserved_and_malformed_truncated_fails_video():
    v1, v2 = synth_id(1), synth_id(2)
    series, _pub, truncated = mapping.map_history_entry(
        make_history_video(v1, truncated=True), v1, make_ctx(), now=NOW
    )
    assert truncated is True
    assert any("truncated" in n for n in series.notes)

    mapped, _missing, failed, _notes = mapping.map_history_response(
        {"videos": [{"videoId": v2, "points": [], "truncated": "yes"}]},
        [v2],
        make_ctx(),
        now=NOW,
    )
    assert mapped == {}
    assert failed == {v2: "invalid_response"}


@pytest.mark.parametrize("bad_pub", [None, "", "2026-11-01T12:00:00", "not-a-date"])
def test_mapper_missing_null_or_naive_published_at_preserves_history(bad_pub):
    vid = synth_id(1)
    series, pub, _truncated = mapping.map_history_entry(
        make_history_video(vid, published_at=bad_pub), vid, make_ctx(), now=NOW
    )
    assert pub is None
    assert len(series.points) == 3


def test_mapper_view_count_null_invalid_and_zero_semantics():
    vid = synth_id(1)
    base_t = NOW - timedelta(hours=10)
    points = [
        {"capturedAt": (base_t + timedelta(hours=i)).isoformat(), "timestampSemantics": "batch_write_utc",
         "viewCount": val}
        for i, val in enumerate([None, True, -5, 12.5, "100", 0])
    ]
    series, _pub, _truncated = mapping.map_history_entry(
        {"videoId": vid, "points": points}, vid, make_ctx(), now=NOW
    )
    # Null
    assert series.points[0].status is ObservationStatus.MISSING_METRIC
    assert series.points[0].value is None
    # Invalid values -> MISSING_METRIC with invalid note
    for pt in series.points[1:5]:
        assert pt.status is ObservationStatus.MISSING_METRIC
        assert pt.value is None
        assert pt.note is not None and "invalid" in pt.note
    # Numeric zero -> preserved as 0 with UNKNOWN_ZERO_AMBIGUITY
    assert series.points[5].status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
    assert series.points[5].value == 0


def test_mapper_duplicate_timestamps_preserved_then_cleaned():
    vid = synth_id(1)
    t_agree = (NOW - timedelta(hours=48)).isoformat()
    t_conflict = (NOW - timedelta(hours=24)).isoformat()
    t_ok = NOW.isoformat()
    entry = {
        "videoId": vid,
        "points": [
            {"capturedAt": t_agree, "timestampSemantics": "batch_write_utc", "viewCount": 100},
            {"capturedAt": t_agree, "timestampSemantics": "batch_write_utc", "viewCount": 100},
            {"capturedAt": t_conflict, "timestampSemantics": "batch_write_utc", "viewCount": 200},
            {"capturedAt": t_conflict, "timestampSemantics": "batch_write_utc", "viewCount": 250},
            {"capturedAt": t_ok, "timestampSemantics": "batch_write_utc", "viewCount": 400},
        ],
    }
    series, _pub, _truncated = mapping.map_history_entry(entry, vid, make_ctx(), now=NOW)
    assert len(series.points) == 5
    cleaned = clean_observations(series.points, now=NOW)
    assert cleaned.counts.duplicates_collapsed == 1
    assert cleaned.counts.conflicting_duplicates_excluded == 2
    assert [p.value for p in cleaned.points] == [100, 400]


def test_mapper_malformed_naive_timestamps_and_non_dict_points():
    vid = synth_id(1)
    entry = {
        "videoId": vid,
        "points": [
            "not-a-dict",
            {"capturedAt": "2026-11-14T12:00:00", "timestampSemantics": "batch_write_utc",
             "viewCount": 100},
            {"capturedAt": "bad-ts", "timestampSemantics": "batch_write_utc", "viewCount": 200},
            {"capturedAt": None, "timestampSemantics": "batch_write_utc", "viewCount": 300},
        ],
    }
    series, _pub, _truncated = mapping.map_history_entry(entry, vid, make_ctx(), now=NOW)
    assert len(series.points) == 3
    for pt in series.points:
        assert pt.status is ObservationStatus.AMBIGUOUS_TIMESTAMP
        assert pt.observed_at is None
        assert pt.timestamp_semantics is TimestampSemantics.UNKNOWN
    assert any("1 malformed snapshot entry ignored" in n for n in series.notes)


def test_mapper_timestamp_semantics_unknown_vs_batch_write_utc():
    vid = synth_id(1)
    s_unknown, _, _ = mapping.map_history_entry(
        {
            "videoId": vid,
            "points": [
                {"capturedAt": NOW.isoformat(), "timestampSemantics": "unknown", "viewCount": 10}
            ],
        },
        vid,
        make_ctx(),
        now=NOW,
    )
    assert s_unknown.timestamp_semantics is TimestampSemantics.UNKNOWN
    assert s_unknown.points[0].timestamp_semantics is TimestampSemantics.UNKNOWN

    s_batch, _, _ = mapping.map_history_entry(
        {
            "videoId": vid,
            "points": [
                {"capturedAt": NOW.isoformat(), "timestampSemantics": "batch_write_utc", "viewCount": 10}
            ],
        },
        vid,
        make_ctx(),
        now=NOW,
    )
    assert s_batch.timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC
    assert s_batch.points[0].timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC


def test_mapper_30_day_retention_cutoff_exact_boundary():
    vid = synth_id(1)
    cutoff = NOW - timedelta(days=30)
    entry = {
        "videoId": vid,
        "points": [
            {"capturedAt": (cutoff - timedelta(seconds=1)).isoformat(),
             "timestampSemantics": "batch_write_utc", "viewCount": 100},
            {"capturedAt": cutoff.isoformat(),
             "timestampSemantics": "batch_write_utc", "viewCount": 200},
        ],
    }
    series, _pub, _truncated = mapping.map_history_entry(entry, vid, make_ctx(), now=NOW)
    assert series.points[0].status is ObservationStatus.EXPIRED
    assert series.points[1].status is ObservationStatus.OBSERVED


def test_mapper_discards_derived_text_and_engagement_fields():
    vid = synth_id(1)
    entry = {
        "videoId": vid,
        "title": "SECRET_TITLE",
        "baselineMedianViews": 99999,
        "expected": [{"ageHours": 24, "views": 88888}],
        "marks": [{"ageHours": 12, "kind": "title"}],
        "points": [
            {
                "capturedAt": NOW.isoformat(),
                "timestampSemantics": "batch_write_utc",
                "viewCount": 500,
                "likeCount": 42,
                "commentCount": 9,
                "expected": 111,
                "baselineMedianViews": 222,
                "marks": ["x"],
            }
        ],
    }
    series, _pub, _truncated = mapping.map_history_entry(entry, vid, make_ctx(), now=NOW)
    repr_text = repr(series)
    for banned in ("SECRET_TITLE", "baselineMedianViews", "expected", "marks", "likeCount", "commentCount"):
        assert banned not in repr_text


def test_rebind_series_window_forward_backward_and_preserves_ambiguous():
    vid = synth_id(1)
    t_old = NOW - timedelta(days=20)
    p_obs = ObservationPoint(
        platform=Platform.YOUTUBE,
        content_id=vid,
        metric_name="views",
        value=500,
        observed_at=t_old,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        source="youtube-data-api",
        adapter="youtube/niche-finder-http",
        origin=DataOrigin.TEST,
        kind=MetricKind.RAW,
        exposure=Exposure.ALLOWED,
        status=ObservationStatus.OBSERVED,
        retention_expires_at=t_old + timedelta(days=30),
    )
    p_amb = ObservationPoint(
        platform=Platform.YOUTUBE,
        content_id=vid,
        metric_name="views",
        value=100,
        observed_at=None,
        timestamp_semantics=TimestampSemantics.UNKNOWN,
        source="youtube-data-api",
        adapter="youtube/niche-finder-http",
        origin=DataOrigin.TEST,
        kind=MetricKind.RAW,
        exposure=Exposure.ALLOWED,
        status=ObservationStatus.AMBIGUOUS_TIMESTAMP,
        retention_expires_at=None,
        note="ambiguous",
    )
    base = make_series(vid, points=(p_obs, p_amb), retention_window_days=30)

    # Forward past retention window -> p_obs becomes EXPIRED, p_amb unchanged
    expired = mapping.rebind_series_window(base, now=NOW + timedelta(days=15), retention_window_days=30)
    assert expired.points[0].status is ObservationStatus.EXPIRED
    assert expired.points[1] == p_amb

    # Backward inside retention window -> p_obs restored to OBSERVED, p_amb unchanged
    restored = mapping.rebind_series_window(expired, now=NOW, retention_window_days=30)
    assert restored.points[0].status is ObservationStatus.OBSERVED
    assert restored.points[1] == p_amb


# ---- 5. Public API boundary regression check -------------------------------------------------------


def test_public_api_no_batch_route_cors_get_only_and_single_endpoint_intact():
    vid = synth_id(1)

    def handler(req: httpx.Request):
        if req.url.path == "/api/videos/trajectory":
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "videoId": vid,
                            "channelId": CID_BASE,
                            "publishedAt": "2026-11-05T00:00:00Z",
                            "baselineMedianViews": 99999,
                            "expected": [{"ageHours": 24, "views": 88888}],
                            "points": [
                                {"t": (NOW - timedelta(hours=48)).isoformat(), "views": 1000},
                                {"t": NOW.isoformat(), "views": 2000},
                            ],
                        }
                    ],
                    "missing": [],
                },
            )
        return httpx.Response(404)

    settings = load_settings(
        {"VT_YOUTUBE_FOUNDATION_URL": "http://nf.test", "VT_YOUTUBE_DATA_ORIGIN": "test"}
    )
    api_settings = load_api_settings({"VT_API_CORS_ORIGINS": "http://localhost:3000"})
    app = create_app(
        settings,
        api_settings,
        providers={Platform.YOUTUBE: make_provider(handler)},
        clock=lambda: NOW,
    )
    tc = TestClient(app, raise_server_exceptions=False)

    # Batch route does NOT exist
    batch_resp = tc.post("/api/v1/content/observations/batch", json={"ids": [vid]})
    assert batch_resp.status_code in (404, 405)

    # CORS stays GET-only
    preflight = tc.options(
        f"/api/v1/content/{vid}/observations",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    allow_methods = preflight.headers.get("access-control-allow-methods", "")
    assert "POST" not in allow_methods.upper()

    # Single-video endpoint still works cleanly without banned keys
    get_resp = tc.get(f"/api/v1/content/{vid}/observations")
    assert get_resp.status_code == 200, get_resp.text
    data = get_resp.json()["data"]
    assert data["momentum_method_version"] == MOMENTUM_METHOD_VERSION
    assert data["views_delta"] == 1000
    for banned in ("baselineMedianViews", "expected", "outlierScore", "viralScore", "acceleration"):
        assert banned not in get_resp.text


# ---- Independent review regression tests -----------------------------------------------------------


def test_review_explicit_now_bypasses_batch_cache_no_poisoning():
    seen_untils = []

    def handler(req: httpx.Request):
        payload = json.loads(req.content)
        seen_untils.append(payload["until"])
        until_dt = datetime.fromisoformat(payload["until"])
        v = payload["ids"][0]
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "videoId": v,
                        "publishedAt": "2026-10-01T00:00:00Z",
                        "points": [
                            {
                                "capturedAt": (until_dt - timedelta(days=2)).isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 100,
                            },
                            {
                                "capturedAt": (until_dt - timedelta(days=1)).isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 250,
                            },
                        ],
                        "truncated": False,
                    }
                ],
                "missing": [],
            },
        )

    provider = make_provider(handler, monotonic=lambda: 100.0)
    vid = synth_id(1)
    t_past = NOW - timedelta(days=10)
    r_past = provider.get_content_observations_batch([vid], now=t_past)
    r_now = provider.get_content_observations_batch([vid], now=NOW)
    r_default = provider.get_content_observations_batch([vid])
    assert seen_untils == [t_past.isoformat(), NOW.isoformat(), NOW.isoformat()]
    assert r_past.series[vid].points[-1].observed_at == t_past - timedelta(days=1)
    assert r_now.series[vid].points[-1].observed_at == NOW - timedelta(days=1)
    assert r_default.series[vid].points[-1].observed_at == NOW - timedelta(days=1)


def test_review_contradictory_videos_and_missing_rejected_and_not_cached():
    vid = synth_id(1)
    other = synth_id(99)
    calls = 0

    def handler(_req: httpx.Request):
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "videos": [make_history_video(vid)],
                "missing": [vid, other, 123, ""],
            },
        )

    provider = make_provider(handler, monotonic=lambda: 0.0)
    res = provider.get_content_observations_batch([vid])
    assert vid not in res.series
    assert vid not in res.missing
    assert res.failed == {vid: "invalid_response"}
    assert any("both videos and missing" in n for n in res.notes)
    assert any("malformed missing" in n for n in res.notes)
    assert any("unexpected video id" in n for n in res.notes)
    assert other not in " ".join(res.notes)
    # Must NOT have cached the contradiction as a hit or miss
    provider.get_content_observations_batch([vid])
    assert calls == 2


def test_review_exact_30_day_boundary_consistent_through_provider_and_momentum():
    vid = synth_id(1)
    cutoff = NOW - timedelta(days=30)

    def handler(_req: httpx.Request):
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "videoId": vid,
                        "publishedAt": "2026-09-01T00:00:00Z",
                        "points": [
                            {
                                "capturedAt": (cutoff - timedelta(seconds=1)).isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 50,
                            },
                            {
                                "capturedAt": cutoff.isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 100,
                            },
                            {
                                "capturedAt": NOW.isoformat(),
                                "timestampSemantics": "batch_write_utc",
                                "viewCount": 500,
                            },
                        ],
                        "truncated": False,
                    }
                ],
                "missing": [],
            },
        )

    provider = make_provider(handler)
    batch_res = provider.get_content_observations_batch([vid])
    assert [p.value for p in batch_res.series[vid].points] == [100, 500]
    assert batch_res.series[vid].points[0].observed_at == cutoff
    raw_series, _pub = provider.get_content_observations_with_meta(vid, limit=None)
    assert raw_series.points[0].status is ObservationStatus.EXPIRED
    assert raw_series.points[1].status is ObservationStatus.OBSERVED
    assert raw_series.points[2].status is ObservationStatus.OBSERVED


def test_review_cooldown_returns_partial_when_cached_hits_present_else_raises():
    v_cached, v_uncached = synth_id(1), synth_id(2)
    wall = [NOW]
    calls = []

    def handler(req: httpx.Request):
        calls.append(req.url.path)
        payload = json.loads(req.content)
        if payload["ids"] == [v_cached]:
            return httpx.Response(200, json={"videos": [make_history_video(v_cached)], "missing": []})
        return httpx.Response(429, headers={"Retry-After": "30"}, json={"detail": "slow down"})

    provider = make_provider(handler, clock=lambda: wall[0], monotonic=lambda: 0.0)
    provider.get_content_observations_batch([v_cached])
    assert len(calls) == 1

    # First miss triggers live 429 and sets cooldown; cached hit preserved!
    r1 = provider.get_content_observations_batch([v_cached, v_uncached])
    assert list(r1.series) == [v_cached]
    assert r1.failed == {v_uncached: "rate_limited"}
    assert len(calls) == 2

    # Subsequent mixed call during active cooldown also preserves cached hit without HTTP!
    r2 = provider.get_content_observations_batch([v_cached, v_uncached])
    assert list(r2.series) == [v_cached]
    assert r2.failed == {v_uncached: "rate_limited"}
    assert any("cooldown" in n for n in r2.notes)
    assert len(calls) == 2

    # Purely uncached call during active cooldown raises RateLimited immediately without HTTP!
    with pytest.raises(RateLimited):
        provider.get_content_observations_batch([v_uncached])
    assert len(calls) == 2


def test_review_truncated_batch_entry_not_reused_by_single_video():
    vid = synth_id(1)
    paths = []

    def handler(req: httpx.Request):
        paths.append(req.url.path)
        if req.url.path == "/api/videos/history":
            return httpx.Response(
                200,
                json={"videos": [make_history_video(vid, truncated=True)], "missing": []},
            )
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "videoId": vid,
                        "channelId": CID_BASE,
                        "publishedAt": "2026-11-05T00:00:00Z",
                        "points": [
                            {"t": (NOW - timedelta(hours=48)).isoformat(), "views": 1000},
                            {"t": (NOW - timedelta(hours=24)).isoformat(), "views": 2000},
                        ],
                    }
                ],
                "missing": [],
            },
        )

    provider = make_provider(handler, monotonic=lambda: 0.0)
    b = provider.get_content_observations_batch([vid], limit_per_video=100)
    assert b.truncated == (vid,)
    single = provider.get_content_observations(vid, limit=100)
    assert paths == ["/api/videos/history", "/api/videos/trajectory"]
    assert [p.value for p in single.points] == [1000, 2000]


def test_review_cache_truncated_with_none_fetched_limit_misses():
    cache = ObservationCache(monotonic=lambda: 0.0)
    vid = synth_id(1)
    key = make_cache_key(PROVIDER_ID, DataOrigin.TEST, vid, "views", 30)
    cache.put_hit(key, series=make_series(vid), published_at=NOW, fetched_limit=None, truncated=True)
    assert cache.get(key, required_limit=100) is None
    assert cache.get(key, required_limit=None) is None
    assert cache.get(key, required_limit=100, require_untruncated=True) is None


def test_review_huge_retry_after_caps_at_3600():
    resp = httpx.Response(429, headers={"Retry-After": "9" * 5000})
    assert _retry_after(resp, {}, now=NOW) == 3600


@pytest.mark.parametrize(
    ("status", "body", "expected_code"),
    [
        (429, {"error": "QuotaExceeded", "detail": "quota spent"}, "quota_exhausted"),
        (428, {"detail": "missing key"}, "provider_credentials_missing"),
    ],
)
def test_review_quota_and_credentials_errors_abort_remaining_chunks(status, body, expected_code):
    chunk_calls = 0

    def handler(req: httpx.Request):
        nonlocal chunk_calls
        chunk_calls += 1
        ids = json.loads(req.content)["ids"]
        if ids[0] == synth_id(1):
            return httpx.Response(
                200, json={"videos": [make_history_video(v) for v in ids], "missing": []}
            )
        return httpx.Response(status, json=body)

    provider = make_provider(handler)
    ids = [synth_id(i) for i in range(1, 251)]  # 3 chunks: [100, 100, 50]
    res = provider.get_content_observations_batch(ids)
    assert chunk_calls == 2  # chunk 3 skipped immediately!
    assert len(res.series) == 100
    assert len(res.failed) == 150
    assert set(res.failed.values()) == {expected_code}


def test_review_chunk1_all_missing_chunk2_503_returns_partial():
    def handler(req: httpx.Request):
        ids = json.loads(req.content)["ids"]
        if ids[0] == synth_id(1):
            return httpx.Response(200, json={"videos": [], "missing": ids})
        return httpx.Response(503, json={"detail": "down"})

    provider = make_provider(handler, sleep=lambda _s: None, jitter=lambda: 0.0)
    ids = [synth_id(i) for i in range(1, 151)]
    res = provider.get_content_observations_batch(ids)
    assert res.series == {}
    assert len(res.missing) == 100
    assert len(res.failed) == 50
    assert set(res.failed.values()) == {"provider_error"}


def test_review_rebind_round_trip_missing_and_zero():
    vid = synth_id(1)
    t_old = NOW - timedelta(days=20)
    base = ObservationSeries(
        platform=Platform.YOUTUBE,
        content_id=vid,
        metric_name="views",
        origin=DataOrigin.TEST,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        retention_window_days=30,
        points=(
            ObservationPoint(
                platform=Platform.YOUTUBE,
                content_id=vid,
                metric_name="views",
                value=None,
                observed_at=t_old,
                timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
                source="youtube-data-api",
                adapter="youtube/niche-finder-http",
                origin=DataOrigin.TEST,
                kind=MetricKind.RAW,
                exposure=Exposure.ALLOWED,
                status=ObservationStatus.MISSING_METRIC,
                retention_expires_at=t_old + timedelta(days=30),
            ),
            ObservationPoint(
                platform=Platform.YOUTUBE,
                content_id=vid,
                metric_name="views",
                value=0,
                observed_at=t_old + timedelta(hours=1),
                timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
                source="youtube-data-api",
                adapter="youtube/niche-finder-http",
                origin=DataOrigin.TEST,
                kind=MetricKind.RAW,
                exposure=Exposure.ALLOWED,
                status=ObservationStatus.UNKNOWN_ZERO_AMBIGUITY,
                retention_expires_at=t_old + timedelta(days=30, hours=1),
            ),
        ),
    )
    expired = mapping.rebind_series_window(base, now=NOW + timedelta(days=20), retention_window_days=30)
    assert all(p.status is ObservationStatus.EXPIRED for p in expired.points)
    restored = mapping.rebind_series_window(expired, now=NOW, retention_window_days=30)
    assert restored.points[0].status is ObservationStatus.MISSING_METRIC
    assert restored.points[0].value is None
    assert restored.points[1].status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
    assert restored.points[1].value == 0
