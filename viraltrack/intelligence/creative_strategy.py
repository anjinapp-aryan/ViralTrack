"""Deterministic Creative Strategy Engine for Phase 3D (Agent A).

Transforms an Opportunity into either:
- 3 meaningfully distinct original CreativeDirection options when supporting evidence is sufficient, or
- 1 cautious exploratory fallback direction (`is_cautious_fallback=True`) when evidence is insufficient.

Pure, deterministic, zero I/O, zero LLM dependency (stdlib + internal `viraltrack.intelligence.*` only).
Hard safety invariants:
- Never embeds supporting video titles, creator names, URLs, or raw view counts.
- Never uses words matching `PROHIBITED_PROSE_PATTERN`.
- Never claims an idea is validated, guaranteed to succeed, or a YouTube Short (`short_form` is a length tag <= 180 s).
- Keeps `language_code`, creator country, and discovery market strictly distinct.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from viraltrack.intelligence.creative_models import (
    PROHIBITED_PROSE_PATTERN,
    STRATEGY_ENGINE_VERSION,
    ContentFormatKind,
    CreativeDirection,
    category_nouns,
    collect_source_titles,
    country_display,
    deterministic_id,
    format_phrase,
    has_sufficient_evidence,
    infer_format_kind,
    language_display,
    scrub_text,
    theme_terms,
)
from viraltrack.intelligence.opportunities import Opportunity
from viraltrack.intelligence.taxonomy import ContentCategory, FormatType

_URL_PATTERN = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MUSIC_CATEGORIES: frozenset[ContentCategory] = frozenset(
    {ContentCategory.AI_MUSIC_VIDEO, ContentCategory.AI_MUSIC_AUDIO}
)


@dataclass(frozen=True)
class _MusicCues:
    profiled_items: int
    top_styles: tuple[str, ...]
    style_summary: str | None
    vocal_summary: str | None
    primary_vocal: str | None  # "vocal", "instrumental", or None
    mood_hint: str
    genre_label: str


@dataclass(frozen=True)
class _DirectionContext:
    opp: Opportunity
    format_kind: ContentFormatKind
    lang_code: str | None
    lang_label: str
    lang_prefix: str
    fmt_label: str
    fmt_clause: str
    noun: str
    plural_noun: str
    themes: tuple[str, ...]
    primary_theme_text: str
    secondary_theme_text: str
    has_themes: bool
    music: _MusicCues | None
    country_phrase: str
    country_basis_note: str
    production_complexity: str
    lifecycle_stage: str
    distinct_creators: int
    source_titles: tuple[str, ...]
    observed_patterns: tuple[str, ...]
    evidence_limitations: tuple[str, ...]
    base_assumptions: tuple[str, ...]


@dataclass(frozen=True)
class _AngleSpec:
    slug: str
    title: str
    core_premise: str
    audience_need: str
    intended_audience: str
    originality_thesis: str
    tone: str
    mood: str
    genre: str
    content_objective: str
    differentiation_strategy: str
    required_assets: tuple[str, ...]
    angle_assumption: str


def _sanitize_text(text: str, source_titles: Sequence[str]) -> str:
    """Remove source titles, URLs, and prohibited prose terms cleanly."""
    cleaned = scrub_text(text, source_titles)
    cleaned = _URL_PATTERN.sub("[redacted-link]", cleaned)
    cleaned = PROHIBITED_PROSE_PATTERN.sub("notable", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _safe_theme_terms(opp: Opportunity, source_titles: Sequence[str], limit: int = 6) -> tuple[str, ...]:
    """Return high-level recurring metadata theme words, excluding URLs, source titles, or prohibited words."""
    safe: list[str] = []
    for raw in theme_terms(opp, limit=limit * 2):
        term = raw.strip()
        if not term:
            continue
        if _URL_PATTERN.search(term):
            continue
        if PROHIBITED_PROSE_PATTERN.search(term):
            continue
        scrubbed = scrub_text(term, source_titles)
        if "[original concept]" in scrubbed:
            continue
        if scrubbed not in safe:
            safe.append(scrubbed)
        if len(safe) >= limit:
            break
    return tuple(safe)


def _extract_music_cues(opp: Opportunity) -> _MusicCues | None:
    """Parse descriptive music profile cues without inventing unspecified traits."""
    summary = opp.music_profile_summary
    if opp.category not in _MUSIC_CATEGORIES and not summary:
        return None
    if not isinstance(summary, Mapping):
        return _MusicCues(
            profiled_items=0,
            top_styles=(),
            style_summary=None,
            vocal_summary=None,
            primary_vocal=None,
            mood_hint="",
            genre_label="original genre of your choice",
        )

    profiled = int(summary.get("profiled_items", 0) or 0)
    raw_vocals = summary.get("vocal_counts", {})
    raw_styles = summary.get("style_counts", {})

    vocal_items: list[tuple[str, int]] = []
    if isinstance(raw_vocals, Mapping):
        vocal_items = sorted(
            (
                (str(k).lower(), int(v or 0))
                for k, v in raw_vocals.items()
                if str(k).upper() != "UNKNOWN" and int(v or 0) > 0
            ),
            key=lambda kv: (-kv[1], kv[0]),
        )

    style_items: list[tuple[str, int]] = []
    if isinstance(raw_styles, Mapping):
        style_items = sorted(
            (
                (str(k).lower().replace("_", "/"), int(v or 0))
                for k, v in raw_styles.items()
                if str(k).upper() != "UNSPECIFIED" and int(v or 0) > 0
            ),
            key=lambda kv: (-kv[1], kv[0]),
        )

    top_styles = tuple(name for name, _count in style_items[:3])
    style_summary = (
        ", ".join(f"{name} ({count})" for name, count in style_items[:3]) if style_items else None
    )
    vocal_summary = (
        ", ".join(f"{name} ({count})" for name, count in vocal_items) if vocal_items else None
    )
    primary_vocal: str | None = vocal_items[0][0] if vocal_items else None

    mood_hint = f" with a {' / '.join(top_styles[:2])} leaning" if top_styles else ""
    genre_label = " / ".join(top_styles[:2]) if top_styles else "original genre of your choice"

    return _MusicCues(
        profiled_items=profiled,
        top_styles=top_styles,
        style_summary=style_summary,
        vocal_summary=vocal_summary,
        primary_vocal=primary_vocal,
        mood_hint=mood_hint,
        genre_label=genre_label,
    )


def _country_context(opp: Opportunity) -> tuple[str, str]:
    label = country_display(opp.country, opp.country_basis)
    if opp.country_basis == "creator":
        if opp.country:
            phrase = f"creator-listed country: {label}"
        else:
            phrase = "creator-listed country: unknown"
        note = (
            "Creator country is self-declared on channel metadata, unverified, never inferred from "
            "language_code, and not audience country."
        )
    else:
        if opp.country:
            phrase = f"discovery collection market: {label}"
        else:
            phrase = "discovery collection market: outside regional collections"
        note = (
            "Discovery market reflects the regional collection query that returned the metadata, "
            "not creator location, audience country, or language_code."
        )
    return phrase, note


def _format_clause(fmt: FormatType) -> str:
    if fmt is FormatType.SHORT_FORM:
        return "short_form (length tag <= 180 s, not a platform-verified Shorts label)"
    if fmt is FormatType.LONG_FORM:
        return "long_form (length tag > 180 s)"
    if fmt is FormatType.LIVE:
        return "live (broadcast-status format; plan a repeatable live block)"
    return "unknown format length (runtime and framing must be chosen intentionally)"


def _build_observed_patterns(
    opp: Opportunity,
    *,
    lang_code: str | None,
    lang_label: str,
    fmt_clause: str,
    plural_noun: str,
    themes: tuple[str, ...],
    music: _MusicCues | None,
    country_phrase: str,
    distinct_creators: int,
    lifecycle_stage: str,
    source_titles: Sequence[str],
) -> tuple[str, ...]:
    patterns: list[str] = [
        f"Cluster groups {opp.item_count} collected {plural_noun} across {distinct_creators} distinct "
        f"creator account(s) in the examined corpus.",
        f"Format metadata tag: {fmt_clause}.",
        f"Language metadata: {lang_label}"
        + (f" (code: {lang_code})" if lang_code else " (no language code recorded)")
        + "; kept strictly separate from country metadata.",
        f"Geographic metadata basis: {country_phrase}.",
        f"Descriptive lifecycle stage: {lifecycle_stage} (based on observed corpus dates and counts only).",
    ]
    if themes:
        patterns.append(f"Recurring metadata theme terms: {', '.join(themes)}.")
    else:
        patterns.append("No recurring metadata theme terms appeared across multiple items in this cluster.")

    if music is not None:
        if music.profiled_items > 0:
            if music.vocal_summary:
                patterns.append(
                    f"Music metadata vocal cues ({music.profiled_items} profiled item(s)): "
                    f"{music.vocal_summary}."
                )
            else:
                patterns.append(
                    f"Music metadata vocal presence is unconfirmed across {music.profiled_items} "
                    "profiled item(s)."
                )
            if music.style_summary:
                patterns.append(
                    f"Music metadata style cues ({music.profiled_items} profiled item(s)): "
                    f"{music.style_summary}."
                )
            else:
                patterns.append(
                    f"Music style cues are unspecified across {music.profiled_items} profiled item(s)."
                )
        else:
            patterns.append(
                "No music profile metadata was recorded for this cluster; choose vocal/style choices intentionally."
            )

    return tuple(_sanitize_text(p, source_titles) for p in patterns)


def _build_evidence_limitations(
    opp: Opportunity,
    *,
    country_basis_note: str,
    source_titles: Sequence[str],
) -> tuple[str, ...]:
    raw_items: list[str] = []

    raw_items.append(
        "This creative direction is an unvalidated creative hypothesis derived from descriptive metadata, "
        "not a forecast of audience interest, reach, or success."
    )
    if opp.format_type is FormatType.SHORT_FORM:
        raw_items.append(
            "short_form is a duration tag (1 to 180 s), not a platform-verified Shorts classification."
        )
    elif opp.format_type is FormatType.UNKNOWN:
        raw_items.append(
            "Format length is unconfirmed in the cluster; pick runtime and aspect ratio deliberately."
        )

    raw_items.append(country_basis_note)

    if opp.language_code is None:
        raw_items.append("language_code is unspecified; choose the target language intentionally.")

    conf_level = str(opp.assessment.get("evidence_confidence", {}).get("level", "unknown"))
    mom_level = str(opp.assessment.get("momentum", {}).get("level", "not_enough_data"))
    if conf_level == "low":
        raw_items.append(
            "Evidence confidence is low; treat observed themes as broad starting cues only."
        )
    if mom_level == "not_enough_data":
        raw_items.append(
            "Repeated historical observations are unavailable for this cluster; change over time is unknown."
        )

    for lim in opp.explanation.get("unknowns_and_limitations", ()):
        text = str(lim).strip()
        if text:
            raw_items.append(text)

    if opp.category in _MUSIC_CATEGORIES:
        raw_items.append(
            "Any music direction requires independent melody/lyric creation and commercial-use verification "
            "for chosen audio tools."
        )

    deduped: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        cleaned = _sanitize_text(item, source_titles)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            deduped.append(cleaned)
    return tuple(deduped)


def _build_context(opp: Opportunity) -> _DirectionContext:
    source_titles = collect_source_titles(opp)
    format_kind = infer_format_kind(opp)
    lang_code = opp.language_code
    lang_label = language_display(lang_code)
    lang_prefix = f"{lang_label} " if lang_code else ""
    fmt_label = format_phrase(opp.format_type)
    fmt_clause = _format_clause(opp.format_type)
    noun, plural_noun = category_nouns(opp.category)
    themes = _safe_theme_terms(opp, source_titles, limit=6)
    has_themes = bool(themes)
    primary_theme_text = ", ".join(themes[:3]) if has_themes else "an original theme you choose"
    secondary_theme_text = (
        ", ".join(themes[3:6]) if len(themes) > 3 else primary_theme_text
    )
    music = _extract_music_cues(opp)
    country_phrase, country_basis_note = _country_context(opp)
    repro = opp.assessment.get("reproducibility", {})
    production_complexity = str(repro.get("production_difficulty", "unknown") or "unknown")
    lifecycle_stage = str(opp.lifecycle.get("stage", "insufficient_evidence") or "insufficient_evidence")
    distinct_creators = int(opp.assessment.get("competition", {}).get("distinct_creators", 0) or 0)

    observed_patterns = _build_observed_patterns(
        opp,
        lang_code=lang_code,
        lang_label=lang_label,
        fmt_clause=fmt_clause,
        plural_noun=plural_noun,
        themes=themes,
        music=music,
        country_phrase=country_phrase,
        distinct_creators=distinct_creators,
        lifecycle_stage=lifecycle_stage,
        source_titles=source_titles,
    )
    evidence_limitations = _build_evidence_limitations(
        opp,
        country_basis_note=country_basis_note,
        source_titles=source_titles,
    )

    base_assumptions: list[str] = [
        "All concepts, scripts, lyrics, visuals, and branding will be newly authored from scratch.",
        "Human review is required before production, disclosure labeling, and publication.",
    ]
    if lang_code:
        base_assumptions.append(
            f"Final copy targets language metadata '{lang_code}' ({lang_label}) without implying a country; "
            "a fluent reviewer should confirm phrasing and cultural fit."
        )
    else:
        base_assumptions.append(
            "Target language is unspecified in source metadata; decide language explicitly before drafting."
        )
    if opp.format_type is FormatType.SHORT_FORM:
        base_assumptions.append(
            "Runtime is planned within the short_form length tag (<= 180 s), not treated as a "
            "platform-verified Shorts classification."
        )
    elif opp.format_type is FormatType.LIVE:
        base_assumptions.append(
            "Concept assumes live or repeatable broadcast execution with real-time moderation readiness."
        )
    elif opp.format_type is FormatType.UNKNOWN:
        base_assumptions.append(
            "Target runtime and framing (e.g., 16:9 or 9:16) are pending owner selection."
        )

    return _DirectionContext(
        opp=opp,
        format_kind=format_kind,
        lang_code=lang_code,
        lang_label=lang_label,
        lang_prefix=lang_prefix,
        fmt_label=fmt_label,
        fmt_clause=fmt_clause,
        noun=noun,
        plural_noun=plural_noun,
        themes=themes,
        primary_theme_text=primary_theme_text,
        secondary_theme_text=secondary_theme_text,
        has_themes=has_themes,
        music=music,
        country_phrase=country_phrase,
        country_basis_note=country_basis_note,
        production_complexity=production_complexity,
        lifecycle_stage=lifecycle_stage,
        distinct_creators=distinct_creators,
        source_titles=source_titles,
        observed_patterns=observed_patterns,
        evidence_limitations=evidence_limitations,
        base_assumptions=tuple(_sanitize_text(a, source_titles) for a in base_assumptions),
    )


def _vocal_phrase(music: _MusicCues | None) -> str:
    if music is None:
        return "intentional original audio choices"
    if music.primary_vocal == "vocal":
        return "original vocals (or deliberate vocal-led phrasing) without imitating real singers"
    if music.primary_vocal == "instrumental":
        return "an instrumental lead arrangement with distinctive melodic texture"
    return "an intentional vocal or instrumental choice decided during pre-production"


def _music_style_clause(music: _MusicCues | None) -> str:
    if music is None or not music.top_styles:
        return "a self-defined sonic palette"
    return f"a {' / '.join(music.top_styles[:2])} sonic direction"


def _specs_music_video(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    v_phrase = _vocal_phrase(ctx.music)
    s_clause = _music_style_clause(ctx.music)
    genre_base = ctx.music.genre_label if ctx.music else "original music video genre"
    return (
        _AngleSpec(
            slug="grounded_slice_of_life",
            title=f"Grounded Slice-of-Life {ctx.lang_prefix}Music Video",
            core_premise=(
                f"Create an original {ctx.fmt_label} {ctx.lang_prefix}music video centered on "
                f"{ctx.primary_theme_text}, following one newly invented everyday moment with "
                f"{s_clause} and {v_phrase}."
            ),
            audience_need="A relatable, emotionally clear visual song anchored in ordinary human details.",
            intended_audience=f"Viewers seeking expressive {ctx.lang_label} music videos with warm, grounded storytelling.",
            originality_thesis=(
                "Separates itself through an original character setting, bespoke everyday props, and a "
                "freshly composed melody and visual rhythm rather than generic spectacle."
            ),
            tone="warm, observational, sincere",
            mood="intimate and reflective",
            genre=f"{genre_base} (narrative music video)",
            content_objective="Establish emotional connection in the opening bars and sustain one cohesive micro-story.",
            differentiation_strategy="Anchor every chorus in a subtle real-world gesture instead of rapid abstract cuts.",
            required_assets=(
                "original song composition (commercial-use cleared)",
                "original lyric sheet (if vocal) or melodic motif guide",
                "consistent original character reference sheets",
                "scene storyboard synced to song sections",
                "video editor for beat-aligned pacing",
            ),
            angle_assumption="Production can maintain consistent character framing across verse, chorus, and outro.",
        ),
        _AngleSpec(
            slug="visual_contrast_arc",
            title=f"Visual Contrast & Metamorphosis {ctx.lang_prefix}Music Video",
            core_premise=(
                f"Build a {ctx.fmt_label} {ctx.lang_prefix}music video exploring "
                f"{ctx.secondary_theme_text} as a deliberate before-and-after shift: a muted, constrained "
                f"opening transforms into a vivid, open visual world on the musical turn, using {s_clause}."
            ),
            audience_need="Clear visual momentum and payoff tightly synchronized to musical energy shifts.",
            intended_audience=f"Listeners and visual-first viewers drawn to dynamic {ctx.lang_label} music visuals.",
            originality_thesis=(
                "Pairs an original two-state color script and spatial metaphor with newly composed "
                "dynamic arrangement shifts unique to this release."
            ),
            tone="expressive, purposeful, cinematic",
            mood="restrained tension evolving into release",
            genre=f"{genre_base} (visual concept video)",
            content_objective="Deliver an unmistakable visual turning point aligned to the track's core section change.",
            differentiation_strategy="Use a disciplined dual-palette rule rather than dense random visual transitions.",
            required_assets=(
                "original song with distinct dynamic section contrast",
                "two-state color script and environment concepts",
                "original symbolic visual motif",
                "animation or video generation assets for transition scenes",
                "timeline editor for section-accurate cuts",
            ),
            angle_assumption="Musical arrangement will include a clear dynamic contrast point to trigger the palette shift.",
        ),
        _AngleSpec(
            slug="signature_series_pilot",
            title=f"Signature Anthology {ctx.lang_prefix}Music Video Pilot",
            core_premise=(
                f"Launch a repeatable {ctx.fmt_label} {ctx.lang_prefix}music video pilot themed around "
                f"{ctx.primary_theme_text}, establishing a recognizable framing device, recurring visual "
                f"symbol, and cohesive {s_clause} that future original releases can share."
            ),
            audience_need="A recognizable creative identity listeners can return to for future original releases.",
            intended_audience=f"Audiences who follow ongoing {ctx.lang_label} original music channels and themed series.",
            originality_thesis=(
                "Builds a channel-owned anthology grammar—consistent opening cue, typographic card, and "
                "original art direction—designed to host completely new songs each episode."
            ),
            tone="cohesive, distinctive, curated",
            mood="atmospheric and consistent",
            genre=f"{genre_base} (anthology music series)",
            content_objective="Validate creative workflow repeatability across a pilot before committing to a full slate.",
            differentiation_strategy="Treat the visual framing as an unmistakable original series signature from frame one.",
            required_assets=(
                "pilot original composition and master audio",
                "reusable series frame/typography style guide",
                "original recurring visual motif artwork",
                "scene templates adaptable for future episodes",
                "commercial-use documentation for music and visual tools",
            ),
            angle_assumption="Series identity should remain modular enough to accommodate varied future original songs.",
        ),
    )


def _specs_music_audio(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    v_phrase = _vocal_phrase(ctx.music)
    s_clause = _music_style_clause(ctx.music)
    genre_base = ctx.music.genre_label if ctx.music else "original audio-first track"
    return (
        _AngleSpec(
            slug="intimate_motif_single",
            title=f"Intimate Motif-Led {ctx.lang_prefix}Original Track",
            core_premise=(
                f"Compose a {ctx.fmt_label} {ctx.lang_prefix}audio-first release inspired by "
                f"{ctx.primary_theme_text}, centered on one memorable, freshly written melodic motif "
                f"with {s_clause} and {v_phrase}, paired with minimal original cover art."
            ),
            audience_need="Focused, uncluttered listening built around a clear mood and memorable musical hook.",
            intended_audience=f"Listeners seeking {ctx.lang_label} audio-first tracks suited for repeat background or attentive listening.",
            originality_thesis=(
                "Prioritizes restrained arrangement space and original melodic identity over dense "
                "production clutter, supported by clean bespoke cover artwork."
            ),
            tone="sincere, focused, unhurried",
            mood="warm and contemplative",
            genre=f"{genre_base} (single track)",
            content_objective="Deliver an immediately recognizable original motif within the opening seconds.",
            differentiation_strategy="Keep instrumentation intentionally sparse so the central phrase carries the entire track.",
            required_assets=(
                "original composition and master audio file",
                "original lyrics sheet (if vocal) with rights log",
                "minimal bespoke cover art or subtle audio visualiser",
                "loudness-checked stereo mix and metadata sheet",
            ),
            angle_assumption="A clean audio master with restrained visuals fits the listening-first objective.",
        ),
        _AngleSpec(
            slug="dual_section_progression",
            title=f"Two-Part Dynamic {ctx.lang_prefix}Arrangement Journey",
            core_premise=(
                f"Design an original {ctx.fmt_label} {ctx.lang_prefix}track around "
                f"{ctx.secondary_theme_text} structured in two contrasting movements: a sparse, "
                f"expectant opening section that opens into a fuller harmonic payoff using {s_clause}."
            ),
            audience_need="A sense of musical progression and emotional arc inside a single listening session.",
            intended_audience=f"Audiences who enjoy evolving {ctx.lang_label} arrangements rather than flat static loops.",
            originality_thesis=(
                "Uses intentional arrangement contrast—tempo feel, register shift, and instrumentation "
                "density—written specifically for this composition."
            ),
            tone="dynamic, deliberate, evocative",
            mood="anticipatory shifting into expansive",
            genre=f"{genre_base} (progressive arrangement)",
            content_objective="Reward full-duration listening with a distinct second-half structural turn.",
            differentiation_strategy="Plan section automation and timbral change explicitly rather than relying on repetition.",
            required_assets=(
                "two-section original arrangement blueprint",
                "stems/master audio verified for commercial rights",
                "subtle two-state visualiser or static chapter art",
                "mastering check for dynamic transitions",
            ),
            angle_assumption="Target duration gives enough room for both sections to establish their distinct feel.",
        ),
        _AngleSpec(
            slug="repeatable_sound_session",
            title=f"Curated Mood Session {ctx.lang_prefix}Audio Pilot",
            core_premise=(
                f"Produce a pilot {ctx.fmt_label} {ctx.lang_prefix}audio-first release themed on "
                f"{ctx.primary_theme_text} as Volume 1 of an original mood-session series, combining "
                f"{s_clause}, {v_phrase}, and a consistent minimalist visualiser system."
            ),
            audience_need="A dependable sonic series with a predictable listening atmosphere across releases.",
            intended_audience=f"Repeat listeners building playlists of cohesive {ctx.lang_label} original audio releases.",
            originality_thesis=(
                "Establishes a channel-owned audio aesthetic and consistent cover-art grid so every "
                "subsequent track is wholly original yet unmistakably part of the same series."
            ),
            tone="curated, calm, dependable",
            mood="cohesive and atmospheric",
            genre=f"{genre_base} (series session)",
            content_objective="Establish reusable sonic branding and minimal visual production standards for future volumes.",
            differentiation_strategy="Define a signature intro/outro sonic texture and clean series artwork template.",
            required_assets=(
                "original pilot track and short series sonic ID",
                "reusable minimalist cover-art layout",
                "simple motion visualiser template",
                "licensing archive covering all generation/audio tools",
            ),
            angle_assumption="Series artwork and sonic palette can be reused across future independently composed tracks.",
        ),
    )


def _specs_soundtrack_video(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    return (
        _AngleSpec(
            slug="observational_visual_essay",
            title=f"Score-Driven Observational {ctx.lang_prefix}Vignette",
            core_premise=(
                f"Craft an original {ctx.fmt_label} {ctx.lang_prefix}visual piece around "
                f"{ctx.primary_theme_text}, where an original or properly licensed underscore paces "
                "quiet, grounded scenes and sparse text or narration carries meaning."
            ),
            audience_need="Calm, visually cohesive storytelling where music enhances mood without overwhelming images.",
            intended_audience=f"Viewers drawn to atmospheric {ctx.lang_label} visual stories driven by soundtrack pacing.",
            originality_thesis=(
                "Lets visual restraint and custom-timed audio cues carry the story instead of heavy "
                "voiceover exposition or borrowed music references."
            ),
            tone="measured, observational, atmospheric",
            mood="reflective and grounded",
            genre="score-driven visual vignette",
            content_objective="Create strong harmony between frame rhythm, ambient texture, and original underscore.",
            differentiation_strategy="Build breathing room into edits so visuals and music share storytelling weight equally.",
            required_assets=(
                "original or properly licensed instrumental underscore",
                "scene list anchored to musical cue timestamps",
                "original visual plates or generated scenes",
                "subtle ambient sound effects library (cleared)",
                "video editor for audio-visual sync",
            ),
            angle_assumption="Soundtrack licensing covers commercial distribution on every target publishing platform.",
        ),
        _AngleSpec(
            slug="tension_to_release_montage",
            title=f"Build & Resolution {ctx.lang_prefix}Soundtrack Arc",
            core_premise=(
                f"Produce a {ctx.fmt_label} {ctx.lang_prefix}visual sequence examining "
                f"{ctx.secondary_theme_text} through escalating visual pacing—quiet setup, layered "
                "mid-section build, peak moment locked to the soundtrack swell, and calm closing frame."
            ),
            audience_need="Crisp rhythmic pacing that builds anticipation toward a satisfying audio-visual peak.",
            intended_audience=f"Audiences who enjoy cinematic, edit-driven {ctx.lang_label} soundtrack videos.",
            originality_thesis=(
                "Ties cut frequency, camera motion, and lighting shifts directly to an original score "
                "structure rather than laying generic footage over disconnected audio."
            ),
            tone="focused, cinematic, kinetic",
            mood="building tension resolving into clarity",
            genre="cinematic soundtrack montage",
            content_objective="Align the narrative apex cleanly with the score's strongest dynamic moment.",
            differentiation_strategy="Map exact cue points before generating visuals so rhythm feels authored end to end.",
            required_assets=(
                "beat/cue map from the original or licensed score",
                "progressive visual sequence (setup, build, peak, release)",
                "coordinated lighting/color progression sheet",
                "sound design accents for transition hits",
                "video editor with frame-accurate audio waveforms",
            ),
            angle_assumption="Visual generation and editing workflow can hit precise rhythmic cue points.",
        ),
        _AngleSpec(
            slug="episodic_audio_visual_world",
            title=f"Recurring Sound-World {ctx.lang_prefix}Anthology Pilot",
            core_premise=(
                f"Design a pilot {ctx.fmt_label} {ctx.lang_prefix}soundtrack video centered on "
                f"{ctx.primary_theme_text}, launching a repeatable anthology set inside one cohesive "
                "original visual world with a signature musical palette."
            ),
            audience_need="Immersive escapism through a consistent aesthetic and recognizable sonic signature.",
            intended_audience=f"Viewers who follow curated {ctx.lang_label} atmospheric series and world-building channels.",
            originality_thesis=(
                "Pairs an invented visual setting guide with an original recurring musical motif so each "
                "episode tells a fresh self-contained story inside a unified creative brand."
            ),
            tone="immersive, cohesive, understated",
            mood="evocative and steady",
            genre="sound-world visual anthology",
            content_objective="Establish reusable world rules, color palette, and sonic identity for future episodes.",
            differentiation_strategy="Invest in a clear visual-and-audio bible before expanding beyond the pilot.",
            required_assets=(
                "original sonic signature and episode underscore",
                "visual world style guide (palette, framing, textures)",
                "pilot storyboard with self-contained opening/closing frames",
                "asset and license provenance log",
            ),
            angle_assumption="World-building style guide should stay concise enough to replicate consistently.",
        ),
    )


def _specs_story_animation(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    return (
        _AngleSpec(
            slug="character_dilemma_tale",
            title=f"Character-Led Everyday Dilemma ({ctx.lang_label} Story)",
            core_premise=(
                f"Tell an original {ctx.fmt_label} {ctx.lang_prefix}animated story exploring "
                f"{ctx.primary_theme_text} through one newly invented protagonist facing a small, "
                "concrete choice whose outcome carries emotional weight."
            ),
            audience_need="A tight, human-feeling story arc with clear stakes and a satisfying resolution.",
            intended_audience=f"Viewers enjoying character-centered {ctx.lang_label} animated stories and fables.",
            originality_thesis=(
                "Builds distinct original characters, silhouettes, dialogue, and setting details rather "
                "than recycling familiar tropes or derivative character designs."
            ),
            tone="empathetic, clear, vivid",
            mood="curious moving into heartfelt",
            genre="character-driven animated story",
            content_objective="Hook viewers with the character's dilemma quickly and resolve it cleanly by the final scene.",
            differentiation_strategy="Limit cast size to keep visual continuity strong and emotional focus sharp.",
            required_assets=(
                "original story script and scene breakdown",
                "original character turnaround and expression sheets",
                "setting/background concept art",
                "authorized voiceover or original text-caption plan",
                "animation/video assembly tool and cleared sound cues",
            ),
            angle_assumption="Keeping the cast minimal preserves character consistency across generated frames.",
        ),
        _AngleSpec(
            slug="parallel_perspective_fable",
            title=f"Two-Perspective Fable Arc ({ctx.lang_label} Story)",
            core_premise=(
                f"Structure a {ctx.fmt_label} {ctx.lang_prefix}animated fable around "
                f"{ctx.secondary_theme_text} by contrasting two original characters or two diverging "
                "choices side by side, culminating in a surprising yet earned payoff."
            ),
            audience_need="A crisp narrative contrast that sparks reflection without heavy lecturing.",
            intended_audience=f"Audiences drawn to clever, thought-provoking {ctx.lang_label} animated tales.",
            originality_thesis=(
                "Uses parallel visual composition and mirrored dialogue beats written from scratch to "
                "give a timeless contrast structure a fresh original voice."
            ),
            tone="reflective, crisp, gently ironic",
            mood="intriguing shifting to illuminating",
            genre="modern fable / contrast animation",
            content_objective="Contrast two paths clearly so the final reversal lands immediately.",
            differentiation_strategy="Echo identical camera angles across both halves to visually reinforce the narrative turn.",
            required_assets=(
                "mirrored two-path script and beat sheet",
                "distinct original character pairs with contrasting palettes",
                "matching framing templates for parallel scenes",
                "subtle original score and sound effects",
                "authorized narration or dialogue tracks",
            ),
            angle_assumption="Parallel scenes can maintain matching framing so the contrast reads effortlessly.",
        ),
        _AngleSpec(
            slug="episodic_story_world",
            title=f"Serialized Story-World Pilot ({ctx.lang_label} Animation)",
            core_premise=(
                f"Introduce a repeatable {ctx.fmt_label} {ctx.lang_prefix}animated world themed around "
                f"{ctx.primary_theme_text} via a self-contained pilot episode featuring original cast "
                "rules, a signature setting, and an open invitation for future episodes."
            ),
            audience_need="A memorable fictional world that feels cohesive enough to revisit across multiple installments.",
            intended_audience=f"Viewers who follow ongoing {ctx.lang_label} original animated anthologies or mini-series.",
            originality_thesis=(
                "Establishes a completely original setting bible, naming scheme, and recurring opening "
                "beat designed for long-term independent storytelling."
            ),
            tone="imaginative, consistent, inviting",
            mood="wondrous yet grounded",
            genre="serialized animated world pilot",
            content_objective="Deliver one complete pilot story while signaling the repeatable rules of the wider world.",
            differentiation_strategy="Prioritize distinctive world design details and cohesive art direction over scale.",
            required_assets=(
                "mini world-bible (setting rules, cast list, visual motifs)",
                "self-contained pilot script with episodic outro cue",
                "reusable intro/title card graphics",
                "consistent palette and texture reference pack",
                "rights/disclosure log for animation and voice tools",
            ),
            angle_assumption="Pilot must stand alone satisfactorily even if viewers have no prior series context.",
        ),
    )


def _specs_explainer(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    return (
        _AngleSpec(
            slug="question_first_breakdown",
            title=f"Question-First Clear Breakdown ({ctx.lang_label} Explainer)",
            core_premise=(
                f"Produce an original {ctx.fmt_label} {ctx.lang_prefix}explainer anchored on "
                f"{ctx.primary_theme_text}, opening with one clear viewer question and answering it "
                "in three plain-language visual steps supported by verified facts."
            ),
            audience_need="Fast, accurate understanding of a specific concept without filler or jargon.",
            intended_audience=f"Curious viewers seeking straightforward {ctx.lang_label} educational explanations.",
            originality_thesis=(
                "Synthesizes information into original phrasing, custom schematic visuals, and a tight "
                "stepwise structure written independently from verified references."
            ),
            tone="clear, approachable, grounded",
            mood="curious and illuminating",
            genre="structured educational explainer",
            content_objective="State the core question early and leave the viewer with one memorable takeaway.",
            differentiation_strategy="Use clean visual metaphors tailored to the topic instead of generic stock backdrops.",
            required_assets=(
                "fact-checked script outline with verified source citations",
                "original visual diagrams or schematic slides",
                "authorized voiceover (own voice or licensed synthetic voice)",
                "legible on-screen captions and step markers",
                "video editor for paced diagram reveals",
            ),
            angle_assumption="All factual claims will be independently checked before recording narration.",
        ),
        _AngleSpec(
            slug="myth_vs_mechanism_compare",
            title=f"Assumption vs. Mechanism ({ctx.lang_label} Explainer)",
            core_premise=(
                f"Build a {ctx.fmt_label} {ctx.lang_prefix}explainer covering "
                f"{ctx.secondary_theme_text} by contrasting a common misconception with the real "
                "underlying mechanism using side-by-side original diagrams."
            ),
            audience_need="Clarity on why intuitive guesses mislead and how the mechanism actually works.",
            intended_audience=f"Analytical learners who appreciate visual side-by-side {ctx.lang_label} breakdowns.",
            originality_thesis=(
                "Frames the explanation around an original split-screen comparison design and custom "
                "examples rather than summarizing existing articles verbatim."
            ),
            tone="analytical, calm, respectful",
            mood="focused and clarifying",
            genre="comparison explainer",
            content_objective="Replace confusion with a crisp visual contrast viewers can recall afterward.",
            differentiation_strategy="Keep comparison graphics minimal and consistent so differences pop immediately.",
            required_assets=(
                "verified misconception-vs-fact research sheet",
                "side-by-side comparison visual templates",
                "clear, paced narration script in target language",
                "subtle non-distracting background bed (cleared)",
                "caption and typography style sheet",
            ),
            angle_assumption="Only well-supported, verifiable distinctions should be framed as misconception vs. reality.",
        ),
        _AngleSpec(
            slug="repeatable_field_guide",
            title=f"Numbered Field-Guide Pilot ({ctx.lang_label} Explainer Series)",
            core_premise=(
                f"Launch a repeatable {ctx.fmt_label} {ctx.lang_prefix}field-guide pilot focused on "
                f"{ctx.primary_theme_text}, establishing consistent numbered chapter cues, visual "
                "summary cards, and a reusable teaching layout."
            ),
            audience_need="Predictable, well-organized reference episodes that make complex themes approachable.",
            intended_audience=f"Regular learners looking for structured {ctx.lang_label} explainer series.",
            originality_thesis=(
                "Creates a recognizable modular card layout, original diagram language, and concise recap "
                "format built for long-term educational consistency."
            ),
            tone="organized, steady, helpful",
            mood="constructive and clear",
            genre="modular explainer series",
            content_objective="Prove out a reusable visual teaching system with one complete standalone topic.",
            differentiation_strategy="Standardize visual hierarchy and closing summary card so every episode feels cohesive.",
            required_assets=(
                "series layout template (intro cue, chapter tags, recap card)",
                "researched pilot script with source notes",
                "custom icon/diagram kit",
                "authorized voiceover and verified subtitles",
                "license/provenance log for fonts and visual assets",
            ),
            angle_assumption="Template design balances visual polish with fast repeatable production for future episodes.",
        ),
    )


def _specs_general_video(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    return (
        _AngleSpec(
            slug="grounded_slice_of_life",
            title=f"Grounded Perspective Vignette ({ctx.lang_label} Video)",
            core_premise=(
                f"Create an original {ctx.fmt_label} {ctx.lang_prefix}{ctx.noun} centered on "
                f"{ctx.primary_theme_text}, anchored in a concrete everyday scenario with freshly "
                "authored script, original visuals, and distinct voice."
            ),
            audience_need="Clear, relatable content that communicates one focused angle without fluff.",
            intended_audience=f"Viewers interested in thoughtful, original {ctx.lang_label} videos on everyday themes.",
            originality_thesis=(
                "Uses a newly invented concrete scenario and original framing instead of echoing "
                "generic headlines or existing creator templates."
            ),
            tone="approachable, grounded, direct",
            mood="sincere and relatable",
            genre="original narrative vignette",
            content_objective="Deliver one coherent premise and satisfying closing thought inside the chosen runtime.",
            differentiation_strategy="Lead with a specific tangible detail rather than broad abstract statements.",
            required_assets=(
                "original script and scene outline",
                "original visual assets matching chosen aspect ratio",
                "authorized voiceover or clean caption script",
                "properly licensed background audio (optional)",
                "video editor for tight pacing",
            ),
            angle_assumption="Runtime and framing are aligned intentionally with the video's core narrative beat.",
        ),
        _AngleSpec(
            slug="visual_contrast_arc",
            title=f"Two-Part Contrast & Payoff Arc ({ctx.lang_label} Video)",
            core_premise=(
                f"Structure an original {ctx.fmt_label} {ctx.lang_prefix}{ctx.noun} exploring "
                f"{ctx.secondary_theme_text} as a clear before-and-after or two-part progression with "
                "a deliberate visual and pacing shift at the midpoint."
            ),
            audience_need="Forward momentum and a memorable shift in perspective within a single watch.",
            intended_audience=f"Audiences who favor structured, briskly paced {ctx.lang_label} concept videos.",
            originality_thesis=(
                "Pairs an original two-part structural turn with bespoke visual contrast rules unique "
                "to this piece."
            ),
            tone="crisp, deliberate, engaging",
            mood="setup curiosity moving into payoff",
            genre="contrast arc video",
            content_objective="Establish the initial state swiftly and deliver a clear visual/conceptual pivot.",
            differentiation_strategy="Keep both halves visually linked through a recurring prop, frame, or motif.",
            required_assets=(
                "two-part script with clear midpoint pivot",
                "contrasting visual scene set",
                "consistent transition/motif graphic",
                "authorized narration and cleared sound accents",
                "video editor for rhythm and pacing",
            ),
            angle_assumption="Contrast structure works cleanly within the selected duration envelope.",
        ),
        _AngleSpec(
            slug="signature_series_pilot",
            title=f"Signature Recurring Series Pilot ({ctx.lang_label} Video)",
            core_premise=(
                f"Frame an original {ctx.fmt_label} {ctx.lang_prefix}{ctx.noun} pilot around "
                f"{ctx.primary_theme_text} using a consistent opening cue, visual palette, and "
                "repeatable structure built exclusively for your channel."
            ),
            audience_need="A recognizable creative format viewers immediately associate with one original voice.",
            intended_audience=f"Audiences who return for cohesive {ctx.lang_label} series built on a clear creative format.",
            originality_thesis=(
                "Focuses on channel-owned structural identity—distinct opening frame, palette, and closing "
                "tag—designed to host completely new original topics over time."
            ),
            tone="cohesive, confident, distinct",
            mood="consistent and inviting",
            genre="repeatable series pilot",
            content_objective="Test whether the format template feels fresh, sustainable, and genuinely repeatable.",
            differentiation_strategy="Document explicit visual and structural rules so future episodes stay unmistakably yours.",
            required_assets=(
                "pilot original script and episode structure card",
                "reusable visual palette and typography template",
                "original opening/closing signature cue",
                "commercial-use documentation for all creation tools",
            ),
            angle_assumption="Series framing must remain flexible enough for unrelated future original episodes.",
        ),
    )


def _select_angle_specs(ctx: _DirectionContext) -> tuple[_AngleSpec, _AngleSpec, _AngleSpec]:
    if ctx.format_kind == "music_video":
        return _specs_music_video(ctx)
    if ctx.format_kind == "music_audio":
        return _specs_music_audio(ctx)
    if ctx.format_kind == "soundtrack_video":
        return _specs_soundtrack_video(ctx)
    if ctx.format_kind == "story_animation":
        return _specs_story_animation(ctx)
    if ctx.format_kind == "explainer":
        return _specs_explainer(ctx)
    return _specs_general_video(ctx)


def _build_opportunity_relevance(ctx: _DirectionContext) -> str:
    theme_clause = (
        f"recurring metadata theme terms ({ctx.primary_theme_text})"
        if ctx.has_themes
        else "shared category, format, language, and country metadata (no recurring themes detected)"
    )
    return _sanitize_text(
        f"Responds strictly as an exploratory original hypothesis to {ctx.opp.item_count} collected "
        f"{ctx.plural_noun} across {ctx.distinct_creators} distinct creator account(s) tagged "
        f"{ctx.fmt_clause}, language {ctx.lang_label}, {ctx.country_phrase}, lifecycle "
        f"'{ctx.lifecycle_stage}', with {theme_clause}. Not a validated concept or performance forecast.",
        ctx.source_titles,
    )


def _make_direction(
    ctx: _DirectionContext,
    spec: _AngleSpec,
    *,
    is_cautious_fallback: bool = False,
) -> CreativeDirection:
    direction_id = deterministic_id("dir", ctx.opp.key, STRATEGY_ENGINE_VERSION, spec.slug)
    clean = lambda text: _sanitize_text(text, ctx.source_titles)  # noqa: E731
    assumptions = tuple(clean(a) for a in (*ctx.base_assumptions, spec.angle_assumption))
    return CreativeDirection(
        direction_id=direction_id,
        slug=spec.slug,
        title=clean(spec.title),
        core_premise=clean(spec.core_premise),
        audience_need=clean(spec.audience_need),
        intended_audience=clean(spec.intended_audience),
        opportunity_relevance=_build_opportunity_relevance(ctx),
        observed_patterns=ctx.observed_patterns,
        originality_thesis=clean(spec.originality_thesis),
        format_kind=ctx.format_kind,
        language_code=ctx.lang_code,
        format_type=ctx.opp.format_type.value,
        tone=clean(spec.tone),
        mood=clean(spec.mood),
        genre=clean(spec.genre),
        content_objective=clean(spec.content_objective),
        differentiation_strategy=clean(spec.differentiation_strategy),
        production_complexity=ctx.production_complexity,
        required_assets=tuple(clean(a) for a in spec.required_assets),
        assumptions=assumptions,
        evidence_limitations=ctx.evidence_limitations,
        is_cautious_fallback=is_cautious_fallback,
        template_version=STRATEGY_ENGINE_VERSION,
    )


def _build_cautious_fallback(ctx: _DirectionContext) -> CreativeDirection:
    theme_clause = (
        f"only cautious note of recurring term(s) ({ctx.primary_theme_text})"
        if ctx.has_themes
        else "no established recurring metadata themes"
    )
    reason = (
        f"Supporting corpus evidence is insufficient (item_count={ctx.opp.item_count}, "
        f"lifecycle='{ctx.lifecycle_stage}')."
    )
    spec = _AngleSpec(
        slug="exploratory_cautious_draft",
        title=f"Exploratory Original {ctx.lang_prefix}{ctx.noun.title()} Draft (Limited Evidence)",
        core_premise=(
            f"{reason} Rather than fabricating niche specifics, begin with one small, fully original "
            f"{ctx.fmt_label} {ctx.lang_prefix}{ctx.noun} prototype guided by your own creative goals, "
            f"with {theme_clause}."
        ),
        audience_need="To be confirmed manually through owner judgment rather than inferred from sparse metadata.",
        intended_audience=(
            f"General audience aligned with your chosen {ctx.lang_label} creative goal (not inferred from "
            "sparse cluster metadata)."
        ),
        originality_thesis=(
            "Keep the concept self-authored from blank page—original premise, wording, visuals, and "
            "branding—while treating the cluster strictly as a loose starting prompt."
        ),
        tone="neutral, exploratory, clear",
        mood="deliberate and adaptable",
        genre="owner-defined original genre",
        content_objective=(
            "Create a low-commitment original prototype to test creative fit before investing in a larger slate."
        ),
        differentiation_strategy=(
            "Define your own point of view, visual identity, and audio style manually because cluster "
            "patterns are not reliable enough to guide differentiation."
        ),
        required_assets=(
            "owner-authored one-page original concept note",
            "original script or composition outline",
            "minimal original visual assets matching chosen framing",
            "commercial-use verification for any creation tools used",
            "human originality and disclosure review before publishing",
        ),
        angle_assumption=(
            f"{reason} Do not treat this fallback direction as evidence of niche demand or creative validation."
        ),
    )
    return _make_direction(ctx, spec, is_cautious_fallback=True)


def build_strategies(opp: Opportunity) -> tuple[CreativeDirection, ...]:
    """Generate deterministic original creative directions for an Opportunity.

    Returns 3 meaningfully different directions when `has_sufficient_evidence(opp)` is True,
    or 1 cautious fallback direction (`is_cautious_fallback=True`) otherwise.
    """
    ctx = _build_context(opp)
    if not has_sufficient_evidence(opp):
        return (_build_cautious_fallback(ctx),)
    specs = _select_angle_specs(ctx)
    return tuple(_make_direction(ctx, spec, is_cautious_fallback=False) for spec in specs)


def select_strategy(
    strategies: Sequence[CreativeDirection],
    strategy_id: str | None = None,
) -> CreativeDirection:
    """Select a strategy by `direction_id`, or default to the first strategy when None."""
    if not strategies:
        raise ValueError("strategies sequence is empty; cannot select a CreativeDirection")
    if strategy_id is None:
        return strategies[0]
    for strategy in strategies:
        if strategy.direction_id == strategy_id:
            return strategy
    available = ", ".join(s.direction_id for s in strategies)
    raise ValueError(
        f"Unknown strategy_id {strategy_id!r}; expected one of: {available}"
    )


__all__ = ["build_strategies", "select_strategy"]
