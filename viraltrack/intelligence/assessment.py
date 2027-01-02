"""Dimension-level opportunity assessment. Pure, no I/O, no composite rating.

Each opportunity is assessed on five separate dimensions, each with a level and the reason for it:

- momentum: observed change in raw views over time, computed by reusing
  `viraltrack.intelligence.momentum.compute_group_momentum()`. When per-video snapshot history is absent or
  insufficient, it is reported as `not_enough_data` and nothing is estimated in its place.
- freshness: how recently the group's earliest supporting item was published, within the examined window.
- competition: how many collected items, and how many distinct creators, already make this kind of content.
  It describes the collected corpus only, never the whole platform or market.
- evidence_confidence: how much and how strong the supporting evidence is (item count, AI-classification
  strength, distinct creators, and metadata completeness).
- reproducibility: whether we can make an original version depends on our own tools and skills, which the
  system does not know; the owner decides. A rule-based production difficulty, tool types and originality
  requirements are given as input to that decision.

Inputs are publication times, item counts, creator ids, the AI classification, the category, the format,
the known length, and optionally pre-computed per-video raw-view momentum records. No restricted metric is
read. The dimensions are strictly independent and are never combined into a single rating, grade or
prediction (docs/ai-intelligence/OPPORTUNITY_ASSESSMENT.md).
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from viraltrack.intelligence.classifier import CLASSIFIER_VERSION
from viraltrack.intelligence.corpus import ClassifiedItem
from viraltrack.intelligence.momentum import (
    MIN_GROUP_COVERAGE,
    MOMENTUM_METHOD_VERSION,
    MomentumStatus,
    VideoMomentum,
    compute_group_momentum,
)
from viraltrack.intelligence.taxonomy import AIStatus, Confidence, ContentCategory, FormatType

METHOD_VERSION = "opportunity-dimensions/1.1.0"

FRESH_DAYS = 7
RECENT_DAYS = 21
COMPETITION_HIGH_ITEMS, COMPETITION_HIGH_CREATORS = 15, 10
COMPETITION_MODERATE_ITEMS, COMPETITION_MODERATE_CREATORS = 6, 4
CONFIDENCE_HIGH_ITEMS, CONFIDENCE_LOW_ITEMS = 10, 5
STRONG_SHARE_HIGH, STRONG_SHARE_LOW = 0.8, 0.5

# Historical evidence label thresholds (descriptive coverage and span criteria; never predictive).
HIST_STRONG_MIN_ELIGIBLE = 5
HIST_STRONG_MIN_COVERAGE = 0.75
HIST_STRONG_MIN_SPAN_HOURS = 72.0
HIST_MODERATE_MIN_ELIGIBLE = 3
HIST_MODERATE_MIN_COVERAGE = 0.5
HIST_MODERATE_MIN_SPAN_HOURS = 48.0

MOMENTUM_REASON = (
    "Not enough data: momentum needs repeated measurements of the same videos over time, and no per-video "
    "history is available for this corpus. Nothing is estimated in its place."
)
COMPETITION_NOTE = "Counted in the collected corpus only; it does not measure the whole platform or market."
REPRODUCIBILITY_REASON = (
    "Depends on your own tools, skills and budget, which ViralTrack does not know. Review the production "
    "difficulty and tool types below and decide."
)

ORIGINALITY_REQUIREMENTS = (
    "Original concept and newly written script or lyrics; never reuse a supporting item's words or plot.",
    "Distinct characters, settings and visual identity; avoid imitating another creator's branding.",
    "Confirm every tool's terms allow commercial use before publishing.",
    "Disclose realistic synthetic media to the platform wherever rules require it.",
)

_DIFFICULTY = {
    (ContentCategory.AI_MUSIC_AUDIO, FormatType.SHORT_FORM): "lower",
    (ContentCategory.AI_MUSIC_AUDIO, FormatType.LONG_FORM): "moderate",
    (ContentCategory.AI_NORMAL_VIDEO, FormatType.SHORT_FORM): "lower",
    (ContentCategory.AI_NORMAL_VIDEO, FormatType.LONG_FORM): "moderate",
    (ContentCategory.AI_MUSIC_VIDEO, FormatType.SHORT_FORM): "moderate",
    (ContentCategory.AI_MUSIC_VIDEO, FormatType.LONG_FORM): "higher",
    (ContentCategory.AI_VIDEO_WITH_MUSIC, FormatType.SHORT_FORM): "moderate",
    (ContentCategory.AI_VIDEO_WITH_MUSIC, FormatType.LONG_FORM): "higher",
}
_DIFFICULTY_REASON = {
    "lower": "one main asset to produce (a track, or narration over simple visuals)",
    "moderate": "music or narration plus several consistent visual scenes",
    "higher": "original music and many consistent scenes synchronised over a longer runtime",
    "live": "live production requires real-time delivery, moderation and reliable tooling",
}
_TOOLS = {
    ContentCategory.AI_MUSIC_AUDIO: [
        "music generation or composition tool whose terms allow commercial use",
        "lyric writing (your own words)",
        "simple cover art or visualiser you made",
    ],
    ContentCategory.AI_MUSIC_VIDEO: [
        "music generation or composition tool whose terms allow commercial use",
        "image or video generation tool with consistent characters",
        "video editor for timing scenes to the song",
    ],
    ContentCategory.AI_VIDEO_WITH_MUSIC: [
        "image or video generation tool",
        "original or properly licensed soundtrack",
        "video editor",
    ],
    ContentCategory.AI_NORMAL_VIDEO: [
        "script writing (your own words)",
        "image or video generation tool",
        "voice-over: your own voice, or a synthetic voice you have the right to use",
        "video editor",
    ],
}

_SANITIZE_RULES = (
    (re.compile(r"\bcomposite score\b", re.IGNORECASE), "combined rating"),
    (re.compile(r"\bscore\b", re.IGNORECASE), "rating"),
    (re.compile(r"\bviral\b", re.IGNORECASE), "high-reach"),
    (re.compile(r"\boutlier\b", re.IGNORECASE), "unusual item"),
    (re.compile(r"\brpm\b", re.IGNORECASE), "ad-rate"),
    (re.compile(r"\bvsr\b", re.IGNORECASE), "subscriber-ratio"),
    (re.compile(r"\bacceleration\b", re.IGNORECASE), "rate change"),
    (re.compile(r"\bbreakout\b", re.IGNORECASE), "notable shift"),
    (re.compile(r"\bper subscriber\b", re.IGNORECASE), "relative to subscribers"),
    (re.compile(r"\bvelocity\b", re.IGNORECASE), "change rate"),
)


def _sanitize_text(text: str) -> str:
    out = text
    for pattern, replacement in _SANITIZE_RULES:
        out = pattern.sub(replacement, out)
    return out


def _sanitize_caveats(raw: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        text = _sanitize_text(item).strip()
        if text and text not in seen:
            seen.add(text)
            cleaned.append(text)
    return cleaned


def _days(now: datetime, then: datetime) -> float:
    return (now - then).total_seconds() / 86400


def historical_evidence_label(
    eligible: int, total: int, median_span_hours: float | None
) -> str:
    """Classify historical observation coverage and span into a descriptive label."""
    if eligible <= 0 or total <= 0:
        return "insufficient_evidence"
    coverage = eligible / total
    span = median_span_hours or 0.0
    if (
        eligible >= HIST_STRONG_MIN_ELIGIBLE
        and coverage >= HIST_STRONG_MIN_COVERAGE
        and span >= HIST_STRONG_MIN_SPAN_HOURS
    ):
        return "strong_historical_evidence"
    if (
        eligible >= HIST_MODERATE_MIN_ELIGIBLE
        and coverage >= HIST_MODERATE_MIN_COVERAGE
        and span >= HIST_MODERATE_MIN_SPAN_HOURS
    ):
        return "moderate_historical_evidence"
    return "limited_historical_evidence"


def momentum_assessment(
    members: list[ClassifiedItem],
    video_momenta: Mapping[str, VideoMomentum] | None = None,
) -> dict:
    """Summarize observed raw-view momentum for a group by reusing `compute_group_momentum()`."""
    total_items = len(members)
    if video_momenta is None:
        return dict(
            level=MomentumStatus.NOT_ENOUGH_DATA.value,
            reason=MOMENTUM_REASON,
            method_version=MOMENTUM_METHOD_VERSION,
            evidence_label=historical_evidence_label(0, total_items, None),
            eligible_items=0,
            total_items=total_items,
            coverage_ratio=0.0,
            median_views_delta=None,
            median_views_per_day=None,
            median_span_hours=None,
            negative_delta_count=0,
            age_buckets={},
            caveats=[],
        )

    matched_momenta = [
        video_momenta[m.content.content_id]
        for m in members
        if m.content.content_id in video_momenta
    ]
    group = compute_group_momentum(matched_momenta)
    eligible_momenta = [vm for vm in matched_momenta if vm.status is MomentumStatus.OBSERVED_DELTA]
    eligible_count = group.eligible_items
    coverage_ratio = round(eligible_count / total_items, 4) if total_items else 0.0
    negative_delta_count = sum(1 for vm in eligible_momenta if vm.negative_delta_detected)

    raw_caveats: list[str] = list(group.caveats)
    missing_series = total_items - len(matched_momenta)
    if missing_series > 0:
        raw_caveats.append(
            f"{missing_series} of {total_items} group items have no observation series supplied."
        )
    for vm in matched_momenta:
        raw_caveats.extend(vm.caveats)
    caveats = _sanitize_caveats(raw_caveats)

    if (
        group.status is MomentumStatus.OBSERVED_DELTA
        and total_items > 0
        and (eligible_count / total_items) < MIN_GROUP_COVERAGE
    ):
        level = MomentumStatus.NOT_ENOUGH_DATA.value
        median_views_delta = None
        median_views_per_day = None
        median_span_hours = None
        negative_delta_count = 0
        age_buckets: dict[str, int] = {}
        reason = (
            f"Only {eligible_count} of {total_items} group items have eligible historical observations "
            f"(minimum {int(MIN_GROUP_COVERAGE * 100)}% group coverage required)."
        )
    else:
        level = group.status.value
        median_views_delta = group.median_views_delta
        median_views_per_day = group.median_views_per_day
        median_span_hours = group.median_span_hours
        age_buckets = dict(group.age_buckets)
        reason = _sanitize_text(group.reason)

    evidence_label = historical_evidence_label(eligible_count, total_items, median_span_hours)

    return dict(
        level=level,
        reason=reason,
        method_version=group.method_version,
        evidence_label=evidence_label,
        eligible_items=eligible_count,
        total_items=total_items,
        coverage_ratio=coverage_ratio,
        median_views_delta=median_views_delta,
        median_views_per_day=median_views_per_day,
        median_span_hours=median_span_hours,
        negative_delta_count=negative_delta_count,
        age_buckets=age_buckets,
        caveats=caveats,
    )


def freshness(members: list[ClassifiedItem], now: datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    total_items = len(members)
    dated = [
        m.content.published_at
        for m in members
        if m.content.published_at is not None
        and m.content.published_at.tzinfo is not None
        and m.content.published_at.utcoffset() is not None
    ]
    dated_items = len(dated)
    undated_items = total_items - dated_items
    if not dated:
        return dict(
            level="unknown",
            earliest_published_at=None,
            newest_published_at=None,
            median_age_days=None,
            recent_share=0.0,
            dated_items=0,
            undated_items=undated_items,
            total_items=total_items,
            reason="No supporting item has a known publication time.",
        )
    earliest = min(dated).astimezone(timezone.utc)
    newest = max(dated).astimezone(timezone.utc)
    age = _days(now, earliest)
    ages = sorted(_days(now, d) for d in dated)
    future_count = sum(1 for a in ages if a < 0)
    median_age_days = round(max(0.0, float(statistics.median(ages))), 1)
    recent_share = round(sum(1 for a in ages if a <= FRESH_DAYS) / len(ages), 4)
    if age <= FRESH_DAYS:
        level = "fresh"
    elif age <= RECENT_DAYS:
        level = "recent"
    else:
        level = "established"
    reason = (
        f"The earliest supporting item was published {max(0, round(age))} days ago "
        f"(fresh: {FRESH_DAYS} days or less; recent: {RECENT_DAYS} days or less). Only the examined "
        "window is visible, so an older start cannot be ruled out."
    )
    if future_count:
        reason += (
            f" Note: {future_count} item(s) have a publication time ahead of the reference clock "
            "(possible clock skew)."
        )
    return dict(
        level=level,
        earliest_published_at=earliest,
        newest_published_at=newest,
        median_age_days=median_age_days,
        recent_share=recent_share,
        dated_items=dated_items,
        undated_items=undated_items,
        total_items=total_items,
        reason=reason,
    )


def competition(
    members: list[ClassifiedItem],
    pool: list[ClassifiedItem],
    *,
    corpus_limit_reached: bool = False,
) -> dict:
    note = (
        f"{COMPETITION_NOTE} The corpus collection limit was reached, so additional matching items may "
        "exist beyond what was returned."
        if corpus_limit_reached
        else COMPETITION_NOTE
    )
    if not members:
        return dict(
            level="low",
            group_items=0,
            distinct_creators=0,
            similar_items=0,
            creator_concentration=0.0,
            max_creator_share=0.0,
            corpus_limit_reached=corpus_limit_reached,
            reason=f"No supporting items supplied. {note}",
        )
    first = members[0].classification
    similar = sum(
        1
        for i in pool
        if i.classification.category is first.category
        and i.classification.format.format_type is first.format.format_type
    )
    creator_counts = Counter(
        (m.content.platform.value, m.content.creator.creator_id)
        for m in members
        if m.content.creator
    )
    creators = len(creator_counts)
    n = len(members)
    creator_concentration = round(sum((c / n) ** 2 for c in creator_counts.values()), 4)
    max_creator_share = round(max(creator_counts.values()) / n, 4) if creator_counts else 0.0
    if n >= COMPETITION_HIGH_ITEMS or creators >= COMPETITION_HIGH_CREATORS:
        level = "high"
    elif n >= COMPETITION_MODERATE_ITEMS or creators >= COMPETITION_MODERATE_CREATORS:
        level = "moderate"
    else:
        level = "low"
    return dict(
        level=level,
        group_items=n,
        distinct_creators=creators,
        similar_items=similar,
        creator_concentration=creator_concentration,
        max_creator_share=max_creator_share,
        corpus_limit_reached=corpus_limit_reached,
        reason=(
            f"{n} collected items from {creators} creators in this group; {similar} items in the examined "
            f"corpus share its category and format. {note}"
        ),
    )


def _strong(i: ClassifiedItem) -> bool:
    c = i.classification
    return c.status is AIStatus.CONFIRMED_AI or (
        c.status is AIStatus.LIKELY_AI and c.confidence in (Confidence.HIGH, Confidence.MEDIUM)
    )


def evidence_confidence(
    members: list[ClassifiedItem],
    *,
    classifier_version: str = CLASSIFIER_VERSION,
) -> dict:
    n = len(members)
    strong = sum(1 for m in members if _strong(m))
    share = strong / n if n else 0.0
    strong_evidence_ratio = round(share, 4) if n else 0.0
    creators = len(
        {
            (m.content.platform.value, m.content.creator.creator_id)
            for m in members
            if m.content.creator
        }
    )
    missing_signals_count = sum(1 for m in members if not m.signals_found)
    unknown_country_count = sum(1 for m in members if m.country.creator_country is None)
    unknown_language_count = sum(1 for m in members if m.country.language_code is None)
    undated_count = sum(1 for m in members if m.content.published_at is None)
    present_fields = (
        (n - missing_signals_count)
        + (n - unknown_country_count)
        + (n - unknown_language_count)
        + (n - undated_count)
    )
    completeness_ratio = round(present_fields / (4 * n), 4) if n else 0.0
    if n >= CONFIDENCE_HIGH_ITEMS and share >= STRONG_SHARE_HIGH and creators >= 3:
        level = "high"
    elif n < CONFIDENCE_LOW_ITEMS or share < STRONG_SHARE_LOW or creators < 2:
        level = "low"
    else:
        level = "medium"
    factors = [
        f"{n} supporting items (high needs {CONFIDENCE_HIGH_ITEMS}+; "
        f"fewer than {CONFIDENCE_LOW_ITEMS} is low)",
        f"{strong} of {n} have confirmed or medium-to-high-confidence likely AI evidence",
        f"{creators} distinct creators (one creator alone is low)",
        (
            f"data completeness {completeness_ratio:.0%}: {missing_signals_count} missing signals, "
            f"{unknown_country_count} unknown creator country, {unknown_language_count} unknown language, "
            f"{undated_count} undated"
        ),
    ]
    return dict(
        level=level,
        supporting_items=n,
        strong_ai_evidence=strong,
        strong_evidence_ratio=strong_evidence_ratio,
        distinct_creators=creators,
        missing_signals_count=missing_signals_count,
        unknown_country_count=unknown_country_count,
        unknown_language_count=unknown_language_count,
        undated_count=undated_count,
        completeness_ratio=completeness_ratio,
        classifier_version=classifier_version,
        factors=factors,
    )


def reproducibility(members: list[ClassifiedItem]) -> dict:
    if not members:
        return dict(
            level="owner_assessment_required",
            production_difficulty="unknown",
            difficulty_basis="no supporting items supplied",
            tool_requirements=[],
            originality_requirements=list(ORIGINALITY_REQUIREMENTS),
            reason=REPRODUCIBILITY_REASON,
        )
    c = members[0].classification
    fmt = c.format.format_type
    difficulty = _DIFFICULTY.get((c.category, fmt), "higher" if fmt is FormatType.LIVE else "unknown")
    if fmt is FormatType.LIVE:
        basis = _DIFFICULTY_REASON["live"]
    else:
        basis = _DIFFICULTY_REASON.get(difficulty, "the format of the supporting items is not known")
    return dict(
        level="owner_assessment_required",
        production_difficulty=difficulty,
        difficulty_basis=basis,
        tool_requirements=list(_TOOLS.get(c.category, [])),
        originality_requirements=list(ORIGINALITY_REQUIREMENTS),
        reason=REPRODUCIBILITY_REASON,
    )


def assess(
    members: list[ClassifiedItem],
    pool: list[ClassifiedItem],
    now: datetime,
    *,
    video_momenta: Mapping[str, VideoMomentum] | None = None,
    corpus_limit_reached: bool = False,
) -> dict:
    return dict(
        method_version=METHOD_VERSION,
        momentum=momentum_assessment(members, video_momenta=video_momenta),
        freshness=freshness(members, now),
        competition=competition(members, pool, corpus_limit_reached=corpus_limit_reached),
        evidence_confidence=evidence_confidence(members),
        reproducibility=reproducibility(members),
        note=(
            "Dimensions are reported separately and are not combined into a single rating or ranking. "
            "None of them predicts performance."
        ),
    )
