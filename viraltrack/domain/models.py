"""Platform-neutral content model.

Every number that came from outside ViralTrack is a `Metric` carrying its
`Provenance`: which provider produced it, from which upstream source, when it
was collected, and whether it is raw platform data or derived by software.
Raw and derived metrics live in separate collections so they cannot be mixed
up when displayed or stored.

Every record also says whether it is real provider data or demo/test data, and
`Content` only accepts metrics whose exposure is ALLOWED (see metric_policy).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from viraltrack.domain.metric_policy import Exposure


class Platform(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    TIKTOK = "tiktok"


class ContentType(str, Enum):
    VIDEO = "video"
    SHORT = "short"   # YouTube Short / Instagram Reel / TikTok video
    UNKNOWN = "unknown"


class DataOrigin(str, Enum):
    REAL_PROVIDER_DATA = "real_provider_data"  # read from a platform through a provider
    DEMO = "demo"                              # synthetic demo corpus (e.g. niche-finder seed_demo)
    TEST = "test"                              # test fixtures


class MetricKind(str, Enum):
    RAW = "raw"          # returned by the platform API as-is
    DERIVED = "derived"  # calculated by software from raw data


@dataclass(frozen=True)
class Provenance:
    provider: str            # ViralTrack provider id, e.g. "youtube"
    source: str              # who produced the value, e.g. "youtube-data-api", "niche-finder"
    collected_at: datetime | None  # when the provider last read it; None = unknown
    kind: MetricKind
    origin: DataOrigin
    adapter: str             # which ViralTrack adapter produced it, e.g. "youtube/niche-finder-http"
    exposure: Exposure       # ALLOWED, or the reason it may not be shown
    note: str | None = None  # formula or caveat, shown to users for derived values
    # The upstream (foundation) store's own "first seen" time for the item, in UTC: when the
    # foundation first inserted the row. It is neither ViralTrack's receive time (that is
    # `Content.retrieved_at`) nor the time the value was read from the platform (that is
    # `collected_at`, which stays None while unknown). Never a substitute for either.
    # A naive datetime is refused.
    foundation_first_seen_at: datetime | None = None

    def __post_init__(self):
        if self.foundation_first_seen_at is not None:
            if self.foundation_first_seen_at.tzinfo is None:
                raise ValueError("foundation_first_seen_at must be timezone-aware (UTC)")
            object.__setattr__(self, "foundation_first_seen_at",
                               self.foundation_first_seen_at.astimezone(timezone.utc))


@dataclass(frozen=True)
class Metric:
    name: str
    value: float | int
    provenance: Provenance


@dataclass(frozen=True)
class Creator:
    platform: Platform
    creator_id: str
    name: str | None = None
    handle: str | None = None
    url: str | None = None
    followers: Metric | None = None
    content_count: Metric | None = None


@dataclass(frozen=True)
class Content:
    platform: Platform
    content_id: str
    content_type: ContentType
    url: str
    creator: Creator
    origin: DataOrigin
    title: str | None = None
    thumbnail_url: str | None = None
    published_at: datetime | None = None
    duration_seconds: int | None = None
    language: str | None = None
    region: str | None = None
    category: str | None = None
    hashtags: tuple[str, ...] = ()
    metrics: tuple[Metric, ...] = ()          # RAW only
    derived: tuple[Metric, ...] = ()          # DERIVED only
    retrieved_at: datetime | None = None      # when ViralTrack read it from the provider
    provider: str = ""

    def __post_init__(self):
        everything = list(self.metrics + self.derived)
        everything += [m for m in (self.creator.followers, self.creator.content_count) if m]
        for m in everything:
            if m.provenance.exposure is not Exposure.ALLOWED:
                raise ValueError(f"metric {m.name!r} is {m.provenance.exposure.value}; "
                                 "it cannot be part of user-facing content")
            if m.provenance.origin is not self.origin:
                raise ValueError(f"metric {m.name!r} origin {m.provenance.origin.value} "
                                 f"differs from content origin {self.origin.value}")
        for m in self.metrics:
            if m.provenance.kind is not MetricKind.RAW:
                raise ValueError(f"metric {m.name!r} is not raw; put it in `derived`")
        for m in self.derived:
            if m.provenance.kind is not MetricKind.DERIVED:
                raise ValueError(f"metric {m.name!r} is not derived; put it in `metrics`")

    def metric(self, name: str) -> Metric | None:
        return next((m for m in self.metrics + self.derived if m.name == name), None)


@dataclass(frozen=True)
class FunnelStage:
    """One step of a discovery funnel: how many items were left after `step` was applied."""
    step: str
    remaining: int

    def __post_init__(self):
        if not isinstance(self.step, str) or not self.step.strip():
            raise ValueError("a funnel step needs a non-empty name")
        if isinstance(self.remaining, bool) or not isinstance(self.remaining, int) or self.remaining < 0:
            raise ValueError("a funnel count must be a non-negative integer (a boolean is not a count)")


@dataclass(frozen=True)
class ContentPage:
    items: tuple[Content, ...]
    total: int | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)
    # None: the provider reported no funnel (unknown). (): it reported an empty one. Never inferred.
    funnel: tuple[FunnelStage, ...] | None = None


class ObservationStatus(str, Enum):
    """Data-quality state of one historical raw-metric observation."""
    OBSERVED = "observed"
    MISSING_METRIC = "missing_metric"
    UNKNOWN_ZERO_AMBIGUITY = "unknown_zero_ambiguity"
    AMBIGUOUS_TIMESTAMP = "ambiguous_timestamp"
    EXPIRED = "expired"
    UNAVAILABLE = "unavailable"


class TimestampSemantics(str, Enum):
    """What an observation's timestamp actually represents."""
    PROVIDER_WRITE_BATCH_UTC = "provider_write_batch_utc"
    PROVIDER_READ_UTC = "provider_read_utc"
    UNKNOWN = "unknown"


