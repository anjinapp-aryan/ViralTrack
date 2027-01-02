# ViralTrack — Phase 3D: Intelligence-to-Creation Bridge

> **Status:** **PASS WITH LIMITATIONS (OFFLINE / SYNTHETIC VERIFIED)** — Complete deterministic backend creative engines, versioned Phase 4 production manifest contract (`production-manifest/1.0.0`), read-only GET API v1 extensions, OpenAPI/TypeScript types, full React/TypeScript Creative Studio workspace with browser-local draft continuity, independent review & remediation, and automated regression suites are complete. **Live upstream batch history (`POST /api/videos/history`) remains pending merge in `upstream/youtube-niche-finder` at pinned commit `d87201454cd6210eb9a604fc663e2db61cefd2ca`**, and server-side draft persistence awaits a future authenticated write API.

**Date:** 2027-01-02  
**Branch:** `feat/ai-content-intelligence`  
**Base & Ending HEAD:** `a16e2df50a5fca60dd3799fb9ddce2fe5bfd09ff` (no commits or pushes performed)  
**Submodule pin:** `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unchanged)  
**Engine versions:**
- Package schema: `creative-package/1.0.0`
- Production manifest schema: `production-manifest/1.0.0`
- Strategy engine: `creative-strategy/1.0.0` (`viraltrack/intelligence/creative_strategy.py`)
- Script engine: `script-engine/1.0.0` (`viraltrack/intelligence/script_engine.py`)
- Audio direction engine: `audio-direction/1.0.0` (`viraltrack/intelligence/audio_direction.py`, reuses `ai-music-rules/1.1.0`)
- Visual direction engine: `visual-direction/1.0.0` (`viraltrack/intelligence/visual_direction.py`)
- Manifest builder: `manifest-builder/1.0.0` (`viraltrack/intelligence/production_manifest.py`)
- Generation method: `deterministic_template` (`LLM_PROVIDER=none`)

---

## 1. Objectives & Scope

Phase 3D delivers the **Intelligence-to-Creation Bridge**, enabling creators to transform any Phase 3C Opportunity Radar cluster into a structured, original, editable, validated production package ready for Phase 4 media creation:

```text
Opportunity -> Evidence Review -> Creative Strategy -> Original Concepts
  -> Script & Storyboard -> Audio/Music Direction -> Visual Direction
  -> Production Blueprint (production-manifest/1.0.0)
  -> Originality & Rights Review (7 items) -> Phase 4 Handoff
```

No actual media generation, voice cloning, soundtrack synthesis, video rendering, or automated publishing occurs in Phase 3D.

---

## 2. Architecture & Data Flow

```text
GET /api/v1/ai/opportunities/{opportunity_key}/creative-package
GET /api/v1/ai/schemas/production-manifest
   |  (read-only GET-only, localhost-bound, CORS GET-only, GuardedJSONResponse)
   v
viraltrack/intelligence/
   |-- creative_models.py      Shared frozen dataclasses, deterministic SHA-256 IDs,
   |                           7-item checklist specs, guard-synced forbidden keys
   |-- creative_strategy.py    3 distinct original directions (or 1 cautious fallback
   |                           when evidence is insufficient)
   |-- script_engine.py        Format-aware narrative arcs, contiguous largest-remainder
   |                           scene timing, multilingual notes (non-claimed native quality)
   |-- audio_direction.py      Exact music.py taxonomy reuse (Vocal, MusicStyle, UNSPECIFIED),
   |                           BPM ranges, contiguous arrangement, 1:1 scene cues, mixing
   |-- visual_direction.py     16:9 / 9:16 / 1:1 framing, shot/camera variety, Indic/RTL
   |                           script shaping notes, vendor-neutral asset requirements
   |-- production_manifest.py  production-manifest/1.0.0 builder, untrusted-input validator,
                               source-title leakage checker, Phase 4 instruction blocks
   v
Creative Studio UI (web/src/features/ai/)
   |-- /ai/briefs?opp={key}    Full 7-tab CreativeStudioWorkspace + local draft continuity
   |-- manifest-schema.ts      Zod v4 strict schema, security scan, Markdown export, localStorage
   |-- Radar entry points      Opportunity cards, table rows, and OpportunityDetailDrawer
