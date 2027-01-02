"""YouTube provider: adapter over the niche-finder foundation."""
from __future__ import annotations

import math
import random
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from viraltrack.config import (
    YOUTUBE_AMENDMENT_STATS_DAYS,
    YOUTUBE_ANALYTICS_AMENDMENT,
    YOUTUBE_DEFAULT_DAYS,
    YouTubeProviderSettings,
)
from viraltrack.domain import (
    Capability,
    CapabilityInfo,
    ContentPage,
    Creator,
    DataOrigin,
    IngestionDisabled,
    NotFound,
    ObservationSeries,
    Platform,
    PlatformCapabilities,
    ProviderAuthFailed,
    ProviderCredentialsMissing,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    QuotaExhausted,
    RateLimited,
    RestrictedMetric,
)
from viraltrack.intelligence import country as market
from viraltrack.intelligence import momentum as momentum_rules
from viraltrack.intelligence.taxonomy import ContentSignals
from viraltrack.providers.base import (
    CreatorSnapshot,
    DiscoveryQuery,
    IngestionResult,
    ObservationBatchResult,
    PlatformProvider,
    QuotaStatus,
    SearchQuery,
)
from viraltrack.providers.youtube import ingestion, mapping
from viraltrack.providers.youtube.cache import (
    OBSERVATIONS_CACHE_MAX_ENTRIES,
    OBSERVATIONS_MISS_TTL_SECONDS,
    OBSERVATIONS_TTL_SECONDS,
    ObservationCache,
    make_cache_key,
)
from viraltrack.providers.youtube.client import (
    PROVIDER_ID,
    READ_RETRY_BACKOFF_SECONDS,
    FoundationClient,
)
from viraltrack.providers.youtube.metric_policy import youtube_metric_policy

# A period: `all`, or a whole number of hours or days from 1 to 9999, lowercase, no leading zero. The
# foundation would also accept uppercase, zero, aliases and `m` (30 days); none of that is accepted here.
_PERIOD = re.compile(r"all|[1-9][0-9]{0,3}[hd]")
# Keyword collection: `all`, or a whole number of hours or days from 1 to 9999, lowercase, no leading zero.
_COLLECT_PERIOD = re.compile(r"all|[1-9][0-9]{0,3}[hd]")
_REGION = re.compile(r"^[A-Z]{2}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")

# ViralTrack sort key -> niche-finder `sort_by` (upstream discovery.SORTS).
# niche-finder's own defaults ("viral", "outlier") rank by RESTRICTED scores, so
# the adapter always sends an explicit sort that the policy has cleared.
#
# `_SORTS` and `_SORTS_NEEDING_APPROVAL` are the ONLY orders ViralTrack will request (D3-07): anything else is
# refused before a request is made, so an unknown name can never reach the foundation, which would otherwise
# fall back to its restricted `viral` order. A new order is added here and nowhere else.
_SORTS = {
    "views": "views",
    "published_at": "published",
}
# Restricted metrics: refused (RestrictedMetric) until the policy carries their approval.
_SORTS_NEEDING_APPROVAL = {
    "acceleration": "acceleration",
    "views_per_follower": "vsr",
    "outlier_score": "outlier",
    "outlier_score_age_adjusted": "outlier_adjusted",
    "viral_score": "viral",
}
_RAW_SORTS = {"views", "published_at"}
# Orders that are refused outright, with the reason. Ordering by a value discloses it, and the foundation's
# order can be wrong even where the value is hidden, so these are not sortable at all (owner decisions, D3).
_REFUSED_SORTS = {
    "views_per_hour_24h": "the foundation reports no snapshot time, so the recency of the rate is unknown",
    "views_gained_24h": "the foundation reports no snapshot time, so the recency of the rate is unknown",
    "views_per_hour_lifetime": "the foundation ranks an undated video by a fabricated rate (age 0 h) and "
                               "places it first; hiding the value does not remove it from the ordering",
    "engagement_rate": "the foundation counts a hidden like count as zero when it orders by this rate, so a "
                       "video with hidden likes is placed by an understated value that ViralTrack omits",
}
# A creator's video list is one window of at most this many videos: the foundation computes each video's rates
# one query at a time and has no offset or cap, so ViralTrack bounds it.
CREATOR_CONTENT_WINDOW = 200
# Classification metadata is read per item from the foundation's database and kept in memory this long.
SIGNALS_TTL_SECONDS = 600
SIGNALS_WORKERS = 8
SIGNALS_MAX_TAGS = 100
OBSERVATIONS_MAX_LIMIT = 500
OBSERVATIONS_BATCH_MAX_CHUNK = 100
OBSERVATIONS_BATCH_MAX_IDS = 500
READ_COOLDOWN_DEFAULT_SECONDS = 30
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_MARKET_NICHE = re.compile(r"^vt-market-[a-z]{2}-[\w-]{1,64}$", re.UNICODE)
_LIVE = frozenset({"live", "upcoming", "none"})

# The most subscribers a discovery query may allow a channel to have: a bounded limit, never "no limit".
MAX_CREATOR_FOLLOWERS = 1_000_000

