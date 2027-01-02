"""Phase 3D Audio & Music Direction Engine (pure, deterministic, zero I/O, zero LLM).

Reuses the exact music taxonomy from ``viraltrack.intelligence.music``:
- ``Vocal``: ``VOCAL``, ``INSTRUMENTAL``, ``UNKNOWN``
- ``MusicStyle``: ``DEVOTIONAL``, ``ROMANTIC_EMOTIONAL``, ``CINEMATIC``, ``BACKGROUND_AMBIENT``
  (plus ``UNSPECIFIED`` when a music item carries no explicit style cue)
- ``MUSIC_RULES_VERSION``

Produces an ``AudioDirection`` brief safe for downstream production planning and Phase 4 FFmpeg
stem assembly. Never guesses vocal presence or style when metadata is absent or ambiguous, never
infers creator country from language, never leaks source titles, and never claims legal clearance.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from viraltrack.intelligence.creative_models import (
    AUDIO_ENGINE_VERSION,
    AudioDirection,
    CreativeDirection,
    ScriptPlan,
    ScriptScene,
    collect_source_titles,
    language_display,
    scrub_text,
)
from viraltrack.intelligence.music import (
    MUSIC_RULES_VERSION,
    UNSPECIFIED,
    MusicStyle,
    Vocal,
)
from viraltrack.intelligence.opportunities import Opportunity
from viraltrack.intelligence.taxonomy import ContentCategory

VocalTargetLiteral = Literal["VOCAL", "INSTRUMENTAL", "UNKNOWN"]

_MUSIC_CATEGORIES: frozenset[ContentCategory] = frozenset(
    {
        ContentCategory.AI_MUSIC_VIDEO,
        ContentCategory.AI_MUSIC_AUDIO,
    }
)
_APPLICABLE_CATEGORIES: frozenset[ContentCategory] = _MUSIC_CATEGORIES | {
    ContentCategory.AI_VIDEO_WITH_MUSIC,
}
_VALID_STYLE_VALUES: tuple[str, ...] = tuple(s.value for s in MusicStyle)
_INDIC_LANGUAGE_CODES: frozenset[str] = frozenset(
    {"kn", "hi", "ta", "te", "ml", "bn", "mr", "gu", "pa"}
)

_STYLE_BPM_RANGES: dict[str, tuple[int, int]] = {
    MusicStyle.BACKGROUND_AMBIENT.value: (65, 85),
    MusicStyle.DEVOTIONAL.value: (70, 96),
    MusicStyle.ROMANTIC_EMOTIONAL.value: (72, 104),
    MusicStyle.CINEMATIC.value: (80, 128),
    UNSPECIFIED: (85, 115),
}

_STYLE_GENRE_LABEL: dict[str, str] = {
    MusicStyle.DEVOTIONAL.value: "original contemplative devotional arrangement with spacious phrasing",
    MusicStyle.ROMANTIC_EMOTIONAL.value: "original intimate melodic ballad or warm acoustic-led score",
    MusicStyle.CINEMATIC.value: "original widescreen orchestral-hybrid cue with dynamic brass and percussion arcs",
    MusicStyle.BACKGROUND_AMBIENT.value: "original downtempo ambient underscore designed for unobtrusive listening",
    UNSPECIFIED: "original genre-open contemporary arrangement selected intentionally by the creator",
}

_STYLE_BASE_INSTRUMENTS: dict[str, tuple[str, ...]] = {
    MusicStyle.DEVOTIONAL.value: (
        "sustained low harmonic drone or warm pad",
        "airy acoustic woodwind or solo string melody",
        "gentle hand percussion entering lightly during lifted sections",
        "subtle reverberant bell or chime accents marking phrase turns",
    ),
    MusicStyle.ROMANTIC_EMOTIONAL.value: (
        "felt piano or warm fingerpicked acoustic guitar",
        "legato solo cello or soft string quartet swell",
        "brushed snare or understated shaker groove",
        "warm rounded bass supporting chord resolution",
    ),
    MusicStyle.CINEMATIC.value: (
        "layered low strings and evolving atmospheric synth bed",
        "melodic horn or solo string lead carrying the central motif",
        "measured concert-style percussion and subtle pulse ostinato",
        "controlled brass swell reserved for the climax peak",
    ),
    MusicStyle.BACKGROUND_AMBIENT.value: (
        "soft electric piano or muted felt keys",
        "textured ambient pads with gentle harmonic movement",
        "low-key brushed rhythm or understated downtempo pulse",
        "warm sub-bass bed kept out of the vocal clarity band",
    ),
    UNSPECIFIED: (
        "foundational harmonic bed (piano, guitar, or warm analog synth)",
        "distinctive original lead timbre for the main motif",
        "clean low-end bass locking with a restrained percussion groove",
        "light textural layer introduced selectively to shape transitions",
    ),
}

_INDIC_OPTIONAL_INSTRUMENTS: dict[str, tuple[str, ...]] = {
    MusicStyle.DEVOTIONAL.value: (
        "optional sonic idea (language/style-compatible, not a geographic claim): "
        "subtle tanpura-like drone, bansuri-style flute, veena/sitar plucks, or soft tabla/mridangam pulse",
    ),
    MusicStyle.ROMANTIC_EMOTIONAL.value: (
        "optional sonic idea (language-compatible, not a geographic claim): "
        "delicate acoustic flute, light plucked string ornaments, or soft tabla undertone",
    ),
    MusicStyle.CINEMATIC.value: (
        "optional sonic idea (language-compatible, not a geographic claim): "
        "resonant ensemble frame drums or solo bowed string phrasing alongside orchestral layers",
    ),
    MusicStyle.BACKGROUND_AMBIENT.value: (
        "optional sonic idea (language-compatible, not a geographic claim): "
        "warm acoustic drone or sparse bamboo-flute atmosphere layered softly behind keys",
    ),
    UNSPECIFIED: (
        "optional sonic idea (language-compatible, not a geographic claim): "
        "incorporating acoustic flute, plucked strings, or hand percussion if it fits the creator's own sound",
    ),
}

_STYLE_SFX_NOTES: dict[str, tuple[str, ...]] = {
    MusicStyle.DEVOTIONAL.value: (
        "soft distant room-tone reverberation and natural acoustic decay between phrases",
        "delicate metallic chime or wind texture used sparingly at section transitions",
    ),
    MusicStyle.ROMANTIC_EMOTIONAL.value: (
        "intimate room ambience and subtle organic foley aligned with visual storytelling moments",
        "gentle breath-like swell or soft reverse-cymbal lift bridging emotional transitions",
    ),
    MusicStyle.CINEMATIC.value: (
        "subtle low-frequency whoosh and distant atmospheric air supporting visual cuts",
        "restrained percussive impact accents reserved strictly for major turning points",
    ),
    MusicStyle.BACKGROUND_AMBIENT.value: (
        "soft environmental bed (e.g., quiet rain, gentle wind, or distant room air) kept well below music",
        "unobtrusive organic transition textures that avoid startling peaks",
    ),
    UNSPECIFIED: (
        "clean natural room tone bridging transitions between sections",
        "selective foley accents reinforcing key visual actions without cluttering the mix",
    ),
}

_RIGHTS_NOTE = (
    "Audio and music directions are original, metadata-grounded starting guidelines only. "
    "They do not reproduce existing melodies, lyrics, recordings, or protected arrangements, "
    "and are NOT claimed to be copyright-free or legally cleared. Verify commercial-use license "
    "terms for every audio generation tool, sample library, and sound effect, obtain written "
    "consent for any human voice, and complete qualified human review before publication."
)

_VOICE_CLONE_GUARD = (
    "Never imitate, clone, or replicate any real singer, actor, or creator voice without explicit "
    "written consent."
)

_MIXING_BASE: tuple[str, ...] = (
    "Maintain at least -1.0 dBTP true-peak ceiling and headroom of -6 dB on pre-master mixes.",
    "Target approximately -14 LUFS integrated stereo loudness for standard web video delivery "
    "(verify exact specs for each publishing platform before export).",
    "Carve competing mid-range frequencies (roughly 1-4 kHz) gently under spoken narration or lead "
    "vocals so intelligibility stays clear on small speakers.",
    "Export separated, time-aligned 48 kHz / 24-bit WAV stems (music_bed, vocals_or_dialogue, "
    "sfx_ambience) ready for Phase 4 FFmpeg assembly.",
)


def _extract_counts(summary: Mapping[str, object] | None, key: str) -> dict[str, int]:
    """Return a clean, deterministically sorted dict of non-negative integer counts."""
    if not isinstance(summary, Mapping):
        return {}
    raw = summary.get(key)
    if not isinstance(raw, Mapping):
        return {}
    cleaned: dict[str, int] = {}
    for k, v in raw.items():
        if not isinstance(k, str):
            continue
        try:
            count = int(v)
        except (TypeError, ValueError):
            continue
        if count > 0:
            cleaned[k] = count
    return dict(sorted(cleaned.items()))


def _select_vocal_target(observed_vocal_counts: Mapping[str, int]) -> VocalTargetLiteral:
    """Choose VOCAL or INSTRUMENTAL only when metadata counts clearly favor one side without ambiguity."""
    vocal_n = observed_vocal_counts.get(Vocal.VOCAL.value, 0)
    instr_n = observed_vocal_counts.get(Vocal.INSTRUMENTAL.value, 0)
    unknown_n = observed_vocal_counts.get(Vocal.UNKNOWN.value, 0)

    if vocal_n > 0 and instr_n == 0 and vocal_n >= unknown_n:
        return Vocal.VOCAL.value  # type: ignore[return-value]
    if instr_n > 0 and vocal_n == 0 and instr_n >= unknown_n:
        return Vocal.INSTRUMENTAL.value  # type: ignore[return-value]
    return Vocal.UNKNOWN.value  # type: ignore[return-value]


def _infer_soundtrack_style(direction: CreativeDirection) -> str:
    """Select an appropriate underscore MusicStyle for AI_VIDEO_WITH_MUSIC from mood/tone/genre."""
    cue_text = f"{direction.mood} {direction.tone} {direction.genre}".lower()
    if any(w in cue_text for w in ("devotional", "sacred", "spiritual", "reverent", "prayer", "meditative")):
        return MusicStyle.DEVOTIONAL.value
    if any(
        w in cue_text
        for w in ("cinematic", "epic", "dramatic", "suspense", "mystery", "adventure", "heroic", "tension")
    ):
        return MusicStyle.CINEMATIC.value
    if any(
        w in cue_text
        for w in ("romantic", "tender", "emotional", "intimate", "warm", "heartfelt", "nostalgic", "bittersweet")
    ):
        return MusicStyle.ROMANTIC_EMOTIONAL.value
    return MusicStyle.BACKGROUND_AMBIENT.value


def _select_style_targets(
    category: ContentCategory,
    observed_style_counts: Mapping[str, int],
    direction: CreativeDirection,
) -> tuple[str, ...]:
    """Select deterministic MusicStyle targets while never fabricating evidence."""
    if category not in _APPLICABLE_CATEGORIES:
        return ()

    explicit = [
        (style, observed_style_counts[style])
        for style in _VALID_STYLE_VALUES
        if observed_style_counts.get(style, 0) > 0
    ]
    if explicit:
        explicit.sort(key=lambda item: (-item[1], _VALID_STYLE_VALUES.index(item[0])))
        return tuple(style for style, _count in explicit)

    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return (_infer_soundtrack_style(direction),)

    return (UNSPECIFIED,)


def _bpm_range(applicable: bool, style_targets: tuple[str, ...]) -> tuple[int | None, int | None]:
    """Compute realistic BPM min/max bounds for targeted styles, or (None, None) when not applicable."""
    if not applicable or not style_targets:
        return (None, None)
    ranges = [_STYLE_BPM_RANGES.get(st, _STYLE_BPM_RANGES[UNSPECIFIED]) for st in style_targets]
    return (min(r[0] for r in ranges), max(r[1] for r in ranges))


def _build_mood(direction: CreativeDirection, style_targets: tuple[str, ...], applicable: bool) -> str:
    base_mood = direction.mood.strip() or "focused and intentional"
    if not applicable:
        return f"{base_mood} (supported primarily through clean voiceover, foley, and optional light ambience)"
    if style_targets == (UNSPECIFIED,):
        return f"{base_mood} (no explicit style tag observed; creator selects the final sonic character)"
    style_phrase = ", ".join(st.lower().replace("_", " / ") for st in style_targets)
    return f"{base_mood} ({style_phrase} lean)"


def _build_emotional_progression(
    direction: CreativeDirection,
    applicable: bool,
    category: ContentCategory,
    style_targets: tuple[str, ...],
) -> tuple[str, ...]:
    if not applicable:
        return (
            "opening clarity: uncluttered room tone establishing immediate attention",
            "engaged focus: steady narrative pacing supported by subtle foley transitions",
            "key takeaway emphasis: brief dynamic lift or intentional pause highlighting the core point",
            "calm resolution: clean acoustic tail leaving space for the closing thought",
        )
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return (
            "establishing atmosphere: restrained underscore inviting viewers into the visual premise",
            "developing tension or curiosity: gradual harmonic and textural motion following story turns",
            "emotional peak: fuller underscore dynamic supporting the central visual reveal",
            "grounded release: simplified instrumentation fading smoothly beneath the closing frame",
        )
    if MusicStyle.DEVOTIONAL.value in style_targets:
        return (
            "reverent opening: spacious drone and unadorned phrasing setting a calm tone",
            "steady contemplation: gentle melodic phrasing building warmth without rush",
            "lifted chorus/peak: fuller resonant harmony expressing devotion or stillness",
            "peaceful resolve: instruments receding cleanly into natural reverberant decay",
        )
    if MusicStyle.CINEMATIC.value in style_targets:
        return (
            "atmospheric intrigue: sparse low textures introducing the motif",
            "rising momentum: rhythmic pulse and layered strings escalating anticipation",
            "climax payoff: full-range dynamic lift releasing built-up tension",
            "reflective coda: stripped-back motif restating the core theme as energy settles",
        )
    if MusicStyle.ROMANTIC_EMOTIONAL.value in style_targets:
        return (
            "intimate vulnerability: close, minimal phrasing drawing the listener inward",
            "growing warmth: subtle harmonic expansion deepening emotional context",
            "heartfelt crest: expressive melodic peak carrying the central feeling",
            "lingering calm: soft cadence holding space for reflection",
        )
    return (
        "gentle entry: low-key foundational motif setting an uncluttered mood",
        "steady flow: balanced rhythmic and harmonic movement sustaining attention",
        "subtle lift: modest textural peak adding variety without disrupting cohesion",
        "smooth settle: clean taper returning to calm atmosphere",
    )


def _build_genre_direction(
    category: ContentCategory,
    direction: CreativeDirection,
    style_targets: tuple[str, ...],
    applicable: bool,
) -> str:
    mood_text = direction.mood.strip() or "balanced"
    if not applicable:
        return (
            f"No primary music composition required for this {direction.format_kind.replace('_', ' ')}. "
            f"Prioritize crisp narration, natural ambience, and optional minimal underscore matching a "
            f"'{mood_text}' tone."
        )
    parts = [_STYLE_GENRE_LABEL.get(st, _STYLE_GENRE_LABEL[UNSPECIFIED]) for st in style_targets]
    joined = "; blended thoughtfully with ".join(parts)
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return (
            f"Supporting visual-story underscore: {joined}, shaped for a '{mood_text}' narrative arc "
            "so music complements on-screen action without masking dialogue or narration."
        )
    return f"Primary original track direction: {joined}, aligned with a '{mood_text}' creative mood."


def _build_instrumentation(
    style_targets: tuple[str, ...],
    language_code: str | None,
    applicable: bool,
) -> tuple[str, ...]:
    if not applicable:
        return (
            "optional soft ambient pad or minimal plucked underscore bed (kept strictly secondary)",
            "natural acoustic room tone and subtle diegetic foley matched to visual scenes",
            "clean vocal/narration recording chain as the primary foreground sonic element",
        )
    seen: list[str] = []
    for st in style_targets:
        for item in _STYLE_BASE_INSTRUMENTS.get(st, _STYLE_BASE_INSTRUMENTS[UNSPECIFIED]):
            if item not in seen:
                seen.append(item)
    include_indic_option = bool(
        MusicStyle.DEVOTIONAL.value in style_targets
        or (language_code and language_code.lower() in _INDIC_LANGUAGE_CODES)
    )
    if include_indic_option:
        primary_style = style_targets[0] if style_targets else UNSPECIFIED
        for note in _INDIC_OPTIONAL_INSTRUMENTS.get(
            primary_style, _INDIC_OPTIONAL_INSTRUMENTS[UNSPECIFIED]
        ):
            if note not in seen:
                seen.append(note)
    return tuple(seen)


def _build_vocal_direction(
    vocal_target: VocalTargetLiteral,
    language_code: str | None,
    applicable: bool,
    category: ContentCategory,
    observed_vocal_counts: Mapping[str, int],
) -> str:
    lang_label = language_display(language_code)
    lang_review = (
        f" Have a fluent {lang_label} speaker review lyrics, stress, idioms, and pronunciation before "
        "recording or generation."
        if language_code and language_code != "en"
        else ""
    )
    if not applicable:
        return (
            "Primary music vocals are not applicable for this non-music video category. "
            "Handle spoken narration or character dialogue separately under voiceover_requirements. "
            + _VOICE_CLONE_GUARD
        )
    if vocal_target == Vocal.INSTRUMENTAL.value:
        return (
            "Instrumental track direction: no lead vocal line or sung lyrics. Let an original lead "
            "instrument carry the primary melodic hook with clear dynamic phrasing and breathing room. "
            "Keep any optional spoken intro/outro separate from the instrumental master. "
            + _VOICE_CLONE_GUARD
        )
    if vocal_target == Vocal.VOCAL.value:
        return (
            f"Original vocal direction ({lang_label}): write completely original lyrics; favor a "
            "comfortable mid-register delivery with natural breath phrasing, clear consonant articulation, "
            "and restrained vibrato or ornament appropriate to the mood. Leave sparse instrumental pockets "
            "around key lyric lines so phrasing reads effortlessly."
            + lang_review
            + " "
            + _VOICE_CLONE_GUARD
        )
    # UNKNOWN
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return (
            "Observed metadata does not specify vocal vs instrumental preference (vocal_target remains "
            "UNKNOWN). Choose intentionally before production: an instrumental underscore typically avoids "
            "masking narration, whereas wordless vocal textures should stay soft and atmospheric. "
            + _VOICE_CLONE_GUARD
        )
    if observed_vocal_counts:
        summary_txt = ", ".join(f"{k}={v}" for k, v in observed_vocal_counts.items())
        reason = f"observed metadata counts ({summary_txt}) are mixed, absent, or ambiguous"
    else:
        reason = "no vocal or instrumental preference was observed in metadata"
    return (
        f"Vocal vs instrumental preference must be chosen intentionally by the creator because {reason}. "
        "If choosing vocals, author original lyrics with clear phrasing and comfortable register"
        + (f" ({lang_label})" if language_code else "")
        + "; if choosing instrumental, assign the main motif to an expressive solo instrument."
        + lang_review
        + " "
        + _VOICE_CLONE_GUARD
    )


def _allocate_section_spans(
    total_seconds: int,
    specs: Sequence[tuple[str, float, str, str]],
) -> tuple[dict[str, object], ...]:
    """Partition ``0..total_seconds`` cleanly across contiguous non-overlapping arrangement sections."""
    if total_seconds <= 0 or not specs:
        return ()
    active_specs = specs[:total_seconds] if total_seconds < len(specs) else specs
    count = len(active_specs)
    weight_sum = sum(w for _, w, _, _ in active_specs)
    durations = [max(1, round(total_seconds * (w / weight_sum))) for _, w, _, _ in active_specs]

    diff = total_seconds - sum(durations)
    order = sorted(range(count), key=lambda i: (-durations[i], i))
    step = 0
    while diff != 0:
        idx = order[step % count]
        if diff > 0:
            durations[idx] += 1
            diff -= 1
        elif durations[idx] > 1:
            durations[idx] -= 1
            diff += 1
        step += 1

    cursor = 0
    sections: list[dict[str, object]] = []
    for (name, _weight, energy, desc), dur in zip(active_specs, durations):
        end = cursor + dur
        sections.append(
            {
                "section": name,
                "energy": energy,
                "description": desc,
                "start_second": cursor,
                "end_second": end,
            }
        )
        cursor = end
    return tuple(sections)


def _build_arrangement_sections(
    target_duration_seconds: int,
    category: ContentCategory,
    applicable: bool,
    style_targets: tuple[str, ...],
) -> tuple[dict[str, object], ...]:
    if not applicable:
        specs: tuple[tuple[str, float, str, str], ...] = (
            ("intro", 0.15, "low", "Clean room tone with subtle optional bed fade-in to frame the hook."),
            ("build", 0.35, "medium", "Steady narration clarity with light scene-transition foley accents."),
            ("climax", 0.30, "medium-high", "Brief deliberate pause or soft bed swell emphasizing the key insight or turn."),
            ("outro", 0.20, "resolving", "Clean drop back to natural room tone or gentle fade under the closing frame."),
        )
    elif category in _MUSIC_CATEGORIES and target_duration_seconds >= 45:
        style_hint = style_targets[0].lower().replace("_", " ") if style_targets else "original"
        specs = (
            ("intro", 0.10, "low", f"Establish the {style_hint} sonic texture and tonal center with restrained space."),
            ("verse", 0.22, "low-medium", "Present the primary original motif sparsely with clear room for phrasing."),
            ("build", 0.16, "building", "Layer rhythmic pulse or secondary harmonies to lift anticipation."),
            ("chorus", 0.22, "high", "Deliver the main memorable melodic statement with balanced full arrangement."),
            ("climax", 0.18, "peak", "Peak emotional intensity using controlled dynamics and subtle counter-motion."),
            ("outro", 0.12, "resolving", "Strip back layers gradually so the closing cadence resolves cleanly."),
        )
    elif category in _MUSIC_CATEGORIES:
        specs = (
            ("intro", 0.15, "low", "Immediate sonic signature setting mood within the opening seconds."),
            ("build", 0.35, "building", "Introduce core motif and rhythmic groove steadily."),
            ("climax", 0.32, "peak", "Featured melodic payoff with fullest instrumentation."),
            ("outro", 0.18, "resolving", "Clean musical resolution suitable for looping or crisp ending."),
        )
    else:
        # AI_VIDEO_WITH_MUSIC (soundtrack_video)
        specs = (
            ("intro", 0.15, "low", "Subtle underscore entry supporting the opening visual hook."),
            ("build", 0.35, "building", "Gradual textural progression tracking narrative development."),
            ("climax", 0.30, "peak", "Elevated underscore swell aligned with the central visual moment."),
            ("outro", 0.20, "resolving", "Measured release leaving space for closing narration and visual fade."),
        )
    return _allocate_section_spans(target_duration_seconds, specs)


def _scene_energy_level(scene: ScriptScene, index: int, total: int) -> str:
    text = f"{scene.label} {scene.purpose}".lower()
    if any(k in text for k in ("outro", "ending", "resolve", "resolution", "close", "cta")):
        return "resolving"
    if any(k in text for k in ("climax", "peak", "payoff", "reveal", "chorus")):
        return "high"
    if any(k in text for k in ("build", "rising", "escalat", "tension", "turn", "bridge")):
        return "building"
    if any(k in text for k in ("hook", "opening", "intro")):
        return "low"
    if total <= 1:
        return "medium"
    ratio = index / (total - 1)
    if ratio <= 0.18:
        return "low"
    if ratio >= 0.85:
        return "resolving"
    if ratio >= 0.60:
        return "high"
    if ratio >= 0.35:
        return "building"
    return "medium"


def _scene_cue_type(applicable: bool, category: ContentCategory, energy: str) -> str:
    if not applicable:
        if energy in ("low", "resolving"):
            return "ambience_bed"
        if energy == "high":
            return "sound_design_accent"
        return "optional_underscore"
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return {
            "low": "underscore_entry",
            "medium": "underscore_steady",
            "building": "underscore_build",
            "high": "underscore_peak",
            "resolving": "underscore_resolve",
        }.get(energy, "underscore_steady")
    return {
        "low": "intro_bed",
        "medium": "motif_statement",
        "building": "groove_build",
        "high": "featured_peak",
        "resolving": "outro_resolve",
    }.get(energy, "motif_statement")


def _scene_sfx_cue(format_kind: str, energy: str, applicable: bool) -> str:
    if not applicable:
        return {
            "low": "Clean room tone with gentle opening settle; avoid distracting stingers.",
            "medium": "Subtle scene-cut foley reinforcing visual transitions.",
            "building": "Soft rhythmic transition ticks or light air movement building focus.",
            "high": "Single restrained accent sound highlighting the key visual point or turn.",
            "resolving": "Natural room-tone tail fading cleanly beneath the closing visual.",
        }.get(energy, "Light natural foley aligned with on-screen motion.")
    if format_kind == "soundtrack_video":
        return {
            "low": "Soft environmental atmosphere introducing the setting.",
            "medium": "Subtle diegetic foley sitting cleanly under the underscore bed.",
            "building": "Measured air-whoosh or soft percussive transition easing scene pacing.",
            "high": "Controlled impact or swell accent synchronized with the main visual reveal.",
            "resolving": "Ambient decay settling naturally behind the final frame.",
        }.get(energy, "Light diegetic ambience aligned with visual pacing.")
    return {
        "low": "Natural reverberant tail or subtle ambient air opening the track space.",
        "medium": "Minimal organic texture supporting phrasing without masking lead elements.",
        "building": "Soft riser or brushed transition marking the move toward the peak.",
        "high": "Restrained cymbal air or resonant accent framing the melodic climax.",
        "resolving": "Clean acoustic decay tapering smoothly to silence.",
    }.get(energy, "Subtle transition texture supporting arrangement flow.")


def _build_scene_music_cues(
    script_plan: ScriptPlan,
    category: ContentCategory,
    direction: CreativeDirection,
    applicable: bool,
    source_titles: Sequence[str],
) -> tuple[dict[str, object], ...]:
    scenes = script_plan.scenes
    total = len(scenes)
    cues: list[dict[str, object]] = []
    for idx, scene in enumerate(scenes):
        energy = _scene_energy_level(scene, idx, total)
        cue_type = _scene_cue_type(applicable, category, energy)
        existing_cue = (scene.audio_music_cue or "").strip()
        if existing_cue:
            music_cue = scrub_text(existing_cue, source_titles)
        elif not applicable:
            music_cue = f"Optional light bed kept subdued ({energy} focus) behind narration and foley."
        else:
            music_cue = f"Original {cue_type.replace('_', ' ')} matching {energy} energy for '{scene.label}'."
        cues.append(
            {
                "scene_number": scene.scene_number,
                "start_second": scene.start_second,
                "end_second": scene.end_second,
                "cue_type": cue_type,
                "music_cue": music_cue,
                "energy_level": energy,
                "sfx_cue": _scene_sfx_cue(direction.format_kind, energy, applicable),
            }
        )
    return tuple(cues)


def _build_sfx_and_ambience(
    applicable: bool,
    style_targets: tuple[str, ...],
    format_kind: str,
) -> tuple[str, ...]:
    if not applicable:
        if format_kind == "explainer":
            return (
                "consistent quiet studio room tone across all narration segments",
                "subtle non-fatiguing UI ticks or soft page/whoosh foley for diagram transitions",
                "gentle room-decay pauses before key takeaways instead of loud stingers",
            )
        return (
            "layered environmental ambience tailored to each original scene setting",
            "specific diegetic foley accents timed to key character or object actions",
            "smooth crossfaded room-tone beds hiding edit boundaries cleanly",
        )
    seen: list[str] = []
    for st in style_targets:
        for item in _STYLE_SFX_NOTES.get(st, _STYLE_SFX_NOTES[UNSPECIFIED]):
            if item not in seen:
                seen.append(item)
    return tuple(seen)


def _build_voiceover_requirements(
    applicable: bool,
    category: ContentCategory,
    vocal_target: VocalTargetLiteral,
    language_code: str | None,
) -> str:
    lang_label = language_display(language_code)
    review_note = (
        f" Native/fluent {lang_label} speaker review is required before finalizing narration."
        if language_code and language_code != "en"
        else ""
    )
    if not applicable:
        return (
            f"Record clean, intelligible narration/dialogue in {lang_label} using a dry close-mic signal "
            "with minimal room echo (aim for -16 to -14 LUFS loudness after processing). Maintain steady "
            "pacing with short natural pauses for visual comprehension."
            + review_note
            + " "
            + _VOICE_CLONE_GUARD
        )
    if category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return (
            f"Place narration/dialogue in {lang_label} clearly above the underscore bed; carve space "
            "between spoken sentences so musical motifs breathe naturally."
            + review_note
            + " "
            + _VOICE_CLONE_GUARD
        )
    if vocal_target == Vocal.INSTRUMENTAL.value:
        return (
            "No spoken narration required for an instrumental music piece. If adding a brief spoken "
            f"title intro or closing note in {lang_label}, keep it on a separate stem and duck the bed."
            + review_note
            + " "
            + _VOICE_CLONE_GUARD
        )
    return (
        f"Voiceover is optional when primary vocals carry the message ({lang_label}). If spoken "
        "lines are included (e.g., intro/outro or storytelling lines), record them dry on a separate "
        "stem so mixing can prioritize intelligibility."
        + review_note
        + " "
        + _VOICE_CLONE_GUARD
    )


def _build_mixing_considerations(applicable: bool, vocal_target: VocalTargetLiteral) -> tuple[str, ...]:
    notes = list(_MIXING_BASE)
    if not applicable:
        notes.insert(
            2,
            "Apply gentle sidechain ducking (4-6 dB) whenever an optional background bed plays under "
            "voiceover or dialogue so speech stays comfortably foregrounded.",
        )
    elif vocal_target == Vocal.INSTRUMENTAL.value:
        notes.insert(
            2,
            "Keep instrumental lead phrasing dynamically balanced so no harsh upper-mid peaks fatigue "
            "listeners across phones or headphones; duck only if optional spoken lines are added.",
        )
    else:
        notes.insert(
            2,
            "Apply gentle sidechain ducking (3-6 dB on busy backing elements) under lead vocals or "
            "narration to preserve lyric and speech clarity without audible pumping.",
        )
    return tuple(notes)


def build_audio_direction(
    opp: Opportunity,
    direction: CreativeDirection,
    script_plan: ScriptPlan,
) -> AudioDirection:
    """Build a deterministic, taxonomy-grounded ``AudioDirection`` brief for Phase 3D.

    Zero I/O, zero LLM calls, no source-title leaks, and no fabricated vocal or style certainty.
    """
    applicable = opp.category in _APPLICABLE_CATEGORIES
    source_titles = collect_source_titles(opp)

    summary = opp.music_profile_summary
    observed_vocal_counts = _extract_counts(summary, "vocal_counts")
    observed_style_counts = _extract_counts(summary, "style_counts")

    vocal_target: VocalTargetLiteral = (
        _select_vocal_target(observed_vocal_counts) if applicable else Vocal.UNKNOWN.value  # type: ignore[assignment]
    )
    style_targets = _select_style_targets(opp.category, observed_style_counts, direction)
    bpm_min, bpm_max = _bpm_range(applicable, style_targets)
    language_code = script_plan.language_code or direction.language_code or opp.language_code

    mood = scrub_text(_build_mood(direction, style_targets, applicable), source_titles)
    emotional_progression = tuple(
        scrub_text(stage, source_titles)
        for stage in _build_emotional_progression(direction, applicable, opp.category, style_targets)
    )
    genre_direction = scrub_text(
        _build_genre_direction(opp.category, direction, style_targets, applicable),
        source_titles,
    )
    instrumentation = tuple(
        scrub_text(item, source_titles)
        for item in _build_instrumentation(style_targets, language_code, applicable)
    )
    vocal_direction = scrub_text(
        _build_vocal_direction(vocal_target, language_code, applicable, opp.category, observed_vocal_counts),
        source_titles,
    )
    arrangement_sections = _build_arrangement_sections(
        script_plan.target_duration_seconds,
        opp.category,
        applicable,
        style_targets,
    )
    scene_music_cues = _build_scene_music_cues(
        script_plan,
        opp.category,
        direction,
        applicable,
        source_titles,
    )
    sound_effects_and_ambience = tuple(
        scrub_text(item, source_titles)
        for item in _build_sfx_and_ambience(applicable, style_targets, direction.format_kind)
    )
    voiceover_requirements = scrub_text(
        _build_voiceover_requirements(applicable, opp.category, vocal_target, language_code),
        source_titles,
    )
    mixing_considerations = _build_mixing_considerations(applicable, vocal_target)

    return AudioDirection(
        applicable=applicable,
        vocal_target=vocal_target,
        style_targets=style_targets,
        observed_vocal_counts=observed_vocal_counts,
        observed_style_counts=observed_style_counts,
        mood=mood,
        emotional_progression=emotional_progression,
        genre_direction=genre_direction,
        tempo_bpm_min=bpm_min,
        tempo_bpm_max=bpm_max,
        instrumentation=instrumentation,
        vocal_direction=vocal_direction,
        arrangement_sections=arrangement_sections,
        scene_music_cues=scene_music_cues,
        sound_effects_and_ambience=sound_effects_and_ambience,
        voiceover_requirements=voiceover_requirements,
        mixing_considerations=mixing_considerations,
        rights_note=_RIGHTS_NOTE,
        music_rules_version=MUSIC_RULES_VERSION,
        template_version=AUDIO_ENGINE_VERSION,
    )
