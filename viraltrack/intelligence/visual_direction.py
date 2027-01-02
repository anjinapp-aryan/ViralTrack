"""Deterministic Visual Direction & Storyboard Engine for Phase 3D.

Produces a platform-neutral, vendor-neutral `VisualDirection` storyboard with one
`VisualSceneDirection` per scene in `ScriptPlan.scenes`, preserving `scene_number` and
`duration_seconds` verbatim. Pure, deterministic, zero I/O, zero LLM calls, and zero
external dependencies (stdlib + internal `viraltrack.intelligence.*`).

Invariants:
- Never copies, downloads, caches, or hotlinks source thumbnails or visual frames.
- Never embeds source titles, creator names, transcripts, or restricted metric terminology.
- Adapts composition, framing, and safe-zone guidance genuinely to 16:9, 9:16, or 1:1.
- Notes complex-script shaping verification for Indic scripts (kn, hi, ta, te, ml, bn, mr, gu, pa)
  and never asserts native-quality rendering.
"""

from __future__ import annotations

from collections.abc import Sequence

from viraltrack.intelligence.creative_models import (
    PROHIBITED_PROSE_PATTERN,
    VISUAL_ENGINE_VERSION,
    AspectRatio,
    AudioDirection,
    ContentFormatKind,
    CreativeDirection,
    ScriptPlan,
    ScriptScene,
    VisualDirection,
    VisualSceneDirection,
    collect_source_titles,
    deterministic_id,
    language_display,
    resolve_aspect_ratio,
    scrub_text,
    theme_terms,
)
from viraltrack.intelligence.opportunities import Opportunity

# Indic language codes that require complex-script shaping verification (ligatures, vowel signs, conjuncts).
_INDIC_SCRIPTS: dict[str, str] = {
    "kn": "Kannada",
    "hi": "Devanagari (Hindi)",
    "ta": "Tamil",
    "te": "Telugu",
    "ml": "Malayalam",
    "bn": "Bengali",
    "mr": "Devanagari (Marathi)",
    "gu": "Gujarati",
    "pa": "Gurmukhi (Punjabi)",
}

# Right-to-left scripts that also require bidirectional layout and ligature verification.
_RTL_SCRIPTS: dict[str, str] = {
    "ar": "Arabic",
    "ur": "Urdu",
}

# Canonical vendor-neutral asset ordering for deterministic Phase 4 aggregation.
_ASSET_ORDER: tuple[str, ...] = (
    "title_card",
    "keyframe_image",
    "motion_clip",
    "background_plate",
    "diagram_svg",
    "audio_reactive_graphic",
    "caption_overlay",
)

# Style profiles tailored strictly by ContentFormatKind.
_STYLE_PROFILES: dict[ContentFormatKind, dict[str, str]] = {
    "explainer": {
        "style": (
            "Clean stylized motion graphics combining crisp vector diagrams, geometric iconography, "
            "layered paper-like depth, and restrained editorial textures."
        ),
        "motion": (
            "Stylized motion graphics with eased vector reveals, progressive callout highlights, "
            "animated connector paths, and measured kinetic typography."
        ),
        "identity": (
            "Establish an original flat-meets-tactile graphic system using consistent stroke weights, "
            "corner radii, and a dedicated grid so diagrams stay immediately legible."
        ),
        "consistency": (
            "No recurring realistic persona is required. If a stylized guide figure or mascot appears, "
            "lock its silhouette, palette swatches, line weight, and proportion sheet before scene generation."
        ),
        "lighting_base": "Even studio-grade graphic illumination with soft contact shadows",
    },
    "story_animation": {
        "style": (
            "Original stylized 2D/2.5D or painterly animation with distinct world silhouettes, "
            "expressive staging, and layered foreground-to-background depth."
        ),
        "motion": (
            "Character and environment animation using clear key poses, subtle secondary motion "
            "(cloth, foliage, dust motes), and multi-plane parallax depth."
        ),
        "identity": (
            "Develop an original illustrated aesthetic with cohesive brushwork, bespoke prop designs, "
            "and recognizable architectural motifs unrelated to existing franchises."
        ),
        "consistency": (
            "Maintain a written character bible and turnaround reference sheets for every recurring "
            "original character (silhouette, wardrobe palette, proportions, expression range) across all scenes."
        ),
        "lighting_base": "Story-motivated directional lighting with gentle atmospheric haze",
    },
    "music_audio": {
        "style": (
            "Audio-led minimalist visual visualizer pairing subtle abstract textures, geometric waveforms, "
            "and tasteful ambient motion designed to support uninterrupted listening."
        ),
        "motion": (
            "Audio-reactive abstract visuals with gentle rhythmic pulse shaders, smooth frequency-driven "
            "contour motion, slow ambient particle drift, and optional synchronized lyric reveals."
        ),
        "identity": (
            "Build a restrained original emblem or abstract horizon motif that stays visually coherent "
            "for the full track duration without distracting from the audio."
        ),
        "consistency": (
            "Keep the central geometric motif, surface grain, and typography scale consistent across "
            "all sections so section changes register through subtle color and motion shifts rather than abrupt restyling."
        ),
        "lighting_base": "Ambient backlit glow with controlled high-contrast accents",
    },
    "music_video": {
        "style": (
            "Original narrative cinematography with cohesive lens language, expressive color separation, "
            "and intentional visual rhythm aligned to musical phrasing."
        ),
        "motion": (
            "Narrative cinematography driven by controlled camera moves, rhythmic cut phrasing on musical "
            "boundaries, atmospheric motion cues, and selective depth-of-field pulls."
        ),
        "identity": (
            "Anchor every sequence in a distinct original visual world—custom wardrobe concepts, "
            "invented locations, and cohesive texture treatments—without referencing existing music videos."
        ),
        "consistency": (
            "Lock a visual reference sheet for recurring original subjects, garments, lighting ratios, "
            "and core locations before generating individual shots so continuity holds across edits."
        ),
        "lighting_base": "Cinematic motivated key lighting with sculpted rim separation",
    },
    "soundtrack_video": {
        "style": (
            "Visual-first narrative cinematography supported by an original soundtrack, blending "
            "atmospheric environments with purposeful story beats."
        ),
        "motion": (
            "Measured narrative cinematography with smooth environmental motion, layered depth cues, "
            "and edit pacing synchronized to key soundtrack transitions."
        ),
        "identity": (
            "Use a unified original visual language—consistent lens perspective, texture density, "
            "and environmental scale—distinct from any existing film, channel, or creator identity."
        ),
        "consistency": (
            "Keep recurring original subjects, props, and spatial geography documented in a compact "
            "continuity sheet so framing shifts preserve screen direction and visual logic."
        ),
        "lighting_base": "Naturalistic cinematic lighting with balanced mid-tone contrast",
    },
    "general_video": {
        "style": (
            "Cohesive editorial visual style blending crisp illustrative frames, understated graphic "
            "overlays, and uncluttered staging for immediate viewer comprehension."
        ),
        "motion": (
            "Clean editorial motion design with gentle parallax drift, paced graphic reveals, "
            "and restrained transition accents matched to narration rhythm."
        ),
        "identity": (
            "Define an original palette, graphic frame style, and spacing system unique to this "
            "production rather than mirroring templates from existing channels."
        ),
        "consistency": (
            "Document recurring visual motifs, icon style, and any original presenter/character "
            "appearance before asset production so shots cut together cleanly."
        ),
        "lighting_base": "Balanced soft-key illumination with clean figure-ground separation",
    },
}