CAPABILITIES = PlatformCapabilities({
    Capability.DISCOVER_CONTENT: CapabilityInfo(
        True, "Videos within the collected corpus filtered by raw values (period, channel "
              "subscribers, views, duration) via niche-finder /api/viral; not all of YouTube"),
    Capability.SEARCH_CONTENT: CapabilityInfo(
        True, "Search within the collected corpus (niche-finder /api/search); no quota"),
    Capability.GET_CONTENT: CapabilityInfo(
        False, "niche-finder exposes no single-video read endpoint"),
    Capability.GET_CREATOR: CapabilityInfo(
        True, "Channels already collected (niche-finder /api/channels/{id})"),
    Capability.CREATOR_CONTENT: CapabilityInfo(
        True, "A channel's newest collected videos (niche-finder /api/channels/{id}/velocity): title, "
              "publication time and views only, ordered by ViralTrack; no likes, comments, length or "
              "thumbnail; at most 200 videos"),
    Capability.CREATOR_HISTORY: CapabilityInfo(
        True, "Stored channel snapshots; limited by the retention policy"),
    Capability.CONTENT_HISTORY: CapabilityInfo(
        True, "Stored raw view snapshots for a video: single-video reads use niche-finder "
              "GET /api/videos/trajectory, and provider-level batch reads target the approved "
              "POST /api/videos/history contract (up to 100 IDs/request, chunked up to 500 IDs; "
              "pending upstream merge in pandich93/youtube-niche-finder). Timestamps are batch "
              "DB-write UTC times, omitted viewCount may be coerced to 0 upstream, derived fields "
              "are discarded, and reads are limited by the 30-day default retention policy"),
    Capability.GLOBAL_TRENDING: CapabilityInfo(
        False, "chart=mostPopular covers only Music, Movies and Gaming since 2025-07-21; "
               "YouTube offers no general trending feed"),
    Capability.SHORT_FORM: CapabilityInfo(
        True, "Duration filter on raw metadata (<= 180 s inclusive; zero, missing or invalid duration is "
              "not short), applied by ViralTrack. Not YouTube's Shorts classification; the 'short' label "
              "itself is RESTRICTED (the API has no Shorts flag)"),
    Capability.ENGAGEMENT_METRICS: CapabilityInfo(True, "likeCount, commentCount"),
    Capability.HASHTAGS: CapabilityInfo(False, "not exposed by the foundation's read API"),
    Capability.AUDIO: CapabilityInfo(False, "no YouTube API for trending audio"),
    Capability.COLLECT_CREATOR: CapabilityInfo(
        True, "Internal only. niche-finder POST /api/collect/channel (uploads playlist, ~1 unit "
              "per 50 videos); needs VT_YOUTUBE_INGESTION_ENABLED=true and the foundation's key"),
    Capability.COLLECT_QUERY: CapabilityInfo(
        True, "Internal only. niche-finder POST /api/collect/niche (search.list, 100 calls/day "
              "bucket); needs VT_YOUTUBE_INGESTION_ENABLED=true and the foundation's key"),
    Capability.REFRESH_STATS: CapabilityInfo(
        True, "Internal only. niche-finder POST /api/refresh; needs VT_YOUTUBE_INGESTION_ENABLED=true"),
    Capability.INGESTION_STATUS: CapabilityInfo(
        True, "Internal only. Quota left today as niche-finder GET /api/health reports it"),
    Capability.CONTENT_SIGNALS: CapabilityInfo(
        True, "Stored tags, the creator's altered/synthetic-content disclosure, declared channel country and "
              "broadcast status via niche-finder GET /api/inspect/video with fetch=false: read from the "
              "foundation's database only, never from YouTube, no quota. Descriptions are not exposed"),
    Capability.DISCOVERY_MARKETS: CapabilityInfo(
        True, "Markets of ViralTrack's own regional collections, read back from their niche labels "
              "(niche-finder GET /api/niches and /api/niches/{slug}/videos); other items have none"),
    Capability.DERIVED_VELOCITY: CapabilityInfo(
        True, "Views per hour from niche-finder snapshots (simple arithmetic), passed through "
              "as DERIVED; acceleration is RESTRICTED"),
})


def _check_period(period: str) -> str:
    if not isinstance(period, str) or not _PERIOD.fullmatch(period):
        raise ValueError("period must be 'all' or a whole number of hours or days from 1 to 9999, "
                         f"lowercase, such as 24h or 7d, got {period!r}")
    return period


def _check_collect_period(period: str | None) -> str | None:
    """The `period` to send with a keyword collection, or None to send none.

    None and `all` both mean "no publication limit" and send nothing, so the request body is the one
    ViralTrack always sent. Anything else must be exactly `N` + `h` or `d`, N from 1 to 9999. The foundation
    would read an empty string as "no limit", accept `0h` and uppercase, and give `m` the meaning of 30 days;
    none of that is accepted here, and nothing is normalised.
    """
    if period is None:
        return None
    if not isinstance(period, str) or not _COLLECT_PERIOD.fullmatch(period):
        raise ValueError("period must be 'all' or a whole number of hours or days from 1 to 9999, "
                         f"lowercase, such as 24h or 7d, got {period!r}")
    return None if period == "all" else period


PATH_ID_MAX_LENGTH = 128  # platform ids are far shorter (YouTube: 11 for a video, 24 for a channel)


def _path_id(value: str) -> str:
    """An id placed in a URL path: non-empty and fully percent-encoded (no '/', '..')."""
    if not value or not value.strip():
        raise ValueError("id must not be empty")
    if value.strip() in (".", ".."):
        # `quote` leaves dots alone and an HTTP client resolves a "." or ".." segment, so "/api/channels/.."
        # would be sent as "/api": a different route
        raise ValueError("id must not be a dot segment")
    if len(value) > PATH_ID_MAX_LENGTH:
        raise ValueError("id is too long")
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError("id must not contain control characters")
    return quote(value, safe="")


# The foundation's Shorts filters are never used: it decides "short" from a stored `is_short` flag before the
# duration, and the owner-approved `short_form` policy is a duration test (<= 180 s inclusive, unknown is not
# short). Both are sent as false explicitly (its /api/viral default would exclude Shorts), and ViralTrack
# applies the filter itself on `lengthSeconds`.
_NO_UPSTREAM_SHORTS_FILTER = {"only_shorts": "false", "exclude_shorts": "false"}
# With `short_form` set the foundation is asked for this many candidates, in the requested order, so that the
# duration filter has enough to choose `limit` items from; the foundation has no upper cap on `limit`.
_SHORT_FORM_FETCH_LIMIT = 1000


