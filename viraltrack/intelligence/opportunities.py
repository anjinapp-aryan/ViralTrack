"""Opportunity identification and original creative briefs, from the classified corpus. Pure, no I/O.

An opportunity is a group of AI items in the collected corpus that share a content category, a format, a
language and a country. It is reported only when the group has enough items, and it says how many and which
ones. Groups are ordered by approved descriptive sorts (by default: supporting item count, then newest
publication): no composite rating, no restricted metric, no prediction. Each group carries a dimension-level
assessment (assessment.py), an explainable lifecycle classification (lifecycle.py), multilingual theme
details (themes.py), observation coverage, and an original template-based creative brief.

Themes are the creator-provided hashtags, tags and title terms that recur in at least two items of a group.
They are counted, not interpreted. The brief is written from fixed templates (no language model): it points
at a theme and a format and asks for new work; it never reuses a supporting video's title, lyrics, melody,
script, characters, scenes or branding.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from viraltrack.intelligence import assessment
from viraltrack.intelligence import lifecycle as lifecycle_mod
from viraltrack.intelligence import themes as themes_mod
from viraltrack.intelligence.classifier import CLASSIFIER_VERSION
from viraltrack.intelligence.corpus import UNKNOWN, ClassifiedItem, views
from viraltrack.intelligence.momentum import VideoMomentum
from viraltrack.intelligence.taxonomy import ContentCategory, FormatType

MIN_ITEMS_DEFAULT = 3
MAX_THEMES = 6
MAX_EVIDENCE = 10
GENERATED_BY = "template"
TEMPLATE_NOTE = (
    "Written from fixed templates and the collected metadata; no language model was used. A starting point "
    "to edit, not finished copy."
)

APPROVED_SORTS = (
    "evidence_and_recency",
    "newest",
    "confidence_then_items",
    "freshness_then_items",
    "momentum_coverage",
)

_CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}
_FRESHNESS_RANK = {"fresh": 4, "recent": 3, "established": 2, "unknown": 1}

CATEGORY_PLURAL = {
    ContentCategory.AI_MUSIC_VIDEO: "AI music videos",
    ContentCategory.AI_MUSIC_AUDIO: "AI music tracks where audio is the product",
    ContentCategory.AI_VIDEO_WITH_MUSIC: "AI videos with a music soundtrack",
    ContentCategory.AI_NORMAL_VIDEO: "AI videos that are not music-based",
}
CATEGORY_NOUN = {
    ContentCategory.AI_MUSIC_VIDEO: "music video",
    ContentCategory.AI_MUSIC_AUDIO: "song or instrumental track",
    ContentCategory.AI_VIDEO_WITH_MUSIC: "visual story with an original soundtrack",
    ContentCategory.AI_NORMAL_VIDEO: "video",
}
CATEGORY_TITLE = {
    ContentCategory.AI_MUSIC_VIDEO: "AI Music Videos",
    ContentCategory.AI_MUSIC_AUDIO: "AI Music Audio",
    ContentCategory.AI_VIDEO_WITH_MUSIC: "AI Videos with Soundtrack",
    ContentCategory.AI_NORMAL_VIDEO: "AI Videos",
}
MUSIC_CATEGORIES = (ContentCategory.AI_MUSIC_VIDEO, ContentCategory.AI_MUSIC_AUDIO)
FORMAT_PHRASE = {
    FormatType.SHORT_FORM: "short-form (up to 3 min)",
    FormatType.LONG_FORM: "long-form",
    FormatType.LIVE: "live",
    FormatType.UNKNOWN: "unknown-length",
}
FORMAT_TITLE = {
    FormatType.SHORT_FORM: "Short-Form",
    FormatType.LONG_FORM: "Long-Form",
    FormatType.LIVE: "Live",
    FormatType.UNKNOWN: "Unconfirmed-Length",
}
LANGUAGES = {
    "ar": "Arabic", "bn": "Bengali", "de": "German", "en": "English", "es": "Spanish", "fr": "French",
    "gu": "Gujarati", "hi": "Hindi", "id": "Indonesian", "it": "Italian", "ja": "Japanese", "kn": "Kannada",
    "ko": "Korean", "ml": "Malayalam", "mr": "Marathi", "ne": "Nepali", "pa": "Punjabi", "pt": "Portuguese",
    "ru": "Russian", "ta": "Tamil", "te": "Telugu", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian",
    "ur": "Urdu", "vi": "Vietnamese", "zh": "Chinese", "fil": "Filipino", "pl": "Polish", "nl": "Dutch",
}
COUNTRIES = {
    "AE": "the UAE", "AR": "Argentina", "AU": "Australia", "BD": "Bangladesh", "BR": "Brazil", "CA": "Canada",
    "DE": "Germany", "EG": "Egypt", "ES": "Spain", "FR": "France", "GB": "the UK", "ID": "Indonesia",
    "IN": "India", "IT": "Italy", "JP": "Japan", "KR": "South Korea", "LK": "Sri Lanka", "MX": "Mexico",
    "MY": "Malaysia", "NG": "Nigeria", "NP": "Nepal", "PH": "the Philippines", "PK": "Pakistan",
    "RU": "Russia", "SA": "Saudi Arabia", "SG": "Singapore", "TH": "Thailand", "TR": "Turkey",
    "UA": "Ukraine", "US": "the USA", "VN": "Vietnam", "ZA": "South Africa",
}
COUNTRY_LABELS = {
    code: name[4:] if name.startswith("the ") else name
    for code, name in COUNTRIES.items()
}


@dataclass(frozen=True)
class Opportunity:
    key: str
    category: ContentCategory
    format_type: FormatType
    language_code: str | None
    country: str | None
    country_basis: str
    item_count: int
    newest_published_at: datetime | None
    themes: tuple[tuple[str, int], ...]
    summary: str
    evidence: tuple[ClassifiedItem, ...]
    brief: dict = field(default_factory=dict)
    assessment: dict = field(default_factory=dict)
    title: str = ""
    lifecycle: dict = field(default_factory=dict)
    theme_details: tuple[dict, ...] = ()
    music_profile_summary: dict | None = None
    date_range: dict = field(default_factory=dict)
    observation_coverage: dict = field(default_factory=dict)
    explanation: dict = field(default_factory=dict)
    ranking_reason: str = ""


def themes(items: list[ClassifiedItem]) -> tuple[tuple[str, int], ...]:
    """Terms in at least two items, with the number of items, most common first."""
    return themes_mod.extract_themes(items, max_themes=MAX_THEMES)


def _language_name(code: str | None) -> str | None:
    return LANGUAGES.get(code, code) if code else None


def _country_name(code: str | None) -> str | None:
    return COUNTRIES.get(code, code) if code else None


def _country_label(code: str | None, basis: str) -> str:
    if not code:
        return "Unknown Country" if basis == "creator" else "Outside Regional Collections"
    return COUNTRY_LABELS.get(code, code)


def _safe_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _safe_ts(dt: datetime | None) -> float:
    aware = _safe_utc(dt)
    return aware.timestamp() if aware is not None else float("-inf")


def _require_aware_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(timezone.utc)


def _opportunity_title(
    category: ContentCategory,
    fmt: FormatType,
    lang: str | None,
    place: str | None,
    basis: str,
) -> str:
    lang_label = _language_name(lang) or "Unknown-Language"
    basis_label = "Creator" if basis == "creator" else "Market"
    place_label = _country_label(place, basis)
    return f"{lang_label} {FORMAT_TITLE[fmt]} {CATEGORY_TITLE[category]} ({basis_label}: {place_label})"


def _music_profile_summary(
    category: ContentCategory, members: Sequence[ClassifiedItem]
) -> dict | None:
    if category not in MUSIC_CATEGORIES:
        return None
    vocal_counts: Counter[str] = Counter()
    style_counts: Counter[str] = Counter()
    profiled = 0
    for m in members:
        prof = m.music
        if prof is None:
            continue
        profiled += 1
        vocal_counts[prof.vocal.value] += 1
        if prof.styles:
            for st in prof.styles:
                style_counts[st.value] += 1
        else:
            style_counts["UNSPECIFIED"] += 1
    return {
        "vocal_counts": dict(sorted(vocal_counts.items())),
        "style_counts": dict(sorted(style_counts.items())),
        "profiled_items": profiled,
    }


def _id_set(meta: Mapping[str, object] | None, key: str) -> set[str]:
    if not meta:
        return set()
    raw = meta.get(key)
    if isinstance(raw, (set, frozenset, list, tuple)):
        return {str(x) for x in raw}
    return set()


def _observation_coverage(
    members: Sequence[ClassifiedItem],
    mom_dict: Mapping[str, object],
    video_momenta: Mapping[str, VideoMomentum] | None,
    observation_meta: Mapping[str, object] | None,
) -> dict[str, object]:
    member_ids = {m.content.content_id for m in members}
    requested_items = len(members)
    evidence_label = str(mom_dict.get("evidence_label", "insufficient_evidence"))
    eligible_items = int(mom_dict.get("eligible_items", 0) or 0)

    missing_ids = _id_set(observation_meta, "missing_ids")
    failed_ids = _id_set(observation_meta, "failed_ids")
    truncated_ids = _id_set(observation_meta, "truncated_ids")

    failed_items = len(member_ids & failed_ids)
    truncated_items = len(member_ids & truncated_ids)

    if video_momenta is None:
        series_available = 0
        missing_items = len(member_ids & missing_ids)
        if observation_meta and observation_meta.get("source_status") == "unavailable":
            source_status = "unavailable"
        else:
            source_status = "not_requested"
    else:
        series_available = sum(1 for cid in member_ids if cid in video_momenta)
        missing_set = (member_ids & missing_ids) | (
            member_ids - set(video_momenta.keys()) - failed_ids
        )
        missing_items = max(
            0, min(len(missing_set), requested_items - series_available - failed_items)
        )

        if observation_meta and observation_meta.get("source_status") == "unavailable":
            source_status = "unavailable"
        elif (
            series_available < requested_items
            or missing_items > 0
            or failed_items > 0
            or truncated_items > 0
        ):
            source_status = "partial"
        else:
            source_status = "available"

    return {
        "requested_items": requested_items,
        "series_available": series_available,
        "eligible_items": eligible_items,
        "missing_items": missing_items,
        "failed_items": failed_items,
        "truncated_items": truncated_items,
        "historical_evidence_label": evidence_label,
        "source_status": source_status,
    }


def _date_label(dt: datetime | None) -> str:
    aware = _safe_utc(dt)
    return aware.date().isoformat() if aware is not None else "unknown"


def _format_date_range_phrase(date_range: Mapping[str, object]) -> str:
    earliest = date_range.get("earliest_published_at")
    newest = date_range.get("newest_published_at")
    dated = int(date_range.get("dated_items", 0) or 0)
    undated = int(date_range.get("undated_items", 0) or 0)
    if dated == 0 or newest is None:
        return f"publication dates unknown ({undated} undated)"
    e_str = _date_label(earliest if isinstance(earliest, datetime) else None)
    n_str = _date_label(newest if isinstance(newest, datetime) else None)
    span = e_str if e_str == n_str else f"{e_str} to {n_str}"
    if undated > 0:
        return f"published {span} ({dated} dated, {undated} undated)"
    return f"published {span} ({dated} dated)"


def _ranking_reason(opp: Opportunity, sort: str) -> str:
    date_txt = _date_label(opp.newest_published_at)
    mom = opp.assessment.get("momentum", {})
    fresh = opp.assessment.get("freshness", {})
    conf = opp.assessment.get("evidence_confidence", {})
    if sort == "evidence_and_recency":
        return (
            f"Ordered by supporting item count ({opp.item_count}), then newest publication "
            f"({date_txt}); tie-broken by group key."
        )
    if sort == "newest":
        return (
            f"Ordered by newest publication ({date_txt}), then supporting item count "
            f"({opp.item_count}); tie-broken by group key."
        )
    if sort == "confidence_then_items":
        return (
            f"Ordered by evidence confidence ({conf.get('level', 'unknown')}), then supporting item "
            f"count ({opp.item_count}) and newest publication ({date_txt}); tie-broken by group key."
        )
    if sort == "freshness_then_items":
        return (
            f"Ordered by freshness ({fresh.get('level', 'unknown')}), then supporting item count "
            f"({opp.item_count}) and newest publication ({date_txt}); tie-broken by group key."
        )
    if sort == "momentum_coverage":
        cov_ratio = float(mom.get("coverage_ratio", 0.0) or 0.0)
        elig = int(mom.get("eligible_items", 0) or 0)
        return (
            f"Ordered by historical observation coverage ({cov_ratio:.0%}, {elig}/{opp.item_count} "
            f"eligible items), then supporting item count ({opp.item_count}); tie-broken by group key."
        )
    raise ValueError(f"unknown sort {sort!r}; expected one of {', '.join(APPROVED_SORTS)}")


def _sort_key(opp: Opportunity, sort: str) -> tuple:
    ts = _safe_ts(opp.newest_published_at)
    if sort == "evidence_and_recency":
        return (-opp.item_count, -ts, opp.key)
    if sort == "newest":
        return (-ts, -opp.item_count, opp.key)
    if sort == "confidence_then_items":
        level = str(opp.assessment.get("evidence_confidence", {}).get("level", "low"))
        return (-_CONFIDENCE_RANK.get(level, 0), -opp.item_count, -ts, opp.key)
    if sort == "freshness_then_items":
        level = str(opp.assessment.get("freshness", {}).get("level", "unknown"))
        return (-_FRESHNESS_RANK.get(level, 0), -opp.item_count, -ts, opp.key)
    if sort == "momentum_coverage":
        mom = opp.assessment.get("momentum", {})
        cov = float(mom.get("coverage_ratio", 0.0) or 0.0)
        elig = int(mom.get("eligible_items", 0) or 0)
        return (-cov, -elig, -opp.item_count, opp.key)
    raise ValueError(f"unknown sort {sort!r}; expected one of {', '.join(APPROVED_SORTS)}")


def find(
    items: list[ClassifiedItem],
    country_basis: str = "creator",
    min_items: int = MIN_ITEMS_DEFAULT,
    now: datetime | None = None,
    *,
    video_momenta: Mapping[str, VideoMomentum] | None = None,
    observation_meta: Mapping[str, object] | None = None,
    corpus_limit_reached: bool = False,
) -> list[Opportunity]:
    now_utc = _require_aware_now(now)
    if country_basis not in ("creator", "discovery"):
        raise ValueError("country_basis must be creator or discovery")

    # Defensively skip excluded items (e.g. Gaming) even if caller did not filter via corpus.included().
    eligible_pool = [i for i in items if i.classification.excluded_reason is None]

    groups: dict[tuple, list[ClassifiedItem]] = {}
    for i in eligible_pool:
        c = i.classification
        if c.category not in CATEGORY_PLURAL:
            continue
        if country_basis == "creator":
            places = [i.country.creator_country]
        else:
            places = list(dict.fromkeys(i.country.discovery_countries)) or [None]
        for place in places:
            key = (c.category, c.format.format_type, i.country.language_code, place)
            groups.setdefault(key, []).append(i)

    found: list[Opportunity] = []
    for (category, fmt, lang, place), members in groups.items():
        if len(members) < min_items:
            continue

        group_assessment = assessment.assess(
            members,
            eligible_pool,
            now_utc,
            video_momenta=video_momenta,
            corpus_limit_reached=corpus_limit_reached,
        )
        fresh = group_assessment["freshness"]
        mom = group_assessment["momentum"]
        comp = group_assessment["competition"]
        conf = group_assessment["evidence_confidence"]

        dated = [_safe_utc(m.content.published_at) for m in members if m.content.published_at is not None]
        dated_clean = [d for d in dated if d is not None]
        newest = max(dated_clean) if dated_clean else None

        date_range = {
            "earliest_published_at": fresh["earliest_published_at"],
            "newest_published_at": fresh["newest_published_at"],
            "dated_items": fresh["dated_items"],
            "undated_items": fresh["undated_items"],
        }

        lc = lifecycle_mod.classify_lifecycle(
            item_count=len(members),
            distinct_creators=int(comp["distinct_creators"]),
            freshness_level=str(fresh["level"]),
            earliest_published_at=fresh["earliest_published_at"],
            newest_published_at=fresh["newest_published_at"],
            now=now_utc,
            momentum_level=str(mom["level"]),
            median_views_delta=mom["median_views_delta"],
            negative_delta_count=int(mom["negative_delta_count"]),
            eligible_momentum_items=int(mom["eligible_items"]),
            evidence_confidence_level=str(conf["level"]),
        )
        lc_dict = lc.to_dict()

        group_themes = themes(members)
        detail_objs = themes_mod.extract_theme_details(
            members, include_phrases=True, max_themes=MAX_THEMES
        )
        detail_dicts = tuple(d.to_dict() for d in detail_objs)
        music_summary = _music_profile_summary(category, members)
        obs_coverage = _observation_coverage(members, mom, video_momenta, observation_meta)

        evidence = tuple(
            sorted(members, key=lambda m: (views(m) is not None, views(m) or 0), reverse=True)
        )
        opp_title = _opportunity_title(category, fmt, lang, place, country_basis)

        opp = Opportunity(
            key="|".join([category.value, fmt.value, lang or UNKNOWN, place or UNKNOWN, country_basis]),
            category=category,
            format_type=fmt,
            language_code=lang,
            country=place,
            country_basis=country_basis,
            item_count=len(members),
            newest_published_at=newest,
            themes=group_themes,
            summary=_summary(category, fmt, lang, place, country_basis, len(members), group_themes),
            evidence=evidence[:MAX_EVIDENCE],
            assessment=group_assessment,
            title=opp_title,
            lifecycle=lc_dict,
            theme_details=detail_dicts,
            music_profile_summary=music_summary,
            date_range=date_range,
            observation_coverage=obs_coverage,
        )
        opp = _with_brief_and_explanation(opp, members, corpus_limit_reached=corpus_limit_reached)
        opp = replace(opp, ranking_reason=_ranking_reason(opp, "evidence_and_recency"))
        found.append(opp)

    return sorted(found, key=lambda o: _sort_key(o, "evidence_and_recency"))


def _place_phrase(place: str | None, basis: str) -> str:
    if not place:
        if basis == "creator":
            return " with no known country"
        return " outside ViralTrack's regional collections"
    name = _country_name(place)
    return f" from creators who list {name} as their country" if basis == "creator" else f" found in {name}"


def _summary(category, fmt, lang, place, basis, n, group_themes) -> str:
    lang_part = f" in {_language_name(lang)}" if lang else " in an unknown language"
    themes_part = (
        "; recurring themes: " + ", ".join(t for t, _ in group_themes)
        if group_themes
        else "; no recurring theme"
    )
    noun = CATEGORY_NOUN[category]
    lang_name = _language_name(lang)
    suggestion = (
        f" Consider an original {lang_name + ' ' if lang_name else ''}{noun} with your own story, "
        "characters, words and visuals"
        + (", and an original melody" if category in MUSIC_CATEGORIES else "")
        + "."
    )
    return (
        f"{n} {FORMAT_PHRASE[fmt]} {CATEGORY_PLURAL[category]}{lang_part}{_place_phrase(place, basis)} "
        f"appear in the collected corpus{themes_part}.{suggestion}"
    )


def _duration_hint(fmt: FormatType, members: list[ClassifiedItem]) -> str:
    lengths = sorted(m.content.duration_seconds for m in members if m.content.duration_seconds)
    if fmt is FormatType.LIVE:
        if not lengths:
            return (
                "live or variable stream length; plan a repeatable broadcast block rather than a fixed "
                "runtime"
            )
        lo, hi = lengths[0], lengths[-1]
        lo_label = f"{lo} s" if lo < 60 else f"{round(lo / 60)} min"
        hi_label = f"{hi} s" if hi < 60 else f"{round(hi / 60)} min"
        return (
            f"live or variable stream length (supporting broadcasts record {lo_label} to {hi_label}; "
            "plan a repeatable broadcast block)"
        )
    if fmt is FormatType.UNKNOWN:
        if not lengths:
            return (
                "length is not confirmed and varies across unknown-length items; choose an intentional "
                "runtime before producing"
            )
        lo, hi = lengths[0], lengths[-1]
        return (
            f"length is not confirmed (recorded values range from {lo} to {hi} s); choose an intentional "
            "runtime before producing"
        )
    if not lengths:
        if fmt is FormatType.SHORT_FORM:
            return "no length known for the supporting items; keep it at most 180 s"
        return "no length known for the supporting items; choose a duration that fits the story"
    mid = int(statistics.median(lengths))
    lo, hi = lengths[0], lengths[-1]
    if fmt is FormatType.SHORT_FORM:
        return f"about {mid} s (supporting items run {lo} to {hi} s; keep it at most 180 s)"
    return f"about {round(mid / 60)} min (supporting items run {round(lo / 60)} to {round(hi / 60)} min)"


def _hook_concept(fmt: FormatType) -> str:
    if fmt is FormatType.SHORT_FORM:
        return "Show the emotional core in the first two seconds, before any text or logo."
    if fmt is FormatType.LONG_FORM:
        return "State the promise of the video in the first 15 seconds, then deliver it."
    if fmt is FormatType.LIVE:
        return (
            "Open with a real-time welcome and state the live premise in the first 15 to 30 seconds so "
            "joining viewers immediately understand what is happening."
        )
    return (
        "State the core premise early without assuming vertical or horizontal framing, so the opening "
        "fits whichever format you choose."
    )


def _visual_direction(fmt: FormatType) -> str:
    if fmt is FormatType.SHORT_FORM:
        return (
            "A visual style you define (palette, character design, camera language), consistent across "
            "scenes; vertical 9:16."
        )
    if fmt is FormatType.LONG_FORM:
        return (
            "A visual style you define (palette, character design, camera language), consistent across "
            "scenes; horizontal 16:9."
        )
    if fmt is FormatType.LIVE:
        return (
            "Live staging layout (16:9 or 9:16 depending on audience) with consistent branding and "
            "moderation cues."
        )
    return "Choose 9:16 or 16:9 intentionally; length of supporting items is not confirmed."


def _platform_recommendations(fmt: FormatType) -> list[str]:
    if fmt is FormatType.SHORT_FORM:
        return [
            "Vertical short-form platforms (up to 3 min; length-based format only, not a "
            "platform-verified Shorts flag)"
        ]
    if fmt is FormatType.LONG_FORM:
        return ["YouTube (horizontal)"]
    if fmt is FormatType.LIVE:
        return ["Live-streaming platforms (format based on live broadcast status)"]
    return ["Choose platform format explicitly (supporting item format is unconfirmed)"]


def _music_direction(
    category: ContentCategory,
    lang: str | None,
    music_summary: dict | None,
) -> str | None:
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return "An original or properly licensed soundtrack that supports the scenes."
    if category not in MUSIC_CATEGORIES:
        return None
    parts = [
        f"An original composition{' in ' + lang if lang else ''}: new lyrics (if sung), melody and "
        "arrangement.",
        "No imitation of a named artist's voice and no reuse of a supporting item's song.",
    ]
    if music_summary and music_summary.get("profiled_items", 0) > 0:
        vc = music_summary.get("vocal_counts", {})
        sc = music_summary.get("style_counts", {})
        vocal_bits = [f"{k.lower()} ({v})" for k, v in vc.items() if k != "UNKNOWN"]
        style_bits = [
            f"{k.lower().replace('_', '/')} ({v})" for k, v in sc.items() if k != "UNSPECIFIED"
        ]
        if vocal_bits:
            parts.append(f"Metadata vocal cues in this cluster: {', '.join(vocal_bits)}.")
        elif vc.get("UNKNOWN", 0):
            parts.append(
                "Vocal presence is unconfirmed in cluster metadata; choose vocal or instrumental "
                "intentionally."
            )
        if style_bits:
            parts.append(f"Metadata style cues in this cluster: {', '.join(style_bits)}.")
        elif sc.get("UNSPECIFIED", 0):
            parts.append("Music style is unspecified in metadata; define your own sonic palette.")
    return " ".join(parts)


_OUTLINE = {
    ContentCategory.AI_MUSIC_VIDEO: [
        "Opening image that states the theme without words",
        "Verse: introduce your own characters and setting",
        "Chorus: the emotional turn, with a visual motif you designed",
        "Bridge: a change of place or time that deepens the story",
        "Closing image that resolves the story",
    ],
    ContentCategory.AI_MUSIC_AUDIO: [
        "Intro that sets the mood in the first seconds",
        "Verse with newly written lyrics or primary motif on the theme",
        "Chorus or central melodic phrase with an original arrangement",
        "Second section that develops or contrasts the mood",
        "Outro; simple cover art or a minimal visual that you made",
    ],
    ContentCategory.AI_VIDEO_WITH_MUSIC: [
        "Hook shot that poses a question",
        "Build-up: three scenes that develop the theme",
        "Peak moment timed to the soundtrack",
        "Resolution and a closing frame",
    ],
    ContentCategory.AI_NORMAL_VIDEO: [
        "Hook: the question or promise of the video",
        "Context in one or two sentences",
        "Main content in three clear steps or scenes",
        "Payoff and a closing line",
    ],
}


def _creative_directions(opp: Opportunity, lang: str | None) -> list[str]:
    theme_words = [t for t, _ in opp.themes[:MAX_THEMES]]
    primary = ", ".join(theme_words[:3]) if theme_words else "an original theme you choose"
    secondary = ", ".join(theme_words[3:MAX_THEMES]) if len(theme_words) > 3 else primary
    lang_phrase = f"{lang} " if lang else ""
    noun = CATEGORY_NOUN[opp.category]
    fmt_label = FORMAT_PHRASE[opp.format_type]
    mood_hint = ""
    if opp.music_profile_summary and opp.music_profile_summary.get("style_counts"):
        style_counts = opp.music_profile_summary["style_counts"]
        top_styles = [
            k.lower().replace("_", "/")
            for k, _ in sorted(style_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            if k != "UNSPECIFIED"
        ]
        if top_styles:
            mood_hint = f" with a {', '.join(top_styles[:2])} mood"

    return [
        (
            f"Everyday perspective: build an original {fmt_label} {lang_phrase}{noun}{mood_hint} "
            f"centered on {primary}, anchored in a fresh setting and characters you design from scratch."
        ),
        (
            f"Contrast or progression: explore {secondary} through a clear before-and-after or "
            f"two-part narrative arc tailored for {fmt_label} pacing."
        ),
        (
            f"Signature recurring series: frame an original multi-part concept around {primary} "
            "using a consistent visual palette, opening cue, and structure unique to your channel."
        ),
    ]


def _build_explanation(
    opp: Opportunity,
    lang: str | None,
    *,
    corpus_limit_reached: bool,
) -> dict[str, object]:
    mom = opp.assessment.get("momentum", {})
    comp = opp.assessment.get("competition", {})
    conf = opp.assessment.get("evidence_confidence", {})
    lc_stage = str(opp.lifecycle.get("stage", "insufficient_evidence"))
    distinct_creators = int(comp.get("distinct_creators", 0) or 0)
    strong_n = int(conf.get("strong_ai_evidence", 0) or 0)
    strong_ratio = float(conf.get("strong_evidence_ratio", 0.0) or 0.0)
    date_txt = _format_date_range_phrase(opp.date_range)
    obs = opp.observation_coverage
    src_status = str(obs.get("source_status", "not_requested"))
    ev_label = str(obs.get("historical_evidence_label", "insufficient_evidence"))
    theme_words = [t for t, _ in opp.themes[:MAX_THEMES]]
    theme_clause = (
        f"recurring metadata terms ({', '.join(theme_words)})"
        if theme_words
        else "shared category, format, language, and country metadata"
    )
    place_txt = _place_phrase(opp.country, opp.country_basis).strip()
    lang_txt = f"in {lang}" if lang else "with unknown language"

    why_opportunity = (
        f"This cluster groups {opp.item_count} {FORMAT_PHRASE[opp.format_type]} "
        f"{CATEGORY_PLURAL[opp.category]} {lang_txt} ({place_txt}), currently placed in the "
        f"'{lc_stage}' lifecycle stage with {theme_clause}. Reported strictly as observed corpus "
        "activity rather than a demand forecast."
    )

    hist_summary = (
        f"historical observations: {src_status} ({ev_label}; "
        f"{obs.get('eligible_items', 0)}/{obs.get('requested_items', opp.item_count)} eligible items)"
    )
    supporting_evidence_summary = (
        f"{opp.item_count} collected items across {distinct_creators} distinct creators; "
        f"{strong_n}/{opp.item_count} ({strong_ratio:.0%}) meet strong AI-evidence criteria; "
        f"{date_txt}; {hist_summary}."
    )

    limitations: list[str] = [
        "Counts describe the collected corpus examined for this run only, not the whole platform or market."
    ]
    if corpus_limit_reached or comp.get("corpus_limit_reached"):
        limitations.append(
            "The corpus collection limit was reached; additional matching items may exist beyond what was examined."
        )
    if opp.country_basis == "creator":
        limitations.append(
            "Creator country is self-declared on the channel and unverified; it is not audience country."
        )
    else:
        limitations.append(
            "Discovery market reflects the regional collection query that found the item, not creator location or audience country."
        )
    if opp.format_type is FormatType.SHORT_FORM:
        limitations.append(
            "short_form is a length-based tag (1 to 180 s), not a platform-verified Shorts flag."
        )
    if src_status == "not_requested":
        limitations.append(
            "Historical view observations were not requested; momentum is reported as not_enough_data."
        )
    elif src_status == "unavailable":
        limitations.append(
            "Historical observation source was unavailable; momentum could not be evaluated from repeated reads."
        )
    elif src_status == "partial" or int(obs.get("missing_items", 0) or 0) > 0 or int(obs.get("failed_items", 0) or 0) > 0:
        limitations.append(
            f"Historical observation coverage is partial ({obs.get('series_available', 0)}/{obs.get('requested_items', opp.item_count)} "
            f"series available; {obs.get('missing_items', 0)} missing, {obs.get('failed_items', 0)} failed, "
            f"{obs.get('truncated_items', 0)} truncated)."
        )
    if int(mom.get("negative_delta_count", 0) or 0) > 0:
        limitations.append(
            f"{mom['negative_delta_count']} tracked item(s) show negative raw view deltas, which may reflect platform audit adjustments."
        )
    if int(conf.get("unknown_country_count", 0) or 0) > 0:
        limitations.append(
            f"{conf['unknown_country_count']} item(s) have an unknown creator-declared country."
        )
    if int(conf.get("unknown_language_count", 0) or 0) > 0:
        limitations.append(
            f"{conf['unknown_language_count']} item(s) have an unknown language."
        )
    if int(conf.get("undated_count", 0) or 0) > 0:
        limitations.append(
            f"{conf['undated_count']} item(s) are missing a publication timestamp."
        )
    if int(conf.get("missing_signals_count", 0) or 0) > 0:
        limitations.append(
            f"{conf['missing_signals_count']} item(s) are missing stored creator tags or disclosure signals."
        )
    limitations.append(
        f"AI classification uses rule set {CLASSIFIER_VERSION}; unknown status means insufficient evidence, not human-made."
    )
    for lim in opp.lifecycle.get("limitations", ()):
        if lim not in limitations:
            limitations.append(lim)
    limitations.append(
        "Descriptive evidence only; this output does not predict future reach, audience interest, or earnings."
    )

    return {
        "why_opportunity": why_opportunity,
        "supporting_evidence_summary": supporting_evidence_summary,
        "unknowns_and_limitations": limitations,
        "original_creative_directions": _creative_directions(opp, lang),
    }


def _with_brief_and_explanation(
    opp: Opportunity,
    members: list[ClassifiedItem],
    *,
    corpus_limit_reached: bool,
) -> Opportunity:
    lang = _language_name(opp.language_code)
    theme_words = [t for t, _ in opp.themes[:MAX_THEMES]]
    theme_text = ", ".join(theme_words) if theme_words else "a theme of your choice"
    brief = {
        "opportunity_title": (
            f"Original {lang + ' ' if lang else ''}{CATEGORY_NOUN[opp.category]} "
            f"({FORMAT_PHRASE[opp.format_type]}) on {theme_text}"
        ),
        "country": opp.country,
        "country_basis": opp.country_basis,
        "language_code": opp.language_code,
        "category": opp.category.value,
        "format_type": opp.format_type.value,
        "audience_hypothesis": (
            f"A hypothesis to test, not audience data: viewers of {lang or 'this language'} "
            f"{CATEGORY_PLURAL[opp.category]} respond to {theme_text}. It rests only on "
            f"{opp.item_count} collected items."
        ),
        "theme": theme_text,
        "original_creative_angle": (
            f"Tell a new story about {theme_text} from a point of view none of the supporting items uses, "
            "with your own characters and setting. Use them only to understand the format; reuse none of "
            "their titles, words, melodies, characters, scenes or branding."
        ),
        "suggested_duration": _duration_hint(opp.format_type, members),
        "hook_concept": _hook_concept(opp.format_type),
        "story_outline": list(_OUTLINE[opp.category]),
        "music_direction": _music_direction(opp.category, lang, opp.music_profile_summary),
        "visual_direction": _visual_direction(opp.format_type),
        "platform_recommendations": _platform_recommendations(opp.format_type),
        "production_difficulty": opp.assessment["reproducibility"]["production_difficulty"],
        "tool_requirements": list(opp.assessment["reproducibility"]["tool_requirements"]),
        "rights_checklist": list(RIGHTS_CHECKLIST),
        "generated_by": GENERATED_BY,
        "note": TEMPLATE_NOTE,
    }
    explanation = _build_explanation(opp, lang, corpus_limit_reached=corpus_limit_reached)
    return replace(opp, brief=brief, explanation=explanation)


def _matches_search(opp: Opportunity, needle: str) -> bool:
    theme_terms = [t for t, _ in opp.themes]
    detail_terms = [str(d.get("term", "")) for d in opp.theme_details]
    haystack = " ".join(
        [
            opp.title,
            opp.summary,
            " ".join(theme_terms),
            " ".join(detail_terms),
            opp.country or UNKNOWN,
            _country_name(opp.country) or "",
            opp.language_code or UNKNOWN,
            _language_name(opp.language_code) or "",
            opp.category.value,
            CATEGORY_PLURAL.get(opp.category, ""),
            opp.format_type.value,
            FORMAT_PHRASE.get(opp.format_type, ""),
            str(opp.lifecycle.get("stage", "")),
        ]
    ).lower()
    return needle in haystack


def filter_and_rank(
    opps: Sequence[Opportunity],
    *,
    search: str | None = None,
    lifecycles: Sequence[str] = (),
    momentum_levels: Sequence[str] = (),
    freshness_levels: Sequence[str] = (),
    competition_levels: Sequence[str] = (),
    confidence_levels: Sequence[str] = (),
    evidence_labels: Sequence[str] = (),
    production_difficulties: Sequence[str] = (),
    themes_filter: Sequence[str] = (),
    sort: str = "evidence_and_recency",
) -> list[Opportunity]:
    """Filter opportunities with OR-within-dimension / AND-across-dimension semantics and rank cleanly."""
    if sort not in APPROVED_SORTS:
        raise ValueError(f"unknown sort {sort!r}; expected one of {', '.join(APPROVED_SORTS)}")

    needle = (search or "").strip().lower()
    lifecycle_set = set(lifecycles)
    momentum_set = set(momentum_levels)
    freshness_set = set(freshness_levels)
    competition_set = set(competition_levels)
    confidence_set = set(confidence_levels)
    evidence_set = set(evidence_labels)
    difficulty_set = set(production_difficulties)
    theme_set = {t.lower() for t in themes_filter}

    matched: list[Opportunity] = []
    for o in opps:
        if needle and not _matches_search(o, needle):
            continue
        if lifecycle_set and str(o.lifecycle.get("stage", "")) not in lifecycle_set:
            continue
        mom = o.assessment.get("momentum", {})
        if momentum_set and str(mom.get("level", "")) not in momentum_set:
            continue
        fresh = o.assessment.get("freshness", {})
        if freshness_set and str(fresh.get("level", "")) not in freshness_set:
            continue
        comp = o.assessment.get("competition", {})
        if competition_set and str(comp.get("level", "")) not in competition_set:
            continue
        conf = o.assessment.get("evidence_confidence", {})
        if confidence_set and str(conf.get("level", "")) not in confidence_set:
            continue
        ev_label = str(
            o.observation_coverage.get("historical_evidence_label")
            or mom.get("evidence_label", "")
        )
        if evidence_set and ev_label not in evidence_set:
            continue
        repro = o.assessment.get("reproducibility", {})
        if difficulty_set and str(repro.get("production_difficulty", "")) not in difficulty_set:
            continue
        if theme_set:
            opp_terms = {t.lower() for t, _ in o.themes} | {
                str(d.get("term", "")).lower() for d in o.theme_details
            }
            if not (opp_terms & theme_set):
                continue
        matched.append(o)

    ordered = sorted(matched, key=lambda o: _sort_key(o, sort))
    return [replace(o, ranking_reason=_ranking_reason(o, sort)) for o in ordered]


def _count_list(counter: Counter[str], limit: int | None = None) -> list[dict[str, object]]:
    items = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    if limit is not None:
        items = items[:limit]
    return [{"key": k, "count": n} for k, n in items]


def summarize_radar(opps: Sequence[Opportunity]) -> dict[str, object]:
    """Compute aggregate counts across opportunities without combining dimensions into a rating."""
    by_lifecycle: Counter[str] = Counter()
    by_category: Counter[str] = Counter()
    by_format: Counter[str] = Counter()
    by_country: Counter[str] = Counter()
    by_language: Counter[str] = Counter()
    by_confidence: Counter[str] = Counter()
    by_freshness: Counter[str] = Counter()
    by_competition: Counter[str] = Counter()
    by_hist_ev: Counter[str] = Counter()
    theme_opps: Counter[str] = Counter()

    evidence_ids: set[str] = set()
    creator_keys: set[tuple[str, str]] = set()
    total_supporting = 0

    for o in opps:
        total_supporting += o.item_count
        by_lifecycle[str(o.lifecycle.get("stage", "insufficient_evidence"))] += 1
        by_category[o.category.value] += 1
        by_format[o.format_type.value] += 1
        by_country[o.country or UNKNOWN] += 1
        by_language[o.language_code or UNKNOWN] += 1

        conf = o.assessment.get("evidence_confidence", {})
        fresh = o.assessment.get("freshness", {})
        comp = o.assessment.get("competition", {})
        mom = o.assessment.get("momentum", {})

        by_confidence[str(conf.get("level", "unknown"))] += 1
        by_freshness[str(fresh.get("level", "unknown"))] += 1
        by_competition[str(comp.get("level", "unknown"))] += 1
        ev_label = str(
            o.observation_coverage.get("historical_evidence_label")
            or mom.get("evidence_label", "insufficient_evidence")
        )
        by_hist_ev[ev_label] += 1

        for term in {t for t, _ in o.themes}:
            theme_opps[term] += 1

        for e in o.evidence:
            evidence_ids.add(e.content.content_id)
            if e.content.creator is not None:
                creator_keys.add((e.content.platform.value, e.content.creator.creator_id))

    return {
        "total_opportunities": len(opps),
        "total_supporting_items": total_supporting,
        "distinct_evidence_items": len(evidence_ids),
        "distinct_creators": len(creator_keys),
        "by_lifecycle": _count_list(by_lifecycle),
        "by_category": _count_list(by_category),
        "by_format": _count_list(by_format),
        "by_country": _count_list(by_country),
        "by_language": _count_list(by_language),
        "by_evidence_confidence": _count_list(by_confidence),
        "by_freshness": _count_list(by_freshness),
        "by_competition": _count_list(by_competition),
        "by_historical_evidence": _count_list(by_hist_ev),
        "top_themes": _count_list(theme_opps, limit=12),
    }


def compute_facets(opps: Sequence[Opportunity]) -> dict[str, list[str]]:
    """Return sorted distinct available filter values across opportunities (top 30 themes)."""
    lifecycles: set[str] = set()
    categories: set[str] = set()
    formats: set[str] = set()
    countries: set[str] = set()
    languages: set[str] = set()
    momentum_levels: set[str] = set()
    freshness_levels: set[str] = set()
    competition_levels: set[str] = set()
    confidence_levels: set[str] = set()
    evidence_labels: set[str] = set()
    production_difficulties: set[str] = set()
    theme_opps: Counter[str] = Counter()

    for o in opps:
        if o.lifecycle.get("stage"):
            lifecycles.add(str(o.lifecycle["stage"]))
        categories.add(o.category.value)
        formats.add(o.format_type.value)
        countries.add(o.country or UNKNOWN)
        languages.add(o.language_code or UNKNOWN)

        mom = o.assessment.get("momentum", {})
        fresh = o.assessment.get("freshness", {})
        comp = o.assessment.get("competition", {})
        conf = o.assessment.get("evidence_confidence", {})
        repro = o.assessment.get("reproducibility", {})

        if mom.get("level"):
            momentum_levels.add(str(mom["level"]))
        if fresh.get("level"):
            freshness_levels.add(str(fresh["level"]))
        if comp.get("level"):
            competition_levels.add(str(comp["level"]))
        if conf.get("level"):
            confidence_levels.add(str(conf["level"]))
        ev_label = o.observation_coverage.get("historical_evidence_label") or mom.get("evidence_label")
        if ev_label:
            evidence_labels.add(str(ev_label))
        if repro.get("production_difficulty"):
            production_difficulties.add(str(repro["production_difficulty"]))

        for term in {t for t, _ in o.themes}:
            theme_opps[term] += 1

    top_themes = sorted(
        (term for term, _ in sorted(theme_opps.items(), key=lambda kv: (-kv[1], kv[0]))[:30])
    )
    return {
        "lifecycles": sorted(lifecycles),
        "categories": sorted(categories),
        "formats": sorted(formats),
        "countries": sorted(countries),
        "languages": sorted(languages),
        "themes": top_themes,
        "momentum_levels": sorted(momentum_levels),
        "freshness_levels": sorted(freshness_levels),
        "competition_levels": sorted(competition_levels),
        "confidence_levels": sorted(confidence_levels),
        "evidence_labels": sorted(evidence_labels),
        "production_difficulties": sorted(production_difficulties),
    }


RIGHTS_CHECKLIST = (
    "Lyrics, melody, arrangement and script are newly written; nothing is taken from the supporting items.",
    "No cloned voice of a real singer or person without their written consent.",
    "Characters, logos and visual style are your own; no other creator's branding or recognisable "
    "characters.",
    "The terms of every AI tool used allow commercial use of its output; keep a record of them.",
    "Realistic AI-generated or altered content is disclosed to the platform where its rules require it.",
    "Samples, stock footage, fonts and other assets are licensed for this use.",
    "AI output is not automatically free of third-party rights; take advice when unsure.",
)
