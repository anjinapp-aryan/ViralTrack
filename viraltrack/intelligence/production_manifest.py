"""Versioned Phase 4 production manifest builder, package assembler, and untrusted-input validator.

Pure, deterministic, zero I/O, zero LLM.
Integrates:
- creative_strategy.py  (Agent A)
- script_engine.py      (Agent B)
- audio_direction.py    (Agent C)
- visual_direction.py   (Agent D)

Hard rules:
- Exported production-manifest/1.0.0 NEVER embeds source video titles, creator names, raw view counts,
  transcripts, thumbnails, or restricted metrics.
- validate_manifest_dict() treats every input dictionary as untrusted data (rejects oversized payloads,
  unknown keys, restricted keys, unsafe URLs, HTML/script injection, path traversal, and timing errors).
- No vendor lock-in: Phase 4 generation_instructions describe abstract capability slots only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from viraltrack.intelligence import (
    audio_direction as audio_engine,
)
from viraltrack.intelligence import (
    creative_strategy as strategy_engine,
)
from viraltrack.intelligence import (
    script_engine,
)
from viraltrack.intelligence import (
    visual_direction as visual_engine,
)
from viraltrack.intelligence.creative_models import (
    AUDIO_ENGINE_VERSION,
    CHECKLIST_SPECS,
    GENERATION_METHOD,
    MANIFEST_BUILDER_VERSION,
    MANIFEST_SCHEMA_VERSION,
    PACKAGE_SCHEMA_VERSION,
    SCRIPT_ENGINE_VERSION,
    STRATEGY_ENGINE_VERSION,
    SUPPORTED_MANIFEST_VERSIONS,
    VALID_ASPECT_RATIOS,
    VISUAL_ENGINE_VERSION,
    AudioDirection,
    CreativeDirection,
    ScriptPlan,
    VisualDirection,
    build_evidence_snapshot,
    build_originality_review,
    check_dict_forbidden_keys,
    collect_source_titles,
    deterministic_id,
    resolve_aspect_ratio,
    resolve_data_origin,
    resolve_duration_seconds,
    safe_utc,
    theme_terms,
)
from viraltrack.intelligence.opportunities import Opportunity

MAX_MANIFEST_BYTES = 512 * 1024  # 512 KiB untrusted import ceiling
PACKAGE_VERSION = "1.0.0"

_REQUIRED_CHECKLIST_IDS: frozenset[str] = frozenset(spec[0] for spec in CHECKLIST_SPECS)
_VALID_CHECKLIST_STATUSES: frozenset[str] = frozenset({"pending", "confirmed", "not_applicable"})
_VALID_CATEGORIES: frozenset[str] = frozenset(
    {"AI_MUSIC_VIDEO", "AI_MUSIC_AUDIO", "AI_VIDEO_WITH_MUSIC", "AI_NORMAL_VIDEO"}
)
_VALID_FORMATS: frozenset[str] = frozenset({"short_form", "long_form", "live", "unknown"})
_ALLOWED_MANIFEST_TOP_KEYS: frozenset[str] = frozenset(
    {
        "schema_version",
        "package_id",
        "package_version",
        "opportunity_key",
        "creative_direction_id",
        "creative_direction_title",
        "generation_method",
        "template_versions",
        "generated_at",
        "status",
        "category",
        "format_type",
        "language_code",
        "creator_country",
        "discovery_country",
        "country_basis",
        "opportunity_theme",
        "target_duration_seconds",
        "aspect_ratio",
        "script",
        "visual_direction",
        "audio_direction",
        "voice_requirements",
        "asset_requirements",
        "generation_instructions",
        "originality_and_rights",
        "evidence_and_provenance",
        "assumptions_and_limitations",
    }
)
_UNSAFE_TEXT_PATTERN = re.compile(
    r"<\s*(?:script|iframe|object|embed|svg)\b"
    r"|javascript\s*:|vbscript\s*:|blob\s*:|mailto\s*:|file\s*:|ftps?\s*:"
    r"|data\s*:\s*(?:[a-z0-9.+-]+/[a-z0-9.+-]+|;|base64\b)"
    r"|\bon[a-z]+\s*=",
    re.IGNORECASE,
)
_UNSAFE_PATH_PATTERN = re.compile(r"\.\.[\\/]|(?:^|[\s\\/])\.\.$")
_URL_SCHEME_PATTERN = re.compile(r"\b([a-z][a-z0-9+.-]*://)", re.IGNORECASE)
_OPPORTUNITY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_|]{3,160}$")

# Nested object exact key allow-lists for strict extra-field rejection without importing API schemas.
_ALLOWED_SCRIPT_KEYS: frozenset[str] = frozenset(
    {
        "synopsis", "hook_concept", "hook_window_seconds", "narrative_structure", "beats", "scenes",
        "ending", "cta", "target_duration_seconds", "format_type", "language_code", "language_note",
        "native_quality_verified", "creator_country", "discovery_country", "originality_note",
        "template_version",
    }
)
_ALLOWED_SCRIPT_SCENE_KEYS: frozenset[str] = frozenset(
    {
        "scene_number", "label", "purpose", "duration_seconds", "start_second", "end_second",
        "voiceover", "dialogue", "visual_action", "audio_music_cue", "transition", "notes",
    }
)
_ALLOWED_VISUAL_KEYS: frozenset[str] = frozenset(
    {
        "aspect_ratio", "style_summary", "visual_identity_note", "character_consistency_note",
        "color_script", "typography_and_captions", "disclosure_reminder", "scenes",
        "asset_requirements", "rights_note", "template_version",
    }
)
_ALLOWED_VISUAL_SCENE_KEYS: frozenset[str] = frozenset(
    {
        "scene_number", "duration_seconds", "purpose", "visual_description", "shot_type",
        "camera_movement", "subject_and_action", "composition_and_framing", "lighting_and_atmosphere",
        "color_palette", "animation_or_motion", "transition_to_next", "required_asset_types",
        "text_or_captions", "audio_sync_cue",
    }
)
_ALLOWED_AUDIO_KEYS: frozenset[str] = frozenset(
    {
        "applicable", "vocal_target", "style_targets", "observed_vocal_counts", "observed_style_counts",
        "mood", "emotional_progression", "genre_direction", "tempo_bpm_min", "tempo_bpm_max",
        "instrumentation", "vocal_direction", "arrangement_sections", "scene_music_cues",
        "sound_effects_and_ambience", "voiceover_requirements", "mixing_considerations",
        "rights_note", "music_rules_version", "template_version",
    }
)
_ALLOWED_RIGHTS_KEYS: frozenset[str] = frozenset(
    {
        "checklist", "risk_warnings", "overall_status", "human_review_required",
        "legal_clearance_claimed", "automated_similarity_checked", "disclaimer",
    }
)
_ALLOWED_CHECKLIST_ITEM_KEYS: frozenset[str] = frozenset(
    {"id", "statement", "review_guidance", "risk_level", "requires_human_review", "status"}
)
_ALLOWED_EVIDENCE_KEYS: frozenset[str] = frozenset(
    {
        "opportunity_key", "opportunity_title", "category", "format_type", "format_note",
        "language_code", "creator_country", "discovery_country", "country_basis", "country_note",
        "supporting_item_count", "distinct_creator_count", "lifecycle_stage", "recurring_themes",
        "dimensions", "observation_source_status", "data_origin", "classifier_version",
        "music_rules_version", "assessment_method_version", "lifecycle_method_version",
        "validation_note", "evidence_retention_note", "limitations",
    }
)


def template_versions() -> dict[str, str]:
    """Return all deterministic engine versions contributing to a package/manifest."""
    return {
        "strategy_engine": STRATEGY_ENGINE_VERSION,
        "script_engine": SCRIPT_ENGINE_VERSION,
        "audio_engine": AUDIO_ENGINE_VERSION,
        "visual_engine": VISUAL_ENGINE_VERSION,
        "manifest_builder": MANIFEST_BUILDER_VERSION,
    }


def _dedupe(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _is_placeholder_voiceover(text: str) -> bool:
    stripped = text.strip()
    return not stripped or stripped.startswith("[")


def _build_voice_requirements(
    opp: Opportunity,
    script: ScriptPlan,
    audio: AudioDirection,
) -> dict[str, object]:
    has_dialogue = any(bool(s.dialogue and not _is_placeholder_voiceover(s.dialogue)) for s in script.scenes)
    has_voiceover = any(not _is_placeholder_voiceover(s.voiceover) for s in script.scenes)
    is_vocal_music = audio.applicable and audio.vocal_target == "VOCAL"
    is_instrumental_only = audio.applicable and audio.vocal_target == "INSTRUMENTAL" and not has_dialogue
    is_unknown_vocal_audio_only = (
        opp.category.value == "AI_MUSIC_AUDIO" and audio.applicable and audio.vocal_target == "UNKNOWN"
    )
    mode = "none"
    if is_vocal_music and has_voiceover:
        mode = "singing_and_narration"
    elif is_vocal_music:
        mode = "singing_vocal"
    elif is_unknown_vocal_audio_only and not has_dialogue:
        mode = "pending_decision"
    elif has_dialogue and has_voiceover:
        mode = "dialogue_and_narration"
    elif has_dialogue:
        mode = "character_dialogue"
    elif has_voiceover and not is_instrumental_only:
        mode = "narration"
    elif audio.applicable and audio.vocal_target == "UNKNOWN":
        mode = "pending_decision"

    notes = [
        "Only use original voice talent or synthetic voices with explicit commercial license terms.",
        "Never clone or imitate a real person's or singer's voice without written consent.",
    ]
    if opp.language_code and opp.language_code != "en":
        notes.append(
            f"Verify pronunciation, cadence, and phrasing for language '{opp.language_code}' "
            "with a fluent human speaker."
        )
    if audio.applicable and audio.vocal_target == "UNKNOWN":
        notes.append(
            "Observed metadata did not confirm vocal vs instrumental presence; decide intentionally before "
            "commissioning or synthesizing voice tracks."
        )
    return {
        "required": mode != "none",
        "mode": mode,
        "language_code": opp.language_code,
        "native_review_required": bool(opp.language_code and opp.language_code != "en"),
        "authorized_consent_required": True,
        "notes": notes,
    }


def _build_generation_instructions(
    aspect_ratio: str,
    target_duration_seconds: int,
    direction: CreativeDirection,
    audio: AudioDirection,
    visual: VisualDirection,
    voice_requirements: Mapping[str, object],
) -> dict[str, object]:
    """Vendor-neutral instruction blocks for future Phase 4 creation pipelines (never executed here)."""
    return {
        "phase4_execution_only": True,
        "vendor_neutral": True,
        "video_generation": {
            "enabled": False,
            "target_duration_seconds": target_duration_seconds,
            "aspect_ratio": aspect_ratio,
            "scene_count": len(visual.scenes),
            "guidance": (
                f"Generate {len(visual.scenes)} original scene clips matching storyboard durations "
                f"and {aspect_ratio} safe zones for '{direction.format_kind}'."
            ),
        },
        "image_generation": {
            "enabled": False,
            "aspect_ratio": aspect_ratio,
            "keyframe_count": len(visual.scenes),
            "guidance": (
                "Create consistent original style frames and character sheets before motion rendering; "
                "never condition on copied thumbnails or protected characters."
            ),
        },
        "motion_graphics": {
            "enabled": False,
            "captions_required": True,
            "language_code": direction.language_code,
            "guidance": visual.typography_and_captions,
        },
        "voice_tts": {
            "enabled": False,
            "required": bool(voice_requirements.get("required")),
            "mode": str(voice_requirements.get("mode", "none")),
            "language_code": direction.language_code,
            "guidance": (
                "Use licensed original or consented synthetic voices only; export clean dry stems at 48 kHz."
            ),
        },
        "music_audio": {
            "enabled": False,
            "applicable": audio.applicable,
            "vocal_target": audio.vocal_target,
            "style_targets": list(audio.style_targets),
            "tempo_bpm_min": audio.tempo_bpm_min,
            "tempo_bpm_max": audio.tempo_bpm_max,
            "guidance": (
                f"Compose original audio aligned to {len(audio.arrangement_sections)} arrangement sections; "
                "verify tool commercial license before export."
            ),
        },
        "ffmpeg_render": {
            "enabled": False,
            "container": "mp4",
            "aspect_ratio": aspect_ratio,
            "target_duration_seconds": target_duration_seconds,
            "loudness_target_lufs": -14.0,
            "true_peak_dbtp": -1.0,
            "guidance": (
                "Assemble approved scene clips, ducked narration/vocal stems, original music bed, "
                "ambience, and captions; verify total duration and sync manually before publishing."
            ),
        },
    }


def _build_manifest_dict(
    opp: Opportunity,
    direction: CreativeDirection,
    script: ScriptPlan,
    audio: AudioDirection,
    visual: VisualDirection,
    *,
    package_id: str,
    data_origin: str,
    generated_at_iso: str | None,
) -> dict[str, object]:
    terms = theme_terms(opp, limit=6)
    opp_theme = ", ".join(terms) if terms else "original theme (none recurring in corpus)"
    evidence = build_evidence_snapshot(opp, data_origin=data_origin)
    originality = build_originality_review(opp, direction.format_kind)
    voice_reqs = _build_voice_requirements(opp, script, audio)
    gen_instructions = _build_generation_instructions(
        visual.aspect_ratio,
        script.target_duration_seconds,
        direction,
        audio,
        visual,
        voice_reqs,
    )
    assumptions_and_limitations = _dedupe(
        [
            *direction.assumptions,
            *direction.evidence_limitations,
            *[str(x) for x in evidence.get("limitations", ())],
            script.language_note,
            script.originality_note,
        ]
    )

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "package_id": package_id,
        "package_version": PACKAGE_VERSION,
        "opportunity_key": opp.key,
        "creative_direction_id": direction.direction_id,
        "creative_direction_title": direction.title,
        "generation_method": GENERATION_METHOD,
        "template_versions": template_versions(),
        "generated_at": generated_at_iso,
        "status": "needs_review",
        "category": opp.category.value,
        "format_type": opp.format_type.value,
        "language_code": opp.language_code,
        "creator_country": opp.country if opp.country_basis == "creator" else None,
        "discovery_country": opp.country if opp.country_basis == "discovery" else None,
        "country_basis": opp.country_basis,
        "opportunity_theme": opp_theme,
        "target_duration_seconds": script.target_duration_seconds,
        "aspect_ratio": visual.aspect_ratio,
        "script": script.to_dict(),
        "visual_direction": visual.to_dict(),
        "audio_direction": audio.to_dict(),
        "voice_requirements": voice_reqs,
        "asset_requirements": [dict(a) for a in visual.asset_requirements],
        "generation_instructions": gen_instructions,
        "originality_and_rights": originality,
        "evidence_and_provenance": evidence,
        "assumptions_and_limitations": assumptions_and_limitations,
    }


def _scan_untrusted_strings(value: object, path: str = "$") -> list[str]:
    """Reject script injection, unsafe URI schemes, and traversal paths in imported keys & values."""
    errors: list[str] = []
    if isinstance(value, str):
        if _UNSAFE_TEXT_PATTERN.search(value):
            errors.append(f"Unsafe executable or script-like text detected at {path}")
        if _UNSAFE_PATH_PATTERN.search(value):
            errors.append(f"Unsafe relative path traversal detected at {path}")
        for match in _URL_SCHEME_PATTERN.finditer(value):
            scheme = match.group(1).lower()
            if scheme not in ("http://", "https://"):
                errors.append(f"Unsupported URL scheme {scheme!r} at {path}")
    elif isinstance(value, Mapping):
        for k, v in value.items():
            if isinstance(k, str):
                errors.extend(_scan_untrusted_strings(k, f"{path}.<key:{k[:32]}>"))
            errors.extend(_scan_untrusted_strings(v, f"{path}.{k}"))
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            errors.extend(_scan_untrusted_strings(item, f"{path}[{idx}]"))
    return errors


def _check_extra_keys(obj: Mapping[str, object], allowed: frozenset[str], path: str) -> list[str]:
    extra = sorted(str(k) for k in obj.keys() if k not in allowed)
    return [f"Unexpected field(s) at {path}: {', '.join(extra)}"] if extra else []


def _validate_scene_timing(
    scenes: object,
    target_duration: int,
    path: str,
    *,
    require_bounds: bool = False,
    allowed_keys: frozenset[str] | None = None,
) -> tuple[list[str], list[int]]:
    errors: list[str] = []
    durations: list[int] = []
    if not isinstance(scenes, list) or not scenes:
        return [f"{path} must be a non-empty list"], durations
    expected_start = 0
    for idx, scene in enumerate(scenes, start=1):
        if not isinstance(scene, Mapping):
            errors.append(f"{path}[{idx - 1}] must be an object")
            continue
        if allowed_keys is not None:
            errors.extend(_check_extra_keys(scene, allowed_keys, f"{path}[{idx - 1}]"))
        num = scene.get("scene_number")
        dur = scene.get("duration_seconds")
        start = scene.get("start_second")
        end = scene.get("end_second")
        if not isinstance(num, int) or isinstance(num, bool) or num != idx:
            errors.append(f"{path}[{idx - 1}].scene_number must equal {idx}")
        if not isinstance(dur, int) or isinstance(dur, bool) or dur < 1:
            errors.append(f"{path}[{idx - 1}].duration_seconds must be an integer >= 1")
            continue
        durations.append(dur)
        if require_bounds or start is not None or end is not None:
            if not isinstance(start, int) or isinstance(start, bool) or start != expected_start:
                errors.append(f"{path}[{idx - 1}].start_second must equal {expected_start}")
            if not isinstance(end, int) or isinstance(end, bool) or end != expected_start + dur:
                errors.append(f"{path}[{idx - 1}].end_second must equal {expected_start + dur}")
        expected_start += dur
    if durations and sum(durations) != target_duration:
        errors.append(
            f"{path} durations sum to {sum(durations)} s, expected target_duration_seconds={target_duration} s"
        )
    return errors, durations


def validate_manifest_dict(
    data: object, *, max_bytes: int = MAX_MANIFEST_BYTES
) -> dict[str, object]:
    """Validate an untrusted production manifest dict against production-manifest/1.0.0 rules."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, Mapping):
        return {
            "valid": False,
            "errors": ["Manifest root must be a JSON object."],
            "warnings": [],
            "status": "invalid",
        }

    try:
        encoded_size = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        return {
            "valid": False,
            "errors": [f"Manifest is not valid JSON data: {exc}"],
            "warnings": [],
            "status": "invalid",
        }
    if encoded_size > max_bytes:
        return {
            "valid": False,
            "errors": [f"Manifest payload ({encoded_size} bytes) exceeds max allowed {max_bytes} bytes."],
            "warnings": [],
            "status": "invalid",
        }

    # Unknown top-level keys rejected (strict contract).
    extra_top = sorted(str(k) for k in data.keys() if k not in _ALLOWED_MANIFEST_TOP_KEYS)
    if extra_top:
        errors.append(f"Unexpected top-level field(s): {', '.join(extra_top)}")
    missing_top = sorted(_ALLOWED_MANIFEST_TOP_KEYS - set(data.keys()))
    if missing_top:
        errors.append(f"Missing required top-level field(s): {', '.join(missing_top)}")

    # Forbidden / restricted metric & secret keys anywhere in payload.
    errors.extend(check_dict_forbidden_keys(data))
    errors.extend(_scan_untrusted_strings(data))

    version = data.get("schema_version")
    if version not in SUPPORTED_MANIFEST_VERSIONS:
        errors.append(
            f"Unsupported schema_version {version!r}; supported: {sorted(SUPPORTED_MANIFEST_VERSIONS)}"
        )

    opp_key = data.get("opportunity_key")
    if not isinstance(opp_key, str) or not _OPPORTUNITY_KEY_PATTERN.fullmatch(opp_key):
        errors.append("opportunity_key must match ^[A-Za-z0-9_|]{3,160}$")

    for req_str in ("package_id", "package_version", "creative_direction_id", "creative_direction_title"):
        val = data.get(req_str)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"{req_str} must be a non-empty string")

    category = data.get("category")
    if category not in _VALID_CATEGORIES:
        errors.append(f"Invalid category {category!r}; expected one of {sorted(_VALID_CATEGORIES)}")

    if data.get("generation_method") != GENERATION_METHOD:
        errors.append(
            f"generation_method must equal {GENERATION_METHOD!r} in Phase 3D manifests"
        )

    fmt = data.get("format_type")
    if fmt not in _VALID_FORMATS:
        errors.append(f"Invalid format_type {fmt!r}; expected one of {sorted(_VALID_FORMATS)}")

    country_basis = data.get("country_basis")
    creator_country = data.get("creator_country")
    discovery_country = data.get("discovery_country")
    if country_basis not in ("creator", "discovery"):
        errors.append("country_basis must be 'creator' or 'discovery'")
    elif country_basis == "creator" and discovery_country is not None:
        errors.append("discovery_country must be null when country_basis is 'creator'")
    elif country_basis == "discovery" and creator_country is not None:
        errors.append("creator_country must be null when country_basis is 'discovery'")

    ratio = data.get("aspect_ratio")
    if ratio not in VALID_ASPECT_RATIOS:
        errors.append(f"Invalid aspect_ratio {ratio!r}; expected one of {list(VALID_ASPECT_RATIOS)}")

    duration = data.get("target_duration_seconds")
    if not isinstance(duration, int) or isinstance(duration, bool) or duration < 15 or duration > 3600:
        errors.append("target_duration_seconds must be an integer between 15 and 3600")
        duration = 0
    elif fmt == "short_form" and duration > 180:
        errors.append("short_form target_duration_seconds cannot exceed 180 seconds")
    elif fmt == "long_form" and duration <= 180:
        errors.append("long_form target_duration_seconds must be greater than 180 seconds")

    # Script scenes
    script = data.get("script")
    script_durations: list[int] = []
    if not isinstance(script, Mapping):
        errors.append("script must be an object")
    else:
        errors.extend(_check_extra_keys(script, _ALLOWED_SCRIPT_KEYS, "script"))
        if duration and script.get("target_duration_seconds") != duration:
            errors.append(
                "script.target_duration_seconds must match top-level target_duration_seconds"
            )
        if duration:
            sc_errors, script_durations = _validate_scene_timing(
                script.get("scenes"),
                duration,
                "script.scenes",
                require_bounds=True,
                allowed_keys=_ALLOWED_SCRIPT_SCENE_KEYS,
            )
            errors.extend(sc_errors)
        if script.get("native_quality_verified") is True:
            warnings.append(
                "script.native_quality_verified is marked true; verify a fluent human reviewer signed off."
            )

    # Visual scenes
    visual = data.get("visual_direction")
    if not isinstance(visual, Mapping):
        errors.append("visual_direction must be an object")
    else:
        errors.extend(_check_extra_keys(visual, _ALLOWED_VISUAL_KEYS, "visual_direction"))
        if visual.get("aspect_ratio") != ratio:
            errors.append("visual_direction.aspect_ratio must match top-level aspect_ratio")
        if duration:
            vs_errors, visual_durations = _validate_scene_timing(
                visual.get("scenes"),
                duration,
                "visual_direction.scenes",
                require_bounds=False,
                allowed_keys=_ALLOWED_VISUAL_SCENE_KEYS,
            )
            errors.extend(vs_errors)
            if script_durations and visual_durations and script_durations != visual_durations:
                errors.append(
                    "visual_direction.scenes durations must align 1-to-1 with script.scenes durations"
                )

    # Audio direction
    audio = data.get("audio_direction")
    if not isinstance(audio, Mapping):
        errors.append("audio_direction must be an object")
    else:
        errors.extend(_check_extra_keys(audio, _ALLOWED_AUDIO_KEYS, "audio_direction"))
        if audio.get("vocal_target") not in ("VOCAL", "INSTRUMENTAL", "UNKNOWN"):
            errors.append("audio_direction.vocal_target must be VOCAL, INSTRUMENTAL, or UNKNOWN")
        bmin, bmax = audio.get("tempo_bpm_min"), audio.get("tempo_bpm_max")
        if (bmin is not None or bmax is not None) and (
            not isinstance(bmin, int)
            or not isinstance(bmax, int)
            or isinstance(bmin, bool)
            or isinstance(bmax, bool)
            or bmin < 30
            or bmax > 240
            or bmin > bmax
        ):
            errors.append("audio_direction tempo_bpm_min/max must be integers 30..240 with min <= max")
        cues = audio.get("scene_music_cues")
        if script_durations and (not isinstance(cues, list) or len(cues) != len(script_durations)):
            errors.append(
                "audio_direction.scene_music_cues must contain one cue per scene in script.scenes"
            )

    # Originality & rights checklist
    rights = data.get("originality_and_rights")
    all_confirmed = False
    if not isinstance(rights, Mapping):
        errors.append("originality_and_rights must be an object")
    else:
        errors.extend(_check_extra_keys(rights, _ALLOWED_RIGHTS_KEYS, "originality_and_rights"))
        if rights.get("legal_clearance_claimed") is not False:
            errors.append("originality_and_rights.legal_clearance_claimed must be false")
        if rights.get("human_review_required") is not True:
            errors.append("originality_and_rights.human_review_required must be true")
        if rights.get("automated_similarity_checked") is not False:
            errors.append("originality_and_rights.automated_similarity_checked must be false")
        if not isinstance(rights.get("disclaimer"), str) or not rights["disclaimer"].strip():
            errors.append("originality_and_rights.disclaimer must be a non-empty string")
        checklist = rights.get("checklist")
        if not isinstance(checklist, list) or len(checklist) < 7:
            errors.append("originality_and_rights.checklist must contain at least 7 items")
        else:
            seen_ids: set[str] = set()
            statuses: list[str] = []
            for idx, item in enumerate(checklist):
                if not isinstance(item, Mapping):
                    errors.append(f"originality_and_rights.checklist[{idx}] must be an object")
                    continue
                errors.extend(
                    _check_extra_keys(
                        item, _ALLOWED_CHECKLIST_ITEM_KEYS, f"originality_and_rights.checklist[{idx}]"
                    )
                )
                cid = item.get("id")
                st = item.get("status")
                if not isinstance(cid, str) or not cid:
                    errors.append(f"originality_and_rights.checklist[{idx}].id must be a non-empty string")
                elif cid in seen_ids:
                    errors.append(f"originality_and_rights.checklist contains duplicate id {cid!r}")
                else:
                    seen_ids.add(cid)
                if item.get("requires_human_review") is not True:
                    errors.append(
                        f"originality_and_rights.checklist[{idx}].requires_human_review must be true"
                    )
                if st not in _VALID_CHECKLIST_STATUSES:
                    errors.append(
                        f"originality_and_rights.checklist[{idx}].status must be one of "
                        f"{sorted(_VALID_CHECKLIST_STATUSES)}"
                    )
                else:
                    statuses.append(st)
            missing_ids = sorted(_REQUIRED_CHECKLIST_IDS - seen_ids)
            if missing_ids:
                errors.append(
                    f"originality_and_rights.checklist missing required ID(s): {', '.join(missing_ids)}"
                )
            all_confirmed = bool(statuses) and all(s in ("confirmed", "not_applicable") for s in statuses)
            if not all_confirmed:
                warnings.append(
                    "One or more originality & rights checklist items are still pending human review."
                )
        if data.get("status") == "validated" and not all_confirmed:
            errors.append(
                "status cannot be 'validated' while originality_and_rights checklist items remain pending"
            )

    # Evidence provenance check
    evidence = data.get("evidence_and_provenance")
    if not isinstance(evidence, Mapping):
        errors.append("evidence_and_provenance must be an object")
    else:
        errors.extend(_check_extra_keys(evidence, _ALLOWED_EVIDENCE_KEYS, "evidence_and_provenance"))
        if evidence.get("data_origin") not in ("real_provider_data", "demo", "test"):
            errors.append("evidence_and_provenance.data_origin must be real_provider_data, demo, or test")
        if evidence.get("opportunity_key") != opp_key:
            errors.append("evidence_and_provenance.opportunity_key must match top-level opportunity_key")

    if errors:
        status = "invalid"
    elif all_confirmed:
        status = "validated"
    else:
        status = "needs_review"

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "status": status,
    }