def _utc_aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must be timezone-aware (UTC)")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class ObservationPoint:
    """One timestamped observation of a single permitted raw metric.

    Raw-only, platform-neutral, and fail-closed: missing values stay `None`, naive timestamps
    are refused, and restricted/derived metrics cannot enter this model.
    """
    platform: Platform
    content_id: str
    metric_name: str
    value: int | None
    observed_at: datetime | None
    timestamp_semantics: TimestampSemantics
    source: str
    adapter: str
    origin: DataOrigin
    kind: MetricKind
    exposure: Exposure
    status: ObservationStatus
    retention_expires_at: datetime | None
    note: str | None = None

    def __post_init__(self):
        if not isinstance(self.content_id, str) or not self.content_id.strip():
            raise ValueError("content_id must be a non-empty string")
        if not isinstance(self.metric_name, str) or not self.metric_name.strip():
            raise ValueError("metric_name must be a non-empty string")
        if self.kind is not MetricKind.RAW:
            raise ValueError(f"observation metric {self.metric_name!r} must be RAW, got {self.kind.value}")
        if self.exposure is not Exposure.ALLOWED:
            raise ValueError(f"observation metric {self.metric_name!r} is {self.exposure.value}; "
                             "it cannot enter ObservationPoint")
        if self.value is not None:
            if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
                raise ValueError("observation value must be a non-negative integer or None")
        observed = _utc_aware(self.observed_at, "observed_at")
        expires = _utc_aware(self.retention_expires_at, "retention_expires_at")
        if observed is not None and expires is not None and expires < observed:
            raise ValueError("retention_expires_at cannot precede observed_at")
        if self.status is ObservationStatus.OBSERVED:
            if observed is None:
                raise ValueError("OBSERVED point must carry a valid UTC observed_at")
            if self.value is None:
                raise ValueError("OBSERVED point cannot have value=None (use MISSING_METRIC)")
        if self.status is ObservationStatus.MISSING_METRIC and self.value is not None:
            raise ValueError("MISSING_METRIC point must have value=None")
        object.__setattr__(self, "observed_at", observed)
        object.__setattr__(self, "retention_expires_at", expires)


@dataclass(frozen=True)
class ObservationSeries:
    """Ordered or unordered raw observations for a single content item and metric."""
    platform: Platform
    content_id: str
    metric_name: str
    origin: DataOrigin
    timestamp_semantics: TimestampSemantics
    retention_window_days: int
    points: tuple[ObservationPoint, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        if (isinstance(self.retention_window_days, bool)
                or not isinstance(self.retention_window_days, int)
                or self.retention_window_days < 1):
            raise ValueError("retention_window_days must be a positive integer")
        for p in self.points:
            if p.platform is not self.platform:
                raise ValueError(f"point platform {p.platform.value} differs from {self.platform.value}")
            if p.content_id != self.content_id:
                raise ValueError(f"point content_id {p.content_id!r} differs from {self.content_id!r}")
            if p.metric_name != self.metric_name:
                raise ValueError(f"point metric {p.metric_name!r} differs from {self.metric_name!r}")
            if p.origin is not self.origin:
                raise ValueError(f"point origin {p.origin.value} differs from {self.origin.value}")