# Aspect-ratio composition rules genuinely tailored to each frame geometry.
_ASPECT_RATIO_FRAMING: dict[AspectRatio, dict[str, str]] = {
    "9:16": {
        "overview": (
            "Vertical 9:16 framing designed for mobile viewing: stack focal elements vertically along "
            "the center column and reserve dedicated safe zones for platform UI chrome."
        ),
        "safe_zones": (
            "Keep essential subjects, titles, and captions clear of the top 12% status/header area, "
            "the bottom 20% description/progress overlay band, and the right 14% edge control rail."
        ),
        "focal_placement": (
            "Place primary subject eyes or focal graphics in the upper-middle third (30%-55% from top), "
            "with lower-middle space reserved for brief, readable caption blocks."
        ),
        "graphic_placement": (
            "Use vertical card stacks and single-column comparisons rather than wide side-by-side layouts."
        ),
    },
    "16:9": {
        "overview": (
            "Widescreen 16:9 framing using rule-of-thirds horizontal staging, clear foreground/midground/"
            "background depth layers, and intentional negative space."
        ),
        "safe_zones": (
            "Apply a 5% action-safe margin and 10% title-safe margin on all edges; keep bottom-center "
            "caption strips unobstructed from primary visual detail."
        ),
        "focal_placement": (
            "Anchor primary subjects near the left or right vertical rule-of-thirds intersection, "
            "balancing visual weight with contextual scenery or clean negative space on the opposite side."
        ),
        "graphic_placement": (
            "Stage side-by-side comparisons, lower-third callouts, and horizontal progression diagrams "
            "across the full widescreen axis."
        ),
    },
    "1:1": {
        "overview": (
            "Square 1:1 framing built on centered, balanced composition with compact headroom and "
            "symmetrical or radial focal hierarchy."
        ),
        "safe_zones": (
            "Maintain an 8% outer padding buffer on all four sides so thumbnails, square feeds, "
            "and rounded card crops never trim critical visuals or text."
        ),
        "focal_placement": (
            "Center the primary focal anchor with tight surrounding negative space; avoid wide horizontal "
            "sprawl that compresses detail at smaller viewport sizes."
        ),
        "graphic_placement": (
            "Arrange diagrams in centered grids, concentric layouts, or top-and-bottom balanced halves."
        ),
    },
}

