"""AI Content Intelligence routes (read-only): /api/v1/ai/content, /summary, /countries, /opportunities.

Each request reads one window of the collected corpus through the provider (the same approved discovery path,
bounded follower limit and raw sorts as /discover), the stored classification metadata (read from the data
source's database only, never from the platform), and the markets of ViralTrack's regional collections. It
classifies at request time and stores nothing. Gaming content is excluded (owner decision). Restricted
metrics are never read: the inputs are titles, creator tags, the platform's synthetic-content disclosure,
declared channel country, language, duration, broadcast status, publication time and raw views.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, Query

from viraltrack.api import schemas, serialize
from viraltrack.domain import Capability, DataOrigin
from viraltrack.domain.errors import NotFound, ProviderError, RateLimited, UnsupportedCapability
from viraltrack.intelligence import corpus, opportunities, production_manifest
from viraltrack.intelligence import momentum as momentum_rules
from viraltrack.intelligence.classifier import CLASSIFIER_VERSION
from viraltrack.intelligence.corpus import ClassifiedItem, Filters
from viraltrack.intelligence.momentum import VideoMomentum
from viraltrack.intelligence.taxonomy import (
    DEFAULT_AI_STATUSES,
    AIStatus,
    ContentCategory,
    FormatType,
)
from viraltrack.providers.base import DiscoveryQuery, PlatformProvider
from viraltrack.providers.youtube.provider import MAX_CREATOR_FOLLOWERS

CORPUS_LIMIT = 500
logger = logging.getLogger(__name__)
CORPUS_TTL_SECONDS = 60
RECENT_ITEMS = 8
PAGE_SIZE_MAX = 100
PERIOD_PATTERN = r"^(all|[1-9][0-9]{0,3}[hd])$"
COUNTRY_VALUE = r"^([A-Z]{2}|unknown)$"
LANGUAGE_VALUE = r"^([a-z]{2,3}|unknown)$"
OPPORTUNITY_KEY_PATTERN = r"^[A-Za-z0-9_|]{3,160}$"
OBSERVATION_BATCH_CAP = 500
OBSERVATION_WINDOW_DAYS = 30
OBSERVATION_LIMIT_PER_VIDEO = 100

CORPUS_NOTE = (
    "Counts describe the collected corpus examined for this answer, not the platform and not any country's "
    "market."
)
CLASSIFICATION_NOTE = (
    "AI status is decided from evidence in the title, the creator's tags and the platform's "
    "synthetic-content "
    "disclosure; video descriptions are not available. Unknown means not enough evidence, not human-made."
)
FORMAT_NOTE = (
    "short_form is a length tag (1 to 180 s), not the platform's own Shorts classification, which is not "
    "available."
)
GAMING_NOTE = "Gaming content is excluded from AI Content Intelligence."
MUSIC_NOTE = (
    "Music styles and vocal presence come only from explicit wording in titles and creator tags; "
    "unspecified or unknown means the wording does not say, not that the style is absent."
)

Status = schemas.AIStatusName
Category = schemas.CategoryName
Format = schemas.FormatName
Vocal = schemas.VocalName
MusicStyle = schemas.MusicStyleFilter


@dataclass(frozen=True)
class Corpus:
    items: list[ClassifiedItem]        # examined items, Gaming excluded
    examined: int
    excluded: int
    meta: dict


class CorpusCache:
    """One corpus load per (platform, period) at a time, shared for `ttl` seconds.

    A page asks for several AI views at once (summary, content, filter options) and each view needs the
    same corpus. Without sharing, every view re-read up to CORPUS_LIMIT classification records from the
    data source, and a few concurrent views exceeded the data source's per-minute request limit. Concurrent
    requests for the same key now wait for the one load in flight and reuse its result.

    When the data source answers 429, the cache pauses: until its Retry-After (or PAUSE_DEFAULT seconds)
    has passed, requests fail at once with RateLimited and the remaining wait, without asking the data source
    again. Nothing is persisted; it is process memory only.
    """

    PAUSE_DEFAULT = 30

    def __init__(self, ttl: float = CORPUS_TTL_SECONDS, monotonic: Callable[[], float] = time.monotonic):
        self._ttl = ttl
        self._now = monotonic
        self._lock = threading.Lock()
        self._entries: dict[tuple, tuple[float, Corpus]] = {}
        self._loading: dict[tuple, threading.Lock] = {}
        self._paused_until = 0.0

    def _fresh(self, key: tuple) -> Corpus | None:
        now = self._now()
        if now < self._paused_until:
            wait = math.ceil(self._paused_until - now)
            raise RateLimited(
                "youtube", f"the data source asked to wait; retry in {wait} s", 429, retry_after=wait
            )
        hit = self._entries.get(key)
        return hit[1] if hit and now - hit[0] < self._ttl else None

    def get(self, key: tuple, build: Callable[[], Corpus]) -> Corpus:
        with self._lock:
            found = self._fresh(key)
            if found is not None:
                return found
            gate = self._loading.setdefault(key, threading.Lock())
        with gate:
            with self._lock:
                found = self._fresh(key)
                if found is not None:
                    return found
            try:
                value = build()
            except RateLimited as exc:
                with self._lock:
                    self._paused_until = self._now() + (exc.retry_after or self.PAUSE_DEFAULT)
                raise
            with self._lock:
                self._entries[key] = (self._now(), value)
            return value


def install(
    app: FastAPI,
    provider_for: Callable[[str], PlatformProvider],
    origin: DataOrigin,
    errors: dict,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    cache: CorpusCache | None = None,
) -> None:
    shared = cache or CorpusCache()

    def load(platform: str, period: str) -> Corpus:
        return shared.get((platform, period), lambda: build_corpus(platform, period))

    def build_corpus(platform: str, period: str) -> Corpus:
        provider = provider_for(platform)
        page = provider.discover_content(
            DiscoveryQuery(
                period=period,
                limit=CORPUS_LIMIT,
                max_creator_followers=MAX_CREATOR_FOLLOWERS,
                sort="views",
            )
        )
        contents = list(page.items)
        signals = provider.get_content_signals([c.content_id for c in contents])
        markets = provider.discovery_markets()
        everything = corpus.build(contents, signals, markets, clock())
        kept = corpus.included(everything)
        seen = [
            m.provenance.foundation_first_seen_at
            for c in contents
            for m in (c.metric("views"),)
            if m is not None and m.provenance.foundation_first_seen_at is not None
        ]
        notes = [CORPUS_NOTE, CLASSIFICATION_NOTE, FORMAT_NOTE, GAMING_NOTE, MUSIC_NOTE]
        notes += [n for n in page.notes if n not in notes]
        limit_reached = len(contents) >= CORPUS_LIMIT
        if limit_reached:
            notes.append(
                f"Only the {CORPUS_LIMIT} most viewed collected videos of the period were examined; counts "
                "may be incomplete."
            )
        meta = dict(
            platform="youtube",
            data_origin=origin.value,
            demo=serialize.is_demo(origin),
            period=period,
            candidates_examined=len(contents),
            candidate_limit=CORPUS_LIMIT,
            candidate_limit_reached=limit_reached,
            excluded_gaming=len(everything) - len(kept),
            signals_missing=sum(1 for i in everything if not i.signals_found),
            collected_from=min(seen) if seen else None,
            collected_to=max(seen) if seen else None,
            classifier_version=CLASSIFIER_VERSION,
            notes=notes,
        )
        return Corpus(kept, len(contents), len(everything) - len(kept), meta)

    def filters(
        status, category, format, creator_country, discovery_country, language, vocal=None, music_style=None
    ) -> Filters:
        return Filters(
            vocals=tuple(vocal or ()),
            music_styles=tuple(music_style or ()),
            statuses=tuple(AIStatus(s) for s in status) if status else DEFAULT_AI_STATUSES,
            categories=tuple(ContentCategory(c) for c in category or ()),
            formats=tuple(FormatType(f) for f in format or ()),
            creator_countries=tuple(creator_country or ()),
            discovery_countries=tuple(discovery_country or ()),
            languages=tuple(language or ()),
        )

    common = dict(responses=errors, tags=["ai-intelligence"])

    def q_status():
        return Query(None, description="AI statuses; default CONFIRMED_AI and LIKELY_AI")

    def q_vocal():
        return Query(None, description="AI music only: VOCAL, INSTRUMENTAL or UNKNOWN")

    def q_style():
        return Query(None, description="AI music only; UNSPECIFIED = a music item with no style evidence")

    @app.get(
        "/api/v1/ai/content",
        response_model=schemas.AIPage,
        summary="Collected videos with their AI classification, format and country dimensions.",
        **common,
    )
    def ai_content(
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        category: list[Category] | None = Query(None),
        format: list[Format] | None = Query(None),
        creator_country: list[str] | None = Query(None, description="ISO codes or 'unknown'"),
        discovery_country: list[str] | None = Query(None, description="ISO codes or 'unknown'"),
        language: list[str] | None = Query(None, description="language codes or 'unknown'"),
        vocal: list[Vocal] | None = q_vocal(),
        music_style: list[MusicStyle] | None = q_style(),
        sort: Literal["views", "published_at"] = Query("views"),
        platform: schemas.PlatformName = Query("youtube"),
        page: int = Query(1, ge=1, le=CORPUS_LIMIT),
        page_size: int = Query(24, ge=1, le=PAGE_SIZE_MAX),
    ):
        _check_codes(creator_country, discovery_country, language)
        c = load(platform, period)
        f = filters(
            status, category, format, creator_country, discovery_country, language, vocal, music_style
        )
        matching = corpus.order(corpus.apply(c.items, f), sort)
        start = (page - 1) * page_size
        chunk = matching[start : start + page_size]
        return schemas.AIPage(
            data=[ai_video(i) for i in chunk],
            meta=schemas.AIPageMeta(
                **c.meta,
                sort=sort,
                page=page,
                page_size=page_size,
                returned=len(chunk),
                total=len(matching),
                has_more=start + page_size < len(matching),
            ),
        )

    @app.get(
        "/api/v1/ai/summary",
        response_model=schemas.AISummary,
        summary="Counts of the classified corpus by status, category, format, confidence, country and "
        "language.",
        **common,
    )
    def ai_summary(
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        category: list[Category] | None = Query(None),
        format: list[Format] | None = Query(None),
        creator_country: list[str] | None = Query(None),
        discovery_country: list[str] | None = Query(None),
        language: list[str] | None = Query(None),
        vocal: list[Vocal] | None = q_vocal(),
        music_style: list[MusicStyle] | None = q_style(),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        _check_codes(creator_country, discovery_country, language)
        c = load(platform, period)
        f = filters(
            status, category, format, creator_country, discovery_country, language, vocal, music_style
        )
        matching = corpus.apply(c.items, f)
        recent = corpus.order(matching, "published_at")[:RECENT_ITEMS]
        return schemas.AISummary(
            meta=schemas.CorpusMeta(**c.meta),
            matching=len(matching),
            by_status=counts(c.items, corpus.by_status),
            by_category=counts(matching, corpus.by_category),
            by_format=counts(matching, corpus.by_format),
            by_confidence=counts(matching, corpus.by_confidence),
            by_creator_country=counts(matching, corpus.by_creator_country),
            by_discovery_country=counts(matching, corpus.by_discovery_country),
            by_language=counts(matching, corpus.by_language),
            by_vocal=counts(matching, corpus.by_vocal),
            by_music_style=counts(matching, corpus.by_music_style),
            recent=[ai_video(i) for i in recent],
        )

    @app.get(
        "/api/v1/ai/countries",
        response_model=schemas.AICountries,
        summary="Per-country breakdown of the classified corpus (creator-declared or discovery market).",
        **common,
    )
    def ai_countries(
        basis: Literal["creator", "discovery"] = Query("creator"),
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        category: list[Category] | None = Query(None),
        format: list[Format] | None = Query(None),
        country: list[str] | None = Query(None, description="limit to these ISO codes or 'unknown'"),
        language: list[str] | None = Query(None),
        vocal: list[Vocal] | None = q_vocal(),
        music_style: list[MusicStyle] | None = q_style(),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        _check_codes(country, None, language)
        c = load(platform, period)
        matching = corpus.apply(
            c.items, filters(status, category, format, None, None, language, vocal, music_style)
        )
        key = corpus.by_creator_country if basis == "creator" else corpus.by_discovery_country
        rows = []
        for value, _ in counts(matching, key, raw=True):
            if country and value not in country:
                continue
            members = [i for i in matching if value in key(i)]
            rows.append(schemas.CountryRow(country=value, **breakdown(members)))
        return schemas.AICountries(
            meta=schemas.CorpusMeta(**c.meta),
            basis=basis,
            country_source=(
                "creator_declared_channel_country" if basis == "creator" else "viraltrack_regional_collection"
            ),
            total_items=len(matching),
            worldwide=schemas.CorpusBreakdown(**breakdown(matching)),
            data=rows,
        )

    @app.get(
        "/api/v1/ai/opportunities",
        response_model=schemas.AIOpportunities,
        summary="Groups of AI content in the corpus, with evidence and an original creative brief for each.",
        **common,
    )
    def ai_opportunities(
        basis: Literal["creator", "discovery"] = Query("creator"),
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        category: list[Category] | None = Query(None),
        format: list[Format] | None = Query(None),
        creator_country: list[str] | None = Query(None),
        discovery_country: list[str] | None = Query(None),
        language: list[str] | None = Query(None),
        vocal: list[Vocal] | None = q_vocal(),
        music_style: list[MusicStyle] | None = q_style(),
        min_items: int = Query(opportunities.MIN_ITEMS_DEFAULT, ge=2, le=50),
        limit: int = Query(20, ge=1, le=50),
        q: str | None = Query(
            None,
            max_length=100,
            description="Case-insensitive search across title, summary, themes, country, language, "
            "category, format",
        ),
        theme: list[str] | None = Query(None),
        lifecycle: list[schemas.LifecycleStageName] | None = Query(None),
        momentum: list[schemas.MomentumStatusName] | None = Query(None),
        freshness: list[Literal["fresh", "recent", "established", "unknown"]] | None = Query(None),
        competition: list[Literal["low", "moderate", "high"]] | None = Query(None),
        evidence_confidence: list[Literal["low", "medium", "high"]] | None = Query(None),
        evidence_label: list[schemas.HistoricalEvidenceLabelName] | None = Query(None),
        production_difficulty: list[schemas.DifficultyName] | None = Query(None),
        sort: schemas.OpportunitySortName = Query("evidence_and_recency"),
        page: int = Query(1, ge=1, le=50),
        page_size: int | None = Query(None, ge=1, le=50),
        include_observations: bool = Query(False),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        _check_codes(creator_country, discovery_country, language)
        c = load(platform, period)
        f = filters(
            status, category, format, creator_country, discovery_country, language, vocal, music_style
        )
        matching = corpus.apply(c.items, f)
        eval_now = _eval_now(clock)
        if include_observations:
            video_momenta, obs_meta, obs_notes = _load_observations_for_items(
                provider_for(platform), matching, eval_now
            )
        else:
            video_momenta, obs_meta, obs_notes = None, None, []
        found_all = opportunities.find(
            matching,
            basis,
            min_items,
            now=eval_now,
            video_momenta=video_momenta,
            observation_meta=obs_meta,
            corpus_limit_reached=bool(c.meta.get("candidate_limit_reached", False)),
        )
        ranked = opportunities.filter_and_rank(
            found_all,
            search=q,
            lifecycles=lifecycle or (),
            momentum_levels=momentum or (),
            freshness_levels=freshness or (),
            competition_levels=competition or (),
            confidence_levels=evidence_confidence or (),
            evidence_labels=evidence_label or (),
            production_difficulties=production_difficulty or (),
            themes_filter=theme or (),
            sort=sort,
        )
        effective_page_size = page_size if page_size is not None else limit
        start = (page - 1) * effective_page_size
        chunk = ranked[start : start + effective_page_size]
        meta = {**c.meta, "notes": [*c.meta["notes"], *obs_notes]}
        return schemas.AIOpportunities(
            meta=schemas.CorpusMeta(**meta),
            basis=basis,
            min_items=min_items,
            sort=sort,
            page=page,
            page_size=effective_page_size,
            returned=len(chunk),
            total=len(ranked),
            has_more=start + effective_page_size < len(ranked),
            summary=schemas.RadarSummaryOut(**opportunities.summarize_radar(ranked)),
            facets=schemas.RadarFacetsOut(**opportunities.compute_facets(found_all)),
            data=[opportunity(o) for o in chunk],
        )

    @app.get(
        "/api/v1/ai/opportunities/facets",
        response_model=schemas.AIOpportunityFacetsResponse,
        summary="Summary counts and available filter values for Opportunity Radar.",
        **common,
    )
    def ai_opportunity_facets(
        basis: Literal["creator", "discovery"] = Query("creator"),
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        category: list[Category] | None = Query(None),
        format: list[Format] | None = Query(None),
        creator_country: list[str] | None = Query(None),
        discovery_country: list[str] | None = Query(None),
        language: list[str] | None = Query(None),
        vocal: list[Vocal] | None = q_vocal(),
        music_style: list[MusicStyle] | None = q_style(),
        min_items: int = Query(opportunities.MIN_ITEMS_DEFAULT, ge=2, le=50),
        include_observations: bool = Query(False),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        _check_codes(creator_country, discovery_country, language)
        c = load(platform, period)
        f = filters(
            status, category, format, creator_country, discovery_country, language, vocal, music_style
        )
        matching = corpus.apply(c.items, f)
        eval_now = _eval_now(clock)
        if include_observations:
            video_momenta, obs_meta, obs_notes = _load_observations_for_items(
                provider_for(platform), matching, eval_now
            )
        else:
            video_momenta, obs_meta, obs_notes = None, None, []
        found_all = opportunities.find(
            matching,
            basis,
            min_items,
            now=eval_now,
            video_momenta=video_momenta,
            observation_meta=obs_meta,
            corpus_limit_reached=bool(c.meta.get("candidate_limit_reached", False)),
        )
        meta = {**c.meta, "notes": [*c.meta["notes"], *obs_notes]}
        return schemas.AIOpportunityFacetsResponse(
            meta=schemas.CorpusMeta(**meta),
            basis=basis,
            min_items=min_items,
            summary=schemas.RadarSummaryOut(**opportunities.summarize_radar(found_all)),
            facets=schemas.RadarFacetsOut(**opportunities.compute_facets(found_all)),
        )

    @app.get(
        "/api/v1/ai/opportunities/{opportunity_key}",
        response_model=schemas.AIOpportunityDetail,
        summary="Full detail for one opportunity group, with optional per-item observation previews.",
        responses={
            **errors,
            404: {"model": schemas.ErrorOut, "description": "Unknown opportunity"},
        },
        tags=["ai-intelligence"],
    )
    def ai_opportunity_detail(
        opportunity_key: str,
        basis: Literal["creator", "discovery"] | None = Query(None),
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        min_items: int = Query(opportunities.MIN_ITEMS_DEFAULT, ge=2, le=50),
        include_observations: bool = Query(False),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        if not re.fullmatch(OPPORTUNITY_KEY_PATTERN, opportunity_key):
            raise ValueError("invalid opportunity key")
        if (
            basis is not None
            and opportunity_key.endswith(("|creator", "|discovery"))
            and not opportunity_key.endswith(f"|{basis}")
        ):
            raise ValueError("basis does not match opportunity key")
        if basis is not None:
            effective_basis = basis
        elif opportunity_key.endswith("|discovery"):
            effective_basis = "discovery"
        else:
            effective_basis = "creator"
        c = load(platform, period)
        f = filters(status, None, None, None, None, None)
        matching = corpus.apply(c.items, f)
        eval_now = _eval_now(clock)
        corpus_limit_reached = bool(c.meta.get("candidate_limit_reached", False))
        found_base = opportunities.find(
            matching,
            effective_basis,
            min_items,
            now=eval_now,
            corpus_limit_reached=corpus_limit_reached,
        )
        target = next((o for o in found_base if o.key == opportunity_key), None)
        if target is None:
            raise NotFound("youtube", opportunity_key)

        obs_notes: list[str] = []
        previews: list[schemas.AIOpportunityObservationPreview] = []
        if include_observations:
            group_members = [
                i
                for i in matching
                if i.classification.category is target.category
                and i.classification.format.format_type is target.format_type
                and i.country.language_code == target.language_code
                and (
                    i.country.creator_country == target.country
                    if effective_basis == "creator"
                    else (
                        target.country in i.country.discovery_countries
                        if target.country is not None
                        else not i.country.discovery_countries
                    )
                )
            ]
            video_momenta, obs_meta, obs_notes = _load_observations_for_items(
                provider_for(platform), group_members, eval_now
            )
            found_with_obs = opportunities.find(
                matching,
                effective_basis,
                min_items,
                now=eval_now,
                video_momenta=video_momenta,
                observation_meta=obs_meta,
                corpus_limit_reached=corpus_limit_reached,
            )
            target = next((o for o in found_with_obs if o.key == opportunity_key), target)
            if video_momenta is not None:
                for ev in target.evidence[:10]:
                    cid = ev.content.content_id
                    vm = video_momenta.get(cid)
                    if vm is None:
                        continue
                    previews.append(
                        schemas.AIOpportunityObservationPreview(
                            content_id=cid,
                            momentum_status=vm.status.value,
                            reason=vm.reason,
                            observation_count=vm.observation_count,
                            span_hours=vm.span_hours,
                            views_delta=vm.views_delta,
                            views_per_day=vm.views_per_day,
                            negative_delta_detected=vm.negative_delta_detected,
                            age_bucket=vm.age_bucket,
                        )
                    )

        meta = {**c.meta, "notes": [*c.meta["notes"], *obs_notes]}
        return schemas.AIOpportunityDetail(
            meta=schemas.CorpusMeta(**meta),
            basis=effective_basis,
            min_items=min_items,
            data=opportunity(target),
            observation_previews=previews,
            observation_notes=obs_notes,
        )

    @app.get(
        "/api/v1/ai/opportunities/{opportunity_key}/creative-package",
        response_model=schemas.AICreativePackageResponse,
        summary="Deterministic Phase 3D creative package and Phase 4 production manifest for an opportunity.",
        responses={
            **errors,
            404: {"model": schemas.ErrorOut, "description": "Unknown opportunity"},
        },
        tags=["ai-intelligence"],
    )
    def ai_opportunity_creative_package(
        opportunity_key: str,
        basis: Literal["creator", "discovery"] | None = Query(None),
        period: str = Query("30d", pattern=PERIOD_PATTERN),
        status: list[Status] | None = q_status(),
        min_items: int = Query(opportunities.MIN_ITEMS_DEFAULT, ge=2, le=50),
        include_observations: bool = Query(False),
        strategy_id: str | None = Query(None, max_length=64, pattern=r"^[a-z0-9_-]{3,64}$"),
        aspect_ratio: schemas.AspectRatioName | None = Query(None),
        target_duration_seconds: int | None = Query(None, ge=15, le=3600),
        platform: schemas.PlatformName = Query("youtube"),
    ):
        if not re.fullmatch(OPPORTUNITY_KEY_PATTERN, opportunity_key):
            raise ValueError("invalid opportunity key")
        if (
            basis is not None
            and opportunity_key.endswith(("|creator", "|discovery"))
            and not opportunity_key.endswith(f"|{basis}")
        ):
            raise ValueError("basis does not match opportunity key")
        if basis is not None:
            effective_basis = basis
        elif opportunity_key.endswith("|discovery"):
            effective_basis = "discovery"
        else:
            effective_basis = "creator"

        c = load(platform, period)
        f = filters(status, None, None, None, None, None)
        matching = corpus.apply(c.items, f)
        eval_now = _eval_now(clock)
        corpus_limit_reached = bool(c.meta.get("candidate_limit_reached", False))
        found_base = opportunities.find(
            matching,
            effective_basis,
            min_items,
            now=eval_now,
            corpus_limit_reached=corpus_limit_reached,
        )
        target = next((o for o in found_base if o.key == opportunity_key), None)
        if target is None:
            raise NotFound("youtube", opportunity_key)

        obs_notes: list[str] = []
        if include_observations:
            group_members = [
                i
                for i in matching
                if i.classification.category is target.category
                and i.classification.format.format_type is target.format_type
                and i.country.language_code == target.language_code
                and (
                    i.country.creator_country == target.country
                    if effective_basis == "creator"
                    else (
                        target.country in i.country.discovery_countries
                        if target.country is not None
                        else not i.country.discovery_countries
                    )
                )
            ]
            video_momenta, obs_meta, obs_notes = _load_observations_for_items(
                provider_for(platform), group_members, eval_now
            )
            found_with_obs = opportunities.find(
                matching,
                effective_basis,
                min_items,
                now=eval_now,
                video_momenta=video_momenta,
                observation_meta=obs_meta,
                corpus_limit_reached=corpus_limit_reached,
            )
            target = next((o for o in found_with_obs if o.key == opportunity_key), target)

        pkg = production_manifest.build_production_package(
            target,
            strategy_id=strategy_id,
            aspect_ratio=aspect_ratio,
            target_duration_seconds=target_duration_seconds,
            data_origin=origin.value,
            generated_at=eval_now,
        )
        meta = {**c.meta, "notes": [*c.meta["notes"], *obs_notes]}
        return schemas.AICreativePackageResponse(
            meta=schemas.CorpusMeta(**meta),
            basis=effective_basis,
            min_items=min_items,
            persistence_note=(
                "Generated on demand via read-only GET with deterministic templates (no LLM). "
                "Nothing is stored on the server; save edits locally or export the Phase 4 JSON manifest."
            ),
            data=schemas.CreativePackageOut(**pkg),
        )

    @app.get(
        "/api/v1/ai/schemas/production-manifest",
        summary="JSON Schema (Draft 2020-12) for the Phase 4 production-manifest/1.0.0 contract.",
        tags=["ai-intelligence"],
    )
    def ai_production_manifest_schema():
        return schemas.ProductionManifestOut.model_json_schema()


def _eval_now(clock: Callable[[], datetime]) -> datetime:
    raw_now = clock()
    if raw_now.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime")
    return raw_now.astimezone(timezone.utc)


def _load_observations_for_items(
    provider: PlatformProvider,
    items: list[ClassifiedItem],
    eval_now: datetime,
) -> tuple[dict[str, VideoMomentum] | None, dict[str, object] | None, list[str]]:
    unique_ids = list(dict.fromkeys(i.content.content_id for i in items))
    if not unique_ids:
        return (
            {},
            {
                "source_status": "available",
                "requested_ids": set(),
                "missing_ids": set(),
                "failed_ids": set(),
                "truncated_ids": set(),
            },
            [],
        )
    if not provider.capabilities().supports(Capability.CONTENT_HISTORY):
        return (
            None,
            {
                "source_status": "unavailable",
                "requested_ids": set(unique_ids),
                "missing_ids": set(),
                "failed_ids": set(),
                "truncated_ids": set(),
            },
            [
                "Historical observations are not supported by this provider; "
                "momentum remains not_enough_data."
            ],
        )
    batch_ids = unique_ids[:OBSERVATION_BATCH_CAP]
    try:
        batch = provider.get_content_observations_batch(
            batch_ids,
            metric="views",
            window_days=OBSERVATION_WINDOW_DAYS,
            limit_per_video=OBSERVATION_LIMIT_PER_VIDEO,
            now=eval_now,
        )
    except (UnsupportedCapability, RateLimited, ProviderError, ValueError):
        return (
            None,
            {
                "source_status": "unavailable",
                "requested_ids": set(batch_ids),
                "missing_ids": set(),
                "failed_ids": set(),
                "truncated_ids": set(),
            },
            [
                "Historical observations are currently unavailable; "
                "momentum remains not_enough_data."
            ],
        )

    missing_set = set(batch.missing)
    failed_set = set(batch.failed.keys())
    truncated_set = set(batch.truncated)
    video_momenta: dict[str, VideoMomentum] = {}
    for cid, series in batch.series.items():
        try:
            cleaned = momentum_rules.clean_observations(
                series.points,
                now=eval_now,
                retention_window_days=series.retention_window_days,
                expected_origin=series.origin,
            )
            video_momenta[cid] = momentum_rules.compute_momentum_from_cleaned(
                cleaned,
                now=eval_now,
                published_at=batch.published_at.get(cid),
            )
        except ValueError:
            logger.warning("Skipping invalid observation series for item %r", cid)
            failed_set.add(cid)
    source_status = (
        "partial"
        if (
            missing_set
            or failed_set
            or truncated_set
            or len(video_momenta) < len(batch_ids)
        )
        else "available"
    )
    parts = [f"{len(video_momenta)} series loaded"]
    if missing_set:
        parts.append(f"{len(missing_set)} missing")
    if failed_set:
        parts.append(f"{len(failed_set)} failed")
    if truncated_set:
        parts.append(f"{len(truncated_set)} truncated")
    notes = [f"Historical observations requested for {len(batch_ids)} item(s): {', '.join(parts)}."]
    if len(unique_ids) > OBSERVATION_BATCH_CAP:
        notes.append(
            f"Observation reads were capped at {OBSERVATION_BATCH_CAP} unique item(s) per request."
        )
    return (
        video_momenta,
        {
            "source_status": source_status,
            "requested_ids": set(batch_ids),
            "missing_ids": missing_set,
            "failed_ids": failed_set,
            "truncated_ids": truncated_set,
        },
        notes,
    )


def _check_codes(countries, more_countries, languages) -> None:
    for value in [*(countries or ()), *(more_countries or ())]:
        if not re.match(COUNTRY_VALUE, value):
            raise ValueError("country values must be ISO 3166-1 alpha-2 codes like IN, or 'unknown'")
    for value in languages or ():
        if not re.match(LANGUAGE_VALUE, value):
            raise ValueError("language values must be codes like kn or en, or 'unknown'")


def counts(items, key, raw: bool = False):
    pairs = corpus.count_by(items, key)
    return pairs if raw else [schemas.Count(key=k, count=n) for k, n in pairs]


def breakdown(members: list[ClassifiedItem]) -> dict:
    """The fields of schemas.CorpusBreakdown, all counted over the same members."""
    dated = [m.content.published_at for m in members if m.content.published_at]
    return dict(
        items=len(members),
        by_status=counts(members, corpus.by_status),
        by_confidence=counts(members, corpus.by_confidence),
        by_category=counts(members, corpus.by_category),
        by_format=counts(members, corpus.by_format),
        by_language=counts(members, corpus.by_language),
        by_vocal=counts(members, corpus.by_vocal),
        by_music_style=counts(members, corpus.by_music_style),
        by_published_day=sorted(counts(members, corpus.by_published_day), key=lambda x: x.key),
        newest_published_at=max(dated) if dated else None,
    )


def ai_video(i: ClassifiedItem) -> schemas.AIVideo:
    c = i.classification
    d = i.country
    return schemas.AIVideo(
        video=serialize.video(i.content),
        classification=schemas.AIClassificationOut(
            status=c.status.value,
            confidence=c.confidence.value,
            category=c.category.value,
            reason=c.reason,
            category_reason=c.category_reason,
            evidence_sources=list(c.evidence_sources),
            evidence=list(c.evidence),
            classifier_version=c.classifier_version,
            classified_at=c.classified_at,
        ),
        format=schemas.FormatOut(
            format_type=c.format.format_type.value,
            format_confidence=c.format.format_confidence.value,
            reason=c.format.reason,
            duration_seconds=i.content.duration_seconds,
        ),
        country=schemas.CountryOut(
            discovery_countries=list(d.discovery_countries),
            discovery_source=d.discovery_source,
            creator_country=d.creator_country,
            creator_country_source=d.creator_country_source,
            creator_country_confidence=d.creator_country_confidence.value,
            language_code=d.language_code,
            language_source=d.language_source,
        ),
        music=(
            schemas.MusicOut(
                vocal=i.music.vocal.value,
                vocal_reason=i.music.vocal_reason,
                styles=[s.value for s in i.music.styles],
                style_evidence=list(i.music.style_evidence),
                rules_version=i.music.rules_version,
            )
            if i.music
            else None
        ),
    )


def opportunity(o: opportunities.Opportunity) -> schemas.Opportunity:
    return schemas.Opportunity(
        key=o.key,
        category=o.category.value,
        format_type=o.format_type.value,
        language_code=o.language_code,
        country=o.country,
        country_basis=o.country_basis,
        item_count=o.item_count,
        newest_published_at=o.newest_published_at,
        themes=[schemas.Theme(term=t, items=n) for t, n in o.themes],
        summary=o.summary,
        evidence=[
            schemas.EvidenceItem(
                id=i.content.content_id,
                url=i.content.url,
                title=i.content.title,
                creator_name=i.content.creator.name,
                published_at=i.content.published_at,
                views=serialize.metric(i.content.metric("views")),
                status=i.classification.status.value,
                category=i.classification.category.value,
            )
            for i in o.evidence
        ],
        assessment=schemas.Assessment(**o.assessment),
        brief=schemas.CreativeBrief(**o.brief),
        title=o.title,
        lifecycle=schemas.LifecycleOut(**o.lifecycle) if o.lifecycle else None,
        theme_details=[schemas.ThemeDetailOut(**d) for d in o.theme_details],
        music_profile_summary=(
            schemas.MusicProfileSummaryOut(**o.music_profile_summary)
            if o.music_profile_summary
            else None
        ),
        date_range=schemas.DateRangeOut(**o.date_range) if o.date_range else None,
        observation_coverage=(
            schemas.ObservationCoverageOut(**o.observation_coverage)
            if o.observation_coverage
            else None
        ),
        explanation=(
            schemas.OpportunityExplanationOut(**o.explanation) if o.explanation else None
        ),
        ranking_reason=o.ranking_reason,
    )
