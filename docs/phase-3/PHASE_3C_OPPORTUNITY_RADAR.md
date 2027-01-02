# ViralTrack — Phase 3C: Opportunity Radar

> **Status:** **IMPLEMENTED & VERIFIED (OFFLINE / SYNTHETIC)** — Backend intelligence, read-only GET API v1, OpenAPI/TypeScript schemas, React/TypeScript Opportunity Radar UI, deterministic `DataOrigin.TEST` fixtures, and automated tests are complete and verified. **Live upstream batch history (`POST /api/videos/history`) remains pending merge in `upstream/youtube-niche-finder` at pinned commit `d87201454cd6210eb9a604fc663e2db61cefd2ca`**; when enabled against an unmerged provider, `include_observations=true` degrades honestly to `source_status="unavailable"` and `momentum.level="not_enough_data"`.

**Date:** 2027-01-02  
**Branch:** `feat/ai-content-intelligence`  
**Base HEAD:** `04c8c5f7df5dde5a9eaf1cbb70b9242485b9cc93`  
**Submodule pin:** `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unchanged)  
**Method versions:**
- Classifier: `ai-content-rules/1.1.0` (existing)
- Music rules: `ai-music-rules/1.1.0` (existing)
- Momentum rules: `momentum-rules/0.1.0` (reused unchanged)
- Theme extraction: `theme-rules/1.0.0` (`viraltrack/intelligence/themes.py`)
- Lifecycle classification: `opportunity-lifecycle/1.0.0` (`viraltrack/intelligence/lifecycle.py`)
- Assessment dimensions: `opportunity-dimensions/1.1.0` (`viraltrack/intelligence/assessment.py`)

---

## 1. Purpose & Product Scope

The Opportunity Radar turns ViralTrack's classified AI discovery corpus and optional historical view observations into explainable, evidence-backed content opportunities — **without** composite scores, restricted metrics, popularity rankings, or LLM generation (`LLM_PROVIDER=none`).

It answers:
1. What AI content opportunities are emerging, developing, established, or cooling?
2. Which categories, formats, countries, and languages show recurring activity?
3. Which multilingual creative themes appear repeatedly across distinct items?
4. What historical evidence supports each opportunity, and how complete is it?
5. What remains unknown or limited by the collected corpus?
6. What genuinely original creative directions can a creator explore next (bridging to Phase 3D)?

---

## 2. Architecture & Data Flow

```text
GET /api/v1/ai/opportunities (+ /facets, /{opportunity_key})
   |  (read-only, GET-only, localhost-bound, CORS GET-only)
   v
CorpusCache (60s TTL, single-flight, 429 Pause; immutable meta copy)
   |-- discover_content(limit=500, sort="views") + get_content_signals() + discovery_markets()
   |-- corpus.build() -> corpus.included() (Gaming excluded) -> corpus.apply(filters)
   |-- [optional, include_observations=true]
   |       provider.get_content_observations_batch(ids[:500], window=30d, now=eval_now)
   |       -> momentum.clean_observations() + compute_momentum_from_cleaned()
   |       -> graceful fallback to source_status="unavailable" on UnsupportedCapability/RateLimited/ProviderError
   v
viraltrack.intelligence.opportunities.find()
   |-- defensive excluded_reason & non-AI category filtering
   |-- group by (category, format_type, language_code, country) under country_basis ("creator" | "discovery")
   |-- minimum qualifying group size: min_items (default 3, range 2..50)
   |-- themes.extract_theme_details() (Unicode NFC L*/M* aware, Indic combining marks intact, bigrams + tags)
   |-- assessment.assess() (5 strictly independent dimensions; NO composite score)
   |-- lifecycle.classify_lifecycle() (deterministic 5-stage lifecycle)
   |-- music_profile_summary (VOCAL / MusicStyle counts for music categories only)
   |-- explanation (why, supporting evidence, unknowns/limitations, original creative directions)
   |-- template-only CreativeBrief (no LLM; zero copied source titles/lyrics/melodies/characters)
   v
opportunities.filter_and_rank() + summarize_radar() + compute_facets()
   |-- strict Pydantic _Strict (extra="forbid") schemas
   |-- GuardedJSONResponse (blocks restricted keys and wording)
   v