def _short_form_limit(query) -> tuple[int, int]:
    """(limit to send, limit to return), validated before any request. There is no pagination: one page of
    1 to 1000 items (the foundation has no offset and no cap; 1000 is ViralTrack's own bound)."""
    wanted = query.limit
    if isinstance(wanted, bool) or not isinstance(wanted, int) or not 1 <= wanted <= _SHORT_FORM_FETCH_LIMIT:
        raise ValueError(f"limit must be a whole number from 1 to {_SHORT_FORM_FETCH_LIMIT}, got {wanted!r}")
    if query.short_form is None:
        return wanted, wanted
    if not isinstance(query.short_form, bool):
        raise ValueError(f"short_form must be True, False or None, got {query.short_form!r}")
    return max(wanted, _SHORT_FORM_FETCH_LIMIT), wanted


class YouTubeProvider(PlatformProvider):
    provider_id = PROVIDER_ID
    platform = Platform.YOUTUBE

    def __init__(
        self,
        settings: YouTubeProviderSettings,
        http_client=None,
        clock=lambda: datetime.now(timezone.utc),
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
        retry_backoff_seconds: float = READ_RETRY_BACKOFF_SECONDS,
    ):
        self._client = FoundationClient(
            settings.base_url,
            settings.api_token,
            settings.timeout_seconds,
            http_client=http_client,
            collect_timeout_seconds=settings.ingestion.collect_timeout_seconds,
            sleep=sleep,
            jitter=jitter,
            clock=clock,
            retry_backoff_seconds=retry_backoff_seconds,
        )
        self._clock = clock
        self._origin = mapping.ORIGINS[settings.data_origin]
        self.metric_policy = youtube_metric_policy(settings.approvals)
        self._ingestion = settings.ingestion
        self._cooldown_until: datetime | None = None
        self._read_cooldown_until: datetime | None = None
        self._read_cooldown_lock = threading.Lock()
        self._signals: dict[str, tuple[float, ContentSignals]] = {}
        self._signals_lock = threading.Lock()
        self._observations_cache = ObservationCache(
            max_entries=OBSERVATIONS_CACHE_MAX_ENTRIES,
            hit_ttl_seconds=OBSERVATIONS_TTL_SECONDS,
            miss_ttl_seconds=OBSERVATIONS_MISS_TTL_SECONDS,
            monotonic=monotonic,
        )

    def capabilities(self) -> PlatformCapabilities:
        return CAPABILITIES

    def close(self) -> None:
        self._client.close()

    def _ctx(self) -> mapping.MappingContext:
        return mapping.MappingContext(origin=self._origin, policy=self.metric_policy,
                                      retrieved_at=self._clock())

    def _sort(self, key: str) -> str:
        if not isinstance(key, str):
            raise ValueError(f"sort must be text, got {type(key).__name__}")
        upstream = _SORTS.get(key) or _SORTS_NEEDING_APPROVAL.get(key)
        if upstream is None:
            if key in _REFUSED_SORTS:
                raise ValueError(f"sort {key!r} is not available: {_REFUSED_SORTS[key]}")
            raise ValueError(f"unknown sort {key!r}; use one of {', '.join(_SORTS)}")
        if key not in _RAW_SORTS:
            # ordering by a value discloses it, so it needs the same clearance as showing it
            self.metric_policy.require(key)
        return upstream

    def _page(self, body: dict, short_form: bool | None = None, limit: int | None = None) -> ContentPage:
        results = body.get("results")
        if not isinstance(results, list):
            raise ProviderError(PROVIDER_ID, "response has no results list")
        ctx = self._ctx()
        # D3-02: an entry that is not a valid video object fails the whole response (the same contract as an
        # item without ids); nothing is dropped silently and nothing malformed becomes a default.
        mapped = []
        for index, entry in enumerate(results):
            try:
                mapped.append(mapping.map_video(entry, ctx))
            except ProviderError as exc:
                raise ProviderError(PROVIDER_ID, f"results[{index}] is invalid: {exc.args[-1]}") from exc
        items, notes = _first_of_each(mapped)
        hint = body.get("hint")
        if isinstance(hint, str) and hint and not mapping.mentions_restricted_metric(hint):
            notes = (hint, *notes)
        funnel, funnel_note = mapping.map_funnel(body.get("funnel"))
        if funnel_note:
            notes += (funnel_note,)
        total = mapping.count(body.get("matched"))
        if short_form is not None:
            items = tuple(c for c in items if mapping.is_short_form(c.duration_seconds) is short_form)[:limit]
            total = None    # the foundation's total counts videos of every duration
            notes += (f"short_form is a duration filter (<= {mapping.SHORT_FORM_MAX_SECONDS} s, a video with "
                      "no known duration is not short) applied by ViralTrack after the foundation's funnel, "
                      "which therefore counts videos of every duration",)
            if len(results) >= _SHORT_FORM_FETCH_LIMIT:
                notes += (f"the filter saw only the first {_SHORT_FORM_FETCH_LIMIT} candidates",)
        return ContentPage(items=items, total=total, notes=notes, funnel=funnel)

    def discover_content(self, query: DiscoveryQuery) -> ContentPage:
        # Both thresholds are always sent. The foundation applies max_subscribers=10,000 and min_views=10,000
        # to any request that omits them (and the HTTP client drops None), so "unset" is made explicit here.
        followers = _bounded_followers(query.max_creator_followers)
        min_views = _min_views(query.min_views)
        fetch, wanted = _short_form_limit(query)
        region = query.region
        if region is not None and (not isinstance(region, str) or not _REGION.fullmatch(region)):
            raise ValueError(f"region must be an ISO 3166-1 alpha-2 code like US, got {region!r}")
        params = {
            "period": _check_period(query.period),
            "sort_by": self._sort(query.sort),
            "limit": fetch,
            "region": query.region,
            "niche": query.niche,
            "max_subscribers": followers,
            "min_views": min_views,
            # niche-finder filters by views per subscriber >= 1.0 unless told otherwise;
            # that metric is RESTRICTED, so it must not shape the result set either.
            "min_views_per_subscriber": 0,
            **_NO_UPSTREAM_SHORTS_FILTER,
        }
        return self._page(self._client.get("/api/viral", params), query.short_form, wanted)

    def search_content(self, query: SearchQuery) -> ContentPage:
        fetch, wanted = _short_form_limit(query)
        params = {
            "query": query.text,
            "period": _check_period(query.period),
            "sort_by": self._sort(query.sort),
            "limit": fetch,
            "niche": query.niche,
            **_NO_UPSTREAM_SHORTS_FILTER,
        }
        body = self._client.get("/api/search", params)
        page = self._page(body, query.short_form, wanted)
        if query.text and _no_topic_data(body):
            page = replace(page, notes=(*page.notes, NO_TOPIC_DATA_NOTE))
        return page

    def get_creator_content(self, creator_id: str, period: str = "all", limit: int = 24) -> ContentPage:
        """A creator's newest collected videos, raw fields only, ordered by publication time by ViralTrack.

        The foundation's list is selected newest-first but then ordered by the 24-hour view rate, which is
        withheld (D3-05), so its order is never used: items are sorted here by `published_at`, newest first,
        then by id, and undated items come last. An unknown creator is NotFound (the foundation answers an
        empty list with 200 for any id, which would be indistinguishable from "no videos"). Only the fields in
        `mapping.CREATOR_VIDEO_FIELDS` are read; the foundation's own note is not passed on."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= CREATOR_CONTENT_WINDOW:
            raise ValueError(
                f"limit must be a whole number from 1 to {CREATOR_CONTENT_WINDOW}, got {limit!r}")
        period = _check_period(period)
        creator = self.get_creator(creator_id)          # NotFound if it was never collected; validates the id
        body = self._client.get(f"/api/channels/{_path_id(creator_id)}/velocity",
                                {"period": period, "limit": limit})
        videos = body.get("videos")
        if not isinstance(videos, list):
            raise ProviderError(PROVIDER_ID, "creator videos response has no videos list")
        ctx = self._ctx()
        mapped = []
        for index, entry in enumerate(videos):
            try:
                mapped.append(mapping.map_creator_video(entry, creator, ctx))
            except ProviderError as exc:
                raise ProviderError(PROVIDER_ID, f"videos[{index}] is invalid: {exc.args[-1]}") from exc
        mapped.sort(key=lambda c: (c.published_at is None,
                                   -c.published_at.timestamp() if c.published_at else 0.0, c.content_id))
        items, notes = _first_of_each(mapped)
        # Fewer than asked for: the list is complete for the period. Otherwise there may be more.
        total = len(items) if len(videos) < limit else None
        return ContentPage(items=items, total=total, notes=notes)

    # ---- AI content intelligence: read-only, from the foundation's database, never from YouTube ----

    def get_content_signals(self, content_ids: list[str]) -> dict[str, ContentSignals]:
        ids = list(dict.fromkeys(i for i in content_ids if isinstance(i, str)))
        now = time.monotonic()
        out: dict[str, ContentSignals] = {}
        todo = []
        with self._signals_lock:
            for i in ids:
                hit = self._signals.get(i)
                if hit and hit[0] > now:
                    out[i] = hit[1]
                elif _VIDEO_ID.match(i):
                    todo.append(i)
                else:
                    out[i] = ContentSignals(found=False)
        if todo:
            with ThreadPoolExecutor(max_workers=min(SIGNALS_WORKERS, len(todo))) as pool:
                fetched = dict(zip(todo, pool.map(self._signals_of, todo)))
            expires = time.monotonic() + SIGNALS_TTL_SECONDS
            with self._signals_lock:
                for i, sig in fetched.items():
                    self._signals[i] = (expires, sig)
            out.update(fetched)
        return out

    def _signals_of(self, video_id: str) -> ContentSignals:
        # fetch=false and refresh=false: the foundation answers from its database and never calls YouTube.
        try:
            body = self._client.get(
                "/api/inspect/video", {"video_id": video_id, "fetch": "false", "refresh": "false"}
            )
        except NotFound:
            return ContentSignals(found=False)
        if body.get("found") is not True or not isinstance(body.get("video"), dict):
            return ContentSignals(found=False)
        video = body["video"]
        channel = body.get("channel") if isinstance(body.get("channel"), dict) else {}
        tags = video.get("tags") if isinstance(video.get("tags"), list) else []
        csm = video.get("containsSyntheticMedia")
        live = video.get("liveContent")
        return ContentSignals(
            found=True,
            tags=tuple(t.strip()[:100] for t in tags if isinstance(t, str) and t.strip())[:SIGNALS_MAX_TAGS],
            synthetic_disclosure=csm if isinstance(csm, bool) else None,
            creator_country=market.country_code(channel.get("country")),
            live_status=live if live in _LIVE else None,
        )

    def discovery_markets(self) -> dict[str, tuple[str, ...]]:
        found: dict[str, set[str]] = {}
        listed = self._client.get("/api/niches").get("niches")
        for niche in listed if isinstance(listed, list) else []:
            slug = niche.get("slug") if isinstance(niche, dict) else None
            if not isinstance(slug, str) or not _MARKET_NICHE.match(slug):
                continue
            code = market.market_of_slug(slug)
            body = self._client.get(f"/api/niches/{quote(slug, safe='')}/videos", {"period": "all"})
            for v in body.get("videos") or []:
                vid = v.get("videoId") if isinstance(v, dict) else None
                if isinstance(vid, str) and _VIDEO_ID.match(vid):
                    found.setdefault(vid, set()).add(code)
        return {k: tuple(sorted(v)) for k, v in found.items()}

    def check_ready(self) -> bool:
        """The foundation's GET /api/health (free, read-only, no quota) answered with ok=true."""
        return self._client.get("/api/health").get("ok") is True

    def get_creator(self, creator_id: str) -> Creator:
        return mapping.map_channel(self._client.get(f"/api/channels/{_path_id(creator_id)}"), self._ctx())

    def get_creator_history(self, creator_id: str) -> list[CreatorSnapshot]:
        body = self._client.get(f"/api/channels/{_path_id(creator_id)}/history")
        points = body.get("points")
        if not isinstance(points, list):
            raise ProviderError(PROVIDER_ID, "history response has no points list")
        ctx, out = self._ctx(), []
        for p in points:
            mapped = mapping.map_channel_point(p, ctx) if isinstance(p, dict) else None
            if mapped:
                out.append(CreatorSnapshot(captured_at=mapped[0], metrics=mapped[1]))
        return out

    def max_observation_window_days(self) -> int:
        if YOUTUBE_ANALYTICS_AMENDMENT in self.metric_policy.approvals:
            return YOUTUBE_AMENDMENT_STATS_DAYS
        return YOUTUBE_DEFAULT_DAYS

    def invalidate_observations(self, content_ids: Sequence[str] | None = None) -> int:
        """Evict cached historical observations for specific content IDs, or all entries."""
        return self._observations_cache.invalidate(content_ids)

    def _validate_content_id(self, content_id: str) -> str:
        if not isinstance(content_id, str) or not content_id.strip() or "," in content_id:
            raise ValueError("content_id must be a single non-empty id without commas")
        _path_id(content_id)  # reject dot segments, control chars, oversized ids
        if self._origin is DataOrigin.REAL_PROVIDER_DATA and not _VIDEO_ID.fullmatch(content_id):
            raise ValueError(f"{content_id!r} is not a valid YouTube video id")
        return content_id

    def _validate_observation_params(
        self,
        *,
        metric: str,
        window_days: int,
        limit: int | None,
        now: datetime | None,
    ) -> datetime:
        if metric not in mapping.OBSERVATION_METRICS:
            # Check policy to produce the clearest error for restricted names.
            if metric in self.metric_policy.rules:
                self.metric_policy.require(metric)
            raise ValueError(f"unsupported observation metric {metric!r}; only 'views' is permitted")
        max_window = self.max_observation_window_days()
        if (
            isinstance(window_days, bool)
            or not isinstance(window_days, int)
            or not 1 <= window_days <= max_window
        ):
            raise ValueError(f"window_days must be between 1 and {max_window}, got {window_days!r}")
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= OBSERVATIONS_MAX_LIMIT
        ):
            raise ValueError(f"limit must be between 1 and {OBSERVATIONS_MAX_LIMIT}, got {limit!r}")
        if now is not None:
            if now.tzinfo is None:
                raise ValueError("now must be timezone-aware (UTC)")
            return now.astimezone(timezone.utc)
        retrieved = self._clock()
        if retrieved.tzinfo is None:
            raise ValueError("now must be timezone-aware (UTC)")
        return retrieved.astimezone(timezone.utc)

    def _check_read_cooldown(self) -> None:
        with self._read_cooldown_lock:
            until = self._read_cooldown_until
            if until is None:
                return
            now = self._clock()
            if now.tzinfo is None:
                return
            now_utc = now.astimezone(timezone.utc)
            if now_utc >= until:
                self._read_cooldown_until = None
                return
            wait = max(1, math.ceil((until - now_utc).total_seconds()))
        raise RateLimited(
            PROVIDER_ID,
            "the foundation asked to wait; read cooldown still active",
            429,
            retry_after=wait,
        )

    def _record_read_cooldown(self, exc: RateLimited) -> None:
        seconds = exc.retry_after if exc.retry_after is not None else READ_COOLDOWN_DEFAULT_SECONDS
        if seconds <= 0:
            return
        now = self._clock()
        if now.tzinfo is None:
            return
        until = now.astimezone(timezone.utc) + timedelta(seconds=seconds)
        with self._read_cooldown_lock:
            if self._read_cooldown_until is None or until > self._read_cooldown_until:
                self._read_cooldown_until = until

    def _finalize_observation_series(
        self,
        series: ObservationSeries,
        *,
        effective_now: datetime,
        window_days: int,
        limit: int | None,
    ) -> tuple[ObservationSeries, bool]:
        rebound = mapping.rebind_series_window(
            series, now=effective_now, retention_window_days=window_days
        )
        if limit is None:
            return rebound, False
        cleaned = momentum_rules.clean_observations(
            rebound.points,
            now=effective_now,
            retention_window_days=window_days,
            expected_origin=rebound.origin,
        )
        notes = (*rebound.notes, *cleaned.caveats)
        pts = cleaned.points
        trimmed = False
        if len(pts) > limit:
            pts = pts[-limit:]
            trimmed = True
            notes = (*notes, f"trimmed to the {limit} most recent valid observations")
        final_series = ObservationSeries(
            platform=rebound.platform,
            content_id=rebound.content_id,
            metric_name=rebound.metric_name,
            origin=rebound.origin,
            timestamp_semantics=rebound.timestamp_semantics,
            retention_window_days=rebound.retention_window_days,
            points=pts,
            notes=tuple(dict.fromkeys(notes)),
        )
        return final_series, trimmed

    def get_content_observations(
        self,
        content_id: str,
        *,
        metric: str = "views",
        window_days: int = YOUTUBE_DEFAULT_DAYS,
        limit: int = 100,
    ) -> ObservationSeries:
        """Read stored raw view snapshots for one video via GET /api/videos/trajectory (zero quota)."""
        series, _published_at = self.get_content_observations_with_meta(
            content_id, metric=metric, window_days=window_days, limit=limit
        )
        return series

    def get_content_observations_with_meta(
        self,
        content_id: str,
        *,
        metric: str = "views",
        window_days: int = YOUTUBE_DEFAULT_DAYS,
        limit: int | None = 100,
        now: datetime | None = None,
    ) -> tuple[ObservationSeries, datetime | None]:
        """Same as `get_content_observations`, also returning `published_at` for age-bucket context.

        When `limit` is an integer, observation cleaning runs *before* slicing to the most recent
        `limit` valid observations so trailing invalid, expired, missing, or duplicate snapshots
        cannot displace valid ones. Pass `limit=None` to receive the full mapped series for
        callers (like the HTTP API) that need accurate exclusion counts before applying `limit`.
        """
        self._validate_content_id(content_id)
        effective_now = self._validate_observation_params(
            metric=metric, window_days=window_days, limit=limit, now=now
        )
        cache_key = make_cache_key(PROVIDER_ID, self._origin, content_id, metric, window_days)
        hit = self._observations_cache.get(cache_key, required_limit=limit, require_untruncated=True)
        if hit is not None:
            if hit.is_miss:
                raise NotFound(PROVIDER_ID, f"video {content_id!r} not found in foundation history")
            assert hit.series is not None
            final_series, _trimmed = self._finalize_observation_series(
                hit.series, effective_now=effective_now, window_days=window_days, limit=limit
            )
            return final_series, hit.published_at

        self._check_read_cooldown()
        try:
            body = self._client.get("/api/videos/trajectory", {"ids": content_id})
        except RateLimited as exc:
            self._record_read_cooldown(exc)
            raise

        ctx = mapping.MappingContext(
            origin=self._origin, policy=self.metric_policy, retrieved_at=effective_now
        )
        series, published_at = mapping.map_video_observations(
            body, content_id, ctx, metric=metric, retention_window_days=window_days, now=effective_now
        )
        if series is None:
            self._observations_cache.put_miss(cache_key)
            raise NotFound(PROVIDER_ID, f"video {content_id!r} not found in foundation history")
        self._observations_cache.put_hit(
            cache_key,
            series=series,
            published_at=published_at,
            fetched_limit=None,
            truncated=False,
        )
        final_series, _trimmed = self._finalize_observation_series(
            series, effective_now=effective_now, window_days=window_days, limit=limit
        )
        return final_series, published_at

    def get_content_observations_batch(
        self,
        content_ids: Sequence[str],
        *,
        metric: str = "views",
        window_days: int = YOUTUBE_DEFAULT_DAYS,
        limit_per_video: int = 100,
        now: datetime | None = None,
    ) -> ObservationBatchResult:
        """Read stored raw view snapshots for multiple videos via POST /api/videos/history (zero quota).

        Chunks sequentially at `OBSERVATIONS_BATCH_MAX_CHUNK` (100 IDs/request) up to
        `OBSERVATIONS_BATCH_MAX_IDS` (500 unique IDs). Reuses the bounded LRU observation cache
        (mapped domain objects only, never raw upstream JSON), honors read-side 429 cooldowns,
        and isolates missing or failed per-video outcomes without corrupting sibling results.
        """
        if not isinstance(content_ids, Sequence) or isinstance(content_ids, (str, bytes, bytearray)):
            raise ValueError("content_ids must be a sequence of non-empty string ids")
        validated_ids = [self._validate_content_id(cid) for cid in content_ids]
        unique_ids = list(dict.fromkeys(validated_ids))
        if not unique_ids:
            raise ValueError("content_ids must not be empty")
        if len(unique_ids) > OBSERVATIONS_BATCH_MAX_IDS:
            raise ValueError(
                f"at most {OBSERVATIONS_BATCH_MAX_IDS} unique content ids are allowed per batch, "
                f"got {len(unique_ids)}"
            )
        if (
            isinstance(limit_per_video, bool)
            or not isinstance(limit_per_video, int)
            or not 1 <= limit_per_video <= OBSERVATIONS_MAX_LIMIT
        ):
            raise ValueError(
                f"limit_per_video must be between 1 and {OBSERVATIONS_MAX_LIMIT}, got {limit_per_video!r}"
            )
        effective_now = self._validate_observation_params(
            metric=metric, window_days=window_days, limit=limit_per_video, now=now
        )

        series_out: dict[str, ObservationSeries] = {}
        published_out: dict[str, datetime | None] = {}
        missing_set: set[str] = set()
        failed_out: dict[str, str] = {}
        truncated_set: set[str] = set()
        notes: list[str] = []
        todo: list[str] = []

        use_cache = now is None
        for cid in unique_ids:
            if not use_cache:
                todo.append(cid)
                continue
            key = make_cache_key(PROVIDER_ID, self._origin, cid, metric, window_days)
            hit = self._observations_cache.get(key, required_limit=limit_per_video)
            if hit is None:
                todo.append(cid)
            elif hit.is_miss:
                missing_set.add(cid)
            else:
                assert hit.series is not None
                final_series, trimmed = self._finalize_observation_series(
                    hit.series,
                    effective_now=effective_now,
                    window_days=window_days,
                    limit=limit_per_video,
                )
                series_out[cid] = final_series
                published_out[cid] = hit.published_at
                if hit.truncated or trimmed:
                    truncated_set.add(cid)

        if todo:
            try:
                self._check_read_cooldown()
            except RateLimited:
                if not series_out:
                    raise
                for cid in todo:
                    failed_out[cid] = "rate_limited"
                notes.append(
                    "batch observation read skipped uncached items while read cooldown is active"
                )
                todo = []

        if todo:
            ctx = mapping.MappingContext(
                origin=self._origin, policy=self.metric_policy, retrieved_at=effective_now
            )
            since_iso = (effective_now - timedelta(days=window_days)).isoformat()
            until_iso = effective_now.isoformat()
            chunks_succeeded = 0
            last_error: ProviderError | None = None
            abort_code: str | None = None

            for start in range(0, len(todo), OBSERVATIONS_BATCH_MAX_CHUNK):
                chunk = todo[start : start + OBSERVATIONS_BATCH_MAX_CHUNK]
                if abort_code is not None:
                    for cid in chunk:
                        failed_out[cid] = abort_code
                    continue
                try:
                    body = self._client.post_read(
                        "/api/videos/history",
                        {
                            "ids": chunk,
                            "since": since_iso,
                            "until": until_iso,
                            "limitPerVideo": limit_per_video,
                        },
                    )
                except RateLimited as exc:
                    self._record_read_cooldown(exc)
                    last_error = exc
                    abort_code = "rate_limited"
                    for cid in chunk:
                        failed_out[cid] = abort_code
                    notes.append("batch observation read hit rate limit; remaining chunks were skipped")
                    continue
                except (ProviderAuthFailed, QuotaExhausted, ProviderCredentialsMissing) as exc:
                    last_error = exc
                    abort_code = _sanitized_error_code(exc)
                    for cid in chunk:
                        failed_out[cid] = abort_code
                    notes.append(
                        f"batch observation read stopped ({abort_code}); remaining chunks were skipped"
                    )
                    continue
                except ProviderError as exc:
                    code = _sanitized_error_code(exc)
                    last_error = exc
                    for cid in chunk:
                        failed_out[cid] = code
                    notes.append(f"batch observation chunk failed ({code}); partial results may be returned")
                    continue

                try:
                    mapped, chunk_missing, chunk_failed, chunk_notes = mapping.map_history_response(
                        body,
                        chunk,
                        ctx,
                        metric=metric,
                        retention_window_days=window_days,
                        now=effective_now,
                    )
                except ProviderError as exc:
                    last_error = exc
                    for cid in chunk:
                        failed_out[cid] = "invalid_response"
                    notes.append("batch observation chunk returned an unusable response")
                    continue

                chunks_succeeded += 1
                notes.extend(chunk_notes)
                for cid, (raw_series, pub_at, is_trunc) in mapped.items():
                    if use_cache:
                        key = make_cache_key(PROVIDER_ID, self._origin, cid, metric, window_days)
                        self._observations_cache.put_hit(
                            key,
                            series=raw_series,
                            published_at=pub_at,
                            fetched_limit=limit_per_video,
                            truncated=is_trunc,
                        )
                    final_series, trimmed = self._finalize_observation_series(
                        raw_series,
                        effective_now=effective_now,
                        window_days=window_days,
                        limit=limit_per_video,
                    )
                    series_out[cid] = final_series
                    published_out[cid] = pub_at
                    if is_trunc or trimmed:
                        truncated_set.add(cid)
                for cid in chunk_missing:
                    if use_cache:
                        key = make_cache_key(PROVIDER_ID, self._origin, cid, metric, window_days)
                        self._observations_cache.put_miss(key)
                    missing_set.add(cid)
                for cid, err_code in chunk_failed.items():
                    failed_out[cid] = err_code

            if chunks_succeeded == 0 and last_error is not None and not series_out:
                raise last_error

        return ObservationBatchResult(
            series=series_out,
            missing=tuple(cid for cid in unique_ids if cid in missing_set),
            failed=failed_out,
            truncated=tuple(cid for cid in unique_ids if cid in truncated_set),
            published_at=published_out,
            notes=tuple(dict.fromkeys(notes)),
        )

    # ingestion (internal only; spends YouTube quota through the foundation) ----

    def ingestion_status(self) -> QuotaStatus:
        self._require_ingestion()
        return ingestion.quota_status(self._client.get("/api/health"), self._clock())

    def collect_creator(self, creator_ref: str, max_items: int | None = None) -> IngestionResult:
        self._require_ingestion()
        ref = _ref(creator_ref)
        body = {"channel": ref, "max_videos": self._cap(max_items, "max_items")}
        self._preflight(search_calls=0)
        answer = self._post("/api/collect/channel", body)
        return ingestion.collect_result("collect_creator", answer, self._clock())

    def collect_query(self, text: str, pages: int = 1, region: str | None = None,
                      language: str | None = None, period: str | None = None) -> IngestionResult:
        self._require_ingestion()
        query = _ref(text)
        pages = self._cap(pages, "max_search_pages")
        period = _check_collect_period(period)      # before any request, the health check included
        if region is not None and not _REGION.match(region):
            raise ValueError(f"region must be an ISO 3166-1 alpha-2 code like US, got {region!r}")
        if language is not None and not _LANGUAGE.match(language):
            raise ValueError(f"language must be a code like en or pt-BR, got {language!r}")
        body = {"query": query, "pages": pages, "region": region, "language": language, "period": period}
        self._preflight(search_calls=pages)
        answer = self._post("/api/collect/niche", body)
        return ingestion.collect_result("collect_query", answer, self._clock())

    def collect_market(self, region: str, text: str, pages: int = 1, language: str | None = None,
                       period: str | None = None) -> IngestionResult:
        """A keyword collection for one market, stored under a ViralTrack market label so that the market
        can be read back (`discovery_markets`). The same guards and quota floor as `collect_query`."""
        self._require_ingestion()
        query = _ref(text)
        if not isinstance(region, str) or not _REGION.match(region):
            raise ValueError(f"region must be an ISO 3166-1 alpha-2 code like IN, got {region!r}")
        pages = self._cap(pages, "max_search_pages")
        period = _check_collect_period(period)
        if language is not None and not _LANGUAGE.match(language):
            raise ValueError(f"language must be a code like en or pt-BR, got {language!r}")
        body = {"query": query, "label": market.market_label(region, query), "pages": pages,
                "region": region, "language": language, "period": period}
        self._preflight(search_calls=pages)
        answer = self._post("/api/collect/niche", body)
        return ingestion.collect_result("collect_query", answer, self._clock())

    def refresh_stats(self, period: str = "7d", limit: int | None = None) -> IngestionResult:
        self._require_ingestion()
        body = {"scope": "recent", "period": _check_period(period),
                "limit": self._cap(limit, "max_items")}
        self._preflight(search_calls=0)
        return ingestion.refresh_result(self._post("/api/refresh", body), self._clock())

    def _require_ingestion(self) -> None:
        """First check of every ingestion call: nothing is sent while disabled."""
        if not self._ingestion.enabled:
            raise IngestionDisabled(PROVIDER_ID, "VT_YOUTUBE_INGESTION_ENABLED")

    def _cap(self, value: int | None, setting: str) -> int:
        cap = getattr(self._ingestion, setting)
        if value is None:
            return cap
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= cap:
            raise ValueError(f"must be between 1 and {cap} ({setting}), got {value!r}")
        return value

    def _preflight(self, search_calls: int) -> None:
        """Cooldown, credentials and quota floor, before anything that spends quota."""
        now = self._clock()
        if self._cooldown_until is not None and now < self._cooldown_until:
            wait = int((self._cooldown_until - now).total_seconds()) + 1
            raise RateLimited(PROVIDER_ID, "the foundation asked to wait; cooldown still active",
                              429, retry_after=wait)
        status = ingestion.quota_status(self._client.get("/api/health"), now)
        if not status.has_credentials:
            raise ProviderCredentialsMissing(
                PROVIDER_ID, "the foundation has no YOUTUBE_API_KEY configured")
        if status.units_left < self._ingestion.min_units_left:
            raise QuotaExhausted(PROVIDER_ID, f"{status.units_left} units left today, below the "
                                 f"floor of {self._ingestion.min_units_left} "
                                 "(VT_YOUTUBE_QUOTA_FLOOR_UNITS)")
        if search_calls and (status.search_calls_left
                             < search_calls + self._ingestion.min_search_calls_left):
            raise QuotaExhausted(PROVIDER_ID, f"{status.search_calls_left} search calls left "
                                 f"today; {search_calls} requested and "
                                 f"{self._ingestion.min_search_calls_left} kept in reserve "
                                 "(VT_YOUTUBE_QUOTA_FLOOR_SEARCH_CALLS)")

    def _post(self, path: str, body: dict) -> dict:
        try:
            return self._client.post(path, body)
        except RateLimited as exc:
            if exc.retry_after:
                self._cooldown_until = self._clock() + timedelta(seconds=exc.retry_after)
            raise


