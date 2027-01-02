# ViralTrack Phase 3A/3B-1 — Final QA & Sign-Off Report

Date: 2027-01-02 · Branch: `feat/ai-content-intelligence` · Base HEAD: `b359e98` (up to date with `origin/feat/ai-content-intelligence`) · Submodule `upstream/youtube-niche-finder`: unchanged at `d87201454cd6210eb9a604fc663e2db61cefd2ca`.

## Final Verdict: `PASS WITH LIMITATIONS`

All Phase 3A retention hardening fixes, Phase 3B-1 observation domain / `momentum-rules/0.1.0` / single-video observation API changes, four QA corrective fixes, isolated synthetic PostgreSQL 16.2 validation, frontend checks (on lockfile-pinned `vite@8.3.7`), and independent read-only QA/security review passed. The verdict is **`PASS WITH LIMITATIONS`** (not unconditional `PASS`) because:

1. **120 of the 149 offline-skipped tests were not executed locally** (115 upstream-backed DB/runner tests, 2 live-foundation smoke tests, 3 POSIX-only CI checks; the remaining 29 DB-skipped tests ran and passed separately on isolated `vt_synth` PG16.2 — skipped tests are never counted as passed).
2. **Four minor non-blocking code/contract limitations** were noted by the independent QA/security reviewer (§5).
3. **Production-readiness & governance items remain open pending owner approval** (§7: `vt_real` remediation D1, Git history D2, Phase 3B-2 batch history path D4, upstream issue drafts D5, Analytics & Reporting amendment D6, and auth/localhost-only API boundary).

---

## 1. Git Safety & Pin Verification

