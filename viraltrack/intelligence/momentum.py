"""Transparent raw-view momentum methodology (`momentum-rules/0.1.0`).

Measures observed change in a single permitted raw metric (`views`) between verified observation
timestamps. Never computes a composite score, never extrapolates to 30 days, never infers momentum
from a single view count or publication date, and never reads restricted metrics.

Known upstream definition change: `2026-08-24T00:00:00Z` (matches `youtube-niche-finder`
`backend/domain/metrics.py`, `VIEW_COUNT_CHANGE_AT`). Pre- and post-cutoff observations are never
paired in the same delta.
"""
from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum

from viraltrack.domain import (
    DataOrigin,
    Exposure,
    MetricKind,
    ObservationPoint,
    ObservationStatus,
    TimestampSemantics,
)

MOMENTUM_METHOD_VERSION = "momentum-rules/0.1.0"

# Matches upstream `backend/domain/metrics.py` (`VIEW_COUNT_CHANGE_AT`, Plan 18).
VIEW_COUNT_CHANGE_AT = datetime(2026, 8, 24, 0, 0, 0, tzinfo=timezone.utc)

DEFAULT_RETENTION_DAYS = 30
MIN_OBSERVATIONS = 2
MIN_SPAN_HOURS = 24.0
MIN_PAIR_INTERVAL_HOURS = 1.0
MAX_STALE_GAP_DAYS = 14.0
CLOCK_SKEW_TOLERANCE_SECONDS = 300.0  # 5 minutes
REGULARITY_RATIO_MAX = 1.5
MIN_GROUP_ELIGIBLE = 3
MIN_GROUP_COVERAGE = 0.5

PERMITTED_MOMENTUM_METRIC = "views"


class MomentumStatus(str, Enum):
    NOT_ENOUGH_DATA = "not_enough_data"
    OBSERVED_DELTA = "observed_delta"


@dataclass(frozen=True)
class ExclusionCounts:
    expired_excluded: int = 0
    ambiguous_timestamps_excluded: int = 0
    definition_break_dropped: int = 0
    missing_metric_excluded: int = 0
    conflicting_duplicates_excluded: int = 0
    duplicates_collapsed: int = 0


@dataclass(frozen=True)
class CleanedSeries:
    points: tuple[ObservationPoint, ...]
    counts: ExclusionCounts
    zero_drop_ambiguity: bool
    caveats: tuple[str, ...]


@dataclass(frozen=True)
class VideoMomentum:
    status: MomentumStatus
    method_version: str
    reason: str
    observation_count: int
    earliest_at: datetime | None
    latest_at: datetime | None
    span_hours: float | None
    views_delta: int | None
    views_per_day: float | None
    negative_delta_detected: bool
    regularity: str | None  # "single_pair" | "regular" | "irregular" | None
    min_pair_hours: float | None
    max_pair_hours: float | None
    age_bucket: str
    exclusions: ExclusionCounts
    caveats: tuple[str, ...]


@dataclass(frozen=True)
class GroupMomentum:
    status: MomentumStatus
    method_version: str
    eligible_items: int
    total_items: int
    median_views_delta: float | None
    median_views_per_day: float | None
    median_span_hours: float | None
    age_buckets: dict[str, int]
    reason: str
    caveats: tuple[str, ...]


