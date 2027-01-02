# Open-Source Reuse Audit, Security & Policy Review, Roadmap & Owner Decisions

Date: 2027-01-02 · Branch: `feat/ai-content-intelligence` (base `b359e98`) · Status: **Design & governance review only.**

---

## 1. Fresh Open-Source Reuse Audit (2027-01-02)

Rule applied: **REUSE → ADAPT → COMPOSE → BUILD**. Licenses checked via fresh web/GitHub metadata lookup on 2027-01-02.

| Candidate | Category | Verified License | Commercial Compatible? | Activity / Notes | Decision |
|---|---|---|---|---|---|
| **Existing `youtube-niche-finder` `video_stats_history`, `/api/videos/trajectory`, worker, quota ledger** | Storage / Scheduler / Snapshots | MIT (pinned `d872014`) | Yes | Already adopted | **REUSE** (do not duplicate DB/scheduler/quota manager) |
| **Existing `viraltrack/domain`, `MetricPolicy`, `GuardedJSONResponse`, `CorpusCache`, `assessment.py`, `opportunities.py`** | Policy boundary / API / Intelligence | Project code | Yes | Actively maintained | **REUSE / ADAPT** |
| **`pydantic` (`pydantic/pydantic`)** | Schema validation / JSON Schema Draft 2020-12 export | MIT | Yes | Actively maintained; already transitive dep of FastAPI | **REUSE** (Creative Brief v2 & API schemas; zero new dependency) |
| **`python-jsonschema/jsonschema`** | Standalone JSON Schema validator | MIT | Yes | Actively maintained | **Optional (test-only)** if validating exported briefs outside Pydantic; not needed in runtime yet |
| **`scipy` (`scipy/scipy`) / `statsmodels` (`statsmodels/statsmodels`)** | Statistical analysis / time-series | BSD-3-Clause | Yes | Actively maintained | **DEFER**: not needed for deterministic `Δv / Δd` medians/intervals (stdlib `statistics` suffices until statistical hypothesis testing or calibrated thresholds are approved) |
| **`deepcharles/ruptures`** | Offline change-point detection | BSD-2-Clause | Yes | Maintenance updates through late 2025 | **DEFER**: overkill until long, approved snapshot series (>30d amendment) exist |
| **`stumpy-dev/stumpy`** (formerly `tdameritrade/stumpy`) | Matrix profile / motif discovery | BSD-3-Clause | Yes | Highly active | **DEFER**: heavy numerical dependency, unsuitable for 2–10 sparse snapshots inside a 30d window |
| **`sktime/sktime`** | Time-series ML/anomaly framework | BSD-3-Clause | Yes | Highly active | **DEFER**: ML dependency too heavy; no forecasting approved |
| **`salesforce/merlion`** | Time-series forecasting/anomaly | BSD-3-Clause | Yes | Core feature updates ~3 years old | **REJECT**: heavy, stale core, forecasting out of scope |
| **`linkedin/luminol`** | Anomaly/correlation | Apache-2.0 | Yes | Occasional maintenance only (~3 years) | **REJECT**: stale, wrong abstraction for raw sparse deltas |
| **`timescale/timescaledb`** | PostgreSQL time-series extension | Dual: Apache-2.0 (core) / **TSL** (source-available, `/tsl` features) | Core only; TSL restricts competing DBaaS | Active | **REJECT**: unnecessary operational complexity at <500–3,000 video scale; plain Postgres `video_stats_history` + B-tree index `(video_id, captured_at)` is sufficient |
| **`gpsyrou/tube-virality`** | YouTube trending tracker | MIT | Yes | Academic/ML virality prediction | **REJECT**: wrong product goal (predicts virality; ViralTrack explicitly avoids viral prediction) |
| **`contentauth/c2pa-python`** | C2PA Content Credentials / provenance signing | Dual MIT / Apache-2.0 | Yes | Active | **DEFER to Phase 4**: useful later when signing *exported original AI media assets* with provenance/disclosure manifests, not needed for Phase 3 metadata discovery |

**Result for Phase 3A/3B:** **Zero new runtime dependencies required.** Existing stdlib (`datetime`, `statistics`), Pydantic (already present via FastAPI), and foundation `video_stats_history` cover the entire observation & momentum design cleanly.

### Note on YouTube Developer Policies III.E.4 (re-checked 2027-01-02)

