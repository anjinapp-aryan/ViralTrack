"""Story, Script & Narrative Engine for ViralTrack Phase 3D.

Produces a pure, deterministic, original structural ScriptPlan from an Opportunity and a
CreativeDirection. Zero I/O, zero LLM calls, stdlib + internal intelligence modules only.

Key invariants:
- Duration validated via creative_models.resolve_duration_seconds.
- Scene timings partition [0, target_duration_seconds] contiguously with every scene >= 1 s.
- Format types (short_form, long_form, live, unknown) are planned independently; short_form is
  never called a "YouTube Short".
- All direction.format_kind values receive genuinely distinct narrative architectures.
- Language, creator_country, and discovery_country remain separate; never infers country from language.
- Supporting source video titles are never embedded; generated prose is scrubbed and avoids
  prohibited guard terms.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from viraltrack.intelligence.creative_models import (
    SCRIPT_ENGINE_VERSION,
    ContentFormatKind,
    CreativeDirection,
    ScriptPlan,
    ScriptScene,
    collect_source_titles,
    format_phrase,
    language_display,
    resolve_duration_seconds,
    scrub_text,
    theme_terms,
)
from viraltrack.intelligence.opportunities import Opportunity
from viraltrack.intelligence.taxonomy import FormatType


@dataclass(frozen=True)
class _SceneSpec:
    label: str
    purpose: str
    weight: int
    voiceover: str
    dialogue: str | None
    visual_action: str
    audio_music_cue: str
    transition: str
    notes: str


@dataclass(frozen=True)
class _NarrativeTemplate:
    narrative_structure: str
    synopsis: str
    hook_concept: str
    ending: str
    cta: str | None
    scenes: tuple[_SceneSpec, ...]


def _allocate_durations(total: int, weights: Sequence[int]) -> list[int]:
    """Distribute total seconds across positive weights using largest-remainder integer math.

    Guarantees every allocated duration is >= 1 and sum(result) == total for any total >= len(weights).
    """
    n = len(weights)
    if n == 0:
        raise ValueError("weights must not be empty")
    if any(w <= 0 for w in weights):
        raise ValueError("all scene weights must be positive integers")
    if total < n:
        raise ValueError(f"total duration ({total}s) must be at least the number of scenes ({n})")

    weight_sum = sum(weights)
    raw = [(total * w) / weight_sum for w in weights]
    alloc = [int(q) for q in raw]
    remainders = [raw[i] - alloc[i] for i in range(n)]

    leftover = total - sum(alloc)
    # Deterministic largest-remainder order; earlier scenes win exact ties.
    order = sorted(range(n), key=lambda i: (-remainders[i], i))
    for idx in order[:leftover]:
        alloc[idx] += 1

    # Ensure minimum 1 second per scene without altering the exact total.
    for i in range(n):
        while alloc[i] < 1:
            donor = max(
                (j for j in range(n) if alloc[j] > 1),
                key=lambda j: (alloc[j], remainders[j], -j),
            )
            alloc[donor] -= 1
            alloc[i] += 1

    return alloc


def _hook_window_seconds(format_type: FormatType, total_duration: int) -> int:
    if format_type is FormatType.SHORT_FORM:
        base = 3 if total_duration >= 90 else 2
    elif format_type is FormatType.LONG_FORM:
        base = 15
    elif format_type is FormatType.LIVE:
        base = 20
    else:
        base = 5
    return min(base, total_duration)


def _theme_context(opp: Opportunity) -> str:
    terms = theme_terms(opp, limit=3)
    if not terms:
        return "an original central motif"
    if len(terms) == 1:
        return f"the theme of {terms[0]}"
    if len(terms) == 2:
        return f"themes around {terms[0]} and {terms[1]}"
    return f"themes around {terms[0]}, {terms[1]}, and {terms[2]}"


def _language_note(language_code: str | None) -> str:
    if language_code == "en":
        return (
            "English structural draft written from deterministic templates. Treat all lines as "
            "scaffolding for human rewriting, rhythm tuning, and authentic voice polish."
        )
    if language_code:
        lang_name = language_display(language_code)
        return (
            f"Structural planning draft written in English for a {lang_name} ({language_code}) "
            "production. It is not a mechanical translation and does not claim native-quality "
            "phrasing; a fluent human writer must author and culturally adapt all final copy."
        )
    return (
        "Language is unspecified for this opportunity. This is a neutral English structural "
        "planning draft; choose the target language intentionally and have a fluent human writer "
        "author and culturally adapt all final copy before production (not claimed native-quality)."
    )


def _originality_note() -> str:
    return (
        "All scenes, voiceover prompts, dialogue cues, and narrative beats are original template "
        "scaffolding. Zero source scripts, lyrics, captions, or transcripts were copied or referenced."
    )


def _unknown_format_suffix() -> str:
    return (
        " [Length and aspect framing are unconfirmed: finalize target duration and framing "
        "intentionally before production.]"
    )


def _build_short_form_template(
    format_kind: ContentFormatKind,
    total_duration: int,
    ctx: str,
    title: str,
    tone: str,
    mood: str,
    genre: str,
) -> _NarrativeTemplate:
    concise_four = total_duration < 60

    if format_kind == "music_video":
        return _NarrativeTemplate(
            narrative_structure="Short-Form Verse-Chorus-Bridge Visual Arc (5 scenes)",
            synopsis=(
                f"A tight {total_duration}-second original music video concept ({title}) exploring "
                f"{ctx} with a {mood} atmosphere and {genre} sonic framing."
            ),
            hook_concept=(
                "Open immediately on the signature visual motif and rhythmic pulse within the "
                "first beat so viewers understand the mood and world without exposition."
            ),
            ending="Hold on a resolved visual callback that loops cleanly into the opening frame.",
            cta="Optional quiet end-card inviting listeners to follow for future original releases.",
            scenes=(
                _SceneSpec(
                    "Intro Hook",
                    "hook",
                    1,
                    "[Optional sung/spoken motif intro — write original 3–5 word opener.]",
                    "[Optional vocal cue: single rhythmic anchor line.]",
                    "Immediate kinetic hero shot establishing palette, central subject, and motion rhythm.",
                    "Sub-bass or lead motif drops immediately; sparse rhythmic bed.",
                    "Beat-synced hard cut",
                    "Keep framing legible on vertical or compact screens inside the opening window.",
                ),
                _SceneSpec(
                    "Verse 1 (Setup)",
                    "setup",
                    2,
                    "[Original verse draft: introduce setting and emotional question around " + ctx + ".]",
                    "[Optional vocal cue: two concise original phrasing lines.]",
                    "Two rapid narrative vignettes revealing contrast between starting state and desire.",
                    "Rhythm section locks in; restrained harmony leaves space for melody.",
                    "Match cut on motion",
                    "Avoid dense text overlays; let visual storytelling carry the verse.",
                ),
                _SceneSpec(
                    "Chorus (Core Motif)",
                    "core_motif",
                    3,
                    "[Original chorus draft: state the central emotional hook and repeatable phrase.]",
                    "[Optional vocal cue: main original refrain placeholder.]",
                    "Full palette expansion, wider framing, and boldest kinetic movement synchronized to downbeats.",
                    "Full instrumental arrangement peaks; layered harmonic lift.",
                    "Whip pan or flash cut on snare",
                    "Anchor the visual identity here so this beat is unmistakably original.",
                ),
                _SceneSpec(
                    "Bridge / Visual Turn",
                    "turn",
                    2,
                    "[Original bridge draft: introduce a brief perspective shift or counterpoint line.]",
                    None,
                    "Unexpected lighting flip, silhouette, or slow-motion detail creating contrast.",
                    "Brief strip-back to pad, vocal echo, or solo instrument for tension.",
                    "Rise-and-drop dissolve",
                    "Use contrast to refresh attention before the final musical hit.",
                ),
                _SceneSpec(
                    "Outro Tag",
                    "resolution",
                    1,
                    "[Original closing tag: concise resolving phrase or humming motif.]",
                    "[Optional vocal cue: soft echo of the original title phrase.]",
                    "Visual echo of the opening frame with resolved posture or lighting.",
                    "Tail chord resolves cleanly; subtle reverb decay.",
                    "Clean tail cut",
                    "Verify final audio tail leaves clean room for platform loop or end card.",
                ),
            ),
        )

    if format_kind == "music_audio":
        return _NarrativeTemplate(
            narrative_structure="Short-Form Verse-Chorus-Breakdown Audio Arc (5 scenes)",
            synopsis=(
                f"A concise {total_duration}-second audio-first track ({title}) shaped around "
                f"{ctx} in a {genre} style with {mood} pacing."
            ),
            hook_concept=(
                "Lead with an unmistakable sonic texture or melodic motif in the first 2–3 seconds "
                "before layering percussion."
            ),
            ending="Resolve on a clean tonal cadence or seamless loopable tail.",
            cta=None,
            scenes=(
                _SceneSpec(
                    "Sonic Opening",
                    "hook",
                    1,
                    "[Audio-first cue: no narration. Introduce original signature motif.]",
                    None,
                    "Minimalist reactive waveform or subtle abstract motion synchronized to the lead transient.",
                    "Primary melodic/textural hook plays dry and forward.",
                    "Seamless bar transition",
                    "Zero spoken intro; audio carries immediate identity.",
                ),
                _SceneSpec(
                    "Verse / Groove",
                    "setup",
                    2,
                    "[Audio-first cue: establish original rhythmic pocket and harmonic bed.]",
                    None,
                    "Gentle ambient loop reflecting the track tempo without distracting cuts.",
                    "Bass and light percussion enter; establish steady groove.",
                    "Drum fill into chorus",
                    "Keep lyric phrasing space clear if vocal, or melodic headroom clear if instrumental.",
                ),
                _SceneSpec(
                    "Chorus / Main Theme",
                    "core_motif",
                    3,
                    "[Audio-first cue: present peak original theme and emotional core.]",
                    None,
                    "Slightly brightened reactive visual layer tracking dynamic intensity.",
                    "Full harmonic stack, lead melody prominent, widest stereo field.",
                    "Filter sweep into breakdown",
                    "Ensure loudness stays balanced across mobile playback.",
                ),
                _SceneSpec(
                    "Breakdown / Variation",
                    "turn",
                    2,
                    "[Audio-first cue: introduce rhythmic drop or counter-melody variation.]",
                    None,
                    "Desaturated or slower motion visualizer responding to sparse frequencies.",
                    "Drop percussion momentarily; spotlight one contrasting instrument or harmony.",
                    "Reverse swell into tail",
                    "Creates dynamic lift so the short piece feels composed rather than flat.",
                ),
                _SceneSpec(
                    "Clean Fade / Loop Tail",
                    "resolution",
                    1,
                    "[Audio-first cue: resolve progression cleanly or prep seamless bar loop.]",
                    None,
                    "Static or gently settling title card displaying original track metadata only.",
                    "Final cadence rings out or ducks smoothly toward bar 1.",
                    "Clean end",
                    "Keep visual identity original; no third-party artist references.",
                ),
            ),
        )

    if format_kind == "soundtrack_video":
        return _NarrativeTemplate(
            narrative_structure="Short-Form 3-Act Visual Soundtrack Arc (5 scenes)",
            synopsis=(
                f"A {total_duration}-second visual story carried by an original soundtrack "
                f"({title}), interpreting {ctx} with {mood} pacing."
            ),
            hook_concept=(
                "Start mid-atmosphere with one striking visual question synchronized to the "
                "soundtrack's opening cue."
            ),
            ending="Resolve the visual tension on the soundtrack's final sustained chord.",
            cta="Optional brief closing line asking viewers what original story beat stood out.",
            scenes=(
                _SceneSpec(
                    "Opening Image",
                    "hook",
                    1,
                    "[Minimal narration cue: one evocative framing line, or let score breathe.]",
                    "[Optional whispered/quiet line: 3–5 words hinting at the stakes.]",
                    "Single bold establishing shot placing the original subject in a vivid environment.",
                    "Opening drone or delicate pulse sets emotional temperature.",
                    "Cross-fade on chord change",
                    "Treat music as co-narrator rather than background filler.",
                ),
                _SceneSpec(
                    "Inciting Shift",
                    "setup",
                    2,
                    "[Original draft: state the small disturbance that sets the visual journey moving.]",
                    "[Optional character line: brief reaction to the shift.]",
                    "Motion enters the frame; camera tracks an unexpected object, doorway, or gesture.",
                    "Rhythmic motif introduces forward momentum.",
                    "J-cut audio lead",
                    "Let the soundtrack swell a fraction of a second before the visual cut.",
                ),
                _SceneSpec(
                    "Rising Montage",
                    "escalation",
                    3,
                    "[Original draft: concise poetic thread linking three visual beats around " + ctx + ".]",
                    None,
                    "Rapid triplet of escalating visual scenes moving closer in scale and intensity.",
                    "Percussion and counter-melody build step by step.",
                    "Rhythmic match cuts",
                    "Cut strictly on musical subdivisions to maintain crisp pacing.",
                ),
                _SceneSpec(
                    "Peak Reveal",
                    "climax",
                    2,
                    "[Original draft: deliver the emotional turn or discovery without over-explaining.]",
                    "[Optional dialogue beat: short authentic realization line.]",
                    "Wide payoff shot bathed in contrasting light as the central tension resolves.",
                    "Orchestral/synth peak followed by crisp harmonic release.",
                    "Hold on frame, gentle dip",
                    "Give viewers a moment to absorb the reveal before wrapping.",
                ),
                _SceneSpec(
                    "Lingering Resolve",
                    "resolution",
                    1,
                    "[Original draft: quiet closing reflection tying back to the opening image.]",
                    None,
                    "Return to calmer framing with transformed lighting or posture.",
                    "Solo motif fades gently beneath natural room ambience.",
                    "Slow fade out",
                    "Confirm altered/synthetic media disclosure requirements before publishing.",
                ),
            ),
        )

    if format_kind == "story_animation":
        return _NarrativeTemplate(
            narrative_structure="Short-Form 3-Act Animated Story Arc (5 scenes)",
            synopsis=(
                f"A punchy {total_duration}-second original animated tale ({title}) built around "
                f"{ctx} with a {tone} voice and {mood} visual energy."
            ),
            hook_concept=(
                "Drop straight into an animated character's immediate dilemma inside the opening "
                "seconds—no preamble or logo sting."
            ),
            ending="Land a crisp emotional or comedic payoff that mirrors the opening dilemma.",
            cta="Optional end beat inviting viewers to suggest an original theme for a future tale.",
            scenes=(
                _SceneSpec(
                    "Hook & World",
                    "hook",
                    1,
                    "[Original narrator prompt: introduce protagonist and unusual rule in one line.]",
                    "[Character A — placeholder line]: short reaction revealing immediate want.",
                    "Expressive close-up pulling back to show a distinctive, original animated setting.",
                    "Playful or tense stinger synced to the opening expression.",
                    "Snappy wipe or motion cut",
                    "Lock original character silhouette and color sheet before animating.",
                ),
                _SceneSpec(
                    "Conflict Spark",
                    "setup",
                    2,
                    "[Original narrator prompt: name the obstacle disrupting the routine.]",
                    "[Character B — placeholder line]: crisp obstacle or warning line.",
                    "Visual gag or dramatic turn showing the problem physically entering frame.",
                    "Light underlying rhythm begins to tick upward.",
                    "Action match cut",
                    "Show stakes visually so the scene works even on low volume.",
                ),
                _SceneSpec(
                    "Escalation",
                    "escalation",
                    2,
                    "[Original narrator prompt: one quick attempt fails and raises the stakes.]",
                    "[Character A — placeholder line]: surprised pivot after attempt backfires.",
                    "Dynamic mid-shot sequence where the character improvises with escalating physics.",
                    "Tempo/energy climbs with accented SFX hits on impacts.",
                    "Whip pan",
                    "Keep lip-sync simple and expressive for clean production.",
                ),
                _SceneSpec(
                    "Turn / Climax",
                    "climax",
                    2,
                    "[Original narrator prompt: highlight the clever or heartfelt twist.]",
                    "[Character A — placeholder line]: decisive commitment line.",
                    "Hero framing of the pivotal choice with heightened lighting contrast.",
                    "Brief silence before the payoff sting.",
                    "Hard beat cut",
                    "Original characters only—avoid any resemblance to existing franchises.",
                ),
                _SceneSpec(
                    "Resolution & Payoff",
                    "resolution",
                    1,
                    "[Original narrator prompt: short closing takeaway or wry punchline.]",
                    "[Character B — placeholder line]: brief callback line.",
                    "Settled final pose mirroring Scene 1 with the dilemma humorously or warmly solved.",
                    "Resolved chord plus tidy cartoon/cinematic button sound.",
                    "Clean tail cut",
                    "Check captions and voice-consent documentation before final export.",
                ),
            ),
        )

    if format_kind == "explainer":
        if concise_four:
            return _NarrativeTemplate(
                narrative_structure="Short-Form Thesis-Context-Proof-Takeaway Explainer (4 scenes)",
                synopsis=(
                    f"A brisk {total_duration}-second explainer ({title}) clarifying {ctx} through "
                    f"a single sharp takeaway in a {tone} voice."
                ),
                hook_concept=(
                    "State the concrete question or surprising misconception plainly in the opening "
                    "two seconds."
                ),
                ending="Restate the practical mental model in one memorable sentence.",
                cta="Optional line pointing viewers to a companion checklist or deeper guide.",
                scenes=(
                    _SceneSpec(
                        "Thesis Hook",
                        "hook",
                        1,
                        "[Original script draft: pose the central question about " + ctx + " directly.]",
                        None,
                        "Bold clean diagram or stark visual metaphor replacing cliché stock openings.",
                        "Subtle neutral pulse with gentle transient accent.",
                        "Crisp cut",
                        "Narration-only. Keep on-screen text to five words or fewer.",
                    ),
                    _SceneSpec(
                        "Core Context",
                        "context",
                        2,
                        "[Original script draft: explain why the common assumption misses one key piece.]",
                        None,
                        "Simple animated two-part comparison diagram highlighting the gap.",
                        "Light minimal bed ducks cleanly beneath speech.",
                        "Slide transition",
                        "Verify every factual claim independently before recording.",
                    ),
                    _SceneSpec(
                        "Key Demonstration",
                        "demonstration",
                        3,
                        "[Original script draft: walk through one concrete, original example step by step.]",
                        None,
                        "Clean annotated visual stepping through cause and effect in sync with narration.",
                        "Steady supportive underscore with light tick cues for steps.",
                        "Zoom reset",
                        "Prefer original illustrative data over unverified external claims.",
                    ),
                    _SceneSpec(
                        "Takeaway",
                        "takeaway",
                        1,
                        "[Original script draft: distill the single practical takeaway clearly.]",
                        None,
                        "Resolved summary frame holding the core rule cleanly for readability.",
                        "Gentle resolving swell; clean fade.",
                        "Clean cut",
                        "Avoid exaggerated promises; keep the takeaway grounded and useful.",
                    ),
                ),
            )
        return _NarrativeTemplate(
            narrative_structure="Short-Form Thesis-Context-Steps-Takeaway Explainer (5 scenes)",
            synopsis=(
                f"A structured {total_duration}-second explainer ({title}) unpacking {ctx} with "
                f"two clear steps and a practical close in a {tone} voice."
            ),
            hook_concept=(
                "Lead with the clear thesis sentence so viewers immediately know what concept "
                "this piece clarifies."
            ),
            ending="Summarize both steps in one crisp rule of thumb.",
            cta="Optional calm close inviting questions for future explainer topics.",
            scenes=(
                _SceneSpec(
                    "Thesis Hook",
                    "hook",
                    1,
                    "[Original script draft: crisp opening statement defining what we are unpacking about " + ctx + ".]",
                    None,
                    "Minimalist title visual anchored to a fresh conceptual graphic.",
                    "Subtle opening chime into understated pulse.",
                    "Crisp cut",
                    "Narration-only. Avoid clickbait phrasing or hype.",
                ),
                _SceneSpec(
                    "Core Context",
                    "context",
                    2,
                    "[Original script draft: frame the problem or misconception in plain language.]",
                    None,
                    "Clean contrast graphic illustrating 'assumed model' vs. 'working model'.",
                    "Light underscore sitting comfortably under voice frequencies.",
                    "Element wipe",
                    "Define any domain terms immediately when first spoken.",
                ),
                _SceneSpec(
                    "Step 1 / Principle",
                    "step_1",
                    2,
                    "[Original script draft: introduce the first foundational mechanism clearly.]",
                    None,
                    "Numbered diagram beat 1 illuminating the main lever with crisp motion.",
                    "Subtle cue click marking step 1 transition.",
                    "Continuous pan",
                    "Pair each spoken idea with one focused visual change.",
                ),
                _SceneSpec(
                    "Step 2 / Example",
                    "step_2",
                    2,
                    "[Original script draft: apply the principle to one concrete, original scenario.]",
                    None,
                    "Step-by-step original illustration showing how the mechanism plays out.",
                    "Underscore maintains steady curiosity without overpowering narration.",
                    "Soft pull-back",
                    "Clearly label illustrative examples as original examples.",
                ),
                _SceneSpec(
                    "Takeaway & Close",
                    "takeaway",
                    1,
                    "[Original script draft: restate the rule of thumb and optional quiet next step.]",
                    None,
                    "Summary visual holding both steps neatly side by side.",
                    "Warm resolving chord tapering cleanly.",
                    "Clean end",
                    "Double-check factual accuracy and captions before release.",
                ),
            ),
        )

    # general_video
    if concise_four:
        return _NarrativeTemplate(
            narrative_structure="Short-Form Hook-Context-Observation-Close (4 scenes)",
            synopsis=(
                f"A concise {total_duration}-second original video ({title}) centered on {ctx} "
                f"with a {tone} voice."
            ),
            hook_concept="Open directly on the sharpest original observation or visual contrast.",
            ending="Close with a clear resolving thought that rewards watching to the end.",
            cta="Optional grounded invitation for viewer perspectives in the comments.",
            scenes=(
                _SceneSpec(
                    "Opening Hook",
                    "hook",
                    1,
                    "[Original script draft: single direct opening line introducing " + ctx + ".]",
                    None,
                    "Tight focal visual establishing subject and visual tone immediately.",
                    "Crisp opening accent settling into low bed.",
                    "Hard cut",
                    "Narration-only. Keep opening uncluttered.",
                ),
                _SceneSpec(
                    "Context",
                    "context",
                    2,
                    "[Original script draft: briefly frame the situation or question.]",
                    None,
                    "Supporting wide shot or clean motion-graphic context card.",
                    "Subtle underscore supporting conversational cadence.",
                    "Smooth cut",
                    "Ensure every framing element is original and license-clean.",
                ),
                _SceneSpec(
                    "Core Observation",
                    "development",
                    3,
                    "[Original script draft: share the key original insight or visual proof.]",
                    None,
                    "Two crisp visual angles illustrating the main point with breathing room.",
                    "Gentle lift in texture emphasizing the turn.",
                    "Match cut",
                    "Avoid copying phrasing or structure from any existing video.",
                ),
                _SceneSpec(
                    "Close",
                    "resolution",
                    1,
                    "[Original script draft: concise takeaway line plus optional reflection prompt.]",
                    None,
                    "Composed final shot returning to the opening visual motif.",
                    "Clean resolving decay.",
                    "Clean end",
                    "Confirm readability of captions on compact screens.",
                ),
            ),
        )
    return _NarrativeTemplate(
        narrative_structure="Short-Form Hook-Context-Development-Reframe-Close (5 scenes)",
        synopsis=(
            f"A crisp {total_duration}-second original video ({title}) exploring {ctx} in a "
            f"{tone} register and {mood} mood."
        ),
        hook_concept="Lead with an immediate question or visual surprise tied directly to the premise.",
        ending="Deliver a crisp reframe and close cleanly without dragging past the payoff.",
        cta="Optional brief closing line asking how viewers approach this topic.",
        scenes=(
            _SceneSpec(
                "Opening Hook",
                "hook",
                1,
                "[Original script draft: lead directly with the core hook around " + ctx + ".]",
                None,
                "High-clarity opening shot setting visual identity from frame one.",
                "Minimal rhythmic cue underneath crisp voice start.",
                "Beat cut",
                "Narration-only. Trim throat-clearing intros.",
            ),
            _SceneSpec(
                "Context",
                "context",
                2,
                "[Original script draft: set baseline context and why this angle matters now.]",
                None,
                "Clean visual framing grounding the scenario in familiar cues.",
                "Understated bed keeping voice front and center.",
                "Clean cut",
                "Keep context tight to maintain momentum.",
            ),
            _SceneSpec(
                "Point 1",
                "development",
                2,
                "[Original script draft: develop the first concrete facet with an original example.]",
                None,
                "Focused graphic or scene showing detail in action.",
                "Subtle percussion pulse or warm harmonic layer.",
                "J-cut transition",
                "One distinct idea per visual beat.",
            ),
            _SceneSpec(
                "Point 2 / Reframe",
                "turn",
                2,
                "[Original script draft: flip the lens to reveal the unexpected takeaway.]",
                None,
                "Contrasting angle or palette shift underscoring the reframe.",
                "Momentary dynamic lift or brief pause for emphasis.",
                "Smooth dissolve",
                "This turn earns the short-form payoff.",
            ),
            _SceneSpec(
                "Close",
                "resolution",
                1,
                "[Original script draft: concise closing statement and optional calm prompt.]",
                None,
                "Balanced final frame returning to visual calm.",
                "Gentle chord resolution into silence.",
                "Clean cut",
                "Review pacing and captions with a human editor before export.",
            ),
        ),
    )


def _build_long_form_template(
    format_kind: ContentFormatKind,
    total_duration: int,
    ctx: str,
    title: str,
    tone: str,
    mood: str,
    genre: str,
) -> _NarrativeTemplate:
    if format_kind == "music_video":
        return _NarrativeTemplate(
            narrative_structure="Long-Form Verse-Chorus-Bridge Narrative Music Video (7 scenes)",
            synopsis=(
                f"A developed {total_duration}-second original music video ({title}) fusing a "
                f"complete verse-chorus-bridge song arc with visual storytelling around {ctx} "
                f"in a {genre} direction."
            ),
            hook_concept=(
                "Use the first 15 seconds as a cinematic cold open that pairs a signature visual "
                "question with the track's core musical motif."
            ),
            ending="Resolve both the musical progression and the parallel visual storyline in tandem.",
            cta="Optional end-screen card inviting viewers to explore original liner notes or future releases.",
            scenes=(
                _SceneSpec(
                    "Cold Open & Visual Hook",
                    "hook",
                    2,
                    "[Optional sung/spoken motif intro: 1–2 atmospheric original lines.]",
                    "[Optional dialogue cue: brief spoken line grounding the visual world.]",
                    "Atmospheric wide shot drifting into the central motif before the beat fully drops.",
                    "Ambient texture and distant preview of the main melody.",
                    "Beat-drop cut",
                    "Establish original visual language distinct from existing music videos.",
                ),
                _SceneSpec(
                    "Verse 1 (World Setup)",
                    "setup",
                    4,
                    "[Original Verse 1 draft: introduce character, setting, and emotional tension around " + ctx + ".]",
                    "[Optional vocal cue: narrative phrasing establishing tone.]",
                    "Measured narrative shots grounding the world, color palette, and central motif.",
                    "Core rhythm and bass enter; restrained arrangement supports lyric clarity.",
                    "Match cut on movement",
                    "Give viewers room to settle into the atmosphere.",
                ),
                _SceneSpec(
                    "Chorus 1 (Core Motif)",
                    "core_motif",
                    4,
                    "[Original Chorus 1 draft: anchor emotional thesis with memorable original phrasing.]",
                    "[Optional vocal cue: full refrain delivery.]",
                    "Visual world blooms in movement, scale, and lighting saturation on the downbeat.",
                    "Full arrangement opens up; clear harmonic and rhythmic signature.",
                    "Rhythmic whip pan",
                    "Keep chorus imagery cohesive so Chorus 2 can escalate meaningfully.",
                ),
                _SceneSpec(
                    "Verse 2 (Escalation)",
                    "escalation",
                    5,
                    "[Original Verse 2 draft: raise stakes and complicate the initial situation.]",
                    None,
                    "Deeper narrative progression introducing a secondary location, prop, or contrast.",
                    "Percussion adds syncopation; subtle counter-melody enters.",
                    "Cross-cut montage",
                    "Introduce fresh visual variety while staying faithful to the color script.",
                ),
                _SceneSpec(
                    "Bridge (Midpoint Turn)",
                    "turn",
                    4,
                    "[Original Bridge draft: shift perspective emotionally and musically.]",
                    "[Optional vocal cue: intimate stripped-back line.]",
                    "Dramatic lighting shift, slow-motion sequence, or intimate close-up breaking pattern.",
                    "Strip arrangement down to vocals/pad/solo instrument; build harmonic suspense.",
                    "Rising swell into drop",
                    "Serve as the emotional pivot separating Verse 2 from Final Chorus.",
                ),
                _SceneSpec(
                    "Final Chorus (Climax)",
                    "climax",
                    5,
                    "[Original Final Chorus draft: return to core refrain with transformed meaning.]",
                    "[Optional vocal cue: elevated harmony or ad-lib layer.]",
                    "Widest hero framing, peak choreography or visual synthesis resolving narrative tension.",
                    "Peak dynamic energy, layered harmonies, full percussion lift.",
                    "Impact cut on final downbeat",
                    "Deliver the strongest visual and sonic payoff of the runtime.",
                ),
                _SceneSpec(
                    "Outro & Resolution",
                    "resolution",
                    3,
                    "[Original Outro draft: quiet resolving phrase returning to the opening image.]",
                    None,
                    "Calm visual epilogue echoing Scene 1 under transformed light.",
                    "Arrangement thins back to solo motif; clean harmonic decay.",
                    "Slow fade to credits",
                    "Leave clean end-screen space and verify music rights documentation.",
                ),
            ),
        )

    if format_kind == "music_audio":
        return _NarrativeTemplate(
            narrative_structure="Long-Form Verse-Chorus-Bridge Audio Arrangement (7 scenes)",
            synopsis=(
                f"A full-length {total_duration}-second audio-first composition ({title}) shaped "
                f"around {ctx} with {genre} texture and {mood} progression."
            ),
            hook_concept=(
                "Establish the signature sonic texture, tempo, and mood within the first 15 seconds "
                "using an uncluttered musical introduction."
            ),
            ending="Bring the composition to a satisfying harmonic resolution with clean mastering headroom.",
            cta=None,
            scenes=(
                _SceneSpec(
                    "Intro Atmosphere",
                    "hook",
                    2,
                    "[Audio-first cue: no narration. Introduce signature sonic environment.]",
                    None,
                    "Clean minimalist visual canvas establishing title and ambient motion.",
                    "Filtered pad, solo instrument, or rhythmic teaser introducing key and pulse.",
                    "Bar-aligned transition",
                    "Zero spoken intro; let sound set immediate mood.",
                ),
                _SceneSpec(
                    "Verse 1 (Foundation)",
                    "setup",
                    4,
                    "[Audio-first cue: state initial melodic or lyric motif over grounded groove.]",
                    None,
                    "Subtle reactive geometry mirroring kick/melody dynamics.",
                    "Bass and primary percussion establish stable rhythmic foundation.",
                    "Pre-chorus lift",
                    "Reserve highest frequency sparkle for later sections.",
                ),
                _SceneSpec(
                    "Chorus 1 (Signature Theme)",
                    "core_motif",
                    4,
                    "[Audio-first cue: unveil central original melodic hook.]",
                    None,
                    "Expanded gentle color warmth reacting to fuller mid-range energy.",
                    "Full chord voicing, prominent lead, wider stereo image.",
                    "Smooth transition to verse",
                    "Verify melody originality via dedicated human listening review.",
                ),
                _SceneSpec(
                    "Verse 2 (Texture Expansion)",
                    "escalation",
                    5,
                    "[Audio-first cue: evolve groove with secondary percussion or counter-melody.]",
                    None,
                    "Visualizer introduces subtle secondary wave layer tracking new texture.",
                    "Add subtle rhythmic variations, harmonies, or call-and-response motifs.",
                    "Harmonic turnaround",
                    "Maintain forward momentum without fatiguing the listener.",
                ),
                _SceneSpec(
                    "Bridge (Harmonic Shift)",
                    "turn",
                    4,
                    "[Audio-first cue: modulate mood, drop drums, or introduce contrasting chord path.]",
                    None,
                    "Calm stripped-back visual breathing room matched to sparser dynamics.",
                    "Minimal instrumentation foregrounding tension and emotional space.",
                    "Build into final drop",
                    "Creates structural relief before the final dynamic return.",
                ),
                _SceneSpec(
                    "Final Chorus (Full Arrangement)",
                    "climax",
                    5,
                    "[Audio-first cue: return to signature theme with richest arrangement.]",
                    None,
                    "Most vibrant reactive visual state, still tasteful and distraction-free.",
                    "Fullest dynamic balance with layered harmonics and soaring lead.",
                    "Clean cadence transition",
                    "Keep mastering transparent—avoid harsh clipping or over-compression.",
                ),
                _SceneSpec(
                    "Outro & Tail",
                    "resolution",
                    3,
                    "[Audio-first cue: resolve chords cleanly and decay into natural silence.]",
                    None,
                    "Slow dimming back to clean original track card.",
                    "Instruments peel away one by one leaving the core motif to fade.",
                    "Fade to silence",
                    "Archive AI tool commercial licenses and voice consent records.",
                ),
            ),
        )

    if format_kind == "soundtrack_video":
        return _NarrativeTemplate(
            narrative_structure="Long-Form 3-Act Soundtrack-Driven Visual Narrative (7 scenes)",
            synopsis=(
                f"A {total_duration}-second cinematic visual story ({title}) driven by an original "
                f"soundtrack exploring {ctx} with {mood} atmosphere."
            ),
            hook_concept=(
                "Open inside the first 15 seconds with a striking visual tableau and an unmistakable "
                "musical motif that poses an unspoken dramatic question."
            ),
            ending="Return to the opening visual grammar transformed by the story's climax.",
            cta="Optional discreet closing card inviting viewers to share their interpretation.",
            scenes=(
                _SceneSpec(
                    "Opening Image & Tone",
                    "hook",
                    2,
                    "[Original draft: sparse atmospheric opening voiceover or pure visual cue.]",
                    "[Optional line: quiet opening phrase hinting at the world's rule.]",
                    "Grand establishing sequence pairing stillness with one moving focal detail.",
                    "Signature musical motif introduced softly over ambient bed.",
                    "Slow cross-dissolve",
                    "Give the soundtrack room to tell the emotional subtext.",
                ),
                _SceneSpec(
                    "Act I: Setup & Inciting Moment",
                    "setup",
                    4,
                    "[Original draft: ground protagonist, setting, and the spark that disrupts balance.]",
                    "[Optional dialogue beat: brief exchange revealing what is at stake.]",
                    "Measured character-and-environment scenes building toward the inciting event.",
                    "Gentle rhythmic ostinato begins underneath the scene.",
                    "J-cut audio transition",
                    "Establish clear visual landmarks so later callbacks land.",
                ),
                _SceneSpec(
                    "Act II-A: Escalating Montage",
                    "escalation",
                    5,
                    "[Original draft: trace early progress and growing commitment around " + ctx + ".]",
                    None,
                    "Flowing visual montage cutting gracefully across changing spaces and light.",
                    "Orchestration swells with counter-melody and steady pulse.",
                    "Match cuts across music bars",
                    "Pace cuts to musical phrasing rather than artificial timers.",
                ),
                _SceneSpec(
                    "Midpoint Turn",
                    "turn",
                    4,
                    "[Original draft: introduce a revelation or setback that alters the trajectory.]",
                    "[Optional dialogue beat: single candid line registering the shift.]",
                    "Intimate framing shifting temperature from warm to cool (or inverse).",
                    "Sudden hush dropping down to solo instrument or low harmonic drone.",
                    "Hold on reaction, slow cut",
                    "Midpoint shift keeps the long-form arc cohesive and engaging.",
                ),
                _SceneSpec(
                    "Act II-B: Tension & Contrast",
                    "escalation",
                    4,
                    "[Original draft: deepen stakes as the protagonist prepares for the final test.]",
                    None,
                    "Alternating tight detail shots and expansive silhouettes building anticipation.",
                    "Syncopated percussion and rising strings/synths drive forward.",
                    "Accelerating intercut",
                    "Escalate contrast between quiet stillness and rising score.",
                ),
                _SceneSpec(
                    "Act III: Climax",
                    "climax",
                    5,
                    "[Original draft: deliver the decisive visual and emotional breakthrough.]",
                    "[Optional dialogue beat: quiet decisive phrase before the peak cue.]",
                    "Unforgettable centerpiece shot unifying motion, light, and sound.",
                    "Full dynamic climax resolving the central harmonic tension.",
                    "Sustained chord into silence",
                    "Let the climax breathe visually without cluttering captions.",
                ),
                _SceneSpec(
                    "Resolution & Optional CTA",
                    "resolution",
                    3,
                    "[Original draft: calm epilogue framing the new equilibrium and optional closing prompt.]",
                    None,
                    "Echo of Scene 1 composition now transformed by the journey.",
                    "Gentle reprise of the opening motif tapering into room tone.",
                    "Fade to end card",
                    "Verify synthetic-media disclosure labels prior to upload.",
                ),
            ),
        )

    if format_kind == "story_animation":
        return _NarrativeTemplate(
            narrative_structure="Long-Form 3-Act Animated Story Arc (7 scenes)",
            synopsis=(
                f"A complete {total_duration}-second original animated story ({title}) built "
                f"around {ctx} with a {tone} voice and character-led stakes."
            ),
            hook_concept=(
                "Launch within the first 15 seconds with a vivid visual anomaly and a crisp "
                "character reaction that immediately creates narrative curiosity."
            ),
            ending="Deliver a warm or resonant resolution echoing the opening rule of the world.",
            cta="Optional end-card prompt inviting audience themes for future original stories.",
            scenes=(
                _SceneSpec(
                    "Hook & Opening World",
                    "hook",
                    2,
                    "[Original narrator prompt: introduce the world's defining quirk in two vivid lines.]",
                    "[Character A — placeholder line]: immediate line revealing personality and wish.",
                    "Dynamic animated pan introducing the original environment and hero silhouette.",
                    "Playful/mysterious leitmotif anchors character identity.",
                    "Motion wipe",
                    "Keep character model sheets locked for cross-scene consistency.",
                ),
                _SceneSpec(
                    "Act I: Inciting Disturbance",
                    "setup",
                    4,
                    "[Original narrator prompt: establish normal life and the event that upends it.]",
                    "[Character B — placeholder line]: introduces the core conflict or warning.",
                    "Clear two-shot staging framing the relationship and visible obstacle.",
                    "Underscore shifts from comfortable groove to curious tension.",
                    "Action cut",
                    "Clarify what the protagonist stands to lose or gain.",
                ),
                _SceneSpec(
                    "Act II-A: First Attempt & Escalation",
                    "escalation",
                    5,
                    "[Original narrator prompt: show the protagonist trying an obvious plan with mixed results.]",
                    "[Character A — placeholder line]: optimistic plan followed by wry surprise.",
                    "Energetic animated sequence introducing original props, humor, or wonder.",
                    "Brisk tempo with tailored foley/SFX accenting animated motion.",
                    "Whip pan",
                    "Use visual comedy or atmospheric detail to vary pacing.",
                ),
                _SceneSpec(
                    "Midpoint Reversal",
                    "turn",
                    4,
                    "[Original narrator prompt: flip expectations so the original plan no longer works.]",
                    "[Character B — placeholder line]: reveals the hidden truth behind " + ctx + ".",
                    "Dramatic pause and color-palette shift underscoring the turning point.",
                    "Drop music back to single delicate instrument or ambient hush.",
                    "Slow dissolve",
                    "Marks the transition from reacting to truly understanding the stakes.",
                ),
                _SceneSpec(
                    "Act II-B: Setback & Stakes",
                    "escalation",
                    4,
                    "[Original narrator prompt: depict the lowest moment and quiet resolve to try differently.]",
                    "[Character A — placeholder line]: honest moment of doubt turning to determination.",
                    "Intimate close-up framing with softened lighting and restrained motion.",
                    "Reflective minor variation of the opening leitmotif.",
                    "Lighting-shift cut",
                    "Earn the climax emotionally before raising energy again.",
                ),
                _SceneSpec(
                    "Act III: Climax",
                    "climax",
                    5,
                    "[Original narrator prompt: guide the inventive, earned resolution of the core conflict.]",
                    "[Character A & B — placeholder exchange]: short decisive callback lines.",
                    "Boldest animated choreography of the episode with peak lighting contrast.",
                    "Full motif reprise synced precisely to the climactic action.",
                    "Crisp impact cut",
                    "Verify all characters, voices, and designs remain 100% original.",
                ),
                _SceneSpec(
                    "Resolution & Closing Beat",
                    "resolution",
                    3,
                    "[Original narrator prompt: warm closing reflection plus optional future-story prompt.]",
                    "[Character A — placeholder line]: concise closing button line.",
                    "Settled final composition echoing Scene 1 after growth has occurred.",
                    "Resolved harmonic cadence tapering gently under credits.",
                    "Fade to credits",
                    "Complete human review of dialogue naturalness and voice consent.",
                ),
            ),
        )

    if format_kind == "explainer":
        return _NarrativeTemplate(
            narrative_structure="Long-Form Thesis-Context-Steps-Takeaway Explainer (7 scenes)",
            synopsis=(
                f"A structured {total_duration}-second deep explainer ({title}) breaking down "
                f"{ctx} with clear context, three sequenced steps, nuance, and a practical takeaway."
            ),
            hook_concept=(
                "Open inside the first 15 seconds with a plain-language thesis stating the exact "
                "question the explainer resolves and why it matters."
            ),
            ending="Consolidate the steps into a reusable mental checklist.",
            cta="Optional calm end note inviting thoughtful follow-up questions or topic requests.",
            scenes=(
                _SceneSpec(
                    "Thesis Hook",
                    "hook",
                    2,
                    "[Original script draft: pose the central question about " + ctx + " and preview the thesis.]",
                    None,
                    "Clean animated opening framing the core paradox or visual metaphor.",
                    "Light understated opening sting tapering into a quiet bed.",
                    "Crisp cut",
                    "Narration-only. Avoid sensational phrasing.",
                ),
                _SceneSpec(
                    "Context & Why It Matters",
                    "context",
                    4,
                    "[Original script draft: provide essential background and define key terms clearly.]",
                    None,
                    "Structured timeline or layered diagram orienting the viewer cleanly.",
                    "Neutral underscore supporting measured, steady narration.",
                    "Layered graphic wipe",
                    "Flag any external facts requiring human source verification before publishing.",
                ),
                _SceneSpec(
                    "Core Step 1 (Foundations)",
                    "step_1",
                    4,
                    "[Original script draft: explain the first building block in concrete terms.]",
                    None,
                    "Clean schematic highlighting input, mechanism, and observable outcome.",
                    "Subtle chime introducing chapter 1; soft bed resumes.",
                    "Continuous pan",
                    "Keep one central concept per visual diagram.",
                ),
                _SceneSpec(
                    "Core Step 2 (Mechanics & Midpoint Insight)",
                    "turn",
                    5,
                    "[Original script draft: uncover the subtle interaction or midpoint reframe most people miss.]",
                    None,
                    "Side-by-side comparison visual exposing common vs. accurate mental model.",
                    "Gentle tonal lift signaling the key conceptual shift.",
                    "Split-screen transition",
                    "This midpoint clarity keeps longer explainers purposeful.",
                ),
                _SceneSpec(
                    "Core Step 3 (Worked Original Example)",
                    "demonstration",
                    5,
                    "[Original script draft: walk step by step through one fully original illustrative example.]",
                    None,
                    "Annotated walkthrough moving neatly through each stage of the scenario.",
                    "Steady supportive bed with restrained rhythmic cues for numbered beats.",
                    "Zoom pull-back",
                    "Label illustrative scenarios explicitly as original examples.",
                ),
                _SceneSpec(
                    "Nuance & Common Pitfalls",
                    "nuance",
                    4,
                    "[Original script draft: address limitations, trade-offs, and frequent misunderstandings honestly.]",
                    None,
                    "Simple 'works when / breaks when' matrix for quick visual recall.",
                    "Calmer, uncluttered underscore emphasizing precision.",
                    "Clean fade transition",
                    "Honest nuance builds trust without making unverified claims.",
                ),
                _SceneSpec(
                    "Takeaway & Optional CTA",
                    "takeaway",
                    3,
                    "[Original script draft: summarize the three steps into one concise takeaway and optional prompt.]",
                    None,
                    "Full summary graphic resting comfortably for note-taking or end-screen framing.",
                    "Warm resolving cadence tapering cleanly to silence.",
                    "Fade to end card",
                    "Check accuracy, citations, and captions during final human review.",
                ),
            ),
        )

    # general_video (6 scenes)
    return _NarrativeTemplate(
        narrative_structure="Long-Form Setup-Escalation-Midpoint-Synthesis Arc (6 scenes)",
        synopsis=(
            f"A developed {total_duration}-second original video ({title}) examining {ctx} "
            f"through a balanced {tone} narrative arc."
        ),
        hook_concept=(
            "Lead within the first 15 seconds with a sharp observation or visual question that "
            "clearly frames what viewers will explore."
        ),
        ending="Resolve the central question honestly and leave viewers with a clear takeaway.",
        cta="Optional restrained invitation asking viewers for their own grounded observations.",
        scenes=(
            _SceneSpec(
                "Opening Hook",
                "hook",
                2,
                "[Original script draft: frame the central question surrounding " + ctx + ".]",
                None,
                "Clean signature visual establishing tone and topic immediately.",
                "Minimal opening accent easing into subtle neutral bed.",
                "Hard cut",
                "Narration-only. Keep opening focused and free of fluff.",
            ),
            _SceneSpec(
                "Setup & Framing",
                "setup",
                4,
                "[Original script draft: outline the scope, assumptions, and what this piece will and will not claim.]",
                None,
                "Structured visual roadmap introducing 2–3 core angles clearly.",
                "Quiet conversational underscore.",
                "Smooth wipe",
                "Clarify scope early to keep expectations honest.",
            ),
            _SceneSpec(
                "Escalation & First Angle",
                "escalation",
                5,
                "[Original script draft: unpack the first main perspective with original illustrative detail.]",
                None,
                "Varied B-roll / motion-graphic plates illustrating concrete observations.",
                "Light pulse builds slight momentum.",
                "J-cut transition",
                "Avoid lifting examples or structure from source corpus items.",
            ),
            _SceneSpec(
                "Midpoint Turn / Deeper Lens",
                "turn",
                5,
                "[Original script draft: introduce the counter-perspective or deeper nuance that shifts the frame.]",
                None,
                "Contrasting visual palette or framing marking the conceptual shift.",
                "Brief dynamic pullback creating attentive breathing room.",
                "Soft dissolve",
                "Provides honest depth in place of one-note commentary.",
            ),
            _SceneSpec(
                "Peak Synthesis",
                "climax",
                5,
                "[Original script draft: bring the angles together into one clear, original synthesis.]",
                None,
                "Unified visual graphic or climactic sequence tying earlier motifs together.",
                "Warmest harmonic lift of the runtime.",
                "Measured pull-back",
                "Deliver the clearest value point here.",
            ),
            _SceneSpec(
                "Resolution & Optional CTA",
                "resolution",
                3,
                "[Original script draft: close cleanly with practical reflection and optional viewer question.]",
                None,
                "Calm closing composition with room for optional end cards.",
                "Clean resolving chord fading softly.",
                "Fade out",
                "Verify rights, captions, and disclosure labels before release.",
            ),
        ),
    )


def _build_live_template(
    format_kind: ContentFormatKind,
    total_duration: int,
    ctx: str,
    title: str,
    tone: str,
    mood: str,
    genre: str,
) -> _NarrativeTemplate:
    narration_only = format_kind in ("explainer", "music_audio")

    def _dlg(line: str) -> str | None:
        return None if narration_only else line

    kind_focus = {
        "music_video": f"live original visual-music showcase in a {genre} direction",
        "music_audio": f"live audio-first listening and arrangement session ({genre})",
        "soundtrack_video": f"live soundtrack-scored visual story showcase ({mood})",
        "story_animation": f"live original animated storytelling session ({tone})",
        "explainer": f"live structured walkthrough and educational session ({tone})",
        "general_video": f"live editorial discussion and showcase ({tone})",
    }[format_kind]

    return _NarrativeTemplate(
        narrative_structure="Live 5-Segment Broadcast Rundown",
        synopsis=(
            f"A {total_duration}-second live broadcast rundown ({title}) framed as a {kind_focus} "
            f"exploring {ctx} with room for real-time moderation and audience check-ins."
        ),
        hook_concept=(
            "Use the first 20 seconds to greet joining viewers warmly, state the session plan in "
            "one sentence, and invite an early low-friction prompt."
        ),
        ending="Summarize key highlights from the session and close smoothly on schedule.",
        cta="Optional closing note announcing how to submit questions or themes for the next broadcast.",
        scenes=(
            _SceneSpec(
                "Welcome / Opening",
                "hook",
                1,
                "[Live host draft: welcome viewers, state today's original focus around " + ctx + ", and outline the rundown.]",
                _dlg("[Host / live cue]: 'Welcome in—drop one word in chat describing what brought you here today.'"),
                "Clean broadcast starting frame with concise rundown lower-third and clear audio check.",
                "Short licensed intro bumper fading cleanly under live host mic.",
                "Direct switch to main camera/stage",
                "Confirm latency buffer, captioning, and chat moderation rules before going live.",
            ),
            _SceneSpec(
                "Segment 1 (Core Feature / Setup)",
                "setup",
                3,
                "[Live host draft: present the opening original showcase, track, story beat, or foundation concept.]",
                _dlg("[Host / guest cue]: brief guided reflection introducing the first feature beat."),
                "Primary showcase scene (media player, storyboard deck, or visual canvas) with subtle frame overlay.",
                "Low-level licensed bed or featured original audio track mixed cleanly.",
                "Scene switch with quick verbal signpost",
                "Keep a static fallback slate ready in case of live playback glitches.",
            ),
            _SceneSpec(
                "Interactive Midpoint",
                "interactive_midpoint",
                3,
                "[Live host draft: pause to answer curated audience questions or run a simple live choice.]",
                _dlg("[Host / audience cue]: read 1–2 moderated questions aloud and acknowledge live themes."),
                "Two-zone layout pairing speaker/canvas with moderated question highlights (no unvetted handles).",
                "Drop music bed low or mute so conversational clarity leads.",
                "Verbal recap back to main canvas",
                "Keep human moderation active; never promise unverified live results.",
            ),
            _SceneSpec(
                "Climax / Feature Showcase",
                "climax",
                3,
                "[Live host draft: deliver the main peak reveal, extended original piece, or worked synthesis.]",
                _dlg("[Host / guest cue]: highlight the pivotal choice or element viewers should notice."),
                "Full-focus feature layout minimizing overlay clutter during the centerpiece moment.",
                "Feature soundtrack or original arrangement plays cleanly at primary level.",
                "Gentle swell into wrap-up",
                "Double-check third-party licensing so live streams stay claim-free.",
            ),
            _SceneSpec(
                "Wrap-Up & Close",
                "resolution",
                1,
                "[Live host draft: recap the session's takeaways, thank participants, and share optional next-session note.]",
                _dlg("[Host / live cue]: 'Thanks for joining—share one topic you would like explored next time.'"),
                "Clean wrap-up slate summarizing original credits and disclosure note.",
                "Gentle licensed outro theme fading down on sign-off.",
                "Clean stream stop",
                "Review replay chapter notes and retention checklist after broadcast.",
            ),
        ),
    )


def _build_unknown_template(
    format_kind: ContentFormatKind,
    total_duration: int,
    ctx: str,
    title: str,
    tone: str,
    mood: str,
    genre: str,
) -> _NarrativeTemplate:
    suffix = _unknown_format_suffix()
    narration_only = format_kind in ("explainer", "music_audio")

    def _dlg(line: str) -> str | None:
        return None if narration_only else line

    structure_by_kind = {
        "music_video": "Adaptable 5-Scene Music Video Skeleton (Format Length Unconfirmed)",
        "music_audio": "Adaptable 5-Scene Audio-First Skeleton (Format Length Unconfirmed)",
        "soundtrack_video": "Adaptable 5-Scene Visual Soundtrack Skeleton (Format Length Unconfirmed)",
        "story_animation": "Adaptable 5-Scene Animated Story Skeleton (Format Length Unconfirmed)",
        "explainer": "Adaptable 5-Scene Explainer Skeleton (Format Length Unconfirmed)",
        "general_video": "Adaptable 5-Scene General Narrative Skeleton (Format Length Unconfirmed)",
    }

    return _NarrativeTemplate(
        narrative_structure=structure_by_kind[format_kind],
        synopsis=(
            f"An adaptable {total_duration}-second planning draft ({title}) around {ctx} in a "
            f"{tone} / {mood} register ({genre}). Length and aspect framing are unconfirmed and "
            "must be finalized intentionally before production."
        ),
        hook_concept=(
            "Open with a single format-flexible visual or sonic hook that remains legible whether "
            "you finalize as vertical short-form or horizontal long-form."
        ),
        ending="Close cleanly with an adaptable tail that scales up or trims down once runtime is locked.",
        cta=(
            None
            if format_kind == "music_audio"
            else "Optional adaptable closing note once final publishing format is chosen."
        ),
        scenes=(
            _SceneSpec(
                "Adaptable Hook",
                "hook",
                1,
                "[Original draft: flexible opening line or motif introducing " + ctx + ".]",
                _dlg("[Optional cue: concise opening line workable across short or long edits.]"),
                "Center-weighted hero framing safe for both 16:9 and 9:16 crops.",
                "Immediate original cue establishing mood without locking fixed intro length.",
                "Clean cut",
                "Keep critical focal subject centered until aspect framing is finalized." + suffix,
            ),
            _SceneSpec(
                "Setup / Context",
                "setup",
                2,
                "[Original draft: establish core premise, setting, or background concisely.]",
                _dlg("[Optional cue: brief line naming stakes or central question.]"),
                "Modular establishing visual that can expand with extra beats if lengthened.",
                "Foundational bed/groove supporting steady pacing.",
                "Smooth cut",
                "Tag expandable B-roll notes here if moving to a longer runtime." + suffix,
            ),
            _SceneSpec(
                "Core Feature / Development",
                "development",
                3,
                "[Original draft: deliver the main refrain, story escalation, or central demonstration.]",
                _dlg("[Optional cue: primary beat line reflecting core conflict or theme.]"),
                "Primary showcase sequence capturing the distinctive original identity.",
                "Main dynamic peak or harmonic theme.",
                "Match cut or dissolve",
                "Designed to split into Verse/Chorus or multiple steps if expanded." + suffix,
            ),
            _SceneSpec(
                "Turn / Contrast",
                "turn",
                2,
                "[Original draft: introduce a contrasting perspective, bridge, or visual shift.]",
                None,
                "Secondary angle or palette shift refreshing viewer attention.",
                "Brief textural pullback creating clear dynamic contrast.",
                "Soft dissolve",
                "Can tighten for compact edits or broaden into a full midpoint turn." + suffix,
            ),
            _SceneSpec(
                "Adaptable Close",
                "resolution",
                1,
                "[Original draft: resolve the central motif cleanly and keep ending modular.]",
                _dlg("[Optional cue: soft closing callback line.]"),
                "Balanced final frame leaving neutral margin for final aspect crop.",
                "Clean harmonic resolution or fadeable tail.",
                "Clean fade",
                "Finalize target duration, aspect ratio, and disclosure checks before shooting." + suffix,
            ),
        ),
    )


def build_script_plan(
    opp: Opportunity,
    direction: CreativeDirection,
    target_duration_seconds: int | None = None,
) -> ScriptPlan:
    """Build a deterministic, original ScriptPlan aligned to opp and direction.

    Validates duration against format constraints, partitions [0, target_duration_seconds]
    contiguously across scenes, preserves multilingual/country separation, and scrubs any
    exact supporting source video titles.
    """
    total_duration = resolve_duration_seconds(opp, target_duration_seconds)
    source_titles = collect_source_titles(opp)
    ctx = _theme_context(opp)

    format_kind: ContentFormatKind = direction.format_kind
    title = direction.title or f"Original {format_phrase(opp.format_type)} concept"
    tone = direction.tone or "measured and clear"
    mood = direction.mood or "reflective"
    genre = direction.genre or "original contemporary"

    if opp.format_type is FormatType.SHORT_FORM:
        template = _build_short_form_template(
            format_kind, total_duration, ctx, title, tone, mood, genre
        )
    elif opp.format_type is FormatType.LONG_FORM:
        template = _build_long_form_template(
            format_kind, total_duration, ctx, title, tone, mood, genre
        )
    elif opp.format_type is FormatType.LIVE:
        template = _build_live_template(
            format_kind, total_duration, ctx, title, tone, mood, genre
        )
    else:
        template = _build_unknown_template(
            format_kind, total_duration, ctx, title, tone, mood, genre
        )

    durations = _allocate_durations(total_duration, [s.weight for s in template.scenes])
    hook_window = _hook_window_seconds(opp.format_type, total_duration)

    scenes: list[ScriptScene] = []
    beats: list[dict[str, object]] = []
    cursor = 0
    for idx, (spec, dur) in enumerate(zip(template.scenes, durations), start=1):
        start_s = cursor
        end_s = cursor + dur
        cursor = end_s

        scene = ScriptScene(
            scene_number=idx,
            label=scrub_text(spec.label, source_titles),
            purpose=spec.purpose,
            duration_seconds=dur,
            start_second=start_s,
            end_second=end_s,
            voiceover=scrub_text(spec.voiceover, source_titles),
            dialogue=scrub_text(spec.dialogue, source_titles) if spec.dialogue is not None else None,
            visual_action=scrub_text(spec.visual_action, source_titles),
            audio_music_cue=scrub_text(spec.audio_music_cue, source_titles),
            transition=scrub_text(spec.transition, source_titles),
            notes=scrub_text(spec.notes, source_titles),
        )
        scenes.append(scene)
        beats.append(
            {
                "beat_number": idx,
                "scene_number": idx,
                "name": scene.label,
                "purpose": scene.purpose,
                "start_second": start_s,
                "end_second": end_s,
                "duration_seconds": dur,
            }
        )

    creator_country = opp.country if opp.country_basis == "creator" else None
    discovery_country = opp.country if opp.country_basis == "discovery" else None

    return ScriptPlan(
        synopsis=scrub_text(template.synopsis, source_titles),
        hook_concept=scrub_text(template.hook_concept, source_titles),
        hook_window_seconds=hook_window,
        narrative_structure=scrub_text(template.narrative_structure, source_titles),
        beats=tuple(beats),
        scenes=tuple(scenes),
        ending=scrub_text(template.ending, source_titles),
        cta=scrub_text(template.cta, source_titles) if template.cta is not None else None,
        target_duration_seconds=total_duration,
        format_type=opp.format_type.value,
        language_code=opp.language_code,
        language_note=scrub_text(_language_note(opp.language_code), source_titles),
        native_quality_verified=False,
        creator_country=creator_country,
        discovery_country=discovery_country,
        originality_note=_originality_note(),
        template_version=SCRIPT_ENGINE_VERSION,
    )
