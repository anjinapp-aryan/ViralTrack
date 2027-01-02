"""Phase 3B-1: Offline tests for ObservationPoint, CONTENT_HISTORY, momentum-rules/0.1.0,
and GET /api/v1/content/{content_id}/observations.

Every test uses deterministic synthetic observations and mock HTTP transports.
No database, no network, no YouTube quota, no real identifiers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from viraltrack.api import create_app
from viraltrack.api.settings import load_api_settings
from viraltrack.config import load_settings
from viraltrack.domain import (
    Capability,
    DataOrigin,
    Exposure,
    MetricKind,
    NotFound,
    ObservationPoint,
    ObservationSeries,
    ObservationStatus,
    Platform,
    RestrictedMetric,
    TimestampSemantics,
    UnsupportedCapability,
)
from viraltrack.intelligence.momentum import (
    MOMENTUM_METHOD_VERSION,
    VIEW_COUNT_CHANGE_AT,
    MomentumStatus,
    age_bucket,
    clean_observations,
    compute_group_momentum,
    compute_video_momentum,
)
from viraltrack.providers.base import PlatformProvider
from viraltrack.providers.youtube import YouTubeProvider, mapping

NOW = datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc)
VID = "VTsynth0001"
CID = "UCVTsynth000000000000001"


def obs(
    hours_ago: float | None,
    value: int | None,
    *,
    content_id: str = VID,
    origin: DataOrigin = DataOrigin.TEST,
    metric_name: str = "views",
    kind: MetricKind = MetricKind.RAW,
    exposure: Exposure = Exposure.ALLOWED,
    status: ObservationStatus | None = None,
    semantics: TimestampSemantics = TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
    observed_at: datetime | None = None,
    retention_days: int = 30,
) -> ObservationPoint:
    t = observed_at if observed_at is not None else (
        None if hours_ago is None else NOW - timedelta(hours=hours_ago)
    )
    if status is None:
        if t is None:
            status = ObservationStatus.AMBIGUOUS_TIMESTAMP
        elif value is None:
            status = ObservationStatus.MISSING_METRIC
        elif value == 0:
            status = ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
        else:
            status = ObservationStatus.OBSERVED
    exp = (t + timedelta(days=retention_days)) if (t is not None and t.tzinfo is not None) else None
    return ObservationPoint(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name=metric_name,
        value=value,
        observed_at=t,
        timestamp_semantics=semantics,
        source="youtube-data-api",
        adapter="youtube/niche-finder-http",
        origin=origin,
        kind=kind,
        exposure=exposure,
        status=status,
        retention_expires_at=exp,
    )


def make_provider(handler, origin: str = "test", **env) -> YouTubeProvider:
    s = load_settings(
        {"VT_YOUTUBE_FOUNDATION_URL": "http://nf.test", "VT_YOUTUBE_DATA_ORIGIN": origin, **env}
    )
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return YouTubeProvider(s.youtube, http_client=http, clock=lambda: NOW)


# ---- Domain invariants -----------------------------------------------------------------------------


def test_observation_point_rejects_restricted_and_derived():
    with pytest.raises(ValueError, match="must be RAW"):
        obs(24, 100, kind=MetricKind.DERIVED)
    with pytest.raises(ValueError, match="restricted"):
        obs(24, 100, exposure=Exposure.RESTRICTED)
    with pytest.raises(ValueError, match="internal_only"):
        obs(24, 100, exposure=Exposure.INTERNAL_ONLY)


def test_observation_point_rejects_naive_timestamps_and_invalid_values():
    naive = datetime(2026, 11, 14, 12, 0, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        obs(None, 100, observed_at=naive, status=ObservationStatus.OBSERVED)
    with pytest.raises(ValueError, match="non-negative integer"):
        obs(24, -1)
    with pytest.raises(ValueError, match="non-negative integer"):
        obs(24, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="value=None"):
        obs(24, None, status=ObservationStatus.OBSERVED)
    with pytest.raises(ValueError, match="must have value=None"):
        obs(24, 10, status=ObservationStatus.MISSING_METRIC)


def test_observation_series_rejects_mixed_origin():
    p1 = obs(48, 100, origin=DataOrigin.TEST)
    p2 = obs(24, 200, origin=DataOrigin.DEMO)
    with pytest.raises(ValueError, match="origin"):
        ObservationSeries(
            platform=Platform.YOUTUBE,
            content_id=VID,
            metric_name="views",
            origin=DataOrigin.TEST,
            timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
            retention_window_days=30,
            points=(p1, p2),
        )


def test_default_provider_raises_unsupported_content_history():
    class MinimalProvider(PlatformProvider):
        provider_id = "minimal"
        platform = Platform.YOUTUBE

        def capabilities(self):
            from viraltrack.domain import PlatformCapabilities

            return PlatformCapabilities({})

    with pytest.raises(UnsupportedCapability):
        MinimalProvider().get_content_observations(VID)


# ---- Mapping & naive timestamp rejection -----------------------------------------------------------


def test_map_channel_point_rejects_naive_timestamp():
    s = load_settings({"VT_YOUTUBE_DATA_ORIGIN": "test"})
    ctx = mapping.MappingContext(
        origin=DataOrigin.TEST, policy=YouTubeProvider(s.youtube).metric_policy, retrieved_at=NOW
    )
    assert mapping.map_channel_point({"t": "2026-11-10T12:00:00", "views": 50}, ctx) is None
    assert mapping.map_channel_point({"t": "not-a-date", "views": 50}, ctx) is None
    mapped = mapping.map_channel_point({"t": "2026-11-10T12:00:00Z", "views": 50}, ctx)
    assert mapped is not None and mapped[0].tzinfo is not None


def test_map_video_observations_discards_derived_fields_and_preserves_null():
    s = load_settings({"VT_YOUTUBE_DATA_ORIGIN": "test"})
    ctx = mapping.MappingContext(
        origin=DataOrigin.TEST, policy=YouTubeProvider(s.youtube).metric_policy, retrieved_at=NOW
    )
    body = {
        "videos": [
            {
                "videoId": VID,
                "channelId": CID,
                "title": "Synthetic Track",
                "publishedAt": "2026-11-01T00:00:00Z",
                "baselineMedianViews": 99999,
                "expected": [{"ageHours": 24, "views": 50000}],
                "points": [
                    {"t": "2026-11-10T12:00:00Z", "views": 1000, "ageHours": 228},
                    {"t": "2026-11-11T12:00:00Z", "views": None},
                    {"t": "2026-11-12T12:00:00Z", "views": 0},
                    {"t": "2026-11-13T12:00:00", "views": 1200},  # naive
                ],
            }
        ],
        "missing": [],
    }
    series, pub = mapping.map_video_observations(body, VID, ctx, now=NOW)
    assert series is not None and pub == datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    assert series.timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC
    assert [p.status for p in series.points] == [
        ObservationStatus.OBSERVED,
        ObservationStatus.MISSING_METRIC,
        ObservationStatus.UNKNOWN_ZERO_AMBIGUITY,
        ObservationStatus.AMBIGUOUS_TIMESTAMP,
    ]
    assert series.points[1].value is None
    assert series.points[2].value == 0


# ---- Momentum rules 0.1.0 --------------------------------------------------------------------------


def test_momentum_regular_interval_and_age_bucket():
    pts = [obs(72, 1000), obs(48, 1300), obs(24, 1600), obs(0, 1900)]
    pub = NOW - timedelta(days=5)
    m = compute_video_momentum(pts, now=NOW, published_at=pub)
    assert m.status is MomentumStatus.OBSERVED_DELTA
    assert m.method_version == MOMENTUM_METHOD_VERSION
    assert m.views_delta == 900
    assert m.views_per_day == 300.0
    assert m.span_hours == 72.0
    assert m.regularity == "regular"
    assert m.negative_delta_detected is False
    assert m.age_bucket == "3-7d"
    assert age_bucket(None, NOW) == "unknown"


def test_momentum_irregular_intervals_and_out_of_order():
    pts = [obs(0, 5000), obs(96, 1000), obs(90, 1200)]  # gaps: 6 h vs 90 h -> irregular
    m = compute_video_momentum(pts, now=NOW)
    assert m.status is MomentumStatus.OBSERVED_DELTA
    assert m.regularity == "irregular"
    assert m.min_pair_hours == 6.0 and m.max_pair_hours == 90.0
    assert m.views_delta == 4000
    assert m.views_per_day == 1000.0


def test_momentum_handles_duplicates_bursts_and_conflicts():
    pts = [
        obs(48, 1000),
        obs(48, 1000),     # exact agreeing duplicate -> collapsed
        obs(47.5, 1050),   # within 1h burst bucket -> collapsed (keeps latest 1050)
        obs(24, 2000),
        obs(24, 2500),     # exact conflicting duplicate -> BOTH excluded!
        obs(0, 3050),
    ]
    cleaned = clean_observations(pts, now=NOW)
    assert cleaned.counts.duplicates_collapsed == 2
    assert cleaned.counts.conflicting_duplicates_excluded == 2
    assert [(p.value, round((NOW - p.observed_at).total_seconds() / 3600, 1)) for p in cleaned.points] == [
        (1050, 47.5),
        (3050, 0.0),
    ]
    m = compute_video_momentum(pts, now=NOW)
    assert m.status is MomentumStatus.OBSERVED_DELTA
    assert m.views_delta == 2000


def test_momentum_never_converts_missing_to_zero_and_flags_ambiguous_zero_drop():
    missing_series = [obs(48, 1000), obs(0, None)]
    m_missing = compute_video_momentum(missing_series, now=NOW)
    assert m_missing.status is MomentumStatus.NOT_ENOUGH_DATA
    assert m_missing.exclusions.missing_metric_excluded == 1

    zero_drop = [obs(48, 1000), obs(0, 0)]
    m_zero = compute_video_momentum(zero_drop, now=NOW)
    assert m_zero.status is MomentumStatus.NOT_ENOUGH_DATA
    assert "0" in m_zero.reason and "coercion" in m_zero.reason

    # Positive-to-zero drop inside the same 1h burst bucket must still trigger zero-drop ambiguity!
    burst_zero_drop = [obs(48, 100), obs(0.5, 500), obs(0, 0)]
    m_burst = compute_video_momentum(burst_zero_drop, now=NOW)
    assert m_burst.status is MomentumStatus.NOT_ENOUGH_DATA
    assert "0" in m_burst.reason and "coercion" in m_burst.reason


def test_momentum_preserves_signed_negative_delta():
    pts = [obs(48, 1000), obs(0, 920)]
    m = compute_video_momentum(pts, now=NOW)
    assert m.status is MomentumStatus.OBSERVED_DELTA
    assert m.views_delta == -80
    assert m.views_per_day == -40.0
    assert m.negative_delta_detected is True


def test_momentum_insufficient_history_and_stale_and_expired():
    assert compute_video_momentum([], now=NOW).status is MomentumStatus.NOT_ENOUGH_DATA
    assert compute_video_momentum([obs(48, 100)], now=NOW).status is MomentumStatus.NOT_ENOUGH_DATA
    assert compute_video_momentum([obs(10, 100), obs(0, 200)], now=NOW).status is (
        MomentumStatus.NOT_ENOUGH_DATA
    )
    # Stale: latest observation > 14 days old
    stale = [obs(20 * 24, 100), obs(15 * 24, 500)]
    m_stale = compute_video_momentum(stale, now=NOW)
    assert m_stale.status is MomentumStatus.NOT_ENOUGH_DATA
    assert "14 days" in m_stale.reason
    # Expired: older than 30-day retention window
    expired = [obs(40 * 24, 100), obs(35 * 24, 500)]
    m_exp = compute_video_momentum(expired, now=NOW)
    assert m_exp.status is MomentumStatus.NOT_ENOUGH_DATA
    assert m_exp.exclusions.expired_excluded == 2


def test_momentum_handles_2026_08_24_definition_change():
    # Evaluate with an extended 120d window to exercise the 2026-08-24 break explicitly.
    pre = obs(None, 500, observed_at=VIEW_COUNT_CHANGE_AT - timedelta(days=5), retention_days=120)
    post1 = obs(None, 800, observed_at=VIEW_COUNT_CHANGE_AT + timedelta(days=1), retention_days=120)
    post2 = obs(None, 1200, observed_at=VIEW_COUNT_CHANGE_AT + timedelta(days=3), retention_days=120)
    eval_now = VIEW_COUNT_CHANGE_AT + timedelta(days=4)

    # Pre + 1 post -> pre dropped, only 1 post remains -> NOT_ENOUGH_DATA!
    m_one = compute_video_momentum([pre, post1], now=eval_now, retention_window_days=120)
    assert m_one.status is MomentumStatus.NOT_ENOUGH_DATA
    assert m_one.exclusions.definition_break_dropped == 1

    # Pre + 2 post -> pre dropped, delta computed strictly on post points!
    m_two = compute_video_momentum([pre, post1, post2], now=eval_now, retention_window_days=120)
    assert m_two.status is MomentumStatus.OBSERVED_DELTA
    assert m_two.exclusions.definition_break_dropped == 1
    assert m_two.views_delta == 400
    assert m_two.views_per_day == 200.0


def test_momentum_rejects_mixed_origins():
    mixed = [obs(48, 100, origin=DataOrigin.TEST), obs(0, 200, origin=DataOrigin.DEMO)]
    with pytest.raises(ValueError, match="mix origins"):
        clean_observations(mixed, now=NOW)


def test_group_momentum_requires_three_and_half_coverage():
    good = compute_video_momentum([obs(48, 100), obs(0, 300)], now=NOW)
    bad = compute_video_momentum([obs(0, 100)], now=NOW)
    assert compute_group_momentum([good, good, bad]).status is MomentumStatus.NOT_ENOUGH_DATA
    assert compute_group_momentum(
        [good, good, good, bad, bad, bad, bad]
    ).status is MomentumStatus.NOT_ENOUGH_DATA
    ok = compute_group_momentum([good, good, good, bad])
    assert ok.status is MomentumStatus.OBSERVED_DELTA
    assert ok.eligible_items == 3 and ok.total_items == 4
    assert ok.median_views_delta == 200.0 and ok.median_views_per_day == 100.0


# ---- Provider + HTTP API contract ------------------------------------------------------------------


def test_provider_observations_cache_and_guards():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "videoId": VID,
                        "channelId": CID,
                        "publishedAt": "2026-11-01T00:00:00Z",
                        "baselineMedianViews": 5000,
                        "expected": [{"ageHours": 24, "views": 9999}],
                        "points": [
                            {"t": (NOW - timedelta(hours=48)).isoformat(), "views": 1000},
                            {"t": NOW.isoformat(), "views": 1400},
                        ],
                    }
                ],
                "missing": [],
            },
        )

    p = make_provider(handler)
    assert p.capabilities().supports(Capability.CONTENT_HISTORY)
    s1 = p.get_content_observations(VID)
    s2 = p.get_content_observations(VID)
    assert len(calls) == 1  # cached within 10-min TTL
    assert calls[0].url.path == "/api/videos/trajectory"
    assert calls[0].url.params["ids"] == VID
    assert len(s1.points) == len(s2.points) == 2

    with pytest.raises(ValueError, match="without commas"):
        p.get_content_observations(f"{VID},OTHER000001")
    with pytest.raises(ValueError, match="between 1 and 30"):
        p.get_content_observations(VID, window_days=31)
    with pytest.raises(RestrictedMetric):
        p.get_content_observations(VID, metric="outlier_score")


def test_provider_observations_missing_raises_not_found():
    p = make_provider(lambda req: httpx.Response(200, json={"videos": [], "missing": [VID]}))
    with pytest.raises(NotFound):
        p.get_content_observations(VID)


def test_momentum_burst_boundary_semantics():
    # Exact 59m59s (3599s < 3600s) collapses to latest; exact 60m00s (3600s) starts a new bucket.
    t0 = NOW - timedelta(hours=30)
    near = [
        obs(None, 100, observed_at=t0),
        obs(None, 110, observed_at=t0 + timedelta(seconds=3599)),
    ]
    c_near = clean_observations(near, now=NOW)
    assert len(c_near.points) == 1 and c_near.points[0].value == 110
    assert c_near.counts.duplicates_collapsed == 1

    exact = [
        obs(None, 100, observed_at=t0),
        obs(None, 120, observed_at=t0 + timedelta(seconds=3600)),
    ]
    c_exact = clean_observations(exact, now=NOW)
    assert len(c_exact.points) == 2 and c_exact.counts.duplicates_collapsed == 0

    # Non-chaining: continuous 30-minute stream does NOT collapse into a single point.
    stream = [obs(None, 100 + i * 10, observed_at=t0 + timedelta(minutes=30 * i)) for i in range(5)]
    c_stream = clean_observations(stream, now=NOW)
    assert [p.value for p in c_stream.points] == [110, 130, 140]  # [0..30m]->110, [60..90m]->130, [120m]->140
    assert c_stream.counts.duplicates_collapsed == 2

    # Cross-bucket edge: [0.0h, 0.8h, 1.2h, 26.0h] -> adjacent representatives 0.8h & 1.2h are 0.4h apart.
    cross = [
        obs(None, 100, observed_at=t0),
        obs(None, 150, observed_at=t0 + timedelta(minutes=48)),   # 0.8h (latest in bucket 1)
        obs(None, 180, observed_at=t0 + timedelta(minutes=72)),   # 1.2h (bucket 2; 0.4h after 0.8h)
        obs(None, 500, observed_at=t0 + timedelta(hours=26)),
    ]
    m_cross = compute_video_momentum(cross, now=NOW)
    assert m_cross.status is MomentumStatus.OBSERVED_DELTA
    assert m_cross.observation_count == 3
    assert m_cross.min_pair_hours == 0.4
    assert m_cross.regularity == "irregular"
    assert any("0.40 h apart" in c and "1-hour bucket boundaries" in c for c in m_cross.caveats)


def test_clean_before_limit_preserves_valid_points():
    # Trailing missing/naive/expired snapshots must NOT displace older valid points under limit=2.
    def handler(req):
        return httpx.Response(
            200,
            json={
                "videos": [
                    {
                        "videoId": VID,
                        "channelId": CID,
                        "publishedAt": "2026-11-01T00:00:00Z",
                        "points": [
                            {"t": (NOW - timedelta(days=40)).isoformat(), "views": 500},   # expired
                            {"t": (NOW - timedelta(hours=72)).isoformat(), "views": 1000}, # valid
                            {"t": (NOW - timedelta(hours=48)).isoformat(), "views": 1500}, # valid
                            {"t": (NOW - timedelta(hours=24)).isoformat(), "views": 2000}, # valid
                            {"t": (NOW - timedelta(hours=1)).isoformat(), "views": None},  # missing
                            {"t": "2026-11-15T11:30:00", "views": 2100},                   # naive
                        ],
                    }
                ],
                "missing": [],
            },
        )

    p = make_provider(handler)
    series = p.get_content_observations(VID, limit=2)
    assert [pt.value for pt in series.points] == [1500, 2000]
    assert any("trimmed to the 2 most recent valid observations" in n for n in series.notes)

    s = load_settings({"VT_YOUTUBE_FOUNDATION_URL": "http://nf.test", "VT_YOUTUBE_DATA_ORIGIN": "test"})
    app = create_app(s, load_api_settings({}), providers={Platform.YOUTUBE: p}, clock=lambda: NOW)
    tc = TestClient(app, raise_server_exceptions=False)
    data = tc.get(f"/api/v1/content/{VID}/observations?limit=2").json()["data"]
    assert [pt["value"] for pt in data["observations"]] == [1500, 2000]
    assert data["expired_excluded"] == 1
    assert data["missing_metric_excluded"] == 1
    assert data["ambiguous_timestamps_excluded"] == 1
    assert data["momentum_status"] == "observed_delta"
    assert data["views_delta"] == 1000  # computed over full cleaned series (2000 - 1000), not trimmed view!
    assert any("trimmed to the 2 most recent valid observations" in n for n in data["notes"])


def test_api_uses_injected_clock_without_private_provider_clock():
    class NoClockProvider(PlatformProvider):
        provider_id = "noclock"
        platform = Platform.YOUTUBE

        def capabilities(self):
            from viraltrack.domain import CapabilityInfo, PlatformCapabilities

            return PlatformCapabilities({Capability.CONTENT_HISTORY: CapabilityInfo(True, "test")})

        def get_content_observations(self, content_id, *, metric="views", window_days=30, limit=100):
            return ObservationSeries(
                platform=Platform.YOUTUBE,
                content_id=content_id,
                metric_name=metric,
                origin=DataOrigin.TEST,
                timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
                retention_window_days=window_days,
                points=(obs(48, 1000), obs(0, 1400)),
            )

    provider = NoClockProvider()
    assert not hasattr(provider, "_clock")
    s = load_settings({"VT_YOUTUBE_DATA_ORIGIN": "test"})
    app = create_app(s, load_api_settings({}), providers={Platform.YOUTUBE: provider}, clock=lambda: NOW)
    tc = TestClient(app, raise_server_exceptions=False)
    r = tc.get(f"/api/v1/content/{VID}/observations")
    assert r.status_code == 200, r.text
    assert r.json()["data"]["momentum_status"] == "observed_delta"
    assert r.json()["data"]["views_delta"] == 400

    # Advancing injected clock past 30 days expires both points cleanly (proves injected clock is used).
    future_app = create_app(
        s,
        load_api_settings({}),
        providers={Platform.YOUTUBE: provider},
        clock=lambda: NOW + timedelta(days=40),
    )
    future_tc = TestClient(future_app, raise_server_exceptions=False)
    r_future = future_tc.get(f"/api/v1/content/{VID}/observations")
    assert r_future.status_code == 200
    assert r_future.json()["data"]["expired_excluded"] == 2
    assert r_future.json()["data"]["momentum_status"] == "not_enough_data"

    # Naive injected clock fails closed (422 via ValueError handler).
    naive_app = create_app(
        s,
        load_api_settings({}),
        providers={Platform.YOUTUBE: provider},
        clock=lambda: datetime(2026, 11, 15, 12, 0),
    )
    assert TestClient(naive_app, raise_server_exceptions=False).get(
        f"/api/v1/content/{VID}/observations"
    ).status_code == 422


def test_api_observations_endpoint_and_guard_clean():
    def handler(req):
        if req.url.path == "/api/videos/trajectory":
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "videoId": VID,
                            "channelId": CID,
                            "publishedAt": "2026-11-05T00:00:00Z",
                            "baselineMedianViews": 99999,
                            "expected": [{"ageHours": 24, "views": 88888}],
                            "marks": [{"ageHours": 12, "kind": "title"}],
                            "points": [
                                {"t": (NOW - timedelta(hours=72)).isoformat(), "views": 1000},
                                {"t": (NOW - timedelta(hours=71.5)).isoformat(), "views": 1020},
                                {"t": (NOW - timedelta(hours=24)).isoformat(), "views": 1620},
                                {"t": NOW.isoformat(), "views": 2220},
                            ],
                        }
                    ],
                    "missing": [],
                },
            )
        return httpx.Response(404, json={"detail": "not found"})

    s = load_settings({"VT_YOUTUBE_FOUNDATION_URL": "http://nf.test", "VT_YOUTUBE_DATA_ORIGIN": "test"})
    p = make_provider(handler)
    app = create_app(s, load_api_settings({}), providers={Platform.YOUTUBE: p}, clock=lambda: NOW)
    tc = TestClient(app, raise_server_exceptions=False)

    resp = tc.get(f"/api/v1/content/{VID}/observations")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["content_id"] == VID
    assert data["demo"] is True
    assert data["metric"] == "views"
    assert data["timestamp_semantics"] == "provider_write_batch_utc"
    assert data["duplicates_collapsed"] == 1
    assert data["momentum_status"] == "observed_delta"
    assert data["momentum_method_version"] == MOMENTUM_METHOD_VERSION
    assert data["views_delta"] == 1200  # 2220 - 1020 (latest in burst bucket)
    assert data["regularity"] == "irregular"
    assert data["age_bucket"] == "8-21d"
    # Verify no upstream restricted keys leaked.
    text = resp.text
    for banned in ("baselineMedianViews", "expected", "outlierScore", "viralScore", "acceleration"):
        assert banned not in text

    # Window > 30 days refused without amendment
    bad_win = tc.get(f"/api/v1/content/{VID}/observations?window=31")
    assert bad_win.status_code == 422