# Coherent mood-family color progressions across (opening, development, peak, resolution).
_COLOR_ARCS: dict[str, tuple[str, str, str, str]] = {
    "warm": (
        "Soft ivory, warm sand, and muted terracotta opening accents",
        "Amber ochre, burnished copper, and balanced warm charcoal shadows",
        "Rich saffron gold and sunlit coral highlights against deep espresso contrast",
        "Calm honeyed beige, soft rose dusk, and grounded warm slate resolution",
    ),
    "cool": (
        "Crisp mist gray, pale cerulean, and slate blue opening tones",
        "Layered teal, steel blue, and cool graphite structural mid-tones",
        "Luminous cyan accents balanced by deep indigo shadow planes",
        "Muted sea-glass blue, soft silver, and tranquil navy closing tones",
    ),
    "dramatic": (
        "Low-key obsidian, cool pewter, and restrained muted crimson opening accents",
        "Charcoal slate, desaturated teal shadows, and directional tungsten highlights",
        "High-contrast midnight blue against crisp warm amber focal rim tones",
        "Softened smoke gray, muted steel, and faint dawn gold release",
    ),
    "energetic": (
        "Clean chalk white, bright sky tint, and crisp cobalt opening anchors",
        "Vibrant teal, warm marigold, and high-clarity charcoal grounding",
        "Bold vermilion and electric cyan complementary contrast peaks",
        "Balanced off-white, softened cobalt, and calm amber wrap-up",
    ),
    "calm": (
        "Airy linen white, sage mist, and pale stone opening palette",
        "Soft eucalyptus green, muted clay, and warm taupe mid-tones",
        "Gentle sunlit moss and pale apricot glow with soft shadow depth",
        "Quiet parchment, dusty sage, and serene slate-gray resolution",
    ),
    "mystical": (
        "Deep twilight plum, muted silver, and soft dusty lavender opening",
        "Layered midnight teal, antique gold trim, and smoky violet mid-tones",
        "Radiant moonlight pearl and luminous teal-gold focal accents",
        "Fading indigo dusk, muted heather, and calm obsidian closure",
    ),
    "neutral": (
        "Clean off-white, graphite, and muted steel-blue opening anchors",
        "Balanced cool gray, warm taupe, and disciplined teal accent blocks",
        "High-clarity navy focal planes paired with warm amber highlight accents",
        "Restrained slate, soft alabaster, and cohesive neutral closing frame",
    ),
}

# Arc-aligned lighting descriptors (opening, development, peak, resolution).
_LIGHTING_ARC: tuple[str, str, str, str] = (
    "soft inviting contrast establishing spatial depth and focal clarity",
    "focused mid-range contrast guiding attention smoothly toward the primary subject",
    "heightened tonal separation and deliberate rim accents marking the narrative peak",
    "calm diffused balance easing tension into a clean closing silhouette",
)

# Format-specific shot-type pools chosen to ensure natural variety across scenes.
_SHOT_POOLS: dict[ContentFormatKind, tuple[str, ...]] = {
    "explainer": (
        "Establishing graphic overview",
        "Split-screen diagram",
        "Detail insert",
        "Isometric cutaway view",
        "Medium focal callout",
        "Annotated timeline layout",
        "Close-up visual metaphor",
        "Summary card composition",
    ),
    "story_animation": (
        "Establishing wide",
        "Medium close-up",
        "Over-the-shoulder",
        "Detail insert",
        "Dynamic medium wide",
        "Low-angle heroic frame",
        "Two-shot staging",
        "Pull-back wide finale",
    ),
    "music_audio": (
        "Symmetrical wide canvas",
        "Abstract macro texture",
        "Centered waveform tableau",
        "Layered horizon vista",
        "Minimalist geometric close-up",
        "Ambient particle wide",
        "Atmospheric fade-out plate",
    ),
    "music_video": (
        "Establishing wide",
        "Medium close-up",
        "Tracking medium shot",
        "Detail insert",
        "Over-the-shoulder",
        "Silhouette wide frame",
        "Tight emotional close-up",
        "Atmospheric wide resolve",
    ),
    "soundtrack_video": (
        "Establishing wide",
        "Medium narrative shot",
        "Over-the-shoulder",
        "Detail insert",
        "Environmental wide",
        "Medium close-up",
        "Layered depth medium",
        "Closing wide vista",
    ),
    "general_video": (
        "Establishing wide",
        "Medium close-up",
        "Detail insert",
        "Split-screen diagram",
        "Over-the-shoulder",
        "Clean focal medium",
        "Balanced wide resolve",
    ),
}

# Allowed camera movements (matches spec vocabulary).
_CAMERA_MOVEMENTS_BY_FORMAT: dict[ContentFormatKind, tuple[str, ...]] = {
    "explainer": (
        "locked-off graphic reveal",
        "static",
        "slow push-in",
        "gentle pan",
        "subtle pull-back",
    ),
    "story_animation": (
        "slow push-in",
        "smooth track",
        "gentle pan",
        "static",
        "subtle pull-back",
    ),
    "music_audio": (
        "static",
        "slow push-in",
        "gentle pan",
        "subtle pull-back",
        "locked-off graphic reveal",
    ),
    "music_video": (
        "smooth track",
        "slow push-in",
        "gentle pan",
        "subtle pull-back",
        "static",
    ),
    "soundtrack_video": (
        "gentle pan",
        "smooth track",
        "slow push-in",
        "subtle pull-back",
        "static",
    ),
    "general_video": (
        "static",
        "slow push-in",
        "gentle pan",
        "locked-off graphic reveal",
        "subtle pull-back",
        "smooth track",
    ),
}