# With text, the foundation orders results by an embedding similarity (INTERNAL_ONLY: never mapped or
# returned). When no returned video has one, the order is not by relevance at all, and users are told so.
NO_TOPIC_DATA_NOTE = ("The data source has no topic data for these videos, so they are not ordered by "
                      "relevance to the search text.")


def _no_topic_data(body: dict) -> bool:
    """True when results exist and none carries a similarity value. Only the presence is read."""
    results = body.get("results")
    if not isinstance(results, list) or not results:
        return False
    return all(not isinstance(r, dict) or r.get("semanticScore") is None for r in results)


def _bounded_followers(value: int | None) -> int:
    """The subscriber ceiling to send: unset is the approved maximum (a bounded limit, never "no limit");
    a given value must be a whole number from 0 to that maximum. 0 keeps only channels with 0 or hidden
    subscribers."""
    if value is None:
        return MAX_CREATOR_FOLLOWERS
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_CREATOR_FOLLOWERS:
        raise ValueError(f"max_creator_followers must be a whole number from 0 to "
                         f"{MAX_CREATOR_FOLLOWERS:,} (a bounded limit), got {value!r}")
    return value


def _min_views(value: int | None) -> int:
    """The minimum views to send: unset is 0, which the foundation treats as "no views filter"."""
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"min_views must be a whole number of 0 or more, got {value!r}")
    return value