```

**Protected boundaries verified unchanged:**
- `viraltrack/domain`: untouched (stdlib-only).
- `viraltrack/providers/*`: untouched.
- `viraltrack/retention`: untouched.
- `upstream/youtube-niche-finder`: untouched at `d87201454cd6210eb9a604fc663e2db61cefd2ca`.
- `viraltrack/api/app.py`: untouched (localhost-only, CORS GET-only).
- Zero new Python or npm dependencies added.

---

## 3. Domain, Creative Engine & Safeguards

1. **Five independent dimensions preserved:** `momentum`, `freshness`, `competition`, `evidence_confidence`, and `reproducibility` remain strictly separate — no composite score or virality claim.
2. **Country & language independence:** `language_code`, `creator_country`, and `discovery_country` stay distinct; country is never inferred from language.
3. **Shorts discipline:** `short_form` is strictly a duration tag (`<= 180 s`), never labelled a verified YouTube Short; `long_form`, `live`, and `unknown` formats render format-accurate notes.
4. **Provenance preservation:** `real_provider_data`, `demo`, and `test` origins remain distinguishable end-to-end.
5. **Zero source leakage:** Supporting video titles, creator names, thumbnails, transcripts, and raw view counts are excluded from `production-manifest/1.0.0` exports and verified via automated leakage tests (`min_title_len=4`).
6. **Originality & rights checklist:** Retains and extends all 7 canonical checklist items (`orig_new_work`, `orig_no_voice_clone`, `orig_own_identity`, `rights_tool_terms`, `rights_disclosure`, `rights_third_party_assets`, `rights_legal_review`) with `risk_level`, `review_guidance`, `requires_human_review: true`, `legal_clearance_claimed: false`, `automated_similarity_checked: false`, and explicit non-legal-advice disclaimer.

---

## 4. API, Persistence & Security Boundaries

- **GET-only API:** Added only two read-only GET endpoints (`/api/v1/ai/opportunities/{opportunity_key}/creative-package` and `/api/v1/ai/schemas/production-manifest`). Verified zero POST/PUT/PATCH/DELETE methods in OpenAPI (`POST` returns `405`).
- **Response guard (`viraltrack/api/guard.py`):** Expanded `_EXPLANATORY` to cover Phase 3D API-authored keys (`validation_note`, `evidence_retention_note`, `format_note`, `country_note`, `language_note`, `originality_note`, `rights_note`, `disclaimer`, `persistence_note`).
- **Strict schemas:** Pydantic v2 `_Strict` (`extra="forbid"`) on backend; Zod v4 `.strict()` on frontend; nested key allow-lists inside `production_manifest.py:validate_manifest_dict()`.
- **Untrusted manifest import protection:** Size ceiling (`512 KiB`) checked **before** `file.text()` and `JSON.parse()`; recursive scan via `Object.getOwnPropertyNames` blocks prototype-pollution keys (`__proto__`, `constructor`, `prototype`), all `guard._FORBIDDEN` restricted metric keys, secret keys, script/HTML tags (`script`, `iframe`, `object`, `embed`, `svg`, `on*=`), unsafe URI schemes (`javascript:`, `vbscript:`, `file:`, `ftp:`, `blob:`, `mailto:`, MIME `data:` URIs), and path traversal (`../`, `..\`, trailing `..`) across both keys and values.
- **Persistence honesty:** Draft edits persist in browser `localStorage` only, keyed per `opportunity_key`. The UI clearly states there is no server or cross-device persistence and encourages JSON/Markdown export.

---

## 5. Companion Documentation

- Production Manifest Contract & Phase 4 handoff: [PHASE_3D_PRODUCTION_MANIFEST.md](PHASE_3D_PRODUCTION_MANIFEST.md)
- Open-Source Reuse Audit: [PHASE_3D_REUSE_AUDIT.md](PHASE_3D_REUSE_AUDIT.md)
- OpenAPI Specification (v1): [`docs/api/openapi-v1.json`](../api/openapi-v1.json)
- Prior Phase 3C report: [PHASE_3C_OPPORTUNITY_RADAR.md](PHASE_3C_OPPORTUNITY_RADAR.md)

---

## 6. Known Limitations & Future Dependencies

1. **Client-side draft persistence only:** Server-side, multi-device draft storage requires a future authenticated write API and database migration (deferred to Phase 4/owner approval).
2. **Deterministic templates (`LLM_PROVIDER=none`):** Scripts, premises, and directions are structured planning drafts, not finished native-quality prose; non-English scripts explicitly require fluent human adaptation.
3. **Upstream batch history pending:** Live `include_observations=true` remains pending merge of `POST /api/videos/history` in `upstream/youtube-niche-finder`.
4. **No automated similarity / legal clearance:** Human originality review and commercial tool-license verification remain mandatory before production and publication.
5. **Local environment test limits (Windows sandbox):** `test_database.py` and `test_retention_interval.py` require `psycopg2` (not installed in system Python 3.12); `test_ci_checks.py` (4 tests) hit Windows `Bash/E_ACCESSDENIED`; `test_compose_safety.py` (15 tests) hit sandbox `docker compose` exit 125.