# Vendor-neutral asset specifications for Phase 4 handoff.
_ASSET_SPEC_TEMPLATES: dict[str, str] = {
    "title_card": (
        "Editable vector/layered title card template in {aspect_ratio}; clean title-safe layout "
        "using licensed typography. Format: {format_kind}. {script_note}"
    ),
    "keyframe_image": (
        "Original high-resolution still keyframe in {aspect_ratio} matching the locked style guide "
        "and color script; no copied compositions, logos, or existing character likenesses. "
        "Format: {format_kind}."
    ),
    "motion_clip": (
        "Original animated or generated motion sequence in {aspect_ratio} driven by scene keyframes "
        "and smooth camera pacing; keep motion coherent and artifact-free. Format: {format_kind}."
    ),
    "background_plate": (
        "Clean original background plate in {aspect_ratio} with low visual clutter inside caption "
        "and title safe zones. Format: {format_kind}."
    ),
    "diagram_svg": (
        "Scalable vendor-neutral vector diagram (SVG/layered vector) sized for {aspect_ratio} with "
        "editable labels and consistent stroke weights. Format: {format_kind}. {script_note}"
    ),
    "audio_reactive_graphic": (
        "Loopable audio-reactive visual layer in {aspect_ratio} responding cleanly to rhythm and "
        "dynamics from the approved audio mix; minimal visual strobing. Format: {format_kind}."
    ),
    "caption_overlay": (
        "Timed subtitle/caption overlay track (SRT/VTT or editable text layer) sized for "
        "{aspect_ratio} safe zones with high contrast backing. {script_note}"
    ),
}


def _safe_prose(text: str, source_titles: Sequence[str]) -> str:
    """Scrub source titles and ensure no prohibited guard words enter generated prose."""
    cleaned = scrub_text(text, source_titles)
    cleaned = PROHIBITED_PROSE_PATTERN.sub("notable", cleaned)
    return " ".join(cleaned.split())


def _safe_themes(opp: Opportunity, source_titles: Sequence[str], limit: int = 4) -> tuple[str, ...]:
    """Return high-level metadata theme words filtered against source titles and guard terms."""
    out: list[str] = []
    lower_titles = {t.lower() for t in source_titles if t}
    for raw in theme_terms(opp, limit=limit * 2):
        term = scrub_text(raw, source_titles).strip()
        if not term:
            continue
        if term.lower() in lower_titles:
            continue
        if PROHIBITED_PROSE_PATTERN.search(term):
            continue
        if term not in out:
            out.append(term)
        if len(out) >= limit:
            break
    return tuple(out)


def _select_mood_family(direction: CreativeDirection) -> str:
    """Map direction mood/tone/genre deterministically onto a coherent color-arc family."""
    blob = f"{direction.mood} {direction.tone} {direction.genre}".lower()
    if any(k in blob for k in ("calm", "peace", "serene", "gentle", "soothing", "ambient", "meditat", "soft", "quiet")):
        return "calm"
    if any(k in blob for k in ("mystic", "dream", "fantasy", "cosmic", "ethereal", "myth", "wonder", "magical", "night")):
        return "mystical"
    if any(k in blob for k in ("dramat", "tense", "dark", "intense", "suspense", "moody", "noir", "mystery", "horror")):
        return "dramatic"
    if any(k in blob for k in ("energ", "upbeat", "bold", "dynamic", "playful", "bright", "vibrant", "excit", "fun")):
        return "energetic"
    if any(k in blob for k in ("warm", "nostalg", "hopeful", "heart", "cozy", "emotional", "inspiring", "story")):
        return "warm"
    if any(k in blob for k in ("analyt", "clear", "cool", "tech", "science", "modern", "minimal", "curious", "explain")):
        return "cool"
    return "neutral"


def _arc_stage(index: int, total: int) -> int:
    """Map scene index into 0=opening, 1=development, 2=peak, 3=resolution."""
    if total <= 1 or index == 0:
        return 0
    if index == total - 1:
        return 3
    ratio = index / max(1, total - 1)
    if ratio < 0.55:
        return 1
    return 2


def _script_shaping_note(language_code: str | None) -> str:
    """Return honest script-rendering verification note without claiming native-quality output."""
    if not language_code:
        return (
            "Target language is unspecified. Confirm typography, font licensing, and line breaks "
            "before finalizing rendered text or captions."
        )
    lang_name = language_display(language_code)
    code = language_code.lower().strip()
    if code in _INDIC_SCRIPTS:
        script_name = _INDIC_SCRIPTS[code]
        return (
            f"Verify {script_name} complex-script shaping (ligatures, vowel signs, conjuncts, and "
            f"line breaks) using a licensed font with full OpenType support for {lang_name} ({code}); "
            "do not rely on unverified automated text rendering or assume native-quality phrasing."
        )
    if code in _RTL_SCRIPTS:
        script_name = _RTL_SCRIPTS[code]
        return (
            f"Verify {script_name} right-to-left bidirectional layout, glyph shaping, and punctuation "
            f"order with a licensed font for {lang_name} ({code}); human review is required before rendering "
            "and native-quality phrasing is not asserted."
        )
    return (
        f"Prepare editable text/caption layers for {lang_name} ({code}) using a properly licensed font; "
        "review phrasing, spelling, and pacing with a fluent reader before rendering "
        "(native-quality text rendering is not guaranteed)."
    )