def _first_of_each(contents: list) -> tuple[tuple, tuple[str, ...]]:
    """One item per video id, in the foundation's order: the first occurrence wins (that is its rank) and
    later ones are dropped whole, never merged. Only the canonical id is compared. A note says how many were
    dropped and how many differed from the first, so a collapse is never silent."""
    first: dict = {}
    dropped = different = 0
    for content in contents:
        kept = first.get(content.content_id)
        if kept is None:
            first[content.content_id] = content
            continue
        dropped += 1
        different += content != kept
    notes = ()
    if dropped:
        notes = (f"{dropped} duplicate video id entr{'y' if dropped == 1 else 'ies'} dropped "
                 f"({different} with different data); the first occurrence of each id was kept",)
    return tuple(first.values()), notes


def _sanitized_error_code(exc: ProviderError) -> str:
    if isinstance(exc, RateLimited):
        return "rate_limited"
    if isinstance(exc, QuotaExhausted):
        return "quota_exhausted"
    if isinstance(exc, ProviderCredentialsMissing):
        return "provider_credentials_missing"
    if isinstance(exc, ProviderAuthFailed):
        return "provider_auth_failed"
    if isinstance(exc, ProviderTimeout):
        return "provider_timeout"
    if isinstance(exc, ProviderUnavailable):
        return "provider_unavailable"
    return "provider_error"


def _ref(value: str) -> str:
    """A channel reference or search text sent in a JSON body."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("must not be empty")
    value = value.strip()
    if len(value) > 200:
        raise ValueError("must be at most 200 characters")
    return value


__all__ = [
    "CAPABILITIES",
    "OBSERVATIONS_BATCH_MAX_CHUNK",
    "OBSERVATIONS_BATCH_MAX_IDS",
    "OBSERVATIONS_CACHE_MAX_ENTRIES",
    "OBSERVATIONS_MISS_TTL_SECONDS",
    "OBSERVATIONS_TTL_SECONDS",
    "RestrictedMetric",
    "YouTubeProvider",
]
