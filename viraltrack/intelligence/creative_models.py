"""Shared Phase 3D domain models, constants, and pure helpers for the Intelligence-to-Creation Bridge.

Zero I/O, zero LLM dependency, zero external dependencies (stdlib + internal taxonomy/opportunities).
Preserves all Phase 3C invariants:
- Five independent assessment dimensions (never combined into a composite score).
- Unknown stays distinct from zero.
- language_code, creator_country, and discovery_country remain separate concepts.
- Real, demo, and test data provenance remain distinguishable.
- Exported creative assets and manifests never embed source titles, creator names, raw views, or transcripts.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from viraltrack.intelligence.classifier import CLASSIFIER_VERSION
from viraltrack.intelligence.music import MUSIC_RULES_VERSION
from viraltrack.intelligence.opportunities import (
    CATEGORY_NOUN,
    CATEGORY_PLURAL,
    COUNTRIES,
    COUNTRY_LABELS,
    FORMAT_PHRASE,
    LANGUAGES,
    RIGHTS_CHECKLIST,
    Opportunity,
)
from viraltrack.intelligence.taxonomy import ContentCategory, FormatType

# ---- Version constants ----
PACKAGE_SCHEMA_VERSION = "creative-package/1.0.0"
MANIFEST_SCHEMA_VERSION = "production-manifest/1.0.0"
SUPPORTED_MANIFEST_VERSIONS: frozenset[str] = frozenset({MANIFEST_SCHEMA_VERSION})
STRATEGY_ENGINE_VERSION = "creative-strategy/1.0.0"
SCRIPT_ENGINE_VERSION = "script-engine/1.0.0"
AUDIO_ENGINE_VERSION = "audio-direction/1.0.0"
VISUAL_ENGINE_VERSION = "visual-direction/1.0.0"
MANIFEST_BUILDER_VERSION = "manifest-builder/1.0.0"
GENERATION_METHOD = "deterministic_template"

# ---- Allowed enums / literals ----
AspectRatio = Literal["16:9", "9:16", "1:1"]
VALID_ASPECT_RATIOS: tuple[AspectRatio, ...] = ("16:9", "9:16", "1:1")
PackageStatus = Literal["draft", "needs_review", "validated"]
ChecklistStatus = Literal["pending", "confirmed", "not_applicable"]
RiskLevel = Literal["low", "moderate", "high"]
DataOriginLiteral = Literal["real_provider_data", "demo", "test"]
ContentFormatKind = Literal["music_video", "music_audio", "soundtrack_video", "story_animation", "explainer", "general_video"]

# ---- Canonical 7-item originality & rights checklist (aligned with opportunities.RIGHTS_CHECKLIST
#      and docs/phase-3ab/CREATIVE_BRIEF_CONTRACT.md) ----
CHECKLIST_SPECS: tuple[tuple[str, str, str, RiskLevel, bool], ...] = (
    (
        "orig_new_work",
        RIGHTS_CHECKLIST[0],
        "Confirm premise, script, dialogue, lyrics, and narrative structure were written independently.",
        "high",
        True,
    ),
    (
        "orig_no_voice_clone",
        RIGHTS_CHECKLIST[1],
        "Verify any voice talent or synthetic voice is authorized in writing and does not imitate a real person.",
        "high",
        True,
    ),
    (
        "orig_own_identity",
        RIGHTS_CHECKLIST[2],
        "Confirm characters, artwork, thumbnails, framing, logos, and visual identities are original.",
        "high",
        True,
    ),
    (
        "rights_tool_terms",
        RIGHTS_CHECKLIST[3],
        "Archive commercial-use license terms for every image, audio, voice, and video generation tool used.",
        "moderate",
        True,
    ),
    (
        "rights_disclosure",
        RIGHTS_CHECKLIST[4],
        "Apply platform altered/synthetic media disclosure labels wherever realistic AI content is depicted.",
        "moderate",
        True,
    ),
    (
        "rights_third_party_assets",
        RIGHTS_CHECKLIST[5],
        "Document provenance and license scope for all samples, stock assets, fonts, sound effects, and textures.",
        "moderate",
        True,
    ),
    (
        "rights_legal_review",
        RIGHTS_CHECKLIST[6],
        "Escalate to qualified legal counsel before commercial release whenever rights or similarity are uncertain.",
        "high",
        True,
    ),
)

CHECKLIST_DISCLAIMER = (
    "This checklist supports human review only. It is not legal advice, not proof of copyright clearance, "
    "and not an automated similarity or originality detector. Qualified human review is required before "
    "production and publication."
)

# Forbidden phrases in generated explanatory/template prose so responses stay compliant with guard.py.
PROHIBITED_PROSE_PATTERN = re.compile(
    r"per subscriber|outlier|\bviral\b|viral[ _]score|acceleration|\brpm\b|\bvsr\b",
    re.IGNORECASE,
)

# Restricted keys (synced with viraltrack/api/guard.py._FORBIDDEN plus prototype-pollution & secret keys)
# that must never appear in imported/exported manifests.
PROTOTYPE_POLLUTION_KEYS: frozenset[str] = frozenset({"__proto__", "constructor", "prototype"})

FORBIDDEN_MANIFEST_KEYS: frozenset[str] = frozenset(
    {
        "acceleration",
        "outlierscore",
        "outlierscoreageadjusted",
        "outlierscorenexlev",
        "outlierscorerolling",
        "outlierscoreperiod",
        "outlierband",
        "viralscore",
        "projected30dviews",
        "estimatedrpm",
        "estimatedrpmrange",
        "isshort",
        "shortformlabel",
        "semanticscore",
        "baselinemedianviews",
        "baselinemedianviewsperiod",
        "vsr",
        "vph24h",
        "scoreband",
        "viewvelocity",
        "breakoutscore",
        "discoveryscore",
        "viewsperfollower",
        "viewsperhour24h",
        "viewspersubscriber",
        "viewsgained24h",
        "transcript",
        "rawpayload",
        "apikey",
        "password",
        "secret",
        "accesstoken",
        "cookie",
        "proto",
        "constructor",
        "prototype",
    }
)

# ---- Pure shared helpers ----


def deterministic_id(prefix: str, *parts: str, length: int = 12) -> str:
    """Return a stable, lowercase hex identifier derived strictly from inputs (no RNG, no clock)."""
    clean_prefix = re.sub(r"[^a-z0-9_-]", "", prefix.lower()) or "id"
    payload = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:length]
    return f"{clean_prefix}_{digest}"


def safe_utc(dt: datetime | None) -> datetime | None:
    """Normalize a datetime to aware UTC; return None when absent."""
    if dt is None:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def language_display(code: str | None) -> str:
    """Human-readable language name without ever inferring country."""
    if not code:
        return "unspecified language"
    return LANGUAGES.get(code, code)


def country_display(code: str | None, basis: str) -> str:
    """Human-readable country label preserving creator vs discovery basis."""
    if not code:
        return "unknown creator country" if basis == "creator" else "outside regional collections"
    return COUNTRY_LABELS.get(code, COUNTRIES.get(code, code))


def default_aspect_ratio(format_type: FormatType) -> AspectRatio:
    """Choose the default aspect ratio strictly from format type."""
    if format_type is FormatType.SHORT_FORM:
        return "9:16"
    return "16:9"


def resolve_aspect_ratio(format_type: FormatType, requested: str | None = None) -> AspectRatio:
    """Validate requested aspect ratio or fall back to format default."""
    if requested is None:
        return default_aspect_ratio(format_type)
    if requested not in VALID_ASPECT_RATIOS:
        raise ValueError(
            f"Unsupported aspect_ratio {requested!r}; expected one of {', '.join(VALID_ASPECT_RATIOS)}"
        )
    return requested  # type: ignore[return-value]


def theme_terms(opp: Opportunity, limit: int = 6) -> tuple[str, ...]:
    """Return high-level recurring metadata theme words only (never raw source titles)."""
    seen: list[str] = []
    for term, _count in opp.themes:
        cleaned = str(term).strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
        if len(seen) >= limit:
            break
    return tuple(seen)


def has_sufficient_evidence(opp: Opportunity) -> bool:
    """Determine whether an opportunity has enough observed evidence for full multi-concept generation."""
    lc_stage = str(opp.lifecycle.get("stage", "insufficient_evidence"))
    if opp.item_count < 3:
        return False
    if lc_stage == "insufficient_evidence":
        return False
    return True


def infer_format_kind(opp: Opportunity) -> ContentFormatKind:
    """Infer an honest creative format subtype from category and recurring themes without forcing fit."""
    if opp.category is ContentCategory.AI_MUSIC_VIDEO:
        return "music_video"
    if opp.category is ContentCategory.AI_MUSIC_AUDIO:
        return "music_audio"
    if opp.category is ContentCategory.AI_VIDEO_WITH_MUSIC:
        return "soundtrack_video"
    if opp.category is ContentCategory.AI_NORMAL_VIDEO:
        lower_terms = {t.lower() for t in theme_terms(opp, limit=12)}
        explainer_cues = {
            "explainer", "explained", "explain", "tutorial", "guide", "facts", "science",
            "history", "lesson", "learn", "education", "educational", "tips", "howto", "analysis",
        }
        story_cues = {
            "story", "stories", "tale", "animation", "animated", "cartoon", "anime", "myth",
            "fable", "drama", "horror", "fantasy", "scifi", "adventure", "character", "bedtime",
        }
        if lower_terms & explainer_cues and not (lower_terms & story_cues):
            return "explainer"
        if lower_terms & story_cues:
            return "story_animation"
        return "general_video"
    return "general_video"


def default_duration_seconds(opp: Opportunity) -> int:
    """Pick a deterministic target duration from format and supporting item durations (never 0)."""
    lengths = sorted(
        int(m.content.duration_seconds)
        for m in opp.evidence
        if m.content.duration_seconds is not None and m.content.duration_seconds > 0
    )
    if opp.format_type is FormatType.SHORT_FORM:
        if lengths:
            mid = lengths[len(lengths) // 2]
            return max(15, min(180, mid))
        return 60
    if opp.format_type is FormatType.LONG_FORM:
        if lengths:
            mid = lengths[len(lengths) // 2]
            return max(185, min(900, mid))
        return 300
    if opp.format_type is FormatType.LIVE:
        if lengths:
            mid = lengths[len(lengths) // 2]
            return max(300, min(3600, mid))
        return 900
    # FormatType.UNKNOWN: pick an intentional, neutral sample duration clearly marked as needing choice.
    if lengths:
        mid = lengths[len(lengths) // 2]
        return max(30, min(600, mid))
    return 120


def resolve_duration_seconds(opp: Opportunity, requested: int | None = None) -> int:
    """Validate an explicit duration request against format constraints or compute the default."""
    if requested is None:
        return default_duration_seconds(opp)
    if requested < 15 or requested > 3600:
        raise ValueError("target_duration_seconds must be between 15 and 3600")
    if opp.format_type is FormatType.SHORT_FORM and requested > 180:
        raise ValueError("short_form target_duration_seconds cannot exceed 180 seconds")
    if opp.format_type is FormatType.LONG_FORM and requested <= 180:
        raise ValueError("long_form target_duration_seconds must be greater than 180 seconds")
    return requested


def category_nouns(category: ContentCategory) -> tuple[str, str]:
    """Return (singular noun, plural phrase) for a content category."""
    return (
        CATEGORY_NOUN.get(category, "video"),
        CATEGORY_PLURAL.get(category, "AI videos"),
    )


def format_phrase(format_type: FormatType) -> str:
    """Human-readable format phrase (never calls short_form a YouTube Short)."""
    return FORMAT_PHRASE.get(format_type, "unknown-length")


def scrub_text(text: str, source_titles: Sequence[str] = ()) -> str:
    """Ensure generated template text never leaks exact source titles."""
    cleaned = text
    for title in source_titles:
        t = (title or "").strip()
        if len(t) >= 4 and t.lower() in cleaned.lower():
            cleaned = re.sub(re.escape(t), "[original concept]", cleaned, flags=re.IGNORECASE)
    return cleaned


def collect_source_titles(opp: Opportunity) -> tuple[str, ...]:
    """Collect supporting item titles for leak-checking tests/guards only (never embedded in exports)."""
    return tuple(
        str(m.content.title).strip()
        for m in opp.evidence
        if m.content.title and str(m.content.title).strip()
    )


def build_evidence_snapshot(opp: Opportunity, data_origin: str) -> dict[str, object]:
    """Build a non-predictive, source-title-free evidence snapshot safe for Phase 4 export."""
    mom = opp.assessment.get("momentum", {})
    fresh = opp.assessment.get("freshness", {})
    comp = opp.assessment.get("competition", {})
    conf = opp.assessment.get("evidence_confidence", {})
    repro = opp.assessment.get("reproducibility", {})
    obs = opp.observation_coverage or {}

    return {
        "opportunity_key": opp.key,
        "opportunity_title": opp.title or f"{opp.category.value} ({opp.format_type.value})",
        "category": opp.category.value,
        "format_type": opp.format_type.value,
        "format_note": (
            "short_form is a length tag (1 to 180 s), not a platform-verified Shorts classification."
            if opp.format_type is FormatType.SHORT_FORM
            else "Format reflects collected metadata; verify final publishing specs manually."
        ),
        "language_code": opp.language_code,
        "creator_country": opp.country if opp.country_basis == "creator" else None,
        "discovery_country": opp.country if opp.country_basis == "discovery" else None,
        "country_basis": opp.country_basis,
        "country_note": (
            "Creator country is self-declared and unverified; never inferred from language and not audience country."
            if opp.country_basis == "creator"
            else "Discovery market is the regional collection query market; not creator or audience country."
        ),
        "supporting_item_count": opp.item_count,
        "distinct_creator_count": int(comp.get("distinct_creators", 0) or 0),
        "lifecycle_stage": str(opp.lifecycle.get("stage", "insufficient_evidence")),
        "recurring_themes": [
            {"term": str(t), "items": int(c)} for t, c in opp.themes[:6]
        ],
        "dimensions": {
            "momentum": {
                "level": str(mom.get("level", "not_enough_data")),
                "evidence_label": str(mom.get("evidence_label", "insufficient_evidence")),
                "eligible_items": int(mom.get("eligible_items", 0) or 0),
                "total_items": int(mom.get("total_items", opp.item_count) or 0),
                "reason": str(mom.get("reason", "")),
            },
            "freshness": {
                "level": str(fresh.get("level", "unknown")),
                "reason": str(fresh.get("reason", "")),
            },
            "competition": {
                "level": str(comp.get("level", "low")),
                "distinct_creators": int(comp.get("distinct_creators", 0) or 0),
                "group_items": int(comp.get("group_items", opp.item_count) or 0),
                "reason": str(comp.get("reason", "")),
            },
            "evidence_confidence": {
                "level": str(conf.get("level", "low")),
                "strong_ai_evidence": int(conf.get("strong_ai_evidence", 0) or 0),
                "supporting_items": int(conf.get("supporting_items", opp.item_count) or 0),
                "completeness_ratio": float(conf.get("completeness_ratio", 0.0) or 0.0),
                "factors": [str(f) for f in conf.get("factors", ())],
            },
            "reproducibility": {
                "level": str(repro.get("level", "owner_assessment_required")),
                "production_difficulty": str(repro.get("production_difficulty", "unknown")),
                "difficulty_basis": str(repro.get("difficulty_basis", "")),
                "reason": str(repro.get("reason", "")),
            },
        },
        "observation_source_status": str(obs.get("source_status", "not_requested")),
        "data_origin": data_origin,
        "classifier_version": CLASSIFIER_VERSION,
        "music_rules_version": MUSIC_RULES_VERSION,
        "assessment_method_version": str(opp.assessment.get("method_version", "opportunity-dimensions/1.1.0")),
        "lifecycle_method_version": str(opp.lifecycle.get("method_version", "opportunity-lifecycle/1.0.0")),
        "validation_note": (
            "Descriptive corpus evidence only. Coming from an opportunity does not validate a creative idea "
            "or predict reach, audience interest, or performance."
        ),
        "evidence_retention_note": (
            "Exported packages intentionally exclude source video titles, creator names, thumbnails, "
            "transcripts, and raw view counts so creative artifacts do not retain platform source records."
        ),
        "limitations": [str(x) for x in opp.explanation.get("unknowns_and_limitations", ())],
    }


def build_originality_review(opp: Opportunity, format_kind: ContentFormatKind) -> dict[str, object]:
    """Build the extended 7-item originality & rights checklist with transparent risk warnings."""
    checklist = [
        {
            "id": cid,
            "statement": statement,
            "review_guidance": guidance,
            "risk_level": risk,
            "requires_human_review": req_human,
            "status": "pending",
        }
        for cid, statement, guidance, risk, req_human in CHECKLIST_SPECS
    ]

    warnings: list[str] = [
        "No automated copyright, melody, lyric, or visual similarity detector was run.",
        "Human review is required before production and again before publication.",
    ]
    if format_kind in ("music_video", "music_audio"):
        warnings.append(
            "Music projects require extra human checks for melodic similarity, lyrical originality, "
            "voice consent, and commercial licensing of AI audio tools."
        )
    if opp.language_code and opp.language_code != "en":
        warnings.append(
            f"Script metadata targets language '{opp.language_code}'. Have a fluent speaker review cultural "
            "context, phrasing, idioms, and pronunciation before production."
        )
    if opp.assessment.get("evidence_confidence", {}).get("level") == "low":
        warnings.append(
            "Supporting opportunity evidence confidence is low. Treat all creative directions as exploratory "
            "hypotheses rather than validated patterns."
        )
    if opp.lifecycle.get("stage") == "insufficient_evidence":
        warnings.append(
            "Opportunity lifecycle is 'insufficient_evidence'; verify manually whether this concept fits "
            "your audience goals."
        )

    return {
        "checklist": checklist,
        "risk_warnings": warnings,
        "overall_status": "needs_review",
        "human_review_required": True,
        "legal_clearance_claimed": False,
        "automated_similarity_checked": False,
        "disclaimer": CHECKLIST_DISCLAIMER,
    }


def resolve_data_origin(opp: Opportunity, fallback: str = "real_provider_data") -> DataOriginLiteral:
    """Derive provenance strictly from supporting evidence items or explicit fallback."""
    origins = {m.content.origin.value for m in opp.evidence if hasattr(m.content, "origin")}
    if "test" in origins:
        return "test"
    if "demo" in origins:
        return "demo"
    if "real_provider_data" in origins:
        return "real_provider_data"
    if fallback in ("real_provider_data", "demo", "test"):
        return fallback  # type: ignore[return-value]
    return "real_provider_data"


# ---- Frozen dataclasses shared across workstream engines ----


@dataclass(frozen=True)
class CreativeDirection:
    direction_id: str
    slug: str
    title: str
    core_premise: str
    audience_need: str
    intended_audience: str
    opportunity_relevance: str
    observed_patterns: tuple[str, ...]
    originality_thesis: str
    format_kind: ContentFormatKind
    language_code: str | None
    format_type: str
    tone: str
    mood: str
    genre: str
    content_objective: str
    differentiation_strategy: str
    production_complexity: str
    required_assets: tuple[str, ...]
    assumptions: tuple[str, ...]
    evidence_limitations: tuple[str, ...]
    is_cautious_fallback: bool = False
    template_version: str = STRATEGY_ENGINE_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "direction_id": self.direction_id,
            "slug": self.slug,
            "title": self.title,
            "core_premise": self.core_premise,
            "audience_need": self.audience_need,
            "intended_audience": self.intended_audience,
            "opportunity_relevance": self.opportunity_relevance,
            "observed_patterns": list(self.observed_patterns),
            "originality_thesis": self.originality_thesis,
            "format_kind": self.format_kind,
            "language_code": self.language_code,
            "format_type": self.format_type,
            "tone": self.tone,
            "mood": self.mood,
            "genre": self.genre,
            "content_objective": self.content_objective,
            "differentiation_strategy": self.differentiation_strategy,
            "production_complexity": self.production_complexity,
            "required_assets": list(self.required_assets),
            "assumptions": list(self.assumptions),
            "evidence_limitations": list(self.evidence_limitations),
            "is_cautious_fallback": self.is_cautious_fallback,
            "template_version": self.template_version,
        }


@dataclass(frozen=True)
class ScriptScene:
    scene_number: int
    label: str
    purpose: str
    duration_seconds: int
    start_second: int
    end_second: int
    voiceover: str
    dialogue: str | None
    visual_action: str
    audio_music_cue: str
    transition: str
    notes: str

    def to_dict(self) -> dict[str, object]:
        return {
            "scene_number": self.scene_number,
            "label": self.label,
            "purpose": self.purpose,
            "duration_seconds": self.duration_seconds,
            "start_second": self.start_second,
            "end_second": self.end_second,
            "voiceover": self.voiceover,
            "dialogue": self.dialogue,
            "visual_action": self.visual_action,
            "audio_music_cue": self.audio_music_cue,
            "transition": self.transition,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class ScriptPlan:
    synopsis: str
    hook_concept: str
    hook_window_seconds: int
    narrative_structure: str
    beats: tuple[dict[str, object], ...]
    scenes: tuple[ScriptScene, ...]
    ending: str
    cta: str | None
    target_duration_seconds: int
    format_type: str
    language_code: str | None
    language_note: str
    native_quality_verified: bool
    creator_country: str | None
    discovery_country: str | None
    originality_note: str
    template_version: str = SCRIPT_ENGINE_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "synopsis": self.synopsis,
            "hook_concept": self.hook_concept,
            "hook_window_seconds": self.hook_window_seconds,
            "narrative_structure": self.narrative_structure,
            "beats": [dict(b) for b in self.beats],
            "scenes": [s.to_dict() for s in self.scenes],
            "ending": self.ending,
            "cta": self.cta,
            "target_duration_seconds": self.target_duration_seconds,
            "format_type": self.format_type,
            "language_code": self.language_code,
            "language_note": self.language_note,
            "native_quality_verified": self.native_quality_verified,
            "creator_country": self.creator_country,
            "discovery_country": self.discovery_country,
            "originality_note": self.originality_note,
            "template_version": self.template_version,
        }


@dataclass(frozen=True)
class AudioDirection:
    applicable: bool
    vocal_target: Literal["VOCAL", "INSTRUMENTAL", "UNKNOWN"]
    style_targets: tuple[str, ...]
    observed_vocal_counts: dict[str, int]
    observed_style_counts: dict[str, int]
    mood: str
    emotional_progression: tuple[str, ...]
    genre_direction: str
    tempo_bpm_min: int | None
    tempo_bpm_max: int | None
    instrumentation: tuple[str, ...]
    vocal_direction: str
    arrangement_sections: tuple[dict[str, object], ...]
    scene_music_cues: tuple[dict[str, object], ...]
    sound_effects_and_ambience: tuple[str, ...]
    voiceover_requirements: str
    mixing_considerations: tuple[str, ...]
    rights_note: str
    music_rules_version: str = MUSIC_RULES_VERSION
    template_version: str = AUDIO_ENGINE_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "applicable": self.applicable,
            "vocal_target": self.vocal_target,
            "style_targets": list(self.style_targets),
            "observed_vocal_counts": dict(self.observed_vocal_counts),
            "observed_style_counts": dict(self.observed_style_counts),
            "mood": self.mood,
            "emotional_progression": list(self.emotional_progression),
            "genre_direction": self.genre_direction,
            "tempo_bpm_min": self.tempo_bpm_min,
            "tempo_bpm_max": self.tempo_bpm_max,
            "instrumentation": list(self.instrumentation),
            "vocal_direction": self.vocal_direction,
            "arrangement_sections": [dict(s) for s in self.arrangement_sections],
            "scene_music_cues": [dict(c) for c in self.scene_music_cues],
            "sound_effects_and_ambience": list(self.sound_effects_and_ambience),
            "voiceover_requirements": self.voiceover_requirements,
            "mixing_considerations": list(self.mixing_considerations),
            "rights_note": self.rights_note,
            "music_rules_version": self.music_rules_version,
            "template_version": self.template_version,
        }


@dataclass(frozen=True)
class VisualSceneDirection:
    scene_number: int
    duration_seconds: int
    purpose: str
    visual_description: str
    shot_type: str
    camera_movement: str
    subject_and_action: str
    composition_and_framing: str
    lighting_and_atmosphere: str
    color_palette: str
    animation_or_motion: str
    transition_to_next: str
    required_asset_types: tuple[str, ...]
    text_or_captions: str
    audio_sync_cue: str

    def to_dict(self) -> dict[str, object]:
        return {
            "scene_number": self.scene_number,
            "duration_seconds": self.duration_seconds,
            "purpose": self.purpose,
            "visual_description": self.visual_description,
            "shot_type": self.shot_type,
            "camera_movement": self.camera_movement,
            "subject_and_action": self.subject_and_action,
            "composition_and_framing": self.composition_and_framing,
            "lighting_and_atmosphere": self.lighting_and_atmosphere,
            "color_palette": self.color_palette,
            "animation_or_motion": self.animation_or_motion,
            "transition_to_next": self.transition_to_next,
            "required_asset_types": list(self.required_asset_types),
            "text_or_captions": self.text_or_captions,
            "audio_sync_cue": self.audio_sync_cue,
        }


@dataclass(frozen=True)
class VisualDirection:
    aspect_ratio: AspectRatio
    style_summary: str
    visual_identity_note: str
    character_consistency_note: str
    color_script: str
    typography_and_captions: str
    disclosure_reminder: str
    scenes: tuple[VisualSceneDirection, ...]
    asset_requirements: tuple[dict[str, object], ...]
    rights_note: str
    template_version: str = VISUAL_ENGINE_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "aspect_ratio": self.aspect_ratio,
            "style_summary": self.style_summary,
            "visual_identity_note": self.visual_identity_note,
            "character_consistency_note": self.character_consistency_note,
            "color_script": self.color_script,
            "typography_and_captions": self.typography_and_captions,
            "disclosure_reminder": self.disclosure_reminder,
            "scenes": [s.to_dict() for s in self.scenes],
            "asset_requirements": [dict(a) for a in self.asset_requirements],
            "rights_note": self.rights_note,
            "template_version": self.template_version,
        }


def check_dict_forbidden_keys(value: object, path: str = "$") -> list[str]:
    """Recursively find forbidden/restricted metric, secret, or prototype-pollution keys."""
    errors: list[str] = []
    if isinstance(value, Mapping):
        for k, v in value.items():
            if isinstance(k, str):
                norm = re.sub(r"[^a-z0-9]", "", k.lower())
                if k in PROTOTYPE_POLLUTION_KEYS or norm in FORBIDDEN_MANIFEST_KEYS:
                    errors.append(f"Forbidden key {k!r} at {path}")
            errors.extend(check_dict_forbidden_keys(v, f"{path}.{k}"))
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            errors.extend(check_dict_forbidden_keys(item, f"{path}[{idx}]"))
    return errors
