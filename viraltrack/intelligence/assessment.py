"""Dimension-level opportunity assessment. Pure, no I/O, no composite score.

Each opportunity is assessed on five separate dimensions, each with a level and the reason for it:

- momentum: change in observed performance over time. It needs per-video snapshot history, which the data
  source does not provide for the AI corpus, so it is always reported as not_enough_data. Nothing is
  estimated in its place.
- freshness: how recently the group's earliest supporting item was published, within the examined window.
- competition: how many collected items, and how many distinct creators, already make this kind of content.
  It describes the collected corpus only, never the whole platform or market.
- evidence_confidence: how much and how strong the supporting evidence is (item count, AI-classification
  strength, distinct creators).
- reproducibility: whether we can make an original version depends on our own tools and skills, which the
  system does not know; the owner decides. A rule-based production difficulty and the tool types involved
  are given as input to that decision.

Inputs are publication times, item counts, creator ids, the AI classification, the category, the format and
the known length. No restricted metric is read, and views are not used here at all. The levels are not
combined: a composite needs a documented and tested methodology first (docs/ai-intelligence/
OPPORTUNITY_ASSESSMENT.md).
"""

from __future__ import annotations

from datetime import datetime

from viraltrack.intelligence.corpus import ClassifiedItem
from viraltrack.intelligence.taxonomy import AIStatus, Confidence, ContentCategory, FormatType

METHOD_VERSION = "opportunity-dimensions/1.0.0"

FRESH_DAYS = 7
RECENT_DAYS = 21
COMPETITION_HIGH_ITEMS, COMPETITION_HIGH_CREATORS = 15, 10
COMPETITION_MODERATE_ITEMS, COMPETITION_MODERATE_CREATORS = 6, 4
CONFIDENCE_HIGH_ITEMS, CONFIDENCE_LOW_ITEMS = 10, 5
STRONG_SHARE_HIGH, STRONG_SHARE_LOW = 0.8, 0.5

MOMENTUM_REASON = (
    "Not enough data: momentum needs repeated measurements of the same videos over time, and no per-video "
    "history is available for this corpus. Nothing is estimated in its place."
)
COMPETITION_NOTE = "Counted in the collected corpus only; it does not measure the whole platform or market."
REPRODUCIBILITY_REASON = (
    "Depends on your own tools, skills and budget, which ViralTrack does not know. Review the production "
    "difficulty and tool types below and decide."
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


def _days(now: datetime, then: datetime) -> float:
    return (now - then).total_seconds() / 86400


def freshness(members: list[ClassifiedItem], now: datetime) -> dict:
    dated = [m.content.published_at for m in members if m.content.published_at]
    if not dated:
        return dict(level="unknown", earliest_published_at=None, newest_published_at=None,
                    reason="No supporting item has a known publication time.")
    earliest, newest = min(dated), max(dated)
    age = _days(now, earliest)
    if age <= FRESH_DAYS:
        level = "fresh"
    elif age <= RECENT_DAYS:
        level = "recent"
    else:
        level = "established"
    return dict(
        level=level,
        earliest_published_at=earliest,
        newest_published_at=newest,
        reason=(
            f"The earliest supporting item was published {max(0, round(age))} days ago "
            f"(fresh: {FRESH_DAYS} days or less; recent: {RECENT_DAYS} days or less). Only the examined "
            "window is visible, so an older start cannot be ruled out."
        ),
    )


def competition(members: list[ClassifiedItem], pool: list[ClassifiedItem]) -> dict:
    first = members[0].classification
    similar = sum(
        1
        for i in pool
        if i.classification.category is first.category
        and i.classification.format.format_type is first.format.format_type
    )
    creators = len({m.content.creator.creator_id for m in members if m.content.creator})
    n = len(members)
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
        reason=(
            f"{n} collected items from {creators} creators in this group; {similar} items in the examined "
            f"corpus share its category and format. {COMPETITION_NOTE}"
        ),
    )


def _strong(i: ClassifiedItem) -> bool:
    c = i.classification
    return c.status is AIStatus.CONFIRMED_AI or (
        c.status is AIStatus.LIKELY_AI and c.confidence in (Confidence.HIGH, Confidence.MEDIUM)
    )


def evidence_confidence(members: list[ClassifiedItem]) -> dict:
    n = len(members)
    strong = sum(1 for m in members if _strong(m))
    share = strong / n if n else 0.0
    creators = len({m.content.creator.creator_id for m in members if m.content.creator})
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
    ]
    return dict(level=level, supporting_items=n, strong_ai_evidence=strong, distinct_creators=creators,
                factors=factors)


def reproducibility(members: list[ClassifiedItem]) -> dict:
    c = members[0].classification
    fmt = c.format.format_type
    difficulty = _DIFFICULTY.get((c.category, fmt), "higher" if fmt is FormatType.LIVE else "unknown")
    basis = _DIFFICULTY_REASON.get(difficulty, "the format of the supporting items is not known")
    return dict(
        level="owner_assessment_required",
        production_difficulty=difficulty,
        difficulty_basis=basis,
        tool_requirements=list(_TOOLS.get(c.category, [])),
        reason=REPRODUCIBILITY_REASON,
    )


def assess(members: list[ClassifiedItem], pool: list[ClassifiedItem], now: datetime) -> dict:
    return dict(
        method_version=METHOD_VERSION,
        momentum=dict(level="not_enough_data", reason=MOMENTUM_REASON),
        freshness=freshness(members, now),
        competition=competition(members, pool),
        evidence_confidence=evidence_confidence(members),
        reproducibility=reproducibility(members),
        note=(
            "Dimensions are reported separately and are not combined into a score. None of them predicts "
            "performance."
        ),
    )