| Check | Result |
|---|---|
| Branch | `feat/ai-content-intelligence` (tracking `origin/feat/ai-content-intelligence`) |
| `git rev-parse --short HEAD` | `b359e98` |
| `git rev-parse HEAD:upstream/youtube-niche-finder` | `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unmodified) |
| `git diff --cached --name-only` | *(empty — nothing staged)* |
| Commits / pushes / resets / cleans / stashes / rebases | **None** |
| Upstream PRs or issues submitted | **None** |
| Existing owner changes preserved | **Yes** (`docs/phase-3ab/` preserved; `docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md` redaction preserved) |
| New runtime or dev dependencies | **None** (`pyproject.toml` and `web/package.json` unmodified) |
| Installed Vite binary | `8.3.7` (matches `web/package.json` `"^8.3.7"` and `web/pnpm-lock.yaml` `vite@8.3.7`) |

---

## 2. Synthetic Isolation Confirmation

- **Database tested:** Throwaway local PostgreSQL 16.2 (`pgserver`) created in `D:\WORK_SPACE\_vt_tmp\vt_synth_pg_zw7xserw` with database `vt_synth` (`127.0.0.1/32:50293`), verified via `current_database() == 'vt_synth'`, `inet_server_addr()::text == '127.0.0.1/32'`, and `server_version_num >= 160000`, then stopped and deleted after the run.
- **Data used:** 100% invented synthetic records (`611` videos `VTsyn*`, synthetic channels `UCVTsynth*`, synthetic snapshots).
- **Environment safeguards:** `YOUTUBE_API_KEY` absent, `VT_YOUTUBE_FOUNDATION_TOKEN` absent, `NEON_API_KEY` absent, `LLM_PROVIDER=none`, `VT_YOUTUBE_INGESTION_ENABLED=false`, `VT_YOUTUBE_DATA_ORIGIN=test`.
- **Explicit non-access confirmation:**
  - `vt_real` (and `D:\WORK_SPACE\_vt_phase0_sandbox\pgdata`): **NOT accessed, NOT read, NOT modified, NOT deleted.**
  - Neon / cloud databases / production: **NOT accessed.**
  - Live YouTube Data API: **NOT called (0 quota consumed).**

---

## 3. Four Corrective QA Fixes & Regression Tests

| # | Finding | Root Cause | Minimal Fix (`file:line`) | Regression Test(s) |
|---|---|---|---|---|
| 1 | Observation cleaning ran **after** `limit` trimming | `get_content_observations_with_meta()` trimmed raw snapshots to `limit` before `clean_observations()` ran in `app.py`, allowing trailing `MISSING_METRIC`, `EXPIRED`, `AMBIGUOUS_TIMESTAMP`, or duplicate rows to displace valid `OBSERVED` points | `viraltrack/providers/youtube/provider.py:422-502`: clean full mapped series via `momentum_rules.clean_observations()` **before** slicing `pts[-limit:]` for direct callers; add `limit=None` mode. `viraltrack/api/app.py:616-642`: fetch `limit=None, now=eval_now`, clean once, compute momentum via `compute_momentum_from_cleaned()`, then slice `cleaned.points[-limit:]` for the returned list. Exclusion counts and momentum reflect the full cleaned series | `tests/test_observations_and_momentum.py`: `test_clean_before_limit_preserves_valid_points` (provider + HTTP API); `vt_synth_e2e.py` (`clean_before_limit_kept: [1620, 2220]`, `clean_before_limit_full_delta: 1200`) |
| 2 | Malformed `updated_at` silently invisible when a valid fallback clock exists | If `texts_refreshed_at`/`first_seen_at` was valid and recent while `updated_at` held unparseable garbage, `_ts('updated_at') < %(stats)s` evaluated to `NULL` (fail-safe: not deleted) while `unknown_age["videos"]`/`["channels"]` counted `0` | `viraltrack/retention/job.py:149-170`: preserve fail-safe non-deletion and add `report.unknown_age["videos.updated_at"]` and `report.unknown_age["channels.updated_at"]` counting rows `WHERE {texts} IS NOT NULL AND {_ts('updated_at')} IS NULL` (guarded by column existence; no double-counting) | `tests/test_retention_job.py`: `test_malformed_updated_at_with_valid_fallback_is_reported_and_preserved` (PG16); `tests/test_retention_batch3.py` offline key check; `vt_synth_e2e.py` (`videos_updated_at_unknown_age: 1`, `channels_updated_at_unknown_age: 1`) |
| 3 | One-hour burst-collapse boundary semantics undefined / hidden short cross-bucket gaps | Anchored keep-latest 1-hour windows (`bucket_start`) could leave adjacent retained representatives `< 1.0 h` apart (e.g. `0.8 h` and `1.2 h` → `0.4 h` gap) without documenting or surfacing the gap | `viraltrack/intelligence/momentum.py:222-264, 371-376`: explicitly defined `[bucket_start, bucket_start + 1h)` anchored, non-chaining, keep-latest semantics (`3599 s` collapses; `3600 s` starts a new bucket; dense 30-min streams do not collapse to 1 point; positive-to-zero drops inside a burst remain flagged via `prior_positive_at_slot`). When `min_h < MIN_PAIR_INTERVAL_HOURS`, `compute_momentum_from_cleaned()` reports exact `min_pair_hours` and emits a caveat describing the `< 1.0 h` cross-bucket gap | `tests/test_observations_and_momentum.py`: `test_momentum_burst_boundary_semantics` (3599 s, 3600 s, non-chaining 5-point 30-min stream, cross-bucket `0.4 h` edge) + burst zero-drop test |
| 4 | Direct `provider._clock` coupling in HTTP API | `content_observations()` read `getattr(provider, "_clock", None)` and evaluated `now` separately from `provider._ctx()` | `viraltrack/api/app.py:152, 161, 612-636`: added supported `clock: Callable[[], datetime] | None = None` injection parameter to `create_app()` (matching `YouTubeProvider` and `live_validation.py`). Evaluates `eval_now` once per request, rejects naive datetimes fail-closed (HTTP 422), and passes `eval_now` consistently into `get_content_observations_with_meta`, `clean_observations`, and `compute_momentum_from_cleaned`. Zero `_clock` references remain in `viraltrack/api/` | `tests/test_observations_and_momentum.py`: `test_api_uses_injected_clock_without_private_provider_clock` (`NoClockProvider` without `_clock`, clock advance past 30 d expires observations, naive clock returns HTTP 422) |

---

## 4. Exact Test & Quality-Gate Results

| Gate | Exact Result | Notes |
|---|---|---|
| Full backend offline `pytest` (Git Bash on `PATH`) | **1,277 passed, 149 skipped, 0 failed** (44.78s; `-rs` re-run 44.79s) | 1 `StarletteDeprecationWarning` (`httpx2`). Skips broken down in §6 |
| Ruff (`ruff check .`) | **Exit 0 — All checks passed** | Verified after wrapping 111-char line in `tests/test_observations_and_momentum.py:512` |
| Targeted re-run (`observations or momentum or openapi`) | **25 passed, 148 deselected, 0 failed** (0.89s) | Covers new regression tests and UTF-8 OpenAPI snapshot |
| Isolated `vt_synth` PG16.2 `pytest` | **103 passed, 0 failed** (20.84s) | `test_retention_job.py` (14/14), `test_retention_batch3.py` (24/24), `test_database.py` (65/65) |
| Isolated `vt_synth` E2E script | **PASS (`E2E_SYNTH_PASS`, exit 0)** | 611 synth videos, `banned_keys_leaked: 0`, `retention_dry_run_override_safe: true`, `scenario_zero_ambiguity: "not_enough_data"`, `scenario_rollback_preserved_row: true` |
| Web Vite version check | **`8.3.7`** | Matches `web/package.json` and `web/pnpm-lock.yaml` |
| Web `tsc -b`, `eslint .`, `prettier --check src/lib/api/schema.d.ts` | **Exit 0 — 0 errors** | All matched files formatted cleanly |
| Web `vite build` (`v8.3.7`) | **Exit 0 — built in 549ms** | Harmless Vite `__dirname` config warning |
| Web `vitest run --browser.headless` (incl. axe-core accessibility) | **17 files, 228 passed, 0 failed** (12.96s) | Includes light-theme accessibility checks |

*(Windows-only note: `tests/test_ci_checks.py` requires Git Bash on `PATH` because `C:\WINDOWS\system32\bash.EXE` is an empty WSL stub; Linux CI is unaffected.)*

---

## 5. Independent QA & Security Review Findings (Subagent `fb28fb74-13cf-4231-a7ad-d8b2d73854fd`)

**Reviewer verdict:** **PASS** on all 6 matrix checks (static code/diff inspection + offline pytest subset: `218 passed, 1 skipped, 14 deselected in 4.75s` in system Python 3.12 without `psycopg2` or DB).

| # | Check | Status | Verified Highlights |
|---|---|---|---|
| 1 | Git state & submodule pin | **PASS** | `b359e98`, `d87201454cd6210eb9a604fc663e2db61cefd2ca`, empty staged diff, `pyproject.toml` & `web/package.json` unchanged |
| 2 | Clean before applying `limit` | **PASS** | Raw upstream JSON cached by `(content_id, metric)`, re-mapped and cleaned before `limit` in both provider and API; exclusion counts and momentum reflect full cleaned series |
| 3 | Malformed `updated_at` with valid fallback | **PASS** | Malformed `updated_at` parses to `NULL` (fail-safe non-deletion), reported in `unknown_age["videos.updated_at"]` / `["channels.updated_at"]` without double-counting; missing column safely guarded |
| 4 | 1h burst-collapse boundary semantics | **PASS** | Strict `< 3600 s` vs `== 3600 s`, non-chaining (`bucket_start` updated only on new bucket), zero-drop preserved via `prior_positive_at_slot`, `< 1.0 h` cross-bucket gap reported in `min_pair_hours` & `caveats` |
| 5 | Clock injection without `provider._clock` | **PASS** | Zero `_clock` references in `viraltrack/api/*.py`; single `eval_now` per request from `create_app(..., clock=...)`; naive clock rejected fail-closed (HTTP 422) |
| 6 | Security, guard, retention & data hygiene | **PASS** | All 9 routes in `app.py` are `GET`-only; `ObservationPointOut`/`ObservationSeriesOut` inherit `_Strict` (`extra="forbid"`); zero `_FORBIDDEN` keys or `_RESTRICTED_TEXT` hits; 30-day default retention intact (`apply=False`, `thumbnails_approved=False`, `transcripts_approved=False`); synthetic IDs only; zero secrets in modified/new Phase 3 files |

### Non-Blocking Findings / Limitations (Not Hidden or Downgraded)

1. **`unknown_age["*.updated_at"]` conflates SQL `NULL` and malformed strings:** `updated_at` is nullable in upstream `schema.py:33,50`, so `WHERE {texts} IS NOT NULL AND {_ts('updated_at')} IS NULL` counts both SQL `NULL` and malformed non-NULL strings under the same counter. Neither case is falsely deleted.
2. **No separate counter when `texts_refreshed_at`/`first_seen_at` is malformed while `updated_at` is valid:** `COALESCE(_ts(...))` safely falls back to the valid clock; only total unparseable primary clocks are counted in `unknown_age["videos"]`/`["channels"]`.
3. **Non-YouTube fallback branch (`viraltrack/api/app.py:620-624`):** Providers without `get_content_observations_with_meta()` fall back to `get_content_observations(..., limit=limit)` with `published_at=None` (so exclusion counts reflect the fallback output rather than an un-trimmed raw series).
4. **Cross-bucket `< 1.0 h` caveat emitted only on `OBSERVED_DELTA` (`len(pts) >= 3`):** For `len(pts) == 2`, `span_hours >= 24.0` precludes `< 1.0 h`; for `NOT_ENOUGH_DATA`, `_insufficient()` leaves `min_pair_hours=None`.
5. **Pre-existing auditor environment limitation:** System Python 3.12 lacks `psycopg2`, so the reviewer subagent inspected `test_retention_interval.py` and `test_retention_job.py` statically; both ran and passed inside `_vt_venv` (with `test_retention_job.py` 14/14 passing on isolated `vt_synth` PG16.2).
6. **Upstream data traps remain documented (D5 drafts not submitted):** `captured_at` is batch DB-write UTC time (not YouTube read time), omitted `viewCount` is coerced to `0` upstream, and descriptions are omitted from `/api/inspect/video`.
7. **API boundary:** Still localhost-only with no authentication or rate limiting (must be placed behind auth/proxy before any non-local deployment).

---

## 6. Complete Breakdown of All 149 Offline-Skipped Tests

Captured verbatim from `pytest -q --no-header --tb=no -rs -o addopts=""` (exact sum = **149**). Skipped tests are **not** counted as passed.

### By Skip Reason

| Reason | Count | Executed in `vt_synth`? | Remaining Unexecuted Locally |
|---|---|---|---|
| `VT_TEST_DATABASE_URL not set` | **144** | **29 passed in `vt_synth`** | **115** (upstream-backed DB/runner tests) |
| `VT_TEST_FOUNDATION_URL not set` | **2** | No | **2** (live-foundation smoke tests) |
| `needs POSIX permission bits` | **1** | No (Windows) | **1** (Linux CI only) |
| `needs POSIX uid/gid` | **2** | No (Windows) | **2** (Linux CI only) |
| **Total** | **149** | **29** | **120** |

### By File

| File | Skipped | Reason | Executed on `vt_synth`? | Phase 3 / Production Impact |
|---|---|---|---|---|
| `tests/test_retention_job.py` | **14** | `VT_TEST_DATABASE_URL not set` | **YES — 14/14 PASSED** | None remaining (all Phase 3A PG16 retention tests verified) |
| `tests/test_retention_batch3.py` | **10** | `VT_TEST_DATABASE_URL not set` | **YES — 24/24 file PASSED** | None remaining (retention clocks, orphans, thumbnails, CLI verified) |
| `tests/test_database.py` | **5** | `VT_TEST_DATABASE_URL not set` | **YES — 65/65 file PASSED** | None remaining (connection/pool/UTC/health verified) |
| `tests/test_discovery_d1_upstream.py` | **56** | `VT_TEST_DATABASE_URL not set` | No (needs upstream runner) | **Low for Phase 3A/3B-1** (unchanged D1 discovery code); **re-run in Linux CI `upstream-suite` before merge/release** |
| `tests/test_collect_period_upstream.py` | **35** | `VT_TEST_DATABASE_URL not set` | No (needs upstream runner) | **Low for Phase 3A/3B-1** (unchanged keyword-collection period code); **re-run in Linux CI `upstream-suite` before merge/release** |
| `tests/test_discovery_d1_policy.py` | **18** | `VT_TEST_DATABASE_URL not set` | No (needs upstream runner) | **Low for Phase 3A/3B-1** (unchanged D1 policy code); **re-run in Linux CI `upstream-suite` before merge/release** |
| `tests/test_api_d5.py` | **4** | `VT_TEST_DATABASE_URL not set` | No (needs upstream runner) | **Medium before production** (end-to-end API against real foundation process + PG; unchanged routes, covered offline here — must pass in CI `upstream-suite` before release) |
| `tests/test_creators_2a.py` | **2** | `VT_TEST_DATABASE_URL not set` | No (needs upstream runner) | **Low for Phase 3A/3B-1** (unchanged creator routes); **re-run in CI `upstream-suite`** |
| `tests/test_ingestion.py` | **1** | `VT_TEST_FOUNDATION_URL not set` | No (needs live foundation) | **Low for Phase 3A/3B-1** (no ingestion changes made; manual smoke check before live collection) |
| `tests/test_youtube_provider.py` | **1** | `VT_TEST_FOUNDATION_URL not set` | No (needs live foundation) | **Low for Phase 3A/3B-1** (line 380 live-foundation read smoke check; offline mock tests cover new observation method) |
| `tests/test_ci_checks.py` | **3** | `needs POSIX permission bits` (1), `needs POSIX uid/gid` (2) | No (Windows host) | **None on Phase 3 logic**; enforced in Linux CI `discovery-offline` job |
| **Total** | **149** | — | **29 verified on `vt_synth`** | **120 remain for Linux CI / live-foundation gate** |

---

## 7. Unresolved Owner Decisions

| ID | Decision Required | Status |
|---|---|---|
| **Commits** | Approve splitting working tree into logical commits (retention hardening; observation engine + momentum `0.1.0` + API/OpenAPI; docs/D3 cleanup) | Pending owner approval |
| **D1** | Local `vt_real` (2026-11-25, likely past 30-day limit): Option A (report-only → review → `--apply`) or Option B (`DROP DATABASE vt_real`) per [RETENTION_HARDENING_REPORT.md](RETENTION_HARDENING_REPORT.md) | Pending owner approval |
| **D2** | Real video titles in Git history (`8395427` → remediated in `HEAD` by `dab842b`): accepted as-is (no rewrite) | Closed per owner D2 |
| **D4** | Phase 3B-2 batch history path: submit upstream PR for `POST /api/videos/history` (recommended) vs architecture exception for read-only direct Postgres reads | Pending owner approval |
| **D5** | Submit upstream issue drafts: [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) and [UPSTREAM_ISSUE_DESCRIPTION_METADATA.md](UPSTREAM_ISSUE_DESCRIPTION_METADATA.md) | Pending owner approval |
| **D6** | YouTube Analytics & Reporting amendment (gates >30-day history and restricted metrics) | Not approved |
| **Phase 3B-2 / Radar / 3C** | Begin Opportunity Radar momentum integration and synthetic Part A live-foundation validation | Blocked pending approval |

---

## 8. Complete Changed-File Inventory

### Modified tracked files (19 files · `+1,752 / -125` lines)

```text
docs/api/openapi-v1.json                                  | 419 +++++++++++++++++++++
docs/phase-0/LOCAL_TEST_RESULTS.md                        |   2 +-
docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md      |   4 +-
tests/test_api_d5.py                                      |   2 +
tests/test_retention_batch3.py                            | 131 +++++++
tests/test_retention_interval.py                          |  86 +++++
tests/test_retention_job.py                               | 144 +++++++
tests/test_youtube_provider.py                            |   3 +-
viraltrack/api/app.py                                     | 104 ++++-
viraltrack/api/schemas.py                                 |  57 +++
viraltrack/domain/__init__.py                             |   5 +
viraltrack/domain/capabilities.py                         |   1 +
viraltrack/domain/models.py                               | 103 +++++
viraltrack/providers/base.py                              |   6 +
viraltrack/providers/youtube/mapping.py                   | 154 +++++++-
viraltrack/providers/youtube/provider.py                  | 122 +++++-
viraltrack/retention/__main__.py                          |  16 +-
viraltrack/retention/job.py                               | 327 ++++++++++------
web/src/lib/api/schema.d.ts                               | 191 ++++++++++
```

### Untracked new files

- `viraltrack/intelligence/momentum.py` (`momentum-rules/0.1.0`)
- `tests/test_observations_and_momentum.py`
- `docs/phase-3/PHASE_3_FINAL_QA_AND_SIGNOFF.md` (this file)
- `docs/phase-3/RETENTION_HARDENING_REPORT.md`
- `docs/phase-3/UPSTREAM_BATCH_READ_PROPOSAL.md`
- `docs/phase-3/UPSTREAM_ISSUE_VIEWCOUNT_NULL.md`
- `docs/phase-3/UPSTREAM_ISSUE_DESCRIPTION_METADATA.md`
- `docs/phase-3ab/` (5 Phase 3A/3B investigation docs, preserved with prose IDs redacted)

---

## 9. Stop Statement

Work is stopped cleanly here. Phase 3B-2, Opportunity Radar integration, Phase 3C, and any new features have **not** been started. Waiting for explicit owner approval before committing, pushing, touching `vt_real`, submitting upstream proposals/issues, or beginning subsequent phases.