- Non-authorized public API data and statistics must not be stored longer than **30 calendar days** without refresh or deletion.
- Accumulating multi-month historical time-series snapshots from non-authorized API keys without an accepted **Analytics & Reporting** amendment violates III.E.4.
- Therefore, Phase 3B **must default strictly to a 30-day rolling window** (`VT_RETENTION_YOUTUBE_STATS_DAYS <= 30` unless `VT_YOUTUBE_ANALYTICS_AMENDMENT_ACCEPTED=true`).

---

## 2. Security and Policy Review

| Control | Status | Verification / Gap |
|---|---|---|
| **Adopted submodule untouched** | PASS | `upstream/youtube-niche-finder` unchanged at `d872014` |
| **No duplicate DB / YouTube client / scheduler / quota manager** | PASS | Design reuses foundation `video_stats_history`, `worker_cycle`, and `FoundationClient` |
| **Restricted metric isolation** | PASS | Zero restricted/internal fields (`outlier_score`, `viral_score`, `acceleration`, `views_per_follower`, `projected_30d_views`, `estimated_rpm`, `semantic_score`, `baseline_median_views`) permitted in `ObservationPoint`, momentum, radar, or brief |
| **Read-only API boundary** | PASS | All routes remain `GET`-only, localhost-bound (`127.0.0.1`/`::1`/`localhost`), `extra=forbid`, wrapped in `GuardedJSONResponse` |
| **No live quota / no `vt_real` reads** | PASS | Zero network/YouTube/DB connections executed in this review |
| **Secrets handling** | PASS | No secrets inspected, printed, or written; `.env` untouched |
| **Origin separation (`demo` / `test` / `real_provider_data`)** | PASS | Enforced on `ObservationPoint` and momentum inputs; mixed origins forbidden |
| **Missing vs zero integrity** | KNOWN UPSTREAM GAP | Upstream coerces omitted `viewCount` to `0` (`collecting.py:129,517`); mitigated by `UNKNOWN_ZERO_AMBIGUITY` flag in proposed model |
| **Retention job safety gaps** | ACTION NEEDED | See [DATA_INTEGRITY_AND_RETENTION_REMEDIATION.md](DATA_INTEGRITY_AND_RETENTION_REMEDIATION.md) §2 — 6 concrete edge-case hardening items found in `viraltrack/retention/job.py` and `__main__.py` |
| **Web lockfile vs installed `node_modules`** | ACTION NEEDED | `web/package.json` & `pnpm-lock.yaml` pin `vite@8.3.7` (commit `32a8268`), but local `web/node_modules` ran `vite v8.3.6` during build verification — reinstall with `pnpm install --frozen-lockfile` when approved |
| **Authentication / rate limiting** | OPEN (documented) | Still localhost-only; reverse-proxy/auth boundary required before any non-local deployment |
| **Real titles in Git history** | OPEN (owner decision) | Removed from `HEAD` (`dab842b`); still present in commit `8395427` history on local & public GitHub remote |

---

## 3. Phase 3 Implementation Roadmap (Safe Sequencing)

### Phase 3A-Fix — Offline Hardening (no DB, no quota, low risk; ready once approved)
1. Fix the retention job edge cases in `viraltrack/retention/job.py` and `__main__.py`:
   - `SET LOCAL TimeZone = 'UTC'` inside retention transactions.
   - Safe timestamp validation helper (prevent invalid date strings or malformed JSON in `meta` from aborting the whole transaction).
   - Fix `COALESCE` fallback across `texts_refreshed_at` / `first_seen_at` / `updated_at` so an unparseable column falls through to a valid one.
   - Track `unknown_age` across all 15 `AGE_RULES` tables, `chart_snapshots`, `own_channels`, and `meta`.
   - Fix CLI safety so omitting `--apply` prints a clear warning (or requires explicit opt-in) when `VT_RETENTION_APPLY=true` is set in env.
   - Add targeted unit + Postgres tests for each case.
2. Fix `map_channel_point()` naive-timestamp rejection in `viraltrack/providers/youtube/mapping.py`.
3. Fix `tests/test_ci_checks.py` bash resolution on Windows (optional test-hygiene fix: ignore WSL stub or prefer Git Bash when present; or document Linux CI as authoritative).
4. Run `pnpm install --frozen-lockfile` in `web/` so local `node_modules` matches `vite@8.3.7` (plus `cross-spawn`/`ws` fixes).