React/TypeScript Opportunity Radar (web/src/features/ai/)
   |-- RadarOverview (4 KPIs + 6 single-denominator distribution charts w/ sr-only tables)
   |-- RadarToolbar (search, explainable sorts, card/table toggle, Radar filters, include_obs)
   |-- Opportunities / OpportunityTable (5 independent DimensionMeters, theme strength chips, actions)
   |-- OpportunityDetailDrawer (?opp=... deep-link, 4 Radar questions, ObservationTrendChart on demand)
```

**Architecture boundaries preserved:**
- `viraltrack/domain`: untouched, stdlib-only.
- `viraltrack/providers/*`: untouched (pre-existing Phase 3B-2 owner work preserved).
- `viraltrack/intelligence/momentum.py`: untouched (`momentum-rules/0.1.0` reused verbatim).
- `upstream/youtube-niche-finder`: untouched at `d87201454cd6210eb9a604fc663e2db61cefd2ca`.
- Zero new Python or npm dependencies added.

---

## 3. Opportunity Detection, Grouping & Theme Intelligence

### 3.1 Grouping Rules (`viraltrack/intelligence/opportunities.py`)
- Qualifying categories: `AI_MUSIC_VIDEO`, `AI_MUSIC_AUDIO`, `AI_VIDEO_WITH_MUSIC`, `AI_NORMAL_VIDEO`.
- Gaming items (`excluded_reason is not None`) are defensively excluded inside `find()` even if callers omit `corpus.included()`.
- Grouping key: `"{category}|{format_type}|{language_code or 'unknown'}|{country or 'unknown'}|{country_basis}"`.
- `country_basis="creator"` uses channel-declared `creator_country`; `country_basis="discovery"` uses ViralTrack regional `discovery_countries` (deduplicated per item within each group). **Country is never inferred from language.**
- Minimum qualifying group size: `MIN_ITEMS_DEFAULT = 3` (configurable `2..50`).
- `short_form` represents a duration tag (`1..180 s`), **never** a platform-verified YouTube Short.
- `LIVE` and `UNKNOWN` formats receive format-accurate duration, hook, visual, and platform guidance (no `"0 min"` or horizontal-YouTube assumptions).

### 3.2 Multilingual Theme Intelligence (`viraltrack/intelligence/themes.py`)
- **Unicode combining-mark fix:** `_tokenize()` normalizes text to NFC and groups Unicode letter (`L*`) and combining mark (`M*`) runs (keeping ZWNJ/ZWJ only when flanked by `L*`/`M*`), fixing word splitting in Devanagari (Hindi), Kannada, Tamil, Telugu, Malayalam, Bengali, and Arabic.
- **Inputs:** creator-provided titles, hashtags, and tags only. No transcripts, descriptions, or media downloads.
- **Deduplication:** each term counts at most once per item.
- **Kinds & sources:** `word` (`title`), `phrase` (clean non-identical title bigrams, `title`), `tag` (`hashtag` / `tag`).
- **Filtering:** English and common Indic/Spanish/French stopwords, AI/tool/platform/format boilerplate, years `2023–2028`, compacted multi-word boilerplate (`newsong`, `officialvideo`, etc.), restricted single words (`viral`, `outlier`, `rpm`, `vsr`, `acceleration`, `breakout`, `score`, `velocity`, `subscriber`, `subscribers`), and banned phrases (`"per subscriber"`, `"per subscribers"`, `"market share"`).
- **Strength tiers** (`strength_of(count, total_items)`):
  - `strong`: `count >= max(3, ceil(total_items * 0.5))`
  - `moderate`: `count >= 2` and `count / total_items >= 0.25`
  - `weak`: `count >= 2` below `0.25` share
- **Backward compatibility:** `extract_themes(..., include_phrases=False)` preserves unigram/tag `(-count, term)` ordering; `extract_theme_details(..., include_phrases=True)` powers Phase 3C `theme_details`.

---

## 4. Lifecycle Definitions & Thresholds (`viraltrack/intelligence/lifecycle.py`)

Method version: `opportunity-lifecycle/1.0.0`. All timestamps must be timezone-aware UTC. Evaluated in strict deterministic precedence:

| Stage | Deterministic Rule | Caveat / Limitation |
|---|---|---|
| `insufficient_evidence` | `item_count < 3`, OR `newest_published_at is None`, OR (`freshness == "unknown"` and `evidence_confidence == "low"`) | Explains exact missing input |
| `cooling` | **Case A (observed decline):** `momentum == "observed_delta"` AND `eligible >= 3` AND (`median_views_delta < 0` OR `negative_delta_count * 2 > eligible`). **Case B (recency gap):** `newest_age_days > 21.0`. | Case A notes negative deltas may reflect platform audit adjustments. Case B **explicitly states** recency-only basis — insufficient history never proves declining views. |
| `established` | `freshness == "established"` (earliest > 21d, newest ≤ 21d), OR (`item_count >= 10` AND `distinct_creators >= 4` AND `span_days >= 14.0`) | Corpus-window visibility caveat |
| `emerging` | (`freshness == "fresh"` OR (`newest_age_days <= 7.0` AND `span_days <= 7.0`)) AND `item_count <= 7` AND `distinct_creators <= 5` | Small early cluster; subject to sample size |
| `developing` | Remaining active clusters (`freshness in ("fresh", "recent")` OR `newest_age_days <= 21.0`) | Corpus-window visibility caveat |

---

## 5. Five-Dimension Assessment (`viraltrack/intelligence/assessment.py`)

Method version: `opportunity-dimensions/1.1.0`. **All five dimensions remain strictly independent.** There is no composite score, weighted average, letter grade, or predicted view count.

### 5.1 Momentum (Integrated with `momentum-rules/0.1.0`)
- Reuses `compute_group_momentum()` verbatim.
- Anti-gaming coverage guard: if `eligible_items / total_items < 0.5`, forces `level = "not_enough_data"`, nulls medians, and clears `negative_delta_count = 0` and `age_buckets = {}`.
- **Historical evidence labels** (`historical_evidence_label()`):
  - `strong_historical_evidence`: `eligible >= 5`, `coverage >= 0.75`, `median_span_hours >= 72.0`
  - `moderate_historical_evidence`: `eligible >= 3`, `coverage >= 0.50`, `median_span_hours >= 48.0`
  - `limited_historical_evidence`: `1..2` eligible, OR `>= 3` eligible below `0.50` coverage or `< 48.0h` span
  - `insufficient_evidence`: `eligible == 0` or `total == 0`

### 5.2 Freshness
- Level uses earliest dated supporting item (normalized to UTC; naive or `utcoffset() is None` treated as undated): `<= 7d` → `fresh`, `<= 21d` → `recent`, `> 21d` → `established`, no dated items → `unknown`.
- Also reports `median_age_days`, `recent_share` (`<= 7d`), `dated_items`, `undated_items`, `total_items`, and explicit future clock-skew notice if any item is ahead of `now`.

### 5.3 Competition
- Corpus-only (never platform market saturation).
- `high`: `group_items >= 15` OR `distinct_creators >= 10`
- `moderate`: `group_items >= 6` OR `distinct_creators >= 4`
- `low`: otherwise (including empty groups)
- Distinct creators keyed on `(platform, creator_id)`.
- Reports descriptive `creator_concentration` (HHI-style `sum((c_i/n)^2)` in `[0, 1]`), `max_creator_share`, `similar_items` (same category & format in pool), and `corpus_limit_reached` caveat.

### 5.4 Evidence Confidence
- `high`: `n >= 10` AND `strong_share >= 0.8` AND `distinct_creators >= 3`
- `low`: `n < 5` OR `strong_share < 0.5` OR `distinct_creators < 2`
- `medium`: otherwise
- Strong AI evidence = `CONFIRMED_AI` or (`LIKELY_AI` with `HIGH`/`MEDIUM` confidence).
- Reports `strong_evidence_ratio`, `missing_signals_count`, `unknown_country_count`, `unknown_language_count`, `undated_count`, `completeness_ratio` (over `4 * n` core fields), and `classifier_version`.

### 5.5 Reproducibility
- Always `level = "owner_assessment_required"` (ViralTrack does not know creator tools, skills, or budget).
- Rule-based `production_difficulty` (`lower` / `moderate` / `higher` / `unknown`), fixed `LIVE` basis wording, `tool_requirements`, and `originality_requirements`.

---

## 6. Filtering, Ranking & API Contracts

### 6.1 Approved Sorts (`APPROVED_SORTS`, no popularity or velocity sorting)
1. `evidence_and_recency` (default): `item_count desc`, `newest_published_at desc`, `key asc`
2. `newest`: `newest_published_at desc`, `item_count desc`, `key asc`
3. `confidence_then_items`: confidence tier (`high > medium > low`), `item_count desc`, `newest_published_at desc`, `key asc`
4. `freshness_then_items`: freshness tier (`fresh > recent > established > unknown`), `item_count desc`, `newest_published_at desc`, `key asc`
5. `momentum_coverage`: eligible momentum items desc, `item_count desc`, `key asc` (orders by *evidence sufficiency*, never velocity or predicted outcome)

Every returned opportunity carries `ranking_reason` explaining its ordering under the active sort.

### 6.2 Endpoints (GET-only, `extra="forbid"`, `GuardedJSONResponse`)
- `GET /api/v1/ai/opportunities` — extended with `q`, `theme`, `lifecycle`, `momentum`, `freshness`, `competition`, `evidence_confidence`, `evidence_label`, `production_difficulty`, `sort`, `page`, `page_size` (falls back to `limit`), `include_observations`. Returns `summary` (over filtered results), `facets` (over full qualifying corpus groups so picker options stay visible), and paginated `data`.
- `GET /api/v1/ai/opportunities/facets` — lightweight summary & facets endpoint (registered before `/{opportunity_key}`).
- `GET /api/v1/ai/opportunities/{opportunity_key}` — exact-key detail endpoint (`^[A-Za-z0-9_|]{3,160}$`; `422` on malformed key or explicit `basis` mismatch, `404` when absent). Returns full `Opportunity`, plus `observation_previews` and `observation_notes` when `include_observations=true`.
- `create_app(..., clock=...)` now injects `clock` consistently into `ai.install()`.
- CORS remains `allow_methods=["GET"]`. OpenAPI spec regenerated at [`docs/api/openapi-v1.json`](../api/openapi-v1.json).

---

## 7. Frontend Opportunity Radar (`web/src/features/ai/`)

- **Generated types & hooks:** `schema.d.ts` regenerated from `docs/api/openapi-v1.json`; `useAiOpportunityDetail` and `useContentObservations` added in `web/src/lib/api/queries.ts`.
- **URL-synced state:** `search-params.ts` persists Radar search, filters, sort, `min_items`, `opp_page`, `view` (`cards`/`table`), `include_obs`, and deep-linkable drawer key (`?opp=...`). Changing shared filters automatically resets `opp_page` via `use-ai-search.ts`.
- **Components:**
  - `radar-charts.tsx`: zero-dependency accessible `DimensionMeter` (neutral dot indicator for `observed_delta`, dashed for insufficient/unknown), `DistributionChart` (zero-baseline bar + `sr-only` table), and `ObservationTrendChart` (raw SVG polyline + scatter points, zero interpolation, negative-delta warning, excluded-status legend, `sr-only` table).
  - `radar-overview.tsx`: 4 KPI cards + 6 **single-denominator** distribution charts (Lifecycle, Category, Country, Language, Evidence confidence, Historical evidence).
  - `radar-toolbar.tsx`: search input, explainable sort selector, Card/Table `Segmented` toggle, collapsible Radar filters (including dynamic `min_items` option support and `Load historical observations` toggle), active count, and clear button.
  - `opportunity-list.tsx`: enhanced cards + side-by-side `OpportunityTable`, safe `http:`/`https:` URL check (`safeExternalUrl`), hardened clipboard Copy Brief, action links to `/ai/discover` and `/ai/briefs`.
  - `opportunity-detail-drawer.tsx`: accessible shadcn `Sheet` answering all 4 Radar questions, deduplicated limitations/caveats, fallback error notice, `observation_previews` / `observation_notes`, and on-demand per-video `ObservationInspector` (no unexpected auto-fetch unless `include_obs=true` or user clicks `Load series`).

---

## 8. Synthetic Fixtures, Provenance & Open-Source Reuse Audit

### 8.1 Synthetic Fixtures (`viraltrack/intelligence/radar_fixtures.py`)
- Strictly labelled `DataOrigin.TEST` with synthetic IDs `VTsynthR001`–`VTsynthR073` and anchor clock `SYNTHETIC_NOW = 2027-01-02T12:00:00Z`.
- Covers 14 scenarios: Kannada emerging MV (IN/AE discovery split), Hindi developing music/audio (3/6 eligible at 36h, devotional/ambient/instrumental), Tamil established soundtrack (high confidence, 2/11 history), Telugu cooling stories (recency + audit negative delta + zero-drop ambiguity), US observed negative-delta cooling, US English explainers (5/5 strong history), JP/KR international (KR discovered in US), unknown country/language/dates, BR+en language independence, low-sample FR (2) / ES (1), missing/ambiguous/pre-cutoff metrics, LIVE format, Gaming exclusion (2 items), and high-competition cluster (15 items, 10 creators).
- Imported **only** by tests; never mixed into real discovery API responses.

### 8.2 Open-Source Reuse Audit (0 New Dependencies)
| Option | License | Maintenance / Profile | Decision | Rationale |
|---|---|---|---|---|
| Python stdlib (`unicodedata`, `re`, `statistics`, `collections`, `dataclasses`, `datetime`) | PSF | Built-in | **REUSE** | Covers Unicode NFC/combining marks, math, sorting, grouping |
| Internal `momentum.py`, `classifier.py`, `music.py`, `country.py`, `CorpusCache` | Internal | In repo | **REUSE** | Zero duplication; preserves approved methods |
| `yake` | MIT | Unsupervised statistical extractor | **REJECT** | Adds transitive deps; lacks Indic stopword packs; less transparent than rule-based metadata counting |
| `scipy`, `statsmodels`, `ruptures`, `prophet`, `darts` | BSD / Apache / MIT | Heavy statistical/forecasting | **REJECT** | Forecasting prohibited by policy; medians/HHI are trivial stdlib arithmetic (see [OPEN_SOURCE_REUSE_AUDIT.md](OPEN_SOURCE_REUSE_AUDIT.md)) |
| `recharts` | MIT | ~110–116 KB gzip; React 19 `react-is` caveat | **REJECT** | Avoids heavy bundle & peer mismatch for simple distributions/polylines |
| `visx` / `chart.js` | MIT | ~20–55 KB gzip | **REJECT** | Unnecessary deps; zero-dep SVG/CSS matches existing `BarList`/`CountryTrend` with full `sr-only` accessibility |

---

## 9. Operational Constraints, Limitations & Phase 3D Readiness

### Constraints & Known Limitations
- **Live historical batch observations pending upstream PR:** `POST /api/videos/history` is not merged in `upstream/youtube-niche-finder` at `d872014`. Offline tests use deterministic synthetic `ObservationBatchResult` fixtures; live execution degrades gracefully to `not_enough_data`.
- **Corpus cap:** Opportunity grouping inspects up to `500` most-viewed collected items per `(platform, period)`. Competition and counts reflect this collected corpus only, not YouTube market saturation.
- **No Shorts verification:** `short_form` is strictly duration `<= 180 s`.
- **No LLM / no audience country:** Briefs and creative directions are deterministic templates (`generated_by="template"`). Audience country remains unavailable.
- **`summarize_radar` evidence cap:** `distinct_evidence_items` and `distinct_creators` count over each opportunity's top `MAX_EVIDENCE = 10` evidence items, whereas `total_supporting_items` sums `o.item_count`.
- **`guard.py` scope:** Runtime prose guard continues scanning `note`/`notes` keys (to avoid false positives on untrusted titles); new explanatory fields are verified by unit tests and `themes.py` phrase filtering.

### Phase 3D Readiness (Intelligence-to-Creation Bridge)
**Ready** as the deterministic foundation for Phase 3D:
- Stable `opportunity_key` identity and deep-linkable `/api/v1/ai/opportunities/{key}` detail endpoint.
- Explicit `explanation` answering why, evidence, unknowns, and original creative directions.
- Template `CreativeBrief` carrying category, format, language, country basis, duration hint, music direction (informed by `music_profile_summary`), tool requirements, and 7-item originality & rights checklist without copying source titles/lyrics/melodies/characters.
- Zero LLM lock-in (`LLM_PROVIDER=none`), preserving clean handoff to human-led Phase 3D brief refinement (`creative-brief/2.0.0` contract in [CREATIVE_BRIEF_CONTRACT.md](../phase-3ab/CREATIVE_BRIEF_CONTRACT.md)) and Phase 4 creation workflows.