def _pick_shot_type(
    format_kind: ContentFormatKind,
    index: int,
    total: int,
    prev_shot: str | None,
) -> str:
    """Select a varied, arc-appropriate shot type without consecutive duplicates when possible."""
    pool = _SHOT_POOLS[format_kind]
    if total <= 1 or index == 0:
        choice = pool[0]
    elif index == total - 1:
        choice = pool[-1]
    else:
        inner = pool[1:-1] if len(pool) > 2 else pool
        choice = inner[(index - 1) % len(inner)]
        if choice == prev_shot and len(inner) > 1:
            choice = inner[index % len(inner)]
    if choice == prev_shot and len(pool) > 1:
        for candidate in pool:
            if candidate != prev_shot:
                return candidate
    return choice


def _pick_camera_movement(
    format_kind: ContentFormatKind,
    shot_type: str,
    index: int,
    total: int,
    prev_move: str | None,
) -> str:
    """Select a restrained camera movement coherent with format, shot type, and arc."""
    shot_lower = shot_type.lower()
    if any(k in shot_lower for k in ("diagram", "card", "timeline", "layout")):
        preferred = "locked-off graphic reveal" if prev_move != "locked-off graphic reveal" else "static"
        return preferred
    if index == total - 1 and total > 1:
        return "subtle pull-back" if prev_move != "subtle pull-back" else "static"
    moves = _CAMERA_MOVEMENTS_BY_FORMAT[format_kind]
    candidate = moves[index % len(moves)]
    if candidate == prev_move and len(moves) > 1:
        candidate = moves[(index + 1) % len(moves)]
    return candidate


def _compose_framing(
    aspect_ratio: AspectRatio,
    shot_type: str,
    stage: int,
    format_kind: ContentFormatKind,
) -> str:
    """Generate genuine aspect-ratio-aware composition and framing instructions."""
    rules = _ASPECT_RATIO_FRAMING[aspect_ratio]
    is_graphic = any(k in shot_type.lower() for k in ("diagram", "card", "timeline", "layout"))
    placement = rules["graphic_placement"] if (is_graphic or format_kind == "explainer") else rules["focal_placement"]
    depth_note = (
        "Leave generous breathing room around the focal anchor for orientation."
        if stage == 0
        else "Keep secondary visual layers softer in contrast so the main cue reads in under two seconds."
        if stage in (1, 2)
        else "Simplify visual density to guide the eye smoothly to the closing frame or title space."
    )
    return f"{aspect_ratio} — {placement} {rules['safe_zones']} {depth_note}"


def _scene_asset_types(
    format_kind: ContentFormatKind,
    index: int,
    total: int,
    scene: ScriptScene,
    has_text: bool,
) -> tuple[str, ...]:
    """Select vendor-neutral asset types needed for this scene."""
    is_first = index == 0
    is_last = index == total - 1 and total > 1
    assets: list[str] = []

    if format_kind == "explainer":
        if is_first or is_last:
            assets.append("title_card")
        assets.append("diagram_svg")
        assets.append("background_plate")
        if not is_first and not is_last:
            assets.append("motion_clip" if index % 2 == 1 else "keyframe_image")
        if has_text or scene.voiceover.strip() or scene.dialogue:
            assets.append("caption_overlay")
    elif format_kind == "story_animation":
        if is_first or is_last:
            assets.append("title_card")
        assets.extend(["keyframe_image", "motion_clip", "background_plate"])
        if has_text or scene.voiceover.strip() or scene.dialogue:
            assets.append("caption_overlay")
    elif format_kind == "music_audio":
        if is_first or is_last:
            assets.append("title_card")
        assets.append("audio_reactive_graphic")
        assets.append("background_plate")
        if _arc_stage(index, total) == 2:
            assets.append("motion_clip")
        if has_text or scene.voiceover.strip() or scene.dialogue:
            assets.append("caption_overlay")
    elif format_kind in ("music_video", "soundtrack_video"):
        if is_first or is_last:
            assets.append("title_card")
        assets.extend(["keyframe_image", "motion_clip", "background_plate"])
        if has_text or scene.dialogue or (scene.voiceover.strip() and format_kind == "soundtrack_video"):
            assets.append("caption_overlay")
    else:
        if is_first or is_last:
            assets.append("title_card")
        assets.extend(["keyframe_image", "background_plate"])
        if not is_first:
            assets.append("motion_clip")
        if has_text or scene.voiceover.strip() or scene.dialogue:
            assets.append("caption_overlay")

    # Preserve order while deduplicating.
    deduped: list[str] = []
    for a in assets:
        if a not in deduped:
            deduped.append(a)
    return tuple(deduped)