### Phase 3B-1 — Observation & Momentum Core (offline, zero schema migration)
1. Add `Capability.CONTENT_HISTORY`, `ObservationStatus`, `ObservationPoint` to `viraltrack/domain/`.
2. Add pure `viraltrack/intelligence/momentum.py` implementing `momentum-rules/0.1.0` (cleaning, dedup, 2026-08-24 break, zero-ambiguity guard, eligibility, descriptive raw delta, `NOT_ENOUGH_DATA` guarantee) with comprehensive unit tests covering regular, irregular, missing, duplicate, conflicting, expired, zero-drop, and negative-delta cases.
3. Add `get_content_observations()` adapter method on `YouTubeProvider` using `GET /api/videos/trajectory` for small sets (≤ 5 IDs) with strict response filtering (drop `expected`, `baselineMedianViews`, etc.), 10-min TTL in-memory cache, and fixture-based tests.
4. Expose `GET /api/v1/content/{content_id}/observations` (guarded, read-only), regenerate `docs/api/openapi-v1.json` and `web/src/lib/api/schema.d.ts`.

### Phase 3B-2 — Batch History Path & Radar Integration (requires owner architecture decision)
1. Implement chosen batch history path (Upstream PR for `POST /api/videos/trajectories` **OR** approved read-only Postgres adapter over `video_stats_history`).
2. Wire `momentum` into `assessment.py` (`opportunity-dimensions/1.1.0`) and `MomentumOut` in `viraltrack/api/schemas.py`.
3. Add `corpus_limit_reached` and `signals_missing` transparency fields to Radar UI and API.

### Phase 3C — Synthetic End-to-End Validation (Part A of `LIVE_VALIDATION_PROPOSAL_2.md`, 0 quota)
1. Run throwaway `vt_synth` DB (≥ 600 invented videos including multi-day observation series) to verify `CorpusCache`, 429 pause banner, 500-item limit, `momentum-rules/0.1.0`, and restricted-key scan end-to-end.

### Phase 4 Bridge — Creative Brief v2 & Creation Studio
1. Adopt `creative-brief/2.0.0` schema (`docs/phase-3ab/CREATIVE_BRIEF_CONTRACT.md`) in backend + frontend Creative Studio export (JSON/Markdown, with zero raw source titles).
2. Optional: evaluate `c2pa-python` for signing original exported media assets with AI-disclosure manifests.

---

## 4. Exact Owner Decisions Required Before Proceeding

| # | Decision Needed | Options / Recommendation | Blocks |
|---|---|---|---|
| **D1** | Local `vt_real` database (2026-11-25, likely past 30-day limit) | **(a)** Run `python -m viraltrack.retention` in report mode then `--apply`, or **(b)** `DROP DATABASE vt_real` (recommended if no longer needed) | Retention compliance closure |
| **D2** | Real video titles in Git history (commit `8395427`, public GitHub repo) | **(a)** Accept documented remediation in `HEAD` (`dab842b`) as sufficient, or **(b)** authorize history rewrite + force-push + GitHub cache purge | Git-history exposure closure |
| **D3** | Well-known public format-test IDs (`test_youtube_provider.py:302` & `LOCAL_TEST_RESULTS.md:123`) | **(a)** Keep, or **(b)** replace with synthetic ID (completed in Phase 3) | Identifier policy consistency |
| **D4** | Batch history read path for Phase 3B-2 (since `/api/videos/trajectory` caps at 5 IDs) | **(a)** Submit upstream PR adding read-only batch history route (keeps HTTP boundary pure — **recommended**), or **(b)** approve direct read-only Postgres read on `video_stats_history` (architecture exception) | Phase 3B-2 momentum on AI corpus |
| **D5** | Upstream `viewCount` `0` coercion & missing descriptions | **(a)** File upstream issue/PR to preserve `NULL` `view_count` and serve `description` on `/api/inspect/video` (`fetch=false`), or **(b)** keep current ViralTrack-side `UNKNOWN_ZERO_AMBIGUITY` & title/tags-only limitations | Accuracy of momentum & AI disclosure detection |
| **D6** | `Analytics & Reporting` amendment & legal review | Confirm whether ViralTrack will apply for YouTube's Analytics & Reporting amendment (required for >30d stats retention, calibrated momentum thresholds, and restricted metrics). Also confirm counsel view on bare IDs & public test files | Multi-month history & restricted metrics |
| **D7** | Authorize Phase 3A-Fix + Phase 3B-1 offline implementation | Approve editing `viraltrack/retention/`, `viraltrack/domain/`, `viraltrack/intelligence/momentum.py`, and `viraltrack/api/` (offline only, 0 quota) | Next implementation sprint |
| **D8** | Authorize Part A synthetic live validation (`LIVE_VALIDATION_PROPOSAL_2.md`) | Throwaway `vt_synth` DB, 0 quota, 600+ invented videos | End-to-end validation of cache, 429 pause, radar |
