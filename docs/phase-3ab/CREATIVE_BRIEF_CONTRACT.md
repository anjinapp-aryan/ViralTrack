# Phase 4 Structured Creative Brief Contract (`creative-brief/2.0.0`)

Date: 2027-01-02 · Status: **Contract proposal (backwards-compatible evolution of existing `viraltrack/api/schemas.py:CreativeBrief`)** · No automated publishing, no LLM connected, no copying.

---

## 1. Purpose & Guardrails

The Creative Brief is the handoff boundary between **ViralTrack Phase 3 (Evidence-Based Opportunity Intelligence)** and **Phase 4 (Human-Led Original Creation Studio)**.

**Hard rules:**
1. **No copying or superficial modification.** A brief points only to format, category, language, country context, and recurring high-level theme words. It **never** copies a supporting video's title, lyrics, melody, script, characters, scenes, thumbnails, or branding. Automated regression tests verify that zero supporting video titles appear in any generated brief.
2. **No automated publishing.** Output is a structured JSON/Markdown production specification for a human creator (or an explicitly approved Phase 4 drafting tool). No YouTube upload, scheduling, or account OAuth scope is part of this contract.
3. **Evidence traceability without leakage.** Every brief links to its opportunity key, classifier/assessment versions, and aggregate evidence counts — never to restricted metrics (`outlier_score`, `viral_score`, `estimated_rpm`, etc.).
4. **Honest attribution of authorship.** `generated_by` distinguishes `"template"` (current deterministic builder), `"human_edited"`, or (future opt-in) `"llm_assisted_draft"`. Never claim audience data where only a corpus hypothesis exists.

---

## 2. Proposed Contract Schema (`creative-brief/2.0.0`, Pydantic v2 `_Strict` / JSON Schema Draft 2020-12)