def _match_audio_sync_cue(
    scene: ScriptScene,
    index: int,
    total_scenes: int,
    audio_direction: AudioDirection,
    source_titles: Sequence[str],
) -> str:
    """Align scene audio sync guidance directly with audio_direction.scene_music_cues when present."""
    matched: dict[str, object] | None = None
    cues = audio_direction.scene_music_cues
    for cue in cues:
        if isinstance(cue, dict) and cue.get("scene_number") == scene.scene_number:
            matched = cue
            break
    if matched is None and cues and len(cues) == total_scenes and isinstance(cues[index], dict):
        matched = cues[index]

    if matched is not None:
        parts: list[str] = []
        section = matched.get("section") or matched.get("arrangement_section")
        if section:
            parts.append(f"Section: {section}")
        energy = matched.get("energy") or matched.get("dynamic") or matched.get("intensity")
        if energy:
            parts.append(f"Energy: {energy}")
        cue_text = (
            matched.get("cue")
            or matched.get("music_cue")
            or matched.get("description")
            or matched.get("sync_note")
            or matched.get("note")
            or matched.get("notes")
        )
        if cue_text:
            parts.append(str(cue_text))
        transition_cue = matched.get("transition") or matched.get("transition_cue")
        if transition_cue and str(transition_cue) not in str(cue_text or ""):
            parts.append(f"Transition cue: {transition_cue}")
        if parts:
            return _safe_prose(
                f"Sync visual beats ({scene.start_second}s-{scene.end_second}s) to audio cue — "
                + "; ".join(p.rstrip(".") for p in parts)
                + ".",
                source_titles,
            )

    if scene.audio_music_cue and scene.audio_music_cue.strip():
        return _safe_prose(
            f"Align motion and cuts ({scene.start_second}s-{scene.end_second}s) with script audio cue: "
            f"{scene.audio_music_cue.strip()}",
            source_titles,
        )
    if audio_direction.applicable:
        return _safe_prose(
            f"Align visual cuts ({scene.start_second}s-{scene.end_second}s) to phrase boundaries "
            f"of the {audio_direction.mood} {audio_direction.genre_direction} bed.",
            source_titles,
        )
    return _safe_prose(
        f"Sync visual reveals ({scene.start_second}s-{scene.end_second}s) cleanly to voiceover cadence "
        "and subtle room ambience.",
        source_titles,
    )


def _scene_text_or_captions(
    scene: ScriptScene,
    index: int,
    total: int,
    language_code: str | None,
    format_kind: ContentFormatKind,
    source_titles: Sequence[str],
) -> str:
    """Build language-aware on-screen text and caption guidance without asserting native rendering."""
    lang_label = language_display(language_code)
    code_norm = (language_code or "").lower().strip()
    script_check = ""
    if code_norm in _INDIC_SCRIPTS:
        script_check = (
            f" Verify {_INDIC_SCRIPTS[code_norm]} complex-script shaping (ligatures, vowel marks, "
            "conjuncts) in an OpenType-capable licensed font before burning text."
        )
    elif code_norm in _RTL_SCRIPTS:
        script_check = (
            f" Verify {_RTL_SCRIPTS[code_norm]} right-to-left layout and shaping in a licensed font "
            "before rendering."
        )
    elif language_code:
        script_check = " Review wording with a fluent reader; native-quality rendering is not assured."

    if index == 0:
        base = (
            f"Brief original title card and optional opening cue in {lang_label} "
            "(keep to 3-5 readable words inside title-safe bounds)."
        )
    elif index == total - 1 and total > 1:
        base = (
            f"Optional closing end-card text in {lang_label}; leave quiet space for platform end elements "
            "if published on video platforms."
        )
    elif format_kind == "explainer":
        base = (
            f"Short diagram labels (max 2-4 words each) plus timed {lang_label} captions aligned to narration; "
            "avoid dense paragraphs on screen."
        )
    elif format_kind == "music_audio":
        base = (
            f"Optional subtle {lang_label} section label or synchronized original lyric line "
            "with high figure-ground contrast."
        )
    elif scene.voiceover.strip() or scene.dialogue:
        base = (
            f"Timed {lang_label} captions (max 2 short lines) positioned inside safe margins "
            "with high-contrast backing."
        )
    else:
        base = f"No mandatory on-screen text; reserve clean safe-zone space if {lang_label} captions are added."

    return _safe_prose(base + script_check, source_titles)


def _scene_animation_note(
    format_kind: ContentFormatKind,
    style_motion: str,
    stage: int,
    scene: ScriptScene,
    source_titles: Sequence[str],
) -> str:
    """Tailor motion/animation instructions to format_kind and story arc stage."""
    pacing_by_stage = (
        "Establish motion gently in the first seconds so the frame reads clearly.",
        "Build rhythmic progression step-by-step without visual clutter.",
        "Peak visual energy cleanly using deliberate motion contrast rather than abrupt strobing.",
        "Ease motion back toward stillness so the ending holds cleanly.",
    )
    beat_note = f" Match duration pacing ({scene.duration_seconds}s)."
    return _safe_prose(f"{style_motion} {pacing_by_stage[stage]}{beat_note}", source_titles)