def _require_utc(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware (UTC)")
    return dt.astimezone(timezone.utc)


def age_bucket(published_at: datetime | None, at_time: datetime | None) -> str:
    """Video age bucket at observation time `at_time`; never substitutes `first_seen_at`."""
    if published_at is None or at_time is None:
        return "unknown"
    if published_at.tzinfo is None or at_time.tzinfo is None:
        return "unknown"
    days = (
        at_time.astimezone(timezone.utc) - published_at.astimezone(timezone.utc)
    ).total_seconds() / 86400.0
    if days < 0:
        return "unknown"
    if days <= 2:
        return "0-2d"
    if days <= 7:
        return "3-7d"
    if days <= 21:
        return "8-21d"
    if days <= 30:
        return "22-30d"
    return ">30d"


def clean_observations(
    points: Sequence[ObservationPoint],
    *,
    now: datetime,
    retention_window_days: int = DEFAULT_RETENTION_DAYS,
    expected_origin: DataOrigin | None = None,
) -> CleanedSeries:
    """Clean, validate, and deterministically order raw view observations.

    Every dropped point is counted. Pre- and post-2026-08-24 observations are never mixed.
    Missing values are never converted to 0.
    """
    now_utc = _require_utc(now, "now")
    cutoff = now_utc - timedelta(days=retention_window_days)
    skew_limit = now_utc + timedelta(seconds=CLOCK_SKEW_TOLERANCE_SECONDS)

    seen_origin = expected_origin
    timed: list[ObservationPoint] = []
    expired = ambiguous = missing = 0
    caveats: list[str] = []
    has_batch_write = False

    for p in points:
        if p.metric_name != PERMITTED_MOMENTUM_METRIC:
            raise ValueError(
                f"momentum only accepts raw {PERMITTED_MOMENTUM_METRIC!r}, got {p.metric_name!r}"
            )
        if p.kind is not MetricKind.RAW or p.exposure is not Exposure.ALLOWED:
            raise ValueError("momentum only accepts RAW, ALLOWED observations")
        if seen_origin is None:
            seen_origin = p.origin
        elif p.origin is not seen_origin:
            raise ValueError(f"cannot mix origins {seen_origin.value} and {p.origin.value}")

        if p.timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC:
            has_batch_write = True

        if p.status is ObservationStatus.EXPIRED:
            expired += 1
            continue
        if p.status is ObservationStatus.AMBIGUOUS_TIMESTAMP or p.observed_at is None:
            ambiguous += 1
            continue
        obs_t = p.observed_at
        if obs_t.tzinfo is None or obs_t.astimezone(timezone.utc) > skew_limit:
            ambiguous += 1
            continue
        obs_utc = obs_t.astimezone(timezone.utc)
        if obs_utc < cutoff or (p.retention_expires_at is not None and p.retention_expires_at <= now_utc):
            expired += 1
            continue
        if p.status in (ObservationStatus.MISSING_METRIC, ObservationStatus.UNAVAILABLE) or p.value is None:
            missing += 1
            continue
        timed.append(p)

    # Sort deterministically ascending by UTC timestamp (handles out-of-order input).
    timed.sort(key=lambda x: x.observed_at.astimezone(timezone.utc))  # type: ignore[union-attr]

    # 2026-08-24 upstream view-count definition break: keep only post-cutoff when any post-cutoff exists.
    def_break_dropped = 0
    if any(p.observed_at >= VIEW_COUNT_CHANGE_AT for p in timed):  # type: ignore[operator]
        post = [p for p in timed if p.observed_at >= VIEW_COUNT_CHANGE_AT]  # type: ignore[operator]
        def_break_dropped = len(timed) - len(post)
        timed = post
        if def_break_dropped:
            caveats.append(
                f"{def_break_dropped} observation(s) before 2026-08-24T00:00:00Z were excluded "
                "due to the YouTube view-count definition change."
            )

    # Exact timestamp deduplication: agreeing values collapse; disagreeing values exclude the timestamp.
    by_ts: dict[datetime, list[ObservationPoint]] = {}
    for p in timed:
        by_ts.setdefault(p.observed_at.astimezone(timezone.utc), []).append(p)  # type: ignore[union-attr]

    exact_clean: list[ObservationPoint] = []
    collapsed = conflicting = 0
    for ts in sorted(by_ts):
        group = by_ts[ts]
        values = {p.value for p in group}
        if len(values) > 1:
            conflicting += len(group)
            continue
        exact_clean.append(group[-1])
        if len(group) > 1:
            collapsed += len(group) - 1

    # Near-duplicate burst collapsing: anchored, non-chaining 1-hour windows
    # `[bucket_start, bucket_start + 1h)` that retain the LATEST valid observation in each window.
    # - Exact boundary: `obs_utc - bucket_start == 1.0h` (3600s) starts a NEW bucket (not collapsed).
    # - Non-chaining: a continuous sub-hourly stream retains one point per 1h window instead of
    #   collapsing the whole series into a single point.
    # - Cross-bucket spacing: because each representative is the *latest* point inside its anchored
    #   window, two adjacent representatives across bucket edges (e.g. 0.8h and 1.2h) can sit `< 1.0h`
    #   apart. That exact gap is preserved, reported in `min_pair_hours`, and surfaced in `caveats`.
    # - Zero-drop preservation: positive values discarded inside a burst still set `seen_positive`
    #   so a `100 -> 0` drop within 1h is still flagged as `UNKNOWN_ZERO_AMBIGUITY`.
    bucket_delta = timedelta(hours=MIN_PAIR_INTERVAL_HOURS)
    deduped: list[ObservationPoint] = []
    prior_positive_at_slot: list[bool] = []
    bucket_start: datetime | None = None
    seen_positive = False
    for p in exact_clean:
        obs_utc = p.observed_at.astimezone(timezone.utc)  # type: ignore[union-attr]
        if bucket_start is not None and (obs_utc - bucket_start) < bucket_delta:
            deduped[-1] = p
            prior_positive_at_slot[-1] = prior_positive_at_slot[-1] or seen_positive
            collapsed += 1
        else:
            deduped.append(p)
            prior_positive_at_slot.append(seen_positive)
            bucket_start = obs_utc
        if p.value is not None and p.value > 0:
            seen_positive = True

    # Zero-drop ambiguity check: a positive prior followed by 0 may be upstream missing-viewCount coercion.
    zero_drop_ambiguity = False
    final_points: list[ObservationPoint] = []
    for p, had_positive_prior in zip(deduped, prior_positive_at_slot):
        if p.value == 0 and had_positive_prior:
            zero_drop_ambiguity = True
            if p.status is not ObservationStatus.UNKNOWN_ZERO_AMBIGUITY:
                p = ObservationPoint(
                    platform=p.platform,
                    content_id=p.content_id,
                    metric_name=p.metric_name,
                    value=0,
                    observed_at=p.observed_at,
                    timestamp_semantics=p.timestamp_semantics,
                    source=p.source,
                    adapter=p.adapter,
                    origin=p.origin,
                    kind=p.kind,
                    exposure=p.exposure,
                    status=ObservationStatus.UNKNOWN_ZERO_AMBIGUITY,
                    retention_expires_at=p.retention_expires_at,
                    note="dropped from positive value to 0; may reflect omitted viewCount coerced to 0",
                )
        final_points.append(p)

    if has_batch_write:
        caveats.append(
            "Timestamps represent provider batch DB-write time (UTC), not the platform's internal read time."
        )
    if conflicting:
        caveats.append(
            f"{conflicting} conflicting duplicate observation(s) sharing a timestamp were excluded."
        )
    if zero_drop_ambiguity:
        caveats.append(
            "A view count dropped from positive to 0; upstream may coerce omitted viewCount to 0."
        )
    elif any(p.status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY for p in final_points):
        caveats.append(
            "One or more zero view counts carry ambiguity because upstream coerces omitted viewCount to 0."
        )

    return CleanedSeries(
        points=tuple(final_points),
        counts=ExclusionCounts(
            expired_excluded=expired,
            ambiguous_timestamps_excluded=ambiguous,
            definition_break_dropped=def_break_dropped,
            missing_metric_excluded=missing,
            conflicting_duplicates_excluded=conflicting,
            duplicates_collapsed=collapsed,
        ),
        zero_drop_ambiguity=zero_drop_ambiguity,
        caveats=tuple(caveats),
    )


def _insufficient(reason: str, cleaned: CleanedSeries, age: str) -> VideoMomentum:
    pts = cleaned.points
    earliest = pts[0].observed_at if pts else None
    latest = pts[-1].observed_at if pts else None
    span_h = (
        (latest - earliest).total_seconds() / 3600.0
        if (earliest and latest and len(pts) >= 2)
        else None
    )
    return VideoMomentum(
        status=MomentumStatus.NOT_ENOUGH_DATA,
        method_version=MOMENTUM_METHOD_VERSION,
        reason=reason,
        observation_count=len(pts),
        earliest_at=earliest,
        latest_at=latest,
        span_hours=round(span_h, 2) if span_h is not None else None,
        views_delta=None,
        views_per_day=None,
        negative_delta_detected=False,
        regularity=None,
        min_pair_hours=None,
        max_pair_hours=None,
        age_bucket=age,
        exclusions=cleaned.counts,
        caveats=cleaned.caveats,
    )


def compute_video_momentum(
    points: Sequence[ObservationPoint],
    *,
    now: datetime,
    published_at: datetime | None = None,
    retention_window_days: int = DEFAULT_RETENTION_DAYS,
    expected_origin: DataOrigin | None = None,
) -> VideoMomentum:
    """Compute descriptive observed view change for a single video, or NOT_ENOUGH_DATA."""
    now_utc = _require_utc(now, "now")
    cleaned = clean_observations(
        points,
        now=now_utc,
        retention_window_days=retention_window_days,
        expected_origin=expected_origin,
    )
    return compute_momentum_from_cleaned(cleaned, now=now_utc, published_at=published_at)


def compute_momentum_from_cleaned(
    cleaned: CleanedSeries,
    *,
    now: datetime,
    published_at: datetime | None = None,
) -> VideoMomentum:
    """Compute descriptive observed view change from an already-cleaned series."""
    now_utc = _require_utc(now, "now")
    pts = cleaned.points
    latest_t = pts[-1].observed_at if pts else None
    age = age_bucket(published_at, latest_t)

    if len(pts) < MIN_OBSERVATIONS:
        return _insufficient(
            f"only {len(pts)} valid observation(s) remain after cleaning; "
            f"at least {MIN_OBSERVATIONS} required",
            cleaned,
            age,
        )

    first, last = pts[0], pts[-1]
    assert first.observed_at is not None and last.observed_at is not None
    assert first.value is not None and last.value is not None

    span_hours = (last.observed_at - first.observed_at).total_seconds() / 3600.0
    if span_hours < MIN_SPAN_HOURS:
        return _insufficient(
            f"observation span is {span_hours:.1f} h; at least {MIN_SPAN_HOURS:.1f} h required",
            cleaned,
            age,
        )

    stale_days = (now_utc - last.observed_at).total_seconds() / 86400.0
    if stale_days > MAX_STALE_GAP_DAYS:
        return _insufficient(
            f"latest observation is {stale_days:.1f} days old; maximum allowed gap is "
            f"{MAX_STALE_GAP_DAYS:.0f} days",
            cleaned,
            age,
        )

    if last.status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY and cleaned.zero_drop_ambiguity:
        return _insufficient(
            "latest view count dropped from positive to 0 (possible upstream missing-viewCount coercion); "
            "reliable delta cannot be computed",
            cleaned,
            age,
        )

    delta = last.value - first.value
    span_days = span_hours / 24.0
    rate_per_day = delta / span_days
    neg = delta < 0

    caveats = list(cleaned.caveats)
    if neg:
        caveats.append(
            "Signed negative delta observed (platform view-count audit adjustment); not clamped to zero."
        )
    caveats.append(
        "Observed change covers the listed interval only; it does not predict future views."
    )

    if len(pts) == 2:
        regularity = "single_pair"
        min_pair_h = max_pair_h = round(span_hours, 2)
    else:
        pair_hours = [
            (pts[i].observed_at - pts[i - 1].observed_at).total_seconds() / 3600.0  # type: ignore[operator]
            for i in range(1, len(pts))
        ]
        min_h, max_h = min(pair_hours), max(pair_hours)
        regularity = "regular" if min_h > 0 and (max_h / min_h) <= REGULARITY_RATIO_MAX else "irregular"
        min_pair_h, max_pair_h = round(min_h, 2), round(max_h, 2)
        if min_h < MIN_PAIR_INTERVAL_HOURS:
            caveats.append(
                f"Adjacent retained burst-window representatives are {min_h:.2f} h apart "
                f"(< {MIN_PAIR_INTERVAL_HOURS:.1f} h) across anchored 1-hour bucket boundaries."
            )

    return VideoMomentum(
        status=MomentumStatus.OBSERVED_DELTA,
        method_version=MOMENTUM_METHOD_VERSION,
        reason=(
            f"observed change across {len(pts)} valid snapshots spanning {span_hours:.1f} h "
            f"({span_days:.2f} d)"
        ),
        observation_count=len(pts),
        earliest_at=first.observed_at,
        latest_at=last.observed_at,
        span_hours=round(span_hours, 2),
        views_delta=delta,
        views_per_day=round(rate_per_day, 2),
        negative_delta_detected=neg,
        regularity=regularity,
        min_pair_hours=min_pair_h,
        max_pair_hours=max_pair_h,
        age_bucket=age,
        exclusions=cleaned.counts,
        caveats=tuple(caveats),
    )


def compute_group_momentum(video_momenta: Sequence[VideoMomentum]) -> GroupMomentum:
    """Summarize eligible video-level observed deltas across a group without a composite score."""
    total = len(video_momenta)
    eligible = [m for m in video_momenta if m.status is MomentumStatus.OBSERVED_DELTA]
    buckets: dict[str, int] = {}
    for m in eligible:
        buckets[m.age_bucket] = buckets.get(m.age_bucket, 0) + 1

    caveats = (
        "Group momentum reports descriptive raw-view medians only; no composite score or forecast is made.",
        "Snapshots are limited to the active retention window (30 days by default).",
    )
    if total == 0:
        return GroupMomentum(
            status=MomentumStatus.NOT_ENOUGH_DATA,
            method_version=MOMENTUM_METHOD_VERSION,
            eligible_items=0,
            total_items=0,
            median_views_delta=None,
            median_views_per_day=None,
            median_span_hours=None,
            age_buckets={},
            reason="no videos supplied",
            caveats=caveats,
        )

    coverage = len(eligible) / total
    if len(eligible) < MIN_GROUP_ELIGIBLE or coverage < MIN_GROUP_COVERAGE:
        return GroupMomentum(
            status=MomentumStatus.NOT_ENOUGH_DATA,
            method_version=MOMENTUM_METHOD_VERSION,
            eligible_items=len(eligible),
            total_items=total,
            median_views_delta=None,
            median_views_per_day=None,
            median_span_hours=None,
            age_buckets=buckets,
            reason=(
                f"{len(eligible)} of {total} videos have >= {MIN_OBSERVATIONS} valid observations "
                f"spanning >= {MIN_SPAN_HOURS:.0f} h (need >= {MIN_GROUP_ELIGIBLE} and >= "
                f"{int(MIN_GROUP_COVERAGE * 100)}%)"
            ),
            caveats=caveats,
        )

    deltas = [m.views_delta for m in eligible if m.views_delta is not None]
    rates = [m.views_per_day for m in eligible if m.views_per_day is not None]
    spans = [m.span_hours for m in eligible if m.span_hours is not None]
    return GroupMomentum(
        status=MomentumStatus.OBSERVED_DELTA,
        method_version=MOMENTUM_METHOD_VERSION,
        eligible_items=len(eligible),
        total_items=total,
        median_views_delta=round(float(statistics.median(deltas)), 2),
        median_views_per_day=round(float(statistics.median(rates)), 2),
        median_span_hours=round(float(statistics.median(spans)), 2),
        age_buckets=dict(sorted(buckets.items())),
        reason=(
            f"{len(eligible)} of {total} videos have >= {MIN_OBSERVATIONS} valid observations "
            f"spanning >= {MIN_SPAN_HOURS:.0f} h"
        ),
        caveats=caveats,
    )
