# ViralTrack — Phase 3D Open-Source Reuse Audit

**Date:** 2027-01-02  
**Branch:** `feat/ai-content-intelligence`  
**Policy:** `REUSE → ADAPT → COMPOSE → BUILD`  
**Result:** **0 new Python dependencies, 0 new npm dependencies.**

---

## 1. Existing Repository Capabilities Reused

| Capability | Module / Package | License | Action | Rationale |
|---|---|---|---|---|
| Opportunity grouping, themes, lifecycle, 5-dimension assessment | `viraltrack/intelligence/{opportunities,themes,lifecycle,assessment}.py` | Internal | **REUSE** | Preserves exact `opportunity_key`, 5 independent dimensions, `unknown != 0`, and `DataOrigin` provenance |
| Music intelligence taxonomy (`Vocal`, `MusicStyle`, `UNSPECIFIED`, `MUSIC_RULES_VERSION`) | `viraltrack/intelligence/music.py` | Internal | **REUSE** | Exact vocabulary reuse with zero drift |
| 7-item originality & rights checklist & `CREATIVE_BRIEF_CONTRACT.md` | `opportunities.RIGHTS_CHECKLIST`, `docs/phase-3ab/CREATIVE_BRIEF_CONTRACT.md` | Internal | **ADAPT** | Extended with canonical IDs, review guidance, risk levels, human-review flags, and legal-clearance disclaimer |
| Strict API schemas & response guard | `viraltrack/api/{schemas,guard,ai}.py` | Internal | **REUSE** | `extra="forbid"`, `GuardedJSONResponse`, GET-only CORS, localhost boundary |
| Synthetic 14-scenario corpus fixtures | `viraltrack/intelligence/radar_fixtures.py` | Internal | **REUSE** | `DataOrigin.TEST` offline verification across creator & discovery bases |
| OpenAPI-to-TypeScript pipeline | `viraltrack.api.openapi`, `openapi-typescript`, `openapi-fetch` | MIT | **REUSE** | Zero hand-written API response types |
| UI primitives & accessibility checks | shadcn/ui (Radix), `lucide-react`, `axe-core` | MIT / ISC | **REUSE** | Reuses existing design system and browser test harness |

---

## 2. Ecosystem Libraries Evaluated (Fresh Audit)

| Candidate | Language | Exact License | Commercial Use | Maintenance / Activity | Decision | Reason |
|---|---|---|---|---|---|---|
| **Python stdlib** (`dataclasses`, `hashlib`, `json`, `re`, `datetime`, `typing`) | Python | PSF License | Yes | Core language | **REUSE** | Covers deterministic IDs, JSON serialization, regex scrubbing, date/time handling, and data modeling with zero install overhead |
| **Pydantic v2** (already installed transitively via FastAPI) | Python | MIT | Yes | Active, Rust `pydantic-core` backend | **REUSE** | Native strict validation (`extra="forbid"`) and JSON Schema Draft 2020-12 export via `model_json_schema()` |
| **Zod v4** (`zod@^4.6.7`, already in `web/package.json`) | TypeScript | MIT | Yes | Active, native `z.toJSONSchema()` / `safeParse` | **REUSE** | Covers client-side strict manifest validation and untrusted import checking with zero added bundle dependencies |
| `python-jsonschema` | Python | MIT | Yes | Active | **REJECT** | Redundant with Pydantic v2 strict models + custom untrusted-payload checks (`validate_manifest_dict`) |
| `OpenTimelineIO` (OTIO) | Python/C++ | Apache-2.0 | Yes | Active (ASWF) | **REJECT (defer to Phase 4)** | Compiled C++ bindings overkill for pre-production concept/script manifests; good candidate for a Phase 4 NLE editorial export adapter |
| `jinja2` | Python | BSD-3-Clause | Yes | Mature | **REJECT** | Unnecessary template runtime for strongly typed, scrubbed, deterministic Python dataclasses |
| `ajv` | TypeScript | MIT | Yes | Active | **REJECT** | Redundant with Zod v4 already shipped in `web/` |
| `jszip` | TypeScript | MIT **or** GPL-3.0 (dual) | Yes under MIT | Low recent activity | **REJECT** | Unnecessary for single JSON / Markdown manifest exports; avoids extra dependency |
| `react-hook-form` | TypeScript | MIT | Yes | Active | **REJECT** | Controlled React state + Zod v4 validation is simpler and avoids extra dependency |

---

## 3. Upstream Submodule Safety

- `upstream/youtube-niche-finder` remains untouched at pinned commit `d87201454cd6210eb9a604fc663e2db61cefd2ca`.
- No upstream code imported into ViralTrack modules.

---

## 4. Newly Built Deterministic Modules (Why Built)

Existing open-source libraries do not implement ViralTrack's domain-specific intelligence-to-creation rules, `guard.py` policy compliance, 5-dimension preservation, source-title leakage scrubbing, or 7-item originality & rights checklist. These modules were built cleanly as small, zero-I/O, zero-LLM stdlib modules:
- `viraltrack/intelligence/creative_models.py`
- `viraltrack/intelligence/creative_strategy.py`
- `viraltrack/intelligence/script_engine.py`
- `viraltrack/intelligence/audio_direction.py`
- `viraltrack/intelligence/visual_direction.py`
- `viraltrack/intelligence/production_manifest.py`
- `web/src/features/ai/manifest-schema.ts`
- `web/src/features/ai/components/creative-studio-workspace.tsx`
