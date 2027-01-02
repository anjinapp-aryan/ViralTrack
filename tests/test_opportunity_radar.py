"""Comprehensive offline test suite for ViralTrack Phase 3C — Opportunity Radar.

Covers:
1. Multilingual theme extraction (themes.py)
2. Lifecycle classification (lifecycle.py)
3. Five-dimension assessment (assessment.py opportunity-dimensions/1.1.0)
4. Opportunity engine & 14-scenario synthetic fixtures (opportunities.py + radar_fixtures.py)
5. FastAPI endpoint integration, guards, observation batching, clock injection, cache isolation,
   CORS, and OpenAPI schema checks.

Strictly offline: zero live network, zero database, zero quota spend.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone, tzinfo

import pytest
from fastapi.testclient import TestClient

from viraltrack.api import create_app, guard
from viraltrack.api.settings import load_api_settings
from viraltrack.config import load_settings
from viraltrack.domain import (
    Capability,
    CapabilityInfo,
    Content,
    ContentPage,
    ContentType,
    Creator,
    DataOrigin,
    Exposure,
    Metric,
    MetricKind,
    ObservationPoint,
    ObservationSeries,
    ObservationStatus,
    Platform,
    PlatformCapabilities,
    ProviderError,
    Provenance,
    RateLimited,
    TimestampSemantics,
    UnsupportedCapability,
)
from viraltrack.intelligence import (
    assessment,
    corpus,
    lifecycle,
    momentum,
    opportunities,
    radar_fixtures,
    themes,
)
from viraltrack.intelligence.corpus import ClassifiedItem
from viraltrack.intelligence.momentum import MomentumStatus, VideoMomentum
from viraltrack.intelligence.taxonomy import (
    AIStatus,
    Confidence,
    ContentCategory,
    ContentSignals,
    FormatType,
)
from viraltrack.providers.base import (
    DiscoveryQuery,
    ObservationBatchResult,
    PlatformProvider,
)
from viraltrack.providers.youtube.metric_policy import RULES

NOW = radar_fixtures.SYNTHETIC_NOW
BANNED_TEXT_RE = re.compile(
    r"per subscriber|outlier|\bviral\b|viral[ _]score|acceleration|\brpm\b|\bvsr\b", re.I
)
COMPOSITE_KEYS = {
    "overall_score",
    "composite_score",
    "viral_score",
    "viralScore",
    "rank_score",
    "rankScore",
    "combined_score",
    "combined_rating",
    "score",
    "grade",
    "rating",
    "breakout_score",
    "breakoutScore",
    "discovery_score",
    "discoveryScore",
    "semantic_score",
    "semanticScore",
    "outlier_score",
    "outlierScore",
    "outlierScoreRolling",
    "outlierScorePeriod",
    "outlierBand",
    "projected30dViews",
    "estimatedRpm",
    "estimatedRpmRange",
    "viewsPerSubscriber",
    "vph24h",
    "viewsGained24h",
    "views_per_hour_24h",
    "views_gained_24h",
    "isShort",
    "snapshots",
    "quotaUsed",
    "viewVelocity",
}
RESTRICTED_POLICY_KEYS = {r.name for r in RULES if r.exposure is not Exposure.ALLOWED}


def _collect_keys(obj: object) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                found.add(k)
            found.update(_collect_keys(v))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found.update(_collect_keys(item))
    return found


def _collect_policy_texts(obj: object, target_keys: set[str]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in target_keys:
                if isinstance(v, str):
                    found.append((k, v))
                elif isinstance(v, list):
                    for entry in v:
                        if isinstance(entry, str):
                            found.append((k, entry))
                elif isinstance(v, dict):
                    for subk, subv in v.items():
                        if isinstance(subv, str):
                            found.append((f"{k}.{subk}", subv))
                        elif isinstance(subv, list):
                            for entry in subv:
                                if isinstance(entry, str):
                                    found.append((f"{k}.{subk}", entry))
            else:
                found.extend(_collect_policy_texts(v, target_keys))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found.extend(_collect_policy_texts(item, target_keys))
    return found


def _make_item(
    cid: str,
    *,
    creator_id: str = "UCtest01",
    platform: Platform = Platform.YOUTUBE,
    title: str = "AI generated story",
    tags: tuple[str, ...] = (),
    published_at: datetime | None = NOW - timedelta(days=3),
    duration_seconds: int | None = 60,
    language: str | None = "en",
    platform_category: str | None = "Entertainment",
    creator_country: str | None = "US",
    discovery_countries: tuple[str, ...] = ("US",),
    views: int | None = 1000,
    synthetic_disclosure: bool | None = True,
    live_status: str | None = "none",
    signals_found: bool = True,
    content_type: ContentType = ContentType.VIDEO,
) -> ClassifiedItem:
    prov = Provenance(
        provider="test_stub",
        source="test-stub",
        collected_at=NOW,
        kind=MetricKind.RAW,
        origin=DataOrigin.TEST,
        adapter="test/v1",
        exposure=Exposure.ALLOWED,
    )
    metrics = (Metric(name="views", value=views, provenance=prov),) if views is not None else ()
    content = Content(
        platform=platform,
        content_id=cid,
        content_type=content_type,
        url=f"https://www.youtube.com/watch?v={cid}",
        creator=Creator(
            platform=platform,
            creator_id=creator_id,
            name=f"Creator {creator_id}",
            handle=f"@{creator_id.lower()}",
            url=f"https://www.youtube.com/channel/{creator_id}",
        ),
        origin=DataOrigin.TEST,
        title=title,
        published_at=published_at,
        duration_seconds=duration_seconds,
        language=language,
        category=platform_category,
        metrics=metrics,
        derived=(),
        retrieved_at=NOW,
        provider="test_stub",
    )
    sig = ContentSignals(
        found=signals_found,
        tags=tags,
        synthetic_disclosure=synthetic_disclosure,
        creator_country=creator_country,
        live_status=live_status,
    )
    built = corpus.build([content], {cid: sig} if signals_found else {}, {cid: discovery_countries}, NOW)
    return built[0]


def _make_clean_momentum(
    cid: str,
    *,
    delta: int = 500,
    span_hours: float = 48.0,
    age_bucket: str = "3-7d",
    now: datetime = NOW,
) -> VideoMomentum:
    start_val = 1000
    end_val = start_val + delta
    pts = (
        ObservationPoint(
            platform=Platform.YOUTUBE,
            content_id=cid,
            metric_name="views",
            value=start_val,
            observed_at=now - timedelta(hours=span_hours + 2),
            timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
            source="test-stub",
            adapter="test/v1",
            origin=DataOrigin.TEST,
            kind=MetricKind.RAW,
            exposure=Exposure.ALLOWED,
            status=ObservationStatus.OBSERVED,
            retention_expires_at=now + timedelta(days=25),
        ),
        ObservationPoint(
            platform=Platform.YOUTUBE,
            content_id=cid,
            metric_name="views",
            value=end_val,
            observed_at=now - timedelta(hours=2),
            timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
            source="test-stub",
            adapter="test/v1",
            origin=DataOrigin.TEST,
            kind=MetricKind.RAW,
            exposure=Exposure.ALLOWED,
            status=ObservationStatus.OBSERVED,
            retention_expires_at=now + timedelta(days=25),
        ),
    )
    pub_days = {"0-2d": 1, "3-7d": 5, "8-21d": 12, "22-30d": 25, ">30d": 40}.get(age_bucket, 5)
    return momentum.compute_video_momentum(pts, now=now, published_at=now - timedelta(days=pub_days))


# ================================================================================================
# 1. Multilingual Theme Intelligence (themes.py)
# ================================================================================================


class TestThemes:
    @pytest.mark.parametrize(
        "script_name,words",
        [
            ("Kannada", ["ದೇವರ", "ಹಾಡು"]),
            ("Devanagari", ["भक्ति", "कहानी"]),
            ("Tamil", ["கதை", "பாடல்"]),
            ("Telugu", ["కథ", "పాట"]),
            ("Malayalam", ["ഭക്തി", "കഥ"]),
            ("Bengali", ["ভক্তি", "গল্প"]),
            ("Arabic", ["قصة", "أغنية"]),
        ],
    )
    def test_indic_and_arabic_combining_marks_stay_intact(self, script_name, words):
        title = " ".join(words)
        tokens = themes._tokenize(title)
        expected = [unicodedata.normalize("NFC", w).lower() for w in words]
        assert tokens == expected, f"{script_name} combining marks split: {tokens!r} != {expected!r}"

    def test_extract_theme_details_preserves_non_stopword_multilingual_terms(self):
        multilingual_terms = ("ದೇವರ", "भक्ति", "कहानी", "கதை", "కథ", "ഭക്തി", "ভক্তি", "قصة")
        title = " ".join(multilingual_terms)
        items = [_make_item(f"M{i}", title=title, tags=()) for i in range(3)]
        details = themes.extract_theme_details(items, min_items=2, max_themes=20, include_phrases=False)
        found_terms = {d.term for d in details}
        for term in multilingual_terms:
            assert unicodedata.normalize("NFC", term) in found_terms

    def test_nfd_and_nfc_normalization_are_equivalent(self):
        nfc_title = unicodedata.normalize("NFC", "कहानी भक्ति")
        nfd_title = unicodedata.normalize("NFD", "कहानी भक्ति")
        item_nfc = _make_item("N1", title=nfc_title)
        item_nfd = _make_item("N2", title=nfd_title)
        assert themes._tokenize(nfc_title) == themes._tokenize(nfd_title)
        details = themes.extract_theme_details([item_nfc, item_nfd], min_items=2, include_phrases=False)
        assert {d.term for d in details} == {unicodedata.normalize("NFC", "कहानी"), unicodedata.normalize("NFC", "भक्ति")}
        assert all(d.items == 2 for d in details)

    def test_zwnj_and_zwj_kept_only_when_flanked_by_word_chars(self):
        flanked_zwnj = "ക\u200cഥ"
        flanked_zwj = "ഭക\u200dതി"
        edge_joiners = "\u200cದೇವರ\u200d"
        assert themes._tokenize(flanked_zwnj) == [unicodedata.normalize("NFC", flanked_zwnj)]
        assert themes._tokenize(flanked_zwj) == [unicodedata.normalize("NFC", flanked_zwj)]
        assert themes._tokenize(edge_joiners) == [unicodedata.normalize("NFC", "ದೇವರ")]

    @pytest.mark.parametrize(
        "boilerplate",
        [
            "the and for with from this that",  # English fillers
            "और का की के में एक",  # Hindi fillers
            "ಹಾಡು ಹೊಸ ಮತ್ತು",  # Kannada boilerplate
            "பாடல் புதிய மற்றும்",  # Tamil boilerplate
            "పాట కొత్త మరియు",  # Telugu boilerplate
            "suno udio sora kling veo midjourney elevenlabs",  # AI tools
            "viral trending outlier rpm vsr acceleration breakout score velocity",  # restricted terms
            "newsong officialvideo musicvideo fullvideo aimusicvideo madewithai shorts",  # compacted
        ],
    )
    def test_stopword_filtering(self, boilerplate):
        items = [
            _make_item("S1", title=boilerplate, tags=("newsong", "officialvideo", "suno")),
            _make_item("S2", title=boilerplate, tags=("newsong", "officialvideo", "suno")),
        ]
        assert themes.extract_theme_details(items, min_items=1, include_phrases=True) == ()

    def test_bigram_phrase_extraction_and_per_item_deduplication(self):
        t = "temple bells " * 5
        items = [
            _make_item("B1", title=t),
            _make_item("B2", title="temple bells dawn"),
        ]
        details = themes.extract_theme_details(items, min_items=2, max_themes=10, include_phrases=True)
        by_term = {d.term: d for d in details}
        assert "temple bells" in by_term
        phrase = by_term["temple bells"]
        assert phrase.kind == "phrase"
        assert phrase.items == 2  # repeated 5x in B1 still counts once per item
        assert phrase.sources == ("title",)
        assert by_term["temple"].items == 2
        assert by_term["bells"].items == 2

    @pytest.mark.parametrize(
        "count,total,expected",
        [
            (3, 6, "strong"),   # >= max(3, ceil(3.0)) = 3
            (3, 5, "strong"),   # >= max(3, ceil(2.5)) = 3
            (3, 7, "moderate"), # 3 < ceil(3.5)=4, share=0.429 >= 0.25
            (2, 4, "moderate"), # count=2 < 3, share=0.5 >= 0.25
            (2, 8, "moderate"), # count=2, share=0.25
            (2, 9, "weak"),     # share=0.222 < 0.25
            (1, 3, "weak"),     # count=1 < 2
        ],
    )
    def test_strength_tier_boundaries(self, count, total, expected):
        assert themes.strength_of(count, total) == expected

    def test_extract_themes_backward_compatible_unigram_tuples(self):
        items = [
            _make_item("E1", title="monsoon temple bells", tags=("bhakti",)),
            _make_item("E2", title="monsoon temple rain", tags=("bhakti",)),
            _make_item("E3", title="monsoon forest", tags=("bhakti",)),
        ]
        result = themes.extract_themes(items, min_items=2, max_themes=6)
        assert isinstance(result, tuple)
        assert all(isinstance(row, tuple) and len(row) == 2 for row in result)
        assert all(" " not in term for term, _ in result)
        assert list(result) == sorted(result, key=lambda kv: (-kv[1], kv[0]))
        assert result[0] == ("bhakti", 3) or result[0] == ("monsoon", 3)

    def test_banned_phrases_and_subscriber_stopwords_excluded(self):
        items = [
            _make_item(f"BP{i}", title="per subscriber per subscribers market share temple bells")
            for i in range(3)
        ]
        details = themes.extract_theme_details(items, min_items=1, max_themes=20, include_phrases=True)
        found = {d.term for d in details}
        assert "per subscriber" not in found
        assert "per subscribers" not in found
        assert "market share" not in found
        assert "subscriber" not in found
        assert "subscribers" not in found
        assert "temple bells" in found


# ================================================================================================
# 2. Lifecycle Classification (lifecycle.py)
# ================================================================================================


class TestLifecycle:
    def test_emerging_stage(self):
        lc = lifecycle.classify_lifecycle(
            item_count=4,
            distinct_creators=3,
            freshness_level="fresh",
            earliest_published_at=NOW - timedelta(days=5),
            newest_published_at=NOW - timedelta(days=1),
            now=NOW,
            evidence_confidence_level="medium",
        )
        assert lc.stage is lifecycle.LifecycleStage.EMERGING
        assert lc.method_version == lifecycle.LIFECYCLE_METHOD_VERSION
        assert any("sampling" in lim for lim in lc.limitations)

    def test_developing_stage(self):
        lc = lifecycle.classify_lifecycle(
            item_count=6,
            distinct_creators=4,
            freshness_level="recent",
            earliest_published_at=NOW - timedelta(days=15),
            newest_published_at=NOW - timedelta(days=3),
            now=NOW,
            evidence_confidence_level="medium",
        )
        assert lc.stage is lifecycle.LifecycleStage.DEVELOPING

    def test_established_by_age_and_by_breadth(self):
        by_age = lifecycle.classify_lifecycle(
            item_count=5,
            distinct_creators=3,
            freshness_level="established",
            earliest_published_at=NOW - timedelta(days=28),
            newest_published_at=NOW - timedelta(days=4),
            now=NOW,
            evidence_confidence_level="medium",
        )
        assert by_age.stage is lifecycle.LifecycleStage.ESTABLISHED

        by_breadth = lifecycle.classify_lifecycle(
            item_count=10,
            distinct_creators=4,
            freshness_level="recent",
            earliest_published_at=NOW - timedelta(days=15),
            newest_published_at=NOW - timedelta(days=1),
            now=NOW,
            evidence_confidence_level="high",
        )
        assert by_breadth.stage is lifecycle.LifecycleStage.ESTABLISHED

    def test_cooling_via_observed_negative_delta_includes_audit_limitation(self):
        lc = lifecycle.classify_lifecycle(
            item_count=4,
            distinct_creators=4,
            freshness_level="recent",
            earliest_published_at=NOW - timedelta(days=12),
            newest_published_at=NOW - timedelta(days=8),
            now=NOW,
            momentum_level="observed_delta",
            median_views_delta=-85.0,
            negative_delta_count=3,
            eligible_momentum_items=3,
            evidence_confidence_level="medium",
        )
        assert lc.stage is lifecycle.LifecycleStage.COOLING
        assert "observed historical view decline" in lc.reason
        assert any("audit adjustment" in lim for lim in lc.limitations)

    def test_cooling_via_recency_gap_without_history_never_claims_declining_views(self):
        lc = lifecycle.classify_lifecycle(
            item_count=4,
            distinct_creators=3,
            freshness_level="established",
            earliest_published_at=NOW - timedelta(days=28),
            newest_published_at=NOW - timedelta(days=23),
            now=NOW,
            momentum_level="not_enough_data",
            evidence_confidence_level="medium",
        )
        assert lc.stage is lifecycle.LifecycleStage.COOLING
        assert any("publication recency only" in lim for lim in lc.limitations)
        assert any("do not prove declining view interest" in lim for lim in lc.limitations)
        assert "declining view" not in lc.reason.lower()
        assert "view decline" not in lc.reason.lower()

    def test_insufficient_evidence_stage(self):
        low_count = lifecycle.classify_lifecycle(
            item_count=2,
            distinct_creators=2,
            freshness_level="fresh",
            earliest_published_at=NOW - timedelta(days=3),
            newest_published_at=NOW - timedelta(days=1),
            now=NOW,
        )
        assert low_count.stage is lifecycle.LifecycleStage.INSUFFICIENT_EVIDENCE

        undated = lifecycle.classify_lifecycle(
            item_count=5,
            distinct_creators=3,
            freshness_level="unknown",
            earliest_published_at=None,
            newest_published_at=None,
            now=NOW,
            evidence_confidence_level="low",
        )
        assert undated.stage is lifecycle.LifecycleStage.INSUFFICIENT_EVIDENCE

    @pytest.mark.parametrize("which", ["now", "earliest", "newest"])
    def test_naive_datetimes_rejected_with_value_error(self, which):
        naive = datetime(2027, 1, 1, 12, 0, 0)
        kwargs = dict(
            item_count=4,
            distinct_creators=3,
            freshness_level="fresh",
            earliest_published_at=NOW - timedelta(days=5),
            newest_published_at=NOW - timedelta(days=1),
            now=NOW,
        )
        if which == "now":
            kwargs["now"] = naive
        elif which == "earliest":
            kwargs["earliest_published_at"] = naive
        else:
            kwargs["newest_published_at"] = naive
        with pytest.raises(ValueError, match="timezone-aware"):
            lifecycle.classify_lifecycle(**kwargs)

    def test_zero_banned_policy_words_in_all_stage_outputs(self):
        cases = [
            dict(item_count=1, distinct_creators=1, freshness_level="unknown", earliest_published_at=None, newest_published_at=None, now=NOW),
            dict(item_count=4, distinct_creators=3, freshness_level="fresh", earliest_published_at=NOW - timedelta(days=4), newest_published_at=NOW - timedelta(days=1), now=NOW),
            dict(item_count=6, distinct_creators=4, freshness_level="recent", earliest_published_at=NOW - timedelta(days=14), newest_published_at=NOW - timedelta(days=2), now=NOW),
            dict(item_count=10, distinct_creators=4, freshness_level="established", earliest_published_at=NOW - timedelta(days=25), newest_published_at=NOW - timedelta(days=2), now=NOW),
            dict(item_count=4, distinct_creators=3, freshness_level="established", earliest_published_at=NOW - timedelta(days=30), newest_published_at=NOW - timedelta(days=24), now=NOW),
            dict(item_count=4, distinct_creators=4, freshness_level="recent", earliest_published_at=NOW - timedelta(days=12), newest_published_at=NOW - timedelta(days=8), now=NOW, momentum_level="observed_delta", median_views_delta=-100.0, negative_delta_count=3, eligible_momentum_items=3),
        ]
        for kwargs in cases:
            lc = lifecycle.classify_lifecycle(**kwargs)
            for field_text in (lc.reason, *lc.signals_used, *lc.limitations):
                assert not BANNED_TEXT_RE.search(field_text), f"Banned policy word in {field_text!r}"


# ================================================================================================
# 3. Five-Dimension Assessment (assessment.py)
# ================================================================================================


class TestAssessment:
    def test_momentum_observed_delta_and_anti_gaming_coverage_guard(self):
        members = [_make_item(f"A{i}", creator_id=f"UC{i}") for i in range(4)]
        vm_map = {
            "A0": _make_clean_momentum("A0", delta=400, span_hours=48.0, age_bucket="3-7d"),
            "A1": _make_clean_momentum("A1", delta=-100, span_hours=48.0, age_bucket="3-7d"),
            "A2": _make_clean_momentum("A2", delta=200, span_hours=48.0, age_bucket="8-21d"),
        }
        mom = assessment.momentum_assessment(members, video_momenta=vm_map)
        assert mom["level"] == MomentumStatus.OBSERVED_DELTA.value
        assert mom["method_version"] == momentum.MOMENTUM_METHOD_VERSION
        assert mom["eligible_items"] == 3
        assert mom["total_items"] == 4
        assert mom["coverage_ratio"] == 0.75
        assert mom["negative_delta_count"] == 1
        assert mom["age_buckets"] == {"3-7d": 2, "8-21d": 1}

        # Anti-gaming guard: 3 eligible items out of 7 (42.9% < 50%) -> forced not_enough_data.
        large_group = [_make_item(f"G{i}", creator_id=f"UC{i}") for i in range(7)]
        sparse_map = {
            "G0": _make_clean_momentum("G0", delta=500, span_hours=48.0, age_bucket="3-7d"),
            "G1": _make_clean_momentum("G1", delta=-100, span_hours=48.0, age_bucket="3-7d"),
            "G2": _make_clean_momentum("G2", delta=700, span_hours=48.0, age_bucket="8-21d"),
        }
        guarded = assessment.momentum_assessment(large_group, video_momenta=sparse_map)
        assert guarded["level"] == MomentumStatus.NOT_ENOUGH_DATA.value
        assert guarded["eligible_items"] == 3
        assert guarded["median_views_delta"] is None
        assert guarded["negative_delta_count"] == 0
        assert guarded["age_buckets"] == {}
        assert "50%" in guarded["reason"]

    @pytest.mark.parametrize(
        "eligible,total,span_hours,expected",
        [
            (0, 5, None, "insufficient_evidence"),
            (0, 0, 100.0, "insufficient_evidence"),
            (1, 3, 96.0, "limited_historical_evidence"),
            (2, 3, 96.0, "limited_historical_evidence"),
            (3, 6, 36.0, "limited_historical_evidence"),  # span < 48h
            (3, 6, 48.0, "moderate_historical_evidence"), # exact moderate boundary
            (4, 6, 80.0, "moderate_historical_evidence"), # eligible < 5
            (5, 6, 71.9, "moderate_historical_evidence"), # span < 72h
            (5, 6, 72.0, "strong_historical_evidence"),   # exact strong boundary (83.3% >= 75%)
            (5, 7, 72.0, "moderate_historical_evidence"), # 5/7 = 71.4% < 75%
        ],
    )
    def test_historical_evidence_label_exact_boundaries(self, eligible, total, span_hours, expected):
        assert assessment.historical_evidence_label(eligible, total, span_hours) == expected

    def test_freshness_levels_future_clock_skew_and_naive_handling(self):
        fresh_items = [
            _make_item("F1", published_at=NOW - timedelta(days=2)),
            _make_item("F2", published_at=NOW - timedelta(days=6)),
        ]
        f = assessment.freshness(fresh_items, NOW)
        assert f["level"] == "fresh"
        assert f["median_age_days"] == 4.0
        assert f["recent_share"] == 1.0
        assert f["dated_items"] == 2
        assert f["undated_items"] == 0

        recent_items = [
            _make_item("R1", published_at=NOW - timedelta(days=12)),
            _make_item("R2", published_at=NOW - timedelta(days=3)),
        ]
        r = assessment.freshness(recent_items, NOW)
        assert r["level"] == "recent"
        assert r["recent_share"] == 0.5

        est_items = [_make_item("E1", published_at=NOW - timedelta(days=25))]
        assert assessment.freshness(est_items, NOW)["level"] == "established"

        # Naive published_at is treated as undated.
        naive_pub = [
            _make_item("U1", published_at=datetime(2027, 1, 1, 0, 0, 0)),
            _make_item("U2", published_at=None),
        ]
        u = assessment.freshness(naive_pub, NOW)
        assert u["level"] == "unknown"
        assert u["dated_items"] == 0
        assert u["undated_items"] == 2

        # Future clock skew note.
        future = [_make_item("FS1", published_at=NOW + timedelta(hours=6))]
        fs = assessment.freshness(future, NOW)
        assert "clock skew" in fs["reason"]
        assert fs["median_age_days"] == 0.0

        with pytest.raises(ValueError, match="timezone-aware"):
            assessment.freshness(fresh_items, datetime(2027, 1, 2, 12, 0, 0))

    def test_freshness_normalizes_non_utc_offsets_and_rejects_null_utcoffset(self):
        class _NullOffsetTZ(tzinfo):
            def utcoffset(self, dt):
                return None

            def dst(self, dt):
                return None

            def tzname(self, dt):
                return "NULL"

        ist = timezone(timedelta(hours=5, minutes=30))
        mst = timezone(timedelta(hours=-7))
        early_ist = (NOW - timedelta(days=5)).astimezone(ist)
        late_mst = (NOW - timedelta(days=1)).astimezone(mst)
        items = [
            _make_item("TZ1", published_at=early_ist),
            _make_item("TZ2", published_at=late_mst),
            _make_item("TZ3", published_at=datetime(2027, 1, 1, 12, 0, 0, tzinfo=_NullOffsetTZ())),
        ]
        res = assessment.freshness(items, NOW)
        assert res["dated_items"] == 2
        assert res["undated_items"] == 1
        assert res["earliest_published_at"].tzinfo == timezone.utc
        assert res["newest_published_at"].tzinfo == timezone.utc
        assert res["earliest_published_at"] == early_ist.astimezone(timezone.utc)
        assert res["newest_published_at"] == late_mst.astimezone(timezone.utc)

    def test_competition_empty_dedup_hhi_and_corpus_limit_caveat(self):
        empty = assessment.competition([], [], corpus_limit_reached=True)
        assert empty["level"] == "low"
        assert empty["group_items"] == 0
        assert empty["distinct_creators"] == 0
        assert empty["creator_concentration"] == 0.0
        assert empty["corpus_limit_reached"] is True
        assert "collection limit was reached" in empty["reason"]

        # Same creator_id across two different platforms counts as two distinct creators.
        cross_platform = [
            _make_item("CP1", creator_id="same_id", platform=Platform.YOUTUBE),
            _make_item("CP2", creator_id="same_id", platform=Platform.INSTAGRAM),
        ]
        cp = assessment.competition(cross_platform, cross_platform)
        assert cp["distinct_creators"] == 2
        assert cp["creator_concentration"] == 0.5

        single = [_make_item(f"S{i}", creator_id="UC_ONLY") for i in range(4)]
        s_comp = assessment.competition(single, single)
        assert s_comp["creator_concentration"] == 1.0
        assert s_comp["max_creator_share"] == 1.0

        four_equal = [_make_item(f"Q{i}", creator_id=f"UC{i}") for i in range(4)]
        q_comp = assessment.competition(four_equal, four_equal)
        assert q_comp["creator_concentration"] == 0.25
        assert q_comp["max_creator_share"] == 0.25

    def test_evidence_confidence_levels_and_completeness(self):
        high_group = [
            _make_item(f"H{i}", creator_id=f"UC{i % 4}") for i in range(10)
        ]
        h = assessment.evidence_confidence(high_group)
        assert h["level"] == "high"
        assert h["completeness_ratio"] == 1.0
        assert h["missing_signals_count"] == 0
        assert h["unknown_country_count"] == 0
        assert h["unknown_language_count"] == 0
        assert h["undated_count"] == 0
        assert h["classifier_version"]

        med_group = [_make_item(f"M{i}", creator_id=f"UC{i % 2}") for i in range(5)]
        assert assessment.evidence_confidence(med_group)["level"] == "medium"

        # Single creator is always low even with 10+ strong items.
        one_creator = [_make_item(f"O{i}", creator_id="UC_SOLO") for i in range(10)]
        assert assessment.evidence_confidence(one_creator)["level"] == "low"

        incomplete = [
            _make_item(
                f"I{i}",
                creator_id=f"UC{i}",
                signals_found=False,
                creator_country=None,
                language=None,
                published_at=None,
                title="AI generated video",
            )
            for i in range(4)
        ]
        inc = assessment.evidence_confidence(incomplete)
        assert inc["level"] == "low"
        assert inc["missing_signals_count"] == 4
        assert inc["unknown_country_count"] == 4
        assert inc["unknown_language_count"] == 4
        assert inc["undated_count"] == 4
        assert inc["completeness_ratio"] == 0.0

    def test_reproducibility_empty_and_live_copy(self):
        empty = assessment.reproducibility([])
        assert empty["level"] == "owner_assessment_required"
        assert empty["production_difficulty"] == "unknown"
        assert len(empty["originality_requirements"]) >= 4

        live_item = _make_item(
            "L1",
            title="AI generated lo-fi stream official audio #lofi",
            platform_category="Music",
            duration_seconds=None,
            live_status="live",
        )
        assert live_item.classification.format.format_type is FormatType.LIVE
        live_repro = assessment.reproducibility([live_item])
        assert live_repro["level"] == "owner_assessment_required"
        assert "longer runtime" not in live_repro["difficulty_basis"]
        assert "live" in live_repro["difficulty_basis"].lower()

    def test_strict_non_composite_invariant(self):
        members = [_make_item(f"NC{i}", creator_id=f"UC{i}") for i in range(4)]
        out = assessment.assess(members, members, NOW)
        assert out["method_version"] == "opportunity-dimensions/1.1.0"
        found = _collect_keys(out)
        assert not (found & COMPOSITE_KEYS)
        assert not (found & RESTRICTED_POLICY_KEYS)


# ================================================================================================
# 4. Opportunity Engine & 14 Synthetic Scenarios (opportunities.py + radar_fixtures.py)
# ================================================================================================


class TestOpportunityEngineAndFixtures:
    def test_fixture_purity(self):
        ds = radar_fixtures.build_synthetic_radar_dataset(NOW)
        assert ds.contents
        for c in ds.contents:
            assert c.origin is DataOrigin.TEST
            assert c.content_id.startswith("VTsynthR")
            if c.published_at is not None:
                assert c.published_at.tzinfo is not None and c.published_at.utcoffset() == timedelta(0)
            for m in c.metrics:
                assert m.provenance.origin is DataOrigin.TEST
                assert m.provenance.kind is MetricKind.RAW
                assert m.provenance.exposure is Exposure.ALLOWED
        for series in ds.observations.values():
            assert series.origin is DataOrigin.TEST
            for pt in series.points:
                assert pt.origin is DataOrigin.TEST
                assert pt.kind is MetricKind.RAW
                assert pt.exposure is Exposure.ALLOWED
                if pt.observed_at is not None:
                    assert pt.observed_at.tzinfo is not None and pt.observed_at.utcoffset() == timedelta(0)

    def test_end_to_end_scenarios_including_gaming_exclusion_and_country_separation(self):
        ds = radar_fixtures.build_synthetic_radar_dataset(NOW)
        unfiltered = corpus.build(ds.contents, ds.signals, ds.markets, NOW)
        assert any(i.classification.excluded_reason is not None for i in unfiltered)

        video_momenta = {
            cid: momentum.compute_video_momentum(s.points, now=NOW)
            for cid, s in ds.observations.items()
        }
        # Pass UNFILTERED list directly to verify defensive Gaming exclusion inside find().
        creator_opps = opportunities.find(
            unfiltered, country_basis="creator", min_items=3, now=NOW, video_momenta=video_momenta
        )
        discovery_opps = opportunities.find(
            unfiltered, country_basis="discovery", min_items=3, now=NOW, video_momenta=video_momenta
        )
        by_key = {o.key: o for o in creator_opps}
        d_by_key = {o.key: o for o in discovery_opps}

        # Scenario 13: Gaming never appears in opportunities or evidence.
        for o in (*creator_opps, *discovery_opps):
            assert all(e.classification.excluded_reason is None for e in o.evidence)
            assert all((e.content.category or "").lower() != "gaming" for e in o.evidence)

        # Scenario 1: Emerging Kannada AI Music Videos (IN creator vs IN/AE discovery).
        s1_key = "AI_MUSIC_VIDEO|short_form|kn|IN|creator"
        assert s1_key in by_key
        s1 = by_key[s1_key]
        assert s1.lifecycle["stage"] == "emerging"
        assert s1.music_profile_summary is not None
        assert s1.assessment["momentum"]["level"] == "observed_delta"
        assert any(d["term"] == "ದೇವರ" for d in s1.theme_details)
        assert "AI_MUSIC_VIDEO|short_form|kn|AE|discovery" not in d_by_key  # only 2 items in AE

        # Scenario 7: Korean creator_country="KR" vs discovery_countries=("US",).
        assert "AI_MUSIC_VIDEO|short_form|ko|KR|creator" in by_key
        assert "AI_MUSIC_VIDEO|short_form|ko|US|discovery" in d_by_key
        assert "AI_MUSIC_VIDEO|short_form|ko|KR|discovery" not in d_by_key

        # Scenario 9: Language independence (BR + en never becomes US or GB).
        assert "AI_MUSIC_AUDIO|short_form|en|BR|creator" in by_key

        # Scenario 8: Unknown country and unknown language explicit.
        unk_key = "AI_NORMAL_VIDEO|unknown|unknown|unknown|creator"
        assert unk_key in by_key
        unk = by_key[unk_key]
        assert unk.country is None and unk.language_code is None
        assert unk.lifecycle["stage"] == "insufficient_evidence"
        assert unk.music_profile_summary is None
        assert "0 min" not in unk.brief["suggested_duration"]
        assert "YouTube Short" not in " ".join(unk.brief["platform_recommendations"])

        # Scenario 10: Low sample size FR (2 items) excluded at min_items=3, included at min_items=2.
        fr_key = "AI_MUSIC_AUDIO|long_form|fr|FR|creator"
        assert fr_key not in by_key
        creator_min2 = opportunities.find(unfiltered, country_basis="creator", min_items=2, now=NOW)
        assert any(o.key == fr_key for o in creator_min2)

        # Scenario 12: LIVE format hint accurate.
        live_key = "AI_MUSIC_AUDIO|live|en|US|creator"
        assert live_key in by_key
        live_opp = by_key[live_key]
        assert "0 min" not in live_opp.brief["suggested_duration"]
        assert "YouTube Short" not in " ".join(live_opp.brief["platform_recommendations"])
        assert "live" in live_opp.brief["suggested_duration"].lower()

        # Scenario 14: High competition & high evidence confidence.
        s14 = by_key["AI_MUSIC_VIDEO|short_form|hi|IN|creator"]
        assert s14.assessment["competition"]["level"] == "high"
        assert s14.assessment["evidence_confidence"]["level"] == "high"

        # Scenario 5: Cooling via observed negative deltas.
        s5 = by_key["AI_MUSIC_VIDEO|long_form|en|US|creator"]
        assert s5.lifecycle["stage"] == "cooling"
        assert s5.assessment["momentum"]["negative_delta_count"] == 3

        # Scenario 4: Cooling via recency gap.
        s4 = by_key["AI_NORMAL_VIDEO|long_form|te|IN|creator"]
        assert s4.lifecycle["stage"] == "cooling"

    def test_no_supporting_video_titles_leaked_into_generated_copy(self):
        items, obs = radar_fixtures.build_synthetic_classified_corpus(NOW)
        opps = opportunities.find(items, country_basis="creator", min_items=3, now=NOW)
        for o in opps:
            titles = {e.content.title.strip().lower() for e in o.evidence if e.content.title}
            generated = " ".join(
                [
                    o.title,
                    o.summary,
                    str(o.explanation.get("why_opportunity", "")),
                    str(o.explanation.get("supporting_evidence_summary", "")),
                    " ".join(o.explanation.get("original_creative_directions", ())),
                    str(o.brief.get("opportunity_title", "")),
                    str(o.brief.get("original_creative_angle", "")),
                    str(o.brief.get("audience_hypothesis", "")),
                ]
            ).lower()
            for t in titles:
                assert t not in generated, f"Leaked title {t!r} in opportunity {o.key}"

    def test_filter_and_rank_all_sorts_search_and_error_cases(self):
        items, obs = radar_fixtures.build_synthetic_classified_corpus(NOW)
        vm_map = {
            cid: momentum.compute_video_momentum(s.points, now=NOW)
            for cid, s in obs.items()
        }
        all_opps = opportunities.find(items, "creator", 3, now=NOW, video_momenta=vm_map)

        # Multilingual search + English search.
        kn = opportunities.filter_and_rank(all_opps, search="ದೇವರ")
        assert len(kn) == 1 and kn[0].language_code == "kn"
        hi_search = opportunities.filter_and_rank(all_opps, search="bhajan")
        assert hi_search and all(o.language_code == "hi" for o in hi_search)

        # OR within dimension / AND across dimensions.
        combo = opportunities.filter_and_rank(
            all_opps,
            lifecycles=("emerging", "cooling"),
            competition_levels=("low",),
        )
        assert combo
        for o in combo:
            assert o.lifecycle["stage"] in {"emerging", "cooling"}
            assert o.assessment["competition"]["level"] == "low"

        # All 5 approved sorts execute cleanly and populate accurate ranking_reason.
        for sort_name in opportunities.APPROVED_SORTS:
            ranked = opportunities.filter_and_rank(all_opps, sort=sort_name)
            assert len(ranked) == len(all_opps)
            assert all(o.ranking_reason for o in ranked)

        # Unknown / restricted sorts raise ValueError.
        for bad_sort in ("viral_score", "views_per_hour_24h", "outlier_score"):
            with pytest.raises(ValueError, match="unknown sort"):
                opportunities.filter_and_rank(all_opps, sort=bad_sort)

    def test_summarize_radar_and_compute_facets_consistency(self):
        items, _ = radar_fixtures.build_synthetic_classified_corpus(NOW)
        opps = opportunities.find(items, "creator", 3, now=NOW)
        summary = opportunities.summarize_radar(opps)
        facets = opportunities.compute_facets(opps)
        assert summary["total_opportunities"] == len(opps)
        assert summary["total_supporting_items"] == sum(o.item_count for o in opps)
        assert sum(r["count"] for r in summary["by_lifecycle"]) == len(opps)
        assert sum(r["count"] for r in summary["by_category"]) == len(opps)
        assert sum(r["count"] for r in summary["by_format"]) == len(opps)
        assert set(facets["lifecycles"]) == {r["key"] for r in summary["by_lifecycle"]}
        assert set(facets["categories"]) == {r["key"] for r in summary["by_category"]}

    def test_determinism(self):
        items, obs = radar_fixtures.build_synthetic_classified_corpus(NOW)
        vm_map = {
            cid: momentum.compute_video_momentum(s.points, now=NOW)
            for cid, s in obs.items()
        }
        run1 = opportunities.find(items, "creator", 3, now=NOW, video_momenta=vm_map)
        run2 = opportunities.find(items, "creator", 3, now=NOW, video_momenta=vm_map)
        assert [o.key for o in run1] == [o.key for o in run2]
        assert [o.assessment for o in run1] == [o.assessment for o in run2]
        assert [o.brief for o in run1] == [o.brief for o in run2]
        assert [o.lifecycle for o in run1] == [o.lifecycle for o in run2]

    def test_observation_coverage_failed_not_double_counted_and_truncated_is_partial(self):
        members = [_make_item(f"C{i}", creator_id=f"UC{i}") for i in range(4)]
        vm_three = {
            f"C{i}": _make_clean_momentum(f"C{i}", delta=100, span_hours=48.0) for i in range(3)
        }
        cov_failed = opportunities._observation_coverage(
            members,
            {"eligible_items": 3, "evidence_label": "moderate_historical_evidence"},
            vm_three,
            {"failed_ids": {"C3"}, "missing_ids": {"C3"}, "truncated_ids": set()},
        )
        assert cov_failed["series_available"] == 3
        assert cov_failed["failed_items"] == 1
        assert cov_failed["missing_items"] == 0
        assert cov_failed["source_status"] == "partial"

        vm_all = {
            f"C{i}": _make_clean_momentum(f"C{i}", delta=100, span_hours=48.0) for i in range(4)
        }
        cov_trunc = opportunities._observation_coverage(
            members,
            {"eligible_items": 4, "evidence_label": "moderate_historical_evidence"},
            vm_all,
            {"failed_ids": set(), "missing_ids": set(), "truncated_ids": {"C1"}},
        )
        assert cov_trunc["series_available"] == 4
        assert cov_trunc["failed_items"] == 0
        assert cov_trunc["missing_items"] == 0
        assert cov_trunc["truncated_items"] == 1
        assert cov_trunc["source_status"] == "partial"

    def test_creative_directions_picks_highest_count_styles_before_alphabetical(self):
        opp = opportunities.Opportunity(
            key="AI_MUSIC_VIDEO|short_form|hi|IN|creator",
            category=ContentCategory.AI_MUSIC_VIDEO,
            format_type=FormatType.SHORT_FORM,
            language_code="hi",
            country="IN",
            country_basis="creator",
            item_count=5,
            newest_published_at=NOW,
            themes=(("monsoon", 3),),
            summary="Summary",
            evidence=(),
            music_profile_summary={
                "profiled_items": 5,
                "vocal_counts": {"VOCAL": 3},
                "style_counts": {"AMBIENT": 1, "LO_FI": 4, "DEVOTIONAL": 3, "CHILL": 2},
            },
        )
        directions = opportunities._creative_directions(opp, "Hindi")
        assert "lo/fi, devotional mood" in directions[0]
        assert "ambient" not in directions[0]


# ================================================================================================
# 5. FastAPI Endpoint Integration, Guards & Security (TestClient)
# ================================================================================================


class _StubRadarProvider(PlatformProvider):
    provider_id = "stub_radar"
    platform = Platform.YOUTUBE

    def __init__(
        self,
        *,
        mode: str = "available",
        raise_exc: Exception | None = None,
        supports_history: bool = True,
        now: datetime = NOW,
    ):
        self._ds = radar_fixtures.build_synthetic_radar_dataset(now=now)
        self._mode = mode
        self._raise_exc = raise_exc
        self._supports_history = supports_history
        self.batch_calls: list[list[str]] = []

    def capabilities(self) -> PlatformCapabilities:
        infos = {
            Capability.DISCOVER_CONTENT: CapabilityInfo(True, "stub"),
            Capability.CONTENT_SIGNALS: CapabilityInfo(True, "stub"),
            Capability.DISCOVERY_MARKETS: CapabilityInfo(True, "stub"),
            Capability.CONTENT_HISTORY: CapabilityInfo(self._supports_history, "stub"),
        }
        return PlatformCapabilities(infos)

    def discover_content(self, query: DiscoveryQuery) -> ContentPage:
        return ContentPage(
            items=self._ds.contents[: query.limit],
            total=len(self._ds.contents),
            notes=("Synthetic stub corpus.",),
        )

    def get_content_signals(self, content_ids: list[str]) -> dict[str, ContentSignals]:
        return {cid: self._ds.signals[cid] for cid in content_ids if cid in self._ds.signals}

    def discovery_markets(self) -> dict[str, tuple[str, ...]]:
        return dict(self._ds.markets)

    def get_content_observations_batch(
        self,
        content_ids: Sequence[str],
        *,
        metric: str = "views",
        window_days: int = 30,
        limit_per_video: int = 100,
        now: datetime | None = None,
    ) -> ObservationBatchResult:
        ids = list(content_ids)
        self.batch_calls.append(ids)
        if not self._supports_history:
            raise UnsupportedCapability(self.provider_id, Capability.CONTENT_HISTORY, "no history")
        if self._raise_exc is not None:
            raise self._raise_exc
        series = {cid: self._ds.observations[cid] for cid in ids if cid in self._ds.observations}
        missing = tuple(cid for cid in ids if cid not in series)
        failed: dict[str, str] = {}
        if self._mode == "partial" and series:
            drop_id = next(iter(series))
            series.pop(drop_id)
            failed[drop_id] = "timeout"
        published = {
            c.content_id: c.published_at for c in self._ds.contents if c.content_id in ids
        }
        return ObservationBatchResult(
            series=series,
            missing=missing,
            failed=failed,
            truncated=(),
            published_at=published,
        )


def _client(
    *,
    mode: str = "available",
    raise_exc: Exception | None = None,
    supports_history: bool = True,
    clock_now: datetime = NOW,
    cors_origins: tuple[str, ...] = ("https://radar.example.test",),
) -> tuple[TestClient, _StubRadarProvider]:
    provider = _StubRadarProvider(
        mode=mode,
        raise_exc=raise_exc,
        supports_history=supports_history,
        now=NOW,
    )
    settings = load_settings(env={})
    api_settings = load_api_settings(env={"VT_API_CORS_ORIGINS": ",".join(cors_origins)})
    app = create_app(
        settings=settings,
        api_settings=api_settings,
        providers={Platform.YOUTUBE: provider},
        clock=lambda: clock_now,
    )
    return TestClient(app), provider


class TestOpportunityRadarAPI:
    def test_list_endpoint_filters_search_sorts_pagination_and_zero_match_facets(self):
        tc, _ = _client()
        r = tc.get("/api/v1/ai/opportunities")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] >= 10
        assert body["returned"] == len(body["data"])
        assert body["summary"]["total_opportunities"] == body["total"]
        assert body["facets"]["categories"]

        # Backward-compat `limit` and explicit `page`/`page_size`.
        r_lim = tc.get("/api/v1/ai/opportunities?limit=3")
        assert r_lim.status_code == 200
        assert r_lim.json()["page_size"] == 3
        assert len(r_lim.json()["data"]) == 3
        assert r_lim.json()["has_more"] is True

        r_p2 = tc.get("/api/v1/ai/opportunities?page=2&page_size=3")
        assert r_p2.status_code == 200
        assert r_p2.json()["page"] == 2
        p1_keys = {o["key"] for o in r_lim.json()["data"]}
        p2_keys = {o["key"] for o in r_p2.json()["data"]}
        assert not (p1_keys & p2_keys)

        # All 5 sorts work via HTTP.
        for s in opportunities.APPROVED_SORTS:
            rs = tc.get(f"/api/v1/ai/opportunities?sort={s}")
            assert rs.status_code == 200
            assert rs.json()["sort"] == s

        # Zero-match search preserves facets while summary reports 0.
        rz = tc.get("/api/v1/ai/opportunities?q=zzzz_no_such_cluster_zzzz")
        assert rz.status_code == 200
        zb = rz.json()
        assert zb["total"] == 0
        assert zb["data"] == []
        assert zb["summary"]["total_opportunities"] == 0
        assert zb["facets"]["categories"] == body["facets"]["categories"]

        # Invalid sort, filter, country, and language -> 422.
        assert tc.get("/api/v1/ai/opportunities?sort=viral_score").status_code == 422
        assert tc.get("/api/v1/ai/opportunities?lifecycle=booming").status_code == 422
        assert tc.get("/api/v1/ai/opportunities?creator_country=invalid").status_code == 422
        assert tc.get("/api/v1/ai/opportunities?language=ENGLISH").status_code == 422

    def test_facets_endpoint_precedence_and_strict_schema(self):
        tc, _ = _client()
        r = tc.get("/api/v1/ai/opportunities/facets")
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {"meta", "basis", "min_items", "summary", "facets"}
        assert body["summary"]["total_opportunities"] >= 10
        assert "emerging" in body["facets"]["lifecycles"]

    def test_detail_endpoint_valid_404_422_and_basis_inference(self):
        tc, _ = _client()
        creator_key = "AI_MUSIC_VIDEO|short_form|kn|IN|creator"
        r = tc.get(f"/api/v1/ai/opportunities/{creator_key}")
        assert r.status_code == 200
        assert r.json()["basis"] == "creator"
        assert r.json()["data"]["key"] == creator_key

        # Basis inferred as "discovery" from key suffix when omitted.
        disc_key = "AI_MUSIC_VIDEO|short_form|ko|US|discovery"
        rd = tc.get(f"/api/v1/ai/opportunities/{disc_key}")
        assert rd.status_code == 200
        assert rd.json()["basis"] == "discovery"
        assert rd.json()["data"]["key"] == disc_key

        # Unknown valid key -> 404.
        assert tc.get("/api/v1/ai/opportunities/AI_MUSIC_VIDEO|short_form|xx|ZZ|creator").status_code == 404
        # Explicit basis mismatch -> 422.
        assert (
            tc.get(f"/api/v1/ai/opportunities/{creator_key}?basis=discovery").status_code == 422
        )
        assert (
            tc.get(f"/api/v1/ai/opportunities/{disc_key}?basis=creator").status_code == 422
        )
        # Malformed key -> 422.
        assert tc.get("/api/v1/ai/opportunities/bad!key$here").status_code == 422

    def test_include_observations_happy_path_partial_and_error_fallbacks(self):
        # Happy path (detail endpoint on Scenario 1 where all 4 items have clean series).
        tc_ok, stub_ok = _client(mode="available")
        key = "AI_MUSIC_VIDEO|short_form|kn|IN|creator"
        r = tc_ok.get(f"/api/v1/ai/opportunities/{key}?include_observations=true")
        assert r.status_code == 200
        body = r.json()
        assert stub_ok.batch_calls
        assert body["data"]["observation_coverage"]["source_status"] == "available"
        assert body["data"]["assessment"]["momentum"]["level"] == "observed_delta"
        assert len(body["observation_previews"]) == 4

        # Partial failure path.
        tc_partial, _ = _client(mode="partial")
        rp = tc_partial.get(f"/api/v1/ai/opportunities/{key}?include_observations=true")
        assert rp.status_code == 200
        assert rp.json()["data"]["observation_coverage"]["source_status"] == "partial"

        # Single invalid observation series raises ValueError inside per-item processing;
        # siblings remain available and only the bad item lands in failed_items.
        tc_bad_one, stub_bad_one = _client(mode="available")
        first_id = next(
            c.content_id
            for c in stub_bad_one._ds.contents
            if c.content_id in stub_bad_one._ds.observations and c.language == "kn"
        )
        bad_series = stub_bad_one._ds.observations[first_id]
        bad_points = tuple(
            ObservationPoint(
                platform=pt.platform,
                content_id=pt.content_id,
                metric_name="likes",  # non-views triggers ValueError inside clean_observations
                value=pt.value,
                observed_at=pt.observed_at,
                timestamp_semantics=pt.timestamp_semantics,
                source=pt.source,
                adapter=pt.adapter,
                origin=pt.origin,
                kind=pt.kind,
                exposure=pt.exposure,
                status=pt.status,
                retention_expires_at=pt.retention_expires_at,
            )
            for pt in bad_series.points
        )
        stub_bad_one._ds.observations[first_id] = ObservationSeries(
            platform=bad_series.platform,
            content_id=bad_series.content_id,
            metric_name="likes",
            origin=bad_series.origin,
            points=bad_points,
            timestamp_semantics=bad_series.timestamp_semantics,
            retention_window_days=bad_series.retention_window_days,
        )
        rb = tc_bad_one.get(f"/api/v1/ai/opportunities/{key}?include_observations=true")
        assert rb.status_code == 200
        rb_cov = rb.json()["data"]["observation_coverage"]
        assert rb_cov["source_status"] == "partial"
        assert rb_cov["failed_items"] == 1
        assert rb_cov["missing_items"] == 0
        assert rb_cov["series_available"] == 3
        assert len(rb.json()["observation_previews"]) == 3

        # Graceful fallbacks without leaking host/internal error strings.
        secret_msg = "internal host db.internal.secret:5432 refused connection"
        for exc in (
            UnsupportedCapability("stub_radar", Capability.CONTENT_HISTORY, secret_msg),
            RateLimited("stub_radar", secret_msg, 429, retry_after=15),
            ProviderError("stub_radar", secret_msg, 502),
        ):
            tc_err, _ = _client(raise_exc=exc)
            re_resp = tc_err.get(f"/api/v1/ai/opportunities/{key}?include_observations=true")
            assert re_resp.status_code == 200
            err_body = re_resp.json()
            assert err_body["data"]["observation_coverage"]["source_status"] == "unavailable"
            assert err_body["data"]["assessment"]["momentum"]["level"] == "not_enough_data"
            assert "db.internal.secret" not in re_resp.text
            assert "5432" not in re_resp.text

    def test_clock_injection_flows_into_ai_freshness(self):
        # Advance clock by 30 days so fresh Scenario 1 items become "established".
        tc_now, _ = _client(clock_now=NOW)
        tc_later, _ = _client(clock_now=NOW + timedelta(days=30))
        key = "AI_MUSIC_VIDEO|short_form|kn|IN|creator"
        f_now = tc_now.get(f"/api/v1/ai/opportunities/{key}").json()["data"]["assessment"]["freshness"]["level"]
        f_later = tc_later.get(f"/api/v1/ai/opportunities/{key}").json()["data"]["assessment"]["freshness"]["level"]
        assert f_now == "fresh"
        assert f_later == "established"

    def test_cache_isolation_observations_never_mutate_cached_corpus_notes(self):
        tc, _ = _client(mode="available")
        base_notes_before = tc.get("/api/v1/ai/opportunities").json()["meta"]["notes"]
        obs_resp = tc.get("/api/v1/ai/opportunities?include_observations=true")
        assert obs_resp.status_code == 200
        assert len(obs_resp.json()["meta"]["notes"]) > len(base_notes_before)
        base_notes_after = tc.get("/api/v1/ai/opportunities").json()["meta"]["notes"]
        assert base_notes_after == base_notes_before

    def test_guard_and_policy_invariants_across_all_opportunity_responses(self):
        tc, _ = _client(mode="available")
        urls = [
            "/api/v1/ai/opportunities",
            "/api/v1/ai/opportunities?include_observations=true",
            "/api/v1/ai/opportunities/facets",
            "/api/v1/ai/opportunities/AI_MUSIC_VIDEO|short_form|kn|IN|creator?include_observations=true",
        ]
        policy_keys = {"notes", "note", "reason", "explanation", "summary", "title"}
        for url in urls:
            resp = tc.get(url)
            assert resp.status_code == 200
            body = resp.json()
            guard.check(body)
            found = _collect_keys(body)
            assert not (found & COMPOSITE_KEYS), f"Forbidden key in {url}: {found & COMPOSITE_KEYS}"
            assert not (found & RESTRICTED_POLICY_KEYS), f"Restricted key in {url}: {found & RESTRICTED_POLICY_KEYS}"
            for k, txt in _collect_policy_texts(body, policy_keys):
                assert not BANNED_TEXT_RE.search(txt), f"Banned word in {url} [{k}]: {txt!r}"

    def test_cors_and_get_only_enforcement(self):
        tc, _ = _client()
        for method in ("post", "put", "delete", "patch"):
            r = getattr(tc, method)("/api/v1/ai/opportunities")
            assert r.status_code == 405
            rf = getattr(tc, method)("/api/v1/ai/opportunities/facets")
            assert rf.status_code == 405

        preflight = tc.options(
            "/api/v1/ai/opportunities",
            headers={
                "Origin": "https://radar.example.test",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-methods") == "GET"

    def test_openapi_spec_for_opportunity_endpoints_and_strict_schemas(self):
        tc, _ = _client()
        spec = tc.get("/openapi.json").json()
        for path in (
            "/api/v1/ai/opportunities",
            "/api/v1/ai/opportunities/facets",
            "/api/v1/ai/opportunities/{opportunity_key}",
        ):
            assert path in spec["paths"]
            assert list(spec["paths"][path]) == ["get"]

        schemas = spec["components"]["schemas"]
        for name in (
            "AIOpportunities",
            "AIOpportunityFacetsResponse",
            "AIOpportunityDetail",
            "Opportunity",
            "Assessment",
            "LifecycleOut",
            "ThemeDetailOut",
            "ObservationCoverageOut",
            "OpportunityExplanationOut",
            "RadarSummaryOut",
            "RadarFacetsOut",
            "AIOpportunityObservationPreview",
        ):
            assert name in schemas
            assert schemas[name].get("additionalProperties") is False