def check_no_source_leakage(payload: object, opp: Opportunity, *, min_title_len: int = 6) -> list[str]:
    """Return any supporting video titles that appear verbatim inside a serialized package or manifest."""
    serialized = json.dumps(payload, ensure_ascii=False).lower()
    leaked: list[str] = []
    for title in collect_source_titles(opp):
        cleaned = title.strip()
        if len(cleaned) >= min_title_len and cleaned.lower() in serialized:
            leaked.append(cleaned)
    return leaked


def export_manifest_json(manifest: Mapping[str, Any]) -> str:
    """Serialize a manifest cleanly as canonical deterministic UTF-8 JSON."""
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False)


def build_production_package(
    opp: Opportunity,
    *,
    strategy_id: str | None = None,
    aspect_ratio: str | None = None,
    target_duration_seconds: int | None = None,
    data_origin: str | None = None,
    generated_at: datetime | None = None,
) -> dict[str, object]:
    """Assemble the complete Phase 3D creative package and Phase 4 production manifest."""
    resolved_origin = (
        data_origin
        if data_origin in ("real_provider_data", "demo", "test")
        else resolve_data_origin(opp)
    )
    resolved_ratio = resolve_aspect_ratio(opp.format_type, aspect_ratio)
    resolved_duration = resolve_duration_seconds(opp, target_duration_seconds)
    aware_ts = safe_utc(generated_at) if generated_at is not None else None
    generated_at_iso = aware_ts.astimezone(timezone.utc).isoformat() if aware_ts is not None else None

    strategies = strategy_engine.build_strategies(opp)
    selected = strategy_engine.select_strategy(strategies, strategy_id=strategy_id)
    script = script_engine.build_script_plan(opp, selected, target_duration_seconds=resolved_duration)
    audio = audio_engine.build_audio_direction(opp, selected, script)
    visual = visual_engine.build_visual_direction(opp, selected, script, audio, aspect_ratio=resolved_ratio)

    package_id = deterministic_id(
        "pkg",
        MANIFEST_SCHEMA_VERSION,
        opp.key,
        selected.direction_id,
        str(resolved_duration),
        resolved_ratio,
        STRATEGY_ENGINE_VERSION,
        SCRIPT_ENGINE_VERSION,
        AUDIO_ENGINE_VERSION,
        VISUAL_ENGINE_VERSION,
    )
    manifest = _build_manifest_dict(
        opp,
        selected,
        script,
        audio,
        visual,
        package_id=package_id,
        data_origin=resolved_origin,
        generated_at_iso=generated_at_iso,
    )
    validation = validate_manifest_dict(manifest)

    return {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
        "package_id": package_id,
        "package_version": PACKAGE_VERSION,
        "opportunity_key": opp.key,
        "category": opp.category.value,
        "format_type": opp.format_type.value,
        "language_code": opp.language_code,
        "creator_country": opp.country if opp.country_basis == "creator" else None,
        "discovery_country": opp.country if opp.country_basis == "discovery" else None,
        "country_basis": opp.country_basis,
        "opportunity_theme": manifest["opportunity_theme"],
        "target_duration_seconds": resolved_duration,
        "aspect_ratio": resolved_ratio,
        "status": validation["status"],
        "generation_method": GENERATION_METHOD,
        "template_versions": template_versions(),
        "generated_at": generated_at_iso,
        "data_origin": resolved_origin,
        "evidence_snapshot": manifest["evidence_and_provenance"],
        "alternative_directions": [d.to_dict() for d in strategies],
        "selected_direction": selected.to_dict(),
        "script_plan": manifest["script"],
        "audio_direction": manifest["audio_direction"],
        "visual_direction": manifest["visual_direction"],
        "originality_review": manifest["originality_and_rights"],
        "manifest": manifest,
        "validation": validation,
    }


__all__ = [
    "MAX_MANIFEST_BYTES",
    "PACKAGE_VERSION",
    "build_production_package",
    "check_no_source_leakage",
    "export_manifest_json",
    "template_versions",
    "validate_manifest_dict",
]