def _build_scene_direction(
    index: int,
    total: int,
    scene: ScriptScene,
    opp: Opportunity,
    direction: CreativeDirection,
    audio_direction: AudioDirection,
    aspect_ratio: AspectRatio,
    mood_family: str,
    themes: tuple[str, ...],
    source_titles: Sequence[str],
    prev_shot: str | None,
    prev_move: str | None,
) -> VisualSceneDirection:
    """Create one complete, deterministic VisualSceneDirection matching a ScriptScene verbatim."""
    format_kind = direction.format_kind
    profile = _STYLE_PROFILES[format_kind]
    stage = _arc_stage(index, total)
    color_arc = _COLOR_ARCS[mood_family]

    shot_type = _pick_shot_type(format_kind, index, total, prev_shot)
    camera_movement = _pick_camera_movement(format_kind, shot_type, index, total, prev_move)

    theme_hint = (
        f"touching abstractly on {', '.join(themes[:2])}"
        if themes
        else "grounded in the original premise"
    )
    purpose_clean = _safe_prose(scene.purpose or scene.label, source_titles)
    label_clean = _safe_prose(scene.label or f"Scene {scene.scene_number}", source_titles)

    if format_kind == "explainer":
        visual_description = _safe_prose(
            f"Stylized motion-graphic scene for '{label_clean}' ({purpose_clean}), {theme_hint}. "
            "Use clean original vector metaphors, progressive visual layering, and uncluttered negative space.",
            source_titles,
        )
        subject_and_action = _safe_prose(
            f"Primary geometric diagram or original icon cluster illustrates {purpose_clean.lower()}; "
            "secondary callout connectors animate in sequentially to clarify one concept at a time.",
            source_titles,
        )
    elif format_kind == "story_animation":
        visual_description = _safe_prose(
            f"Original animated storyboard frame for '{label_clean}' ({purpose_clean}), {theme_hint}. "
            "Stage expressive silhouettes and atmospheric background layers unique to this story world.",
            source_titles,
        )
        subject_and_action = _safe_prose(
            f"Original animated subject executes a clear, readable beat supporting {purpose_clean.lower()} "
            "while subtle environmental motion reinforces mood and spatial depth.",
            source_titles,
        )
    elif format_kind == "music_audio":
        visual_description = _safe_prose(
            f"Audio-first visualizer sequence for '{label_clean}' ({purpose_clean}), {theme_hint}. "
            "Pair abstract textures with restrained geometric response to musical phrasing.",
            source_titles,
        )
        subject_and_action = _safe_prose(
            f"Centered original abstract motif pulses smoothly with the track's {audio_direction.mood} character "
            "while ambient grain and subtle light contours evolve across the section.",
            source_titles,
        )
    elif format_kind in ("music_video", "soundtrack_video"):
        visual_description = _safe_prose(
            f"Original cinematic sequence for '{label_clean}' ({purpose_clean}), {theme_hint}. "
            "Balance atmospheric world-building with clear visual phrasing linked to the soundtrack.",
            source_titles,
        )
        subject_and_action = _safe_prose(
            f"Original on-screen subject or environmental focal point advances {purpose_clean.lower()} "
            "through purposeful posture, gaze, or kinetic environmental cues.",
            source_titles,
        )
    else:
        visual_description = _safe_prose(
            f"Clean editorial visual scene for '{label_clean}' ({purpose_clean}), {theme_hint}. "
            "Present one unmistakable visual idea per frame with balanced spacing.",
            source_titles,
        )
        subject_and_action = _safe_prose(
            f"Primary original visual subject or motif communicates {purpose_clean.lower()} "
            "supported by subtle parallax motion and clean background separation.",
            source_titles,
        )

    composition = _compose_framing(aspect_ratio, shot_type, stage, format_kind)
    lighting = _safe_prose(
        f"{profile['lighting_base']}; {_LIGHTING_ARC[stage]} ({direction.mood} mood).",
        source_titles,
    )
    palette = _safe_prose(color_arc[stage], source_titles)
    motion = _scene_animation_note(format_kind, profile["motion"], stage, scene, source_titles)

    raw_transition = (scene.transition or "").strip()
    if raw_transition:
        transition_to_next = _safe_prose(raw_transition, source_titles)
    elif index == total - 1:
        transition_to_next = "gentle fade to neutral end plate"
    else:
        transition_to_next = "clean cut on beat"

    has_text = bool(format_kind in ("explainer", "music_audio") or index in (0, max(0, total - 1)))
    required_assets = _scene_asset_types(format_kind, index, total, scene, has_text)
    text_or_captions = _scene_text_or_captions(
        scene, index, total, opp.language_code, format_kind, source_titles
    )
    audio_sync = _match_audio_sync_cue(scene, index, total, audio_direction, source_titles)

    return VisualSceneDirection(
        scene_number=scene.scene_number,
        duration_seconds=scene.duration_seconds,
        purpose=purpose_clean,
        visual_description=visual_description,
        shot_type=shot_type,
        camera_movement=camera_movement,
        subject_and_action=subject_and_action,
        composition_and_framing=composition,
        lighting_and_atmosphere=lighting,
        color_palette=palette,
        animation_or_motion=motion,
        transition_to_next=transition_to_next,
        required_asset_types=required_assets,
        text_or_captions=text_or_captions,
        audio_sync_cue=audio_sync,
    )


def _aggregate_asset_requirements(
    scenes: tuple[VisualSceneDirection, ...],
    direction: CreativeDirection,
    aspect_ratio: AspectRatio,
    language_code: str | None,
    source_titles: Sequence[str],
) -> tuple[dict[str, object], ...]:
    """Aggregate vendor-neutral Phase 4 asset requirements deterministically across scenes."""
    grouped: dict[str, list[int]] = {}
    for scene in scenes:
        for asset_type in scene.required_asset_types:
            grouped.setdefault(asset_type, []).append(scene.scene_number)

    ordered_types: list[str] = [a for a in _ASSET_ORDER if a in grouped]
    for extra in sorted(grouped):
        if extra not in ordered_types:
            ordered_types.append(extra)

    script_note = _script_shaping_note(language_code)
    results: list[dict[str, object]] = []
    for asset_type in ordered_types:
        scene_nums = sorted(set(grouped[asset_type]))
        spec_tpl = _ASSET_SPEC_TEMPLATES.get(
            asset_type,
            "Original vendor-neutral production asset ({asset_type}) in {aspect_ratio} for {format_kind}.",
        )
        spec = _safe_prose(
            spec_tpl.format(
                asset_type=asset_type,
                aspect_ratio=aspect_ratio,
                format_kind=direction.format_kind,
                script_note=script_note,
            ),
            source_titles,
        )
        results.append(
            {
                "asset_id": deterministic_id("asset", direction.direction_id, asset_type, aspect_ratio),
                "asset_type": asset_type,
                "scene_numbers": scene_nums,
                "quantity": len(scene_nums),
                "aspect_ratio": aspect_ratio,
                "specification": spec,
                "license_check_required": True,
            }
        )
    return tuple(results)