Fields already present in `viraltrack/api/schemas.py:392-417` are marked **[existing]**; new Phase 4 bridge fields are marked **[new]**.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://viraltrack.local/schemas/creative-brief-2.0.0.json",
  "title": "CreativeBriefV2",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "brief_id",
    "opportunity_key",
    "country",
    "country_basis",
    "language_code",
    "category",
    "format_type",
    "opportunity_evidence",
    "original_concept",
    "hook",
    "story_structure",
    "music_direction",
    "visual_direction",
    "production_difficulty",
    "tool_requirements",
    "originality_and_rights_checklist",
    "generated_by",
    "provenance_note"
  ],
  "properties": {
    "schema_version": { "const": "creative-brief/2.0.0" },
    "brief_id": {
      "type": "string",
      "description": "[new] Deterministic hash of opportunity_key + rules versions + created date (no raw titles embedded)."
    },
    "opportunity_key": {
      "type": "string",
      "description": "[new] Exact key from Opportunity.key (category|format|language|country|basis)."
    },
    "opportunity_title": {
      "type": "string",
      "description": "[existing] Working title for the original concept; never reuses a supporting title."
    },
    "country": {
      "type": ["string", "null"],
      "pattern": "^[A-Z]{2}$",
      "description": "[existing] ISO 3166-1 alpha-2 code or null. Never inferred from language."
    },
    "country_basis": {
      "type": "string",
      "enum": ["creator", "discovery"],
      "description": "[existing] Distinct source basis for country."
    },
    "language_code": {
      "type": ["string", "null"],
      "pattern": "^[a-z]{2,3}$",
      "description": "[existing] Primary BCP-47 language code or null. Separate from country."
    },
    "category": {
      "type": "string",
      "enum": ["AI_MUSIC_VIDEO", "AI_MUSIC_AUDIO", "AI_VIDEO_WITH_MUSIC", "AI_NORMAL_VIDEO"],
      "description": "[existing]"
    },
    "format_type": {
      "type": "string",
      "enum": ["short_form", "long_form", "live", "unknown"],
      "description": "[existing] Length tag only (short_form <= 180 s); never labelled 'YouTube Short'."
    },
    "opportunity_evidence": {
      "type": "object",
      "additionalProperties": false,
      "description": "[new] Structured non-predictive snapshot of the evidence supporting this brief.",
      "required": [
        "supporting_item_count",
        "distinct_creator_count",
        "recurring_themes",
        "momentum_level",
        "freshness_level",
        "competition_level",
        "evidence_confidence_level",
        "corpus_scope_note",
        "classifier_version",
        "assessment_method_version",
        "data_origin"
      ],
      "properties": {
        "supporting_item_count": { "type": "integer", "minimum": 2 },
        "distinct_creator_count": { "type": "integer", "minimum": 1 },
        "recurring_themes": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["term", "items"],
            "properties": {
              "term": { "type": "string" },
              "items": { "type": "integer", "minimum": 2 }
            }
          }
        },
        "momentum_level": { "type": "string" },
        "freshness_level": { "type": "string", "enum": ["fresh", "recent", "established", "unknown"] },
        "competition_level": { "type": "string", "enum": ["low", "moderate", "high"] },
        "evidence_confidence_level": { "type": "string", "enum": ["low", "medium", "high"] },
        "corpus_scope_note": { "type": "string" },
        "classifier_version": { "type": "string" },
        "assessment_method_version": { "type": "string" },
        "data_origin": { "type": "string", "enum": ["real_provider_data", "demo", "test"] },
        "evidence_retention_note": {
          "type": "string",
          "description": "Note that source video rows expire under the 30-day retention rule; do not paste raw source titles into exported briefs."
        }
      }
    },
    "original_concept": {
      "type": "object",
      "additionalProperties": false,
      "description": "[new wrapper grouping existing angle/theme/hypothesis/duration fields]",
      "required": ["theme", "audience_hypothesis", "original_creative_angle", "suggested_duration", "point_of_view"],
      "properties": {
        "theme": { "type": "string" },
        "audience_hypothesis": { "type": "string" },
        "original_creative_angle": { "type": "string" },
        "suggested_duration": { "type": "string" },
        "point_of_view": { "type": ["string", "null"], "description": "Optional creator-supplied original POV/character premise." },
        "do_not_reuse": {
          "type": "array",
          "items": { "type": "string" },
          "description": "Explicit list of element classes prohibited from reuse (titles, lyrics, melodies, scripts, voices, characters, branding)."
        }
      }
    },
    "hook": {
      "type": "object",
      "additionalProperties": false,
      "description": "[new structured form of existing hook_concept]",
      "required": ["concept", "window_seconds", "format_guidance"],
      "properties": {
        "concept": { "type": "string" },
        "window_seconds": { "type": "integer", "minimum": 1, "maximum": 30 },
        "format_guidance": { "type": "string" }
      }
    },
    "story_structure": {
      "type": "array",
      "minItems": 1,
      "description": "[new structured form of existing story_outline]",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["beat", "purpose"],
        "properties": {
          "beat": { "type": "string" },
          "purpose": { "type": "string" },
          "target_seconds_range": { "type": ["string", "null"] }
        }
      }
    },
    "music_direction": {
      "type": ["object", "null"],
      "additionalProperties": false,
      "description": "Null when category is AI_NORMAL_VIDEO.",
      "required": ["original_composition_required", "vocal_target", "style_hints", "notes"],
      "properties": {
        "original_composition_required": { "type": "boolean" },
        "vocal_target": { "type": "string", "enum": ["vocal", "instrumental", "either", "not_applicable"] },
        "style_hints": { "type": "array", "items": { "type": "string" } },
        "notes": { "type": "string" }
      }
    },
    "visual_direction": {
      "type": "object",
      "additionalProperties": false,
      "required": ["aspect_ratio", "style_guidance", "character_consistency_note", "disclosure_reminder"],
      "properties": {
        "aspect_ratio": { "type": "string", "enum": ["9:16", "16:9", "1:1", "flexible"] },
        "style_guidance": { "type": "string" },
        "character_consistency_note": { "type": "string" },
        "disclosure_reminder": { "type": "string" }
      }
    },
    "platform_recommendations": {
      "type": "array",
      "items": { "type": "string" }
    },
    "production_difficulty": {
      "type": "object",
      "additionalProperties": false,
      "required": ["level", "basis", "owner_assessment_required"],
      "properties": {
        "level": { "type": "string", "enum": ["lower", "moderate", "higher", "unknown"] },
        "basis": { "type": "string" },
        "owner_assessment_required": { "const": true }
      }
    },
    "tool_requirements": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["role", "commercial_license_check_required"],
        "properties": {
          "role": { "type": "string" },
          "commercial_license_check_required": { "type": "boolean" },
          "notes": { "type": ["string", "null"] }
        }
      }
    },
    "originality_and_rights_checklist": {
      "type": "array",
      "minItems": 7,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["id", "statement", "status"],
        "properties": {
          "id": { "type": "string" },
          "statement": { "type": "string" },
          "status": { "type": "string", "enum": ["pending", "confirmed", "not_applicable"] }
        }
      }
    },
    "generated_by": {
      "type": "string",
      "enum": ["template", "human_edited", "llm_assisted_draft"]
    },
    "provenance_note": { "type": "string" }
  }
}
```

---

## 3. Originality & Rights Checklist (Canonical IDs)

| ID | Statement |
|---|---|
| `orig_new_work` | Lyrics, melody, arrangement, and script are newly written; nothing is copied or paraphrased from supporting videos. |
| `orig_no_voice_clone` | No cloned voice of a real singer or person without written consent. |
| `orig_own_identity` | Characters, logos, and visual style are original; no other creator's branding or recognisable IP. |
| `rights_tool_terms` | Terms of every AI tool used allow commercial use of outputs; evidence of license terms saved. |
| `rights_disclosure` | Realistic AI-generated or altered content is flagged using the platform's synthetic-media disclosure where required. |
| `rights_third_party_assets` | Samples, stock footage, fonts, and other assets are properly licensed for the intended use. |
| `rights_legal_review` | AI output is not automatically free of third-party rights; legal review obtained when uncertain. |

---

## 4. Mapping from Current v1 `CreativeBrief` (`viraltrack/api/schemas.py`)

| Current v1 Field | v2 Field | Migration Note |
|---|---|---|
| `opportunity_title`, `country`, `country_basis`, `language_code`, `category`, `format_type` | Same top-level keys | Direct reuse |
| `theme`, `audience_hypothesis`, `original_creative_angle`, `suggested_duration` | `original_concept.*` | Keep v1 fields during transition if API stays backwards-compatible, or bump route/schema version |
| `hook_concept` | `hook.concept` | Add `window_seconds` (`2` for short-form, `15` for long-form) |
| `story_outline: list[str]` | `story_structure: list[{beat, purpose, target_seconds_range}]` | Deterministic template mapping |
| `music_direction: str \| None` | `music_direction: {...} \| null` | Populate `vocal_target` and `style_hints` from `MusicProfile` counts when available |
| `visual_direction: str` | `visual_direction: {...}` | Add explicit `disclosure_reminder` |
| `production_difficulty: str` | `production_difficulty: {level, basis, owner_assessment_required}` | Reuses `assessment.reproducibility` directly |
| `tool_requirements: list[str]` | `tool_requirements: list[{role, commercial_license_check_required}]` | Default `commercial_license_check_required: true` |
| `rights_checklist: list[str]` | `originality_and_rights_checklist: list[{id, statement, status}]` | All start as `"pending"` |
| `generated_by`, `note` | `generated_by`, `provenance_note` | Direct reuse; `"template"` only until owner approves LLM integration |

**Retention note:** A brief generated at request time stores nothing in ViralTrack. Once a user copies or exports a brief into Phase 4, **the exported brief must NOT embed source video titles, creator names, or raw view counts** — only aggregate `opportunity_evidence` counts and version metadata — so exported creative assets never inherit 30-day YouTube API storage obligations.
