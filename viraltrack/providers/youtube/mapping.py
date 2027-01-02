"""Maps niche-finder JSON to ViralTrack's platform-neutral model.

Raw values (YouTube Data API numbers) and derived values (calculated by
niche-finder) are separated here, following niche-finder's own
`/api/scores` classification (`source: youtube` vs `source: niche-finder`).
Derived values pass through `MetricPolicy`: a value whose exposure is not
allowed is dropped here and never reaches `Content`. Upstream fields not
listed below are ignored (allow-list).
"""
from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from viraltrack.domain import (
    Content,
    ContentType,
    Creator,
    DataOrigin,
    Exposure,
    FunnelStage,
    Metric,
    MetricKind,
    MetricPolicy,
    ObservationPoint,
    ObservationSeries,
    ObservationStatus,
    Platform,
    Provenance,
    ProviderError,
    TimestampSemantics,
)
from viraltrack.providers.youtube.client import PROVIDER_ID

ADAPTER_ID = "youtube/niche-finder-http"
RAW_SOURCE = "youtube-data-api"
DERIVED_SOURCE = "niche-finder"

# niche-finder field -> ViralTrack metric name, raw YouTube numbers
RAW_VIDEO_METRICS = {"views": "views", "likes": "likes", "comments": "comments"}

# niche-finder field -> ViralTrack metric name (policy rule name), values niche-finder
# calculates. Passed through unchanged, and only when the policy allows exposure.
DERIVED_VIDEO_METRICS = {
    "engagementRate": "engagement_rate",
    "vphLifetime": "views_per_hour_lifetime",
    "vph24h": "views_per_hour_24h",
    "viewsGained24h": "views_gained_24h",
    "acceleration": "acceleration",
    "viewsPerSubscriber": "views_per_follower",
    "outlierScore": "outlier_score",
    "outlierScoreAgeAdjusted": "outlier_score_age_adjusted",
    "outlierScoreNexlev": "outlier_score_nexlev",
    "viralScore": "viral_score",
    "projected30dViews": "projected_30d_views",
    "estimatedRpm": "estimated_rpm",
}

# Derived values that are only meaningful when a raw input is present. niche-finder
# counts a hidden like count as 0 in engagementRate, which understates it.
REQUIRES_RAW = {"engagement_rate": ("likes",), "views_per_hour_lifetime": ("views",)}

# D3-05: the foundation computes these over "the latest snapshot at least 24 h older, else the oldest one",
# and reports no snapshot time. How recent the window is, and how long, is therefore unknown; a rate over
# two hours
# or over weeks would be shown as a current 24-hour rate. They are withheld until a snapshot time is reported.
# Neither the response time nor the collection time stands in for it, and no lifetime value is substituted.
WITHHELD_UNKNOWN_SNAPSHOT_RECENCY = frozenset({"views_per_hour_24h", "views_gained_24h"})

# D3-06: a lifetime rate is "views / hours since publication"; without a usable publication date the
# foundation computes it from an age of 0 h (floored to 1 h). It is shown only for a dated video that is not
# in the future.
NEEDS_PUBLICATION_DATE = frozenset({"views_per_hour_lifetime"})

# Real YouTube ids. The niche-finder demo seed uses ids like "bvid008", so a demo
# corpus served as "real" is rejected instead of being passed off as provider data.
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")

ORIGINS = {"real": DataOrigin.REAL_PROVIDER_DATA, "demo": DataOrigin.DEMO, "test": DataOrigin.TEST}


@dataclass(frozen=True)
class MappingContext:
    origin: DataOrigin
    policy: MetricPolicy
    retrieved_at: datetime