def build_visual_direction(
    opp: Opportunity,
    direction: CreativeDirection,
    script_plan: ScriptPlan,
    audio_direction: AudioDirection,
    aspect_ratio: str | None = None,
) -> VisualDirection:
    """Build a deterministic, original, vendor-neutral visual storyboard for a CreativeDirection.

    Args:
        opp: Supporting intelligence opportunity (metadata & high-level themes only).
        direction: Selected original creative direction.
        script_plan: Scene-by-scene script plan whose `scene_number` and `duration_seconds` are preserved.
        audio_direction: Accompanying audio direction used for music/energy sync cues.
        aspect_ratio: Optional explicit override (`"16:9"`, `"9:16"`, or `"1:1"`). Defaults by format_type.

    Returns:
        Frozen `VisualDirection` ready for Phase 4 manifest assembly.
    """
    resolved_ratio: AspectRatio = resolve_aspect_ratio(opp.format_type, aspect_ratio)
    source_titles = collect_source_titles(opp)
    themes = _safe_themes(opp, source_titles, limit=4)
    profile = _STYLE_PROFILES[direction.format_kind]
    framing_rules = _ASPECT_RATIO_FRAMING[resolved_ratio]
    mood_family = _select_mood_family(direction)
    color_arc = _COLOR_ARCS[mood_family]

    scene_directions: list[VisualSceneDirection] = []
    total_scenes = len(script_plan.scenes)
    prev_shot: str | None = None
    prev_move: str | None = None
    for idx, scene in enumerate(script_plan.scenes):
        visual_scene = _build_scene_direction(
            index=idx,
            total=total_scenes,
            scene=scene,
            opp=opp,
            direction=direction,
            audio_direction=audio_direction,
            aspect_ratio=resolved_ratio,
            mood_family=mood_family,
            themes=themes,
            source_titles=source_titles,
            prev_shot=prev_shot,
            prev_move=prev_move,
        )
        scene_directions.append(visual_scene)
        prev_shot = visual_scene.shot_type
        prev_move = visual_scene.camera_movement

    scenes_tuple = tuple(scene_directions)
    asset_requirements = _aggregate_asset_requirements(
        scenes=scenes_tuple,
        direction=direction,
        aspect_ratio=resolved_ratio,
        language_code=opp.language_code,
        source_titles=source_titles,
    )

    theme_clause = (
        f" Informed strictly at a high level by recurring themes: {', '.join(themes)}."
        if themes
        else ""
    )
    style_summary = _safe_prose(
        f"{profile['style']} Framing: {framing_rules['overview']} Tone/mood: {direction.tone}, {direction.mood} "
        f"({direction.genre}).{theme_clause}",
        source_titles,
    )
    visual_identity_note = _safe_prose(
        f"{profile['identity']} {framing_rules['safe_zones']}",
        source_titles,
    )
    character_consistency_note = _safe_prose(profile["consistency"], source_titles)
    color_script = _safe_prose(
        f"Four-stage {mood_family} color progression: "
        f"(1) Opening — {color_arc[0]}; "
        f"(2) Development — {color_arc[1]}; "
        f"(3) Peak — {color_arc[2]}; "
        f"(4) Resolution — {color_arc[3]}.",
        source_titles,
    )
    typography_and_captions = _safe_prose(
        f"{_script_shaping_note(opp.language_code)} "
        f"Respect {resolved_ratio} caption safe zones ({framing_rules['safe_zones']}). "
        "Keep font licensing records alongside production assets.",
        source_titles,
    )
    disclosure_reminder = (
        "Disclosure reminder: Clearly disclose realistic AI-generated or meaningfully altered visual "
        "content (including lifelike people, realistic environments, or synthetic footage) using the "
        "publishing platform's required disclosure labels wherever platform rules apply. Applying "
        "disclosures is the publishing creator's responsibility and is not automated here."
    )
    rights_note = (
        "Rights and originality notice: Never copy existing thumbnails, artwork, characters, logos, "
        "distinctive compositions, or protected visual identities. ViralTrack does not download, cache, "
        "or hotlink source thumbnails or reference video frames. Confirm commercial-use license terms "
        "for every generated or third-party visual asset, font, and texture before publication."
    )

    return VisualDirection(
        aspect_ratio=resolved_ratio,
        style_summary=style_summary,
        visual_identity_note=visual_identity_note,
        character_consistency_note=character_consistency_note,
        color_script=color_script,
        typography_and_captions=typography_and_captions,
        disclosure_reminder=disclosure_reminder,
        scenes=scenes_tuple,
        asset_requirements=asset_requirements,
        rights_note=rights_note,
        template_version=VISUAL_ENGINE_VERSION,
    )