def parse_time(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _bad(item: dict, key: str, expected: str):
    kind = type(item.get(key)).__name__
    raise ProviderError(PROVIDER_ID, f"video item field {key!r} must be {expected}, got {kind}")


def _number(item: dict, key: str):
    """A numeric field: absent or null is None (unknown); a boolean, string or non-finite number is bad."""
    value = item.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _bad(item, key, "a number")
    if isinstance(value, float) and not math.isfinite(value):
        _bad(item, key, "a finite number")
    return value


def _text(item: dict, key: str) -> str | None:
    value = item.get(key)
    if value is not None and not isinstance(value, str):
        _bad(item, key, "text")
    return value


def count(value) -> int | None:
    """A count or total: a non-negative integer. A boolean (an int in Python), a negative, a float, a string
    or anything else is not a count and is None (unknown), never coerced."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


# Funnel steps that name a RESTRICTED threshold. The adapter never sends those thresholds, so a step like this
# means the response is not what was asked for; the funnel (and the hint built from it) is withheld.
_RESTRICTED_STEP = re.compile(r"per subscriber|outlier|viral|acceleration", re.I)


def mentions_restricted_metric(text: str) -> bool:
    return bool(_RESTRICTED_STEP.search(text))


def map_funnel(raw) -> tuple[tuple[FunnelStage, ...] | None, str | None]:
    """The foundation's `funnel` -> (stages, note). (None, None): not reported. (None, note): reported but not
    usable, and the note says so. An empty list is a reported, empty funnel, which is not the same as none."""
    if raw is None:
        return None, None
    if not isinstance(raw, list):
        return None, "the foundation's funnel is malformed and was not used"
    stages = []
    for entry in raw:
        valid = (isinstance(entry, dict) and isinstance(entry.get("step"), str)
                 and count(entry.get("remaining")) is not None)
        if not valid:
            return None, "the foundation's funnel has an invalid stage and was not used"
        if mentions_restricted_metric(entry["step"]):
            return None, "the foundation's funnel names a restricted metric and was withheld"
        stages.append(FunnelStage(entry["step"], entry["remaining"]))
    return tuple(stages), None


# `short_form` is a DURATION test on raw video metadata, not YouTube's Shorts classification (owner
# decision, F-6):
# short = a known duration of more than 0 and at most 180 seconds, inclusive. Zero, missing, null and invalid
# durations are NOT short. The foundation's own `is_short` flag never decides this.
SHORT_FORM_MAX_SECONDS = 180


def duration_seconds(value) -> int | float | None:
    """A video duration: a finite, non-negative number. Missing, null, boolean, text or negative is None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if value >= 0 else None


def is_short_form(duration) -> bool:
    return duration is not None and 0 < duration <= SHORT_FORM_MAX_SECONDS


def published_time(value) -> datetime | None:
    """A publication time as aware UTC. Missing, malformed, not text, or without an offset is None (unknown):
    the date is never assumed to be UTC, and never replaced by the collection or the current time."""
    if not isinstance(value, str):
        return None
    parsed = parse_time(value)
    if parsed is None or parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _check_ids(ctx: MappingContext, video_id: str | None, channel_id: str) -> None:
    if ctx.origin is not DataOrigin.REAL_PROVIDER_DATA:
        return
    if video_id is not None and not _VIDEO_ID.fullmatch(video_id):
        raise ProviderError(PROVIDER_ID, f"{video_id!r} is not a YouTube video id; "
                            "is the foundation serving demo data? (set VT_YOUTUBE_DATA_ORIGIN=demo)")
    if not _CHANNEL_ID.fullmatch(channel_id):
        raise ProviderError(PROVIDER_ID, f"{channel_id!r} is not a YouTube channel id")


def foundation_first_seen_time(value) -> datetime | None:
    """The foundation's `firstSeenAt` (`first_seen_at`: set once, when the foundation first inserted
    the row; its upserts never rewrite it) as an aware UTC datetime.
    A missing, malformed or offset-less value is None: unknown, never assumed to be UTC."""
    parsed = parse_time(value)
    if parsed is None or parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def raw_provenance(ctx: MappingContext, collected_at: datetime | None,
                   first_seen: datetime | None = None) -> Provenance:
    return Provenance(provider=PROVIDER_ID, source=RAW_SOURCE, collected_at=collected_at,
                      kind=MetricKind.RAW, origin=ctx.origin, adapter=ADAPTER_ID,
                      exposure=Exposure.ALLOWED, foundation_first_seen_at=first_seen)


def _derived(ctx: MappingContext, item: dict, first_seen: datetime | None = None,
             published_at: datetime | None = None) -> tuple[Metric, ...]:
    out = []
    for key, name in DERIVED_VIDEO_METRICS.items():
        value = _number(item, key)
        if value is None or not ctx.policy.exposable(name):
            continue
        if name in WITHHELD_UNKNOWN_SNAPSHOT_RECENCY:
            continue
        if name in NEEDS_PUBLICATION_DATE and (published_at is None or published_at > ctx.retrieved_at):
            continue
        if any(_number(item, raw) is None for raw in REQUIRES_RAW.get(name, ())):
            continue
        rule = ctx.policy.rules[name]
        prov = Provenance(provider=PROVIDER_ID, source=DERIVED_SOURCE, collected_at=None,
                          kind=MetricKind.DERIVED, origin=ctx.origin, adapter=ADAPTER_ID,
                          exposure=Exposure.ALLOWED, foundation_first_seen_at=first_seen,
                          note=f"Calculated by niche-finder from YouTube data; not a YouTube "
                               f"metric. {rule.basis}")
        out.append(Metric(name=name, value=value, provenance=prov))
    return tuple(out)


def _raw(item: dict, fields: dict, provenance: Provenance) -> tuple[Metric, ...]:
    out = []
    for key, name in fields.items():
        value = _number(item, key)
        if value is not None:
            out.append(Metric(name=name, value=value, provenance=provenance))
    return tuple(out)


def channel_url(channel_id: str, handle: str | None) -> str:
    if handle and handle.startswith("@"):
        return f"https://www.youtube.com/{handle}"
    return f"https://www.youtube.com/channel/{channel_id}"


def map_video(item: dict, ctx: MappingContext) -> Content:
    """One element of `results` from /api/viral or /api/search."""
    if not isinstance(item, dict):
        raise ProviderError(PROVIDER_ID, f"video item must be an object, got {type(item).__name__}")
    video_id = item.get("videoId")
    channel_id = item.get("channelId")
    if not video_id or not channel_id:
        raise ProviderError(PROVIDER_ID, "video item without videoId/channelId")
    if not isinstance(video_id, str) or not isinstance(channel_id, str):
        raise ProviderError(PROVIDER_ID, "video item videoId/channelId must be text")
    _check_ids(ctx, video_id, channel_id)

    # niche-finder does not report per-item fetch times on these endpoints, so the time the
    # numbers were read from YouTube (`collected_at`) is unknown: None, not invented. What it does
    # report is `firstSeenAt`, when it first stored the item: kept as `foundation_first_seen_at`.
    # ViralTrack's own receive time is `Content.retrieved_at`.
    first_seen = foundation_first_seen_time(item.get("firstSeenAt"))
    raw = raw_provenance(ctx, None, first_seen)
    handle = _text(item, "channelUrl")
    followers = _number(item, "channelSubscribers")
    uploads = _number(item, "channelVideoCount")
    published_at = published_time(item.get("publishedAt"))
    creator = Creator(
        platform=Platform.YOUTUBE,
        creator_id=channel_id,
        name=_text(item, "channelTitle"),
        handle=handle,
        url=channel_url(channel_id, handle),
        followers=Metric("followers", followers, raw) if followers is not None else None,
        content_count=Metric("content_count", uploads, raw) if uploads is not None else None,
    )
    # "Short" is inferred upstream from duration; it is a label only with approval.
    content_type = ContentType.VIDEO
    if item.get("isShort") is True and ctx.policy.exposable("short_form_label"):
        content_type = ContentType.SHORT
    return Content(
        platform=Platform.YOUTUBE,
        content_id=video_id,
        content_type=content_type,
        url=_text(item, "url") or f"https://www.youtube.com/watch?v={video_id}",
        creator=creator,
        origin=ctx.origin,
        title=_text(item, "title"),
        thumbnail_url=_text(item, "thumbnail"),
        published_at=published_at,
        duration_seconds=duration_seconds(item.get("lengthSeconds")),
        language=_text(item, "language"),
        category=_text(item, "category"),
        metrics=_raw(item, RAW_VIDEO_METRICS, raw),
        derived=_derived(ctx, item, first_seen, published_at),
        retrieved_at=ctx.retrieved_at,
        provider=PROVIDER_ID,
    )


# The fields of a /api/channels/{id}/velocity video that ViralTrack reads. Everything else in that payload is
# ignored on purpose: vphLifetime, vph24h, viewsGained24h, acceleration and trend (rates and a classification;
# the 24-hour ones are withheld by D3-05), isShort (RESTRICTED: the platform returns no Shorts flag), ageHours
# and snapshots (bookkeeping). The payload carries no likes, comments, duration or thumbnail, so those stay
# unknown.
CREATOR_VIDEO_FIELDS = ("videoId", "title", "publishedAt", "views")


def map_creator_video(item: dict, creator: Creator, ctx: MappingContext) -> Content:
    """One element of `videos` in /api/channels/{id}/velocity, as a raw-only `Content`.

    A malformed entry fails the whole response (the D3 rule); nothing is dropped silently and no unknown value
    becomes a default. Only `CREATOR_VIDEO_FIELDS` are read, and only `views` becomes a metric."""
    if not isinstance(item, dict):
        raise ProviderError(PROVIDER_ID, f"creator video must be an object, got {type(item).__name__}")
    video_id = item.get("videoId")
    if not video_id or not isinstance(video_id, str):
        raise ProviderError(PROVIDER_ID, "creator video without a text videoId")
    _check_ids(ctx, video_id, creator.creator_id)
    raw = raw_provenance(ctx, None)       # the foundation reports no read time for these values
    return Content(
        platform=Platform.YOUTUBE,
        content_id=video_id,
        content_type=ContentType.VIDEO,
        url=f"https://www.youtube.com/watch?v={video_id}",
        creator=creator,
        origin=ctx.origin,
        title=_text(item, "title"),
        published_at=published_time(item.get("publishedAt")),
        metrics=_raw(item, {"views": "views"}, raw),
        retrieved_at=ctx.retrieved_at,
        provider=PROVIDER_ID,
    )


def map_channel(body: dict, ctx: MappingContext) -> Creator:
    """/api/channels/{channel_id}"""
    channel_id = body.get("channelId")
    profile = body.get("profile")
    if not channel_id or not isinstance(profile, dict):
        raise ProviderError(PROVIDER_ID, "channel payload without channelId/profile")
    _check_ids(ctx, None, channel_id)
    raw = raw_provenance(ctx, None)
    followers = None if profile.get("subscribersHidden") else _num(profile.get("subscribers"))
    uploads = _num(profile.get("videoCount"))
    handle = profile.get("handle")
    return Creator(
        platform=Platform.YOUTUBE,
        creator_id=channel_id,
        name=profile.get("title"),
        handle=handle,
        url=channel_url(channel_id, handle),
        followers=Metric("followers", followers, raw) if followers is not None else None,
        content_count=Metric("content_count", uploads, raw) if uploads is not None else None,
    )


def map_channel_point(point: dict, ctx: MappingContext) -> tuple[datetime, tuple[Metric, ...]] | None:
    """One element of /api/channels/{id}/history `points` (a stored snapshot).

    Requires a timezone-aware timestamp; naive or malformed timestamps return None instead of
    being assumed to be UTC."""
    raw_t = point.get("t")
    if not isinstance(raw_t, str):
        return None
    captured = parse_time(raw_t)
    if captured is None or captured.tzinfo is None:
        return None
    captured = captured.astimezone(timezone.utc)
    fields = {"subscribers": "followers", "videos": "content_count", "views": "total_views"}
    return captured, _raw(point, fields, raw_provenance(ctx, captured))


# Allow-list for /api/videos/trajectory and /api/videos/history: derived fields (`expected`,
# `baselineMedianViews`, `marks`, `ageHours`), unapproved metrics (`likeCount`, `commentCount`),
# and text fields (`title`, `channelTitle`) are intentionally discarded.
OBSERVATION_METRICS = frozenset({"views"})

_BATCH_WRITE_NOTE = (
    "Timestamps are the data source's batch database-write time in UTC, not the platform's internal "
    "read time."
)
_UNKNOWN_SEMANTICS_NOTE = (
    "Snapshot timestamp semantics are unknown; timestamps must not be treated as platform read times."
)
_ZERO_AMBIGUITY_NOTE = (
    "Zero view counts carry ambiguity because the data source coerces an omitted viewCount to 0."
)
_ZERO_POINT_NOTE = "zero view count may reflect omitted viewCount coerced to 0 by the data source"
_MISSING_POINT_NOTE = "view count missing in snapshot; kept as null"
_INVALID_POINT_NOTE = "view count invalid in snapshot; kept as null"
_MISSING_OR_INVALID_POINT_NOTE = "view count missing or invalid in snapshot; kept as null"
_AMBIGUOUS_TIME_NOTE = "timestamp missing, malformed, or lacking timezone offset"


def _validate_retention_window(retention_window_days: int) -> None:
    if (isinstance(retention_window_days, bool)
            or not isinstance(retention_window_days, int)
            or retention_window_days < 1):
        raise ValueError("retention_window_days must be a positive integer")


def _utc_now(now: datetime | None, ctx: MappingContext) -> datetime:
    ref = ctx.retrieved_at if now is None else now
    if ref.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")
    return ref.astimezone(timezone.utc)


def _build_observation_point(
    content_id: str,
    metric: str,
    raw_time,
    raw_value,
    semantics: TimestampSemantics,
    ctx: MappingContext,
    retention_window_days: int,
    cutoff: datetime,
    note_override: str | None = None,
) -> tuple[ObservationPoint, bool]:
    """Build one validated `ObservationPoint` from raw snapshot fields.

    Returns `(point, saw_zero)` where `saw_zero` is True only for an active (non-expired, timed)
    point whose value is `0` (`UNKNOWN_ZERO_AMBIGUITY`).
    """
    parsed_t = parse_time(raw_time) if isinstance(raw_time, str) else None
    raw_val = count(raw_value)
    if parsed_t is None or parsed_t.tzinfo is None:
        return (
            ObservationPoint(
                platform=Platform.YOUTUBE,
                content_id=content_id,
                metric_name=metric,
                value=raw_val,
                observed_at=None,
                timestamp_semantics=TimestampSemantics.UNKNOWN,
                source=RAW_SOURCE,
                adapter=ADAPTER_ID,
                origin=ctx.origin,
                kind=MetricKind.RAW,
                exposure=Exposure.ALLOWED,
                status=ObservationStatus.AMBIGUOUS_TIMESTAMP,
                retention_expires_at=None,
                note=note_override if note_override is not None else _AMBIGUOUS_TIME_NOTE,
            ),
            False,
        )

    obs_utc = parsed_t.astimezone(timezone.utc)
    expires_at = obs_utc + timedelta(days=retention_window_days)
    saw_zero = False
    note: str | None = None
    if obs_utc < cutoff:
        status = ObservationStatus.EXPIRED
        note = f"older than the {retention_window_days}-day retention window"
    elif raw_val is None:
        status = ObservationStatus.MISSING_METRIC
        note = _MISSING_POINT_NOTE if raw_value is None else _INVALID_POINT_NOTE
    elif raw_val == 0:
        saw_zero = True
        status = ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
        note = _ZERO_POINT_NOTE
    else:
        status = ObservationStatus.OBSERVED

    if note_override is not None:
        note = note_override

    return (
        ObservationPoint(
            platform=Platform.YOUTUBE,
            content_id=content_id,
            metric_name=metric,
            value=raw_val,
            observed_at=obs_utc,
            timestamp_semantics=semantics,
            source=RAW_SOURCE,
            adapter=ADAPTER_ID,
            origin=ctx.origin,
            kind=MetricKind.RAW,
            exposure=Exposure.ALLOWED,
            status=status,
            retention_expires_at=expires_at,
            note=note,
        ),
        saw_zero,
    )


def rebind_series_window(
    series: ObservationSeries,
    *,
    now: datetime,
    retention_window_days: int,
) -> ObservationSeries:
    """Re-evaluate `EXPIRED` status and `retention_expires_at` on a cached `ObservationSeries`.

    Preserves `AMBIGUOUS_TIMESTAMP` points untouched and keeps all original `series.notes`.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")
    _validate_retention_window(retention_window_days)
    now_utc = now.astimezone(timezone.utc)
    cutoff = now_utc - timedelta(days=retention_window_days)

    rebound: list[ObservationPoint] = []
    saw_zero = False
    for p in series.points:
        if p.status is ObservationStatus.AMBIGUOUS_TIMESTAMP or p.observed_at is None:
            rebound.append(p)
            continue

        obs_utc = p.observed_at.astimezone(timezone.utc)
        expires_at = obs_utc + timedelta(days=retention_window_days)
        if obs_utc < cutoff:
            status = ObservationStatus.EXPIRED
            note: str | None = f"older than the {retention_window_days}-day retention window"
        elif p.status is ObservationStatus.EXPIRED:
            if p.value is None:
                status = ObservationStatus.MISSING_METRIC
                note = _MISSING_OR_INVALID_POINT_NOTE
            elif p.value == 0:
                status = ObservationStatus.UNKNOWN_ZERO_AMBIGUITY
                note = _ZERO_POINT_NOTE
                saw_zero = True
            else:
                status = ObservationStatus.OBSERVED
                note = None
        else:
            status = p.status
            note = p.note
            if status is ObservationStatus.UNKNOWN_ZERO_AMBIGUITY:
                saw_zero = True

        rebound.append(replace(p, status=status, retention_expires_at=expires_at, note=note))

    notes = list(series.notes)
    if retention_window_days != series.retention_window_days:
        rebind_note = f"Re-evaluated against the active {retention_window_days}-day retention window."
        if rebind_note not in notes:
            notes.append(rebind_note)
    if saw_zero and _ZERO_AMBIGUITY_NOTE not in notes:
        notes.append(_ZERO_AMBIGUITY_NOTE)

    return ObservationSeries(
        platform=series.platform,
        content_id=series.content_id,
        metric_name=series.metric_name,
        origin=series.origin,
        timestamp_semantics=series.timestamp_semantics,
        retention_window_days=retention_window_days,
        points=tuple(rebound),
        notes=tuple(notes),
    )


def map_video_observations(
    body: dict,
    content_id: str,
    ctx: MappingContext,
    *,
    metric: str = "views",
    retention_window_days: int = 30,
    now: datetime | None = None,
) -> tuple[ObservationSeries | None, datetime | None]:
    """Map one video's entry from /api/videos/trajectory into raw `ObservationSeries`.

    Returns `(None, None)` when the video is absent from `body["videos"]` (or listed in `missing`).
    Returns `(series, published_at)` when present.
    - `t` is the foundation's batch DB-write time (`PROVIDER_WRITE_BATCH_UTC`), never YouTube read time.
    - Missing/invalid `views` stay `None` (`MISSING_METRIC`); never coerced to `0`.
    - `views == 0` is flagged `UNKNOWN_ZERO_AMBIGUITY` because upstream coerces omitted `viewCount` to `0`.
    - Naive/malformed timestamps are flagged `AMBIGUOUS_TIMESTAMP` with `observed_at=None`.
    """
    if metric not in OBSERVATION_METRICS:
        raise ValueError(f"unsupported observation metric {metric!r}; only 'views' is permitted")
    _validate_retention_window(retention_window_days)
    now_utc = _utc_now(now, ctx)
    videos = body.get("videos")
    if not isinstance(videos, list):
        raise ProviderError(PROVIDER_ID, "trajectory response has no videos list")
    entry = next(
        (v for v in videos if isinstance(v, dict) and v.get("videoId") == content_id),
        None,
    )
    if entry is None:
        return None, None
    channel_id = entry.get("channelId")
    if ctx.origin is DataOrigin.REAL_PROVIDER_DATA:
        if not _VIDEO_ID.fullmatch(content_id):
            raise ProviderError(PROVIDER_ID, f"{content_id!r} is not a YouTube video id")
        if isinstance(channel_id, str) and not _CHANNEL_ID.fullmatch(channel_id):
            raise ProviderError(PROVIDER_ID, f"{channel_id!r} is not a YouTube channel id")
    raw_points = entry.get("points")
    if not isinstance(raw_points, list):
        raise ProviderError(PROVIDER_ID, "trajectory video entry has no points list")

    cutoff = now_utc - timedelta(days=retention_window_days)
    published_at = published_time(entry.get("publishedAt"))

    points: list[ObservationPoint] = []
    saw_zero = False
    for pt in raw_points:
        if not isinstance(pt, dict):
            continue
        point, is_zero = _build_observation_point(
            content_id,
            metric,
            pt.get("t"),
            pt.get("views"),
            TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
            ctx,
            retention_window_days,
            cutoff,
        )
        saw_zero = saw_zero or is_zero
        points.append(point)

    notes: list[str] = [
        _BATCH_WRITE_NOTE,
        f"Snapshots are limited to the active {retention_window_days}-day retention window.",
    ]
    if saw_zero:
        notes.append(_ZERO_AMBIGUITY_NOTE)
    series = ObservationSeries(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name=metric,
        origin=ctx.origin,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        retention_window_days=retention_window_days,
        points=tuple(points),
        notes=tuple(notes),
    )
    return series, published_at


def map_history_entry(
    entry: dict,
    content_id: str,
    ctx: MappingContext,
    *,
    metric: str = "views",
    retention_window_days: int = 30,
    now: datetime | None = None,
) -> tuple[ObservationSeries, datetime | None, bool]:
    """Map one `videos[]` entry from `POST /api/videos/history` using a strict allow-list.

    Top-level keys read: `videoId`, `publishedAt`, `points`, `truncated`.
    Point keys read: `capturedAt`, `timestampSemantics`, `viewCount`.
    All other fields (including `likeCount`, `commentCount`, derived metrics, and text) are ignored.
    Returns `(series, published_at, truncated)`.
    """
    if metric not in OBSERVATION_METRICS:
        raise ValueError(f"unsupported observation metric {metric!r}; only 'views' is permitted")
    _validate_retention_window(retention_window_days)
    now_utc = _utc_now(now, ctx)
    if not isinstance(entry, dict):
        raise ProviderError(PROVIDER_ID, f"history video entry must be an object, got {type(entry).__name__}")
    if not isinstance(content_id, str) or not content_id:
        raise ProviderError(PROVIDER_ID, "history video content_id must be non-empty text")
    if entry.get("videoId") != content_id:
        raise ProviderError(PROVIDER_ID, "history video entry videoId does not match requested content_id")
    if ctx.origin is DataOrigin.REAL_PROVIDER_DATA and not _VIDEO_ID.fullmatch(content_id):
        raise ProviderError(PROVIDER_ID, f"{content_id!r} is not a YouTube video id")
    raw_points = entry.get("points")
    if not isinstance(raw_points, list):
        raise ProviderError(PROVIDER_ID, "history video entry has no points list")
    raw_truncated = entry.get("truncated", False)
    if raw_truncated is not None and not isinstance(raw_truncated, bool):
        raise ProviderError(PROVIDER_ID, "history video entry truncated field must be a boolean or null")
    truncated = bool(raw_truncated) if raw_truncated is not None else False

    cutoff = now_utc - timedelta(days=retention_window_days)
    published_at = published_time(entry.get("publishedAt"))

    timed_points: list[ObservationPoint] = []
    untimed_points: list[ObservationPoint] = []
    saw_zero = False
    skipped_points = 0
    for pt in raw_points:
        if not isinstance(pt, dict):
            skipped_points += 1
            continue
        raw_sem = pt.get("timestampSemantics")
        semantics = (
            TimestampSemantics.PROVIDER_WRITE_BATCH_UTC
            if isinstance(raw_sem, str) and raw_sem == "batch_write_utc"
            else TimestampSemantics.UNKNOWN
        )
        point, is_zero = _build_observation_point(
            content_id,
            metric,
            pt.get("capturedAt"),
            pt.get("viewCount"),
            semantics,
            ctx,
            retention_window_days,
            cutoff,
        )
        saw_zero = saw_zero or is_zero
        if point.observed_at is not None:
            timed_points.append(point)
        else:
            untimed_points.append(point)

    # Timsort is stable: equal timestamps retain relative order so conflicts remain visible.
    timed_points.sort(key=lambda p: p.observed_at)  # type: ignore[arg-type,return-value]
    ordered_points = tuple(timed_points + untimed_points)

    series_semantics = (
        TimestampSemantics.PROVIDER_WRITE_BATCH_UTC
        if any(
            p.timestamp_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC
            for p in timed_points
        )
        else TimestampSemantics.UNKNOWN
    )

    notes: list[str] = []
    if series_semantics is TimestampSemantics.PROVIDER_WRITE_BATCH_UTC:
        notes.append(_BATCH_WRITE_NOTE)
    elif ordered_points and all(
        p.timestamp_semantics is TimestampSemantics.UNKNOWN for p in ordered_points
    ):
        notes.append(_UNKNOWN_SEMANTICS_NOTE)
    notes.append(f"Snapshots are limited to the active {retention_window_days}-day retention window.")
    if saw_zero:
        notes.append(_ZERO_AMBIGUITY_NOTE)
    if truncated:
        notes.append("History response was truncated by the data source; earlier snapshots may be omitted.")
    if skipped_points:
        notes.append(
            f"{skipped_points} malformed snapshot entr{'y' if skipped_points == 1 else 'ies'} ignored"
        )

    series = ObservationSeries(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name=metric,
        origin=ctx.origin,
        timestamp_semantics=series_semantics,
        retention_window_days=retention_window_days,
        points=ordered_points,
        notes=tuple(notes),
    )
    return series, published_at, truncated


def map_history_response(
    body: dict,
    requested_ids: Sequence[str],
    ctx: MappingContext,
    *,
    metric: str = "views",
    retention_window_days: int = 30,
    now: datetime | None = None,
) -> tuple[
    dict[str, tuple[ObservationSeries, datetime | None, bool]],
    list[str],
    dict[str, str],
    list[str],
]:
    """Map a full `POST /api/videos/history` response for a batch of requested content IDs.

    Returns `(mapped, missing, failed, notes)` where:
    - `mapped`: `{content_id: (series, published_at, truncated)}` for valid requested entries.
    - `missing`: deduplicated `requested_ids` (in first-seen order) neither mapped nor failed.
    - `failed`: `{content_id: "invalid_response"}` for requested entries failing validation.
    - `notes`: sanitized batch-level notes (never leaking unexpected IDs or raw payloads).
    """
    if metric not in OBSERVATION_METRICS:
        raise ValueError(f"unsupported observation metric {metric!r}; only 'views' is permitted")
    _validate_retention_window(retention_window_days)
    now_utc = _utc_now(now, ctx)
    if not isinstance(body, dict) or not isinstance(body.get("videos"), list):
        raise ProviderError(PROVIDER_ID, "history response has no videos list")

    ordered_ids = list(dict.fromkeys(requested_ids))
    requested_set = set(ordered_ids)

    notes: list[str] = []
    raw_missing = body.get("missing")
    reported_missing: set[str] = set()
    if raw_missing is not None:
        if not isinstance(raw_missing, list):
            notes.append("history response missing field was malformed and ignored")
        else:
            malformed_missing = 0
            unexpected_missing = 0
            for item in raw_missing:
                if not isinstance(item, str) or not item:
                    malformed_missing += 1
                elif item not in requested_set:
                    unexpected_missing += 1
                else:
                    reported_missing.add(item)
            if malformed_missing:
                noun = "entry" if malformed_missing == 1 else "entries"
                notes.append(f"{malformed_missing} malformed missing {noun} ignored")
            if unexpected_missing:
                notes.append(
                    f"ignored {unexpected_missing} unexpected video id(s) in batch missing list"
                )

    mapped: dict[str, tuple[ObservationSeries, datetime | None, bool]] = {}
    failed: dict[str, str] = {}
    seen_ids: set[str] = set()
    malformed_count = 0
    unexpected_count = 0
    duplicate_count = 0
    any_video_truncated = False

    for entry in body["videos"]:
        if not isinstance(entry, dict):
            malformed_count += 1
            continue
        vid = entry.get("videoId")
        if not isinstance(vid, str) or not vid:
            malformed_count += 1
            continue
        if vid not in requested_set:
            unexpected_count += 1
            continue
        if vid in seen_ids:
            duplicate_count += 1
            continue
        if vid in reported_missing:
            seen_ids.add(vid)
            failed[vid] = "invalid_response"
            notes.append("batch response listed a video id in both videos and missing")
            continue
        seen_ids.add(vid)
        try:
            series, published_at, truncated = map_history_entry(
                entry,
                vid,
                ctx,
                metric=metric,
                retention_window_days=retention_window_days,
                now=now_utc,
            )
        except ProviderError:
            failed[vid] = "invalid_response"
            continue
        if truncated:
            any_video_truncated = True
        mapped[vid] = (series, published_at, truncated)

    if body.get("truncated") is True and not any_video_truncated:
        notes.append("history response was marked truncated by the data source")
    if unexpected_count:
        notes.append(
            f"{unexpected_count} unexpected video entr{'y' if unexpected_count == 1 else 'ies'} ignored"
        )
    if duplicate_count:
        notes.append(
            f"{duplicate_count} duplicate videoId entr{'y' if duplicate_count == 1 else 'ies'} ignored; "
            "kept first occurrence"
        )
    if malformed_count:
        notes.append(
            f"{malformed_count} malformed video entr{'y' if malformed_count == 1 else 'ies'} ignored"
        )

    missing = [cid for cid in ordered_ids if cid not in mapped and cid not in failed]
    return mapped, missing, failed, notes
