# Data Integrity, Retention Remediation & Verified Baseline (Phase 3A)

Date: 2027-01-02 · Branch: `feat/ai-content-intelligence` · HEAD: `b359e98` (up to date with `origin/feat/ai-content-intelligence`) · Submodule `upstream/youtube-niche-finder`: unchanged at `d87201454cd6210eb9a604fc663e2db61cefd2ca`.

No database was connected, `vt_real` was NOT accessed, no live YouTube call was made, no Git history was rewritten, and nothing was committed or pushed.

---

## 1. Repository Audit Summary

| Area | Current State | Findings / Gaps |
|---|---|---|
| Git state | Clean at `b359e98` before Phase 3A/3B edits | `feat/ai-content-intelligence` ahead of `main` (`4905dc4`) with AI workspace, country/music rules `1.1.0`, retention report (`dab842b`), and Vite/ws/cross-spawn security updates (`32a8268`, `b359e98`) |
| Submodule | `upstream/youtube-niche-finder` at `d872014` | Unmodified |
| Retention policy | `viraltrack/retention/policy.py` classifies every upstream table | Tightly guarded by `tests/test_retention_policy.py`; **6 concrete runtime hardening gaps found in `job.py` / `__main__.py`** (§2) |
| Provenance handling | `Provenance` separates `RAW`/`DERIVED`, `demo`/`test`/`real_provider_data`, `collected_at=None` | `map_channel_point()` (`mapping.py:350-358`) does not reject naive timestamps, unlike `published_time()` / `foundation_first_seen_time()` |
| AI corpus limits | `CORPUS_LIMIT = 500` in `viraltrack/api/ai.py:39`, `CorpusCache` 60s TTL, 30s 429 pause | Properly reported (`candidate_limit_reached`); upstream `GET /api/videos/trajectory` caps at 5 IDs/request |
| API contracts | 12 `GET`-only localhost-bound routes, `extra=forbid`, `GuardedJSONResponse` | OpenAPI 3.1 contract committed at `docs/api/openapi-v1.json`; `MomentumOut.level` currently locked to `Literal["not_enough_data"]` |
| Web `node_modules` drift | `web/package.json` & `pnpm-lock.yaml` pin `vite@8.3.7` (`32a8268`) | Local `web/node_modules` ran `vite v8.3.6` during build verification (needs `pnpm install --frozen-lockfile` when approved) |
| `LIVE_VALIDATION_PROPOSAL_2.md` | Revision 2 (2026-12-26), **NOT AUTHORIZED** | Correctly separates synthetic Part A (`vt_synth`, 0 quota) from real-data Part B; confirms foundation startup writes (`meta.schema_version`, `video_categories`, RLS role) |

---

## 2. Retention Remediation Report

### 2.1 Operational gaps (unchanged — require owner decision)

1. **`vt_real` database (2026-11-25 collection):** Not accessed in this review. Per `docs/ai-intelligence/RETENTION_COMPLIANCE_REPORT.md`, the 30-day window likely ended on **2026-12-25** with no worker or retention service attached. Treat as expired until the owner decides to drop it or run retention report + `--apply`.
2. **Real titles in Git history (`8395427` → parent of `dab842b`):** All collected titles were removed from `HEAD` by `dab842b`, but remain in Git history on this machine and the public GitHub remote. No history rewrite or force-push was performed.
3. **Local ignored `.pytest_cache/v/cache/nodeids`:** May retain historical test node IDs from before `dab842b`. Not inspected or deleted.
4. **No automated check for repository-file retention:** `DATA_RETENTION_POLICY.md` covers docs/tests/screenshots in prose only; no CI check blocks real IDs/titles.

### 2.2 Code-level hardening findings (`viraltrack/retention/`)

Verified by reading `viraltrack/retention/policy.py`, `job.py`, and `__main__.py`:

| # | Location | Finding | Risk | Recommended Remediation (Phase 3A-Fix) |
|---|---|---|---|---|
| 1 | `job.py:37-40` | `_ts()` regex `^[0-9]{4}-[0-9]{2}-[0-9]{2}` accepts invalid dates (e.g. `'2026-99-99'` or trailing garbage), so `::timestamptz` throws and aborts the entire retention transaction | High — DoS on retention sweep | Validate with a safe SQL helper (PL/pgSQL block or strict regex + `pg_input_is_valid(..., 'timestamptz')` on PG16) returning `NULL` on invalid values |
| 2 | `job.py:37-40,95` | No `SET LOCAL TimeZone = 'UTC'` inside retention transaction; offset-free ISO strings are parsed in the DB session timezone | Medium — subtle cutoff drift | Run `SET LOCAL TimeZone = 'UTC'` at transaction start |
| 3 | `job.py:113-126` | `COALESCE(texts_refreshed_at, first_seen_at, updated_at)` selects the first non-NULL string even if unparseable, so `_ts(...)` returns `NULL` instead of falling back to valid `first_seen_at`/`updated_at` | Medium — rows stuck indefinitely in `unknown_age` | Coalesce **after** parsing: `COALESCE(_ts(texts_refreshed_at), _ts(first_seen_at), _ts(updated_at))` |
| 4 | `job.py:118-119,126-127,130-191` | Only `videos` and `channels` populate `report.unknown_age`; all 15 `AGE_RULES` tables, `chart_snapshots`, `own_channels`, and `meta` silently skip NULL/non-ISO timestamps | Medium — silent retention blind spot | Count and report `unknown_age` per rule/table |
| 5 | `job.py:173-174` | `value ~ '^\s*\{'` passes malformed JSON starting with `{`, so `value::jsonb` aborts the transaction | Medium — transaction abort | Use `pg_input_is_valid(value, 'jsonb')` (PG16) or safe cast wrapper |
| 6 | `job.py:121-125` | `stale_channel` checks only `text_cutoff`, omitting `OR _ts('updated_at') < %(stats)s` (unlike `stale_video`) | Low (matters only if `stats_days < text_days`) | Add matching stats-window predicate |
| 7 | `policy.py:122-125`, `job.py:103-135` | Cascade-only tables (`video_niches`, `video_tags`, `sponsor_scan`, `chart_entries`) have no FK constraints upstream; orphan rows without a parent are never purged | Low–Medium | Add orphan-cleanup rule inside `job.py` |
| 8 | `__main__.py:35,77` | `apply=apply or settings.retention.apply`: if `VT_RETENTION_APPLY=true` is set in env, running `python -m viraltrack.retention` **without `--apply`** still deletes rows (help text implies default is report-only) | Medium — operator footgun | Add explicit `--report-only` flag or make CLI report-only unless `--apply` is passed (with separate explicit env mode for `--loop`) |

Verified OK: `video_stats_history.text` / `covered_by_stats` logic (`policy.py:157-159`, `job.py:184-186`) correctly strips `title` and `thumbnail` at 30 days under the 36-month amendment while deleting whole rows at 30 days under the default policy.

---

## 3. Real Identifier Exposure Report (All Tracked Files)

Scanned all tracked files outside `upstream/` (no real collected titles are reproduced here).

### 3.1 Remediated in this change

- **`docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md:40`**: Real collected channel name, handle, and channel ID from the dropped 2026-11-04 `vt_b5` run were replaced with synthetic placeholders (`@ExampleCreator`, `[redacted public developer-relations channel]`, `UC0000000000000000000001`) with a dated redaction note.
- **`docs/phase-2/evidence/batch5_evidence.json`**: Verified aggregates only (zero IDs, titles, handles, or names).

### 3.2 Already clean in `HEAD` (verified vs `8395427` / `dab842b`)

- **`tests/test_ai_intelligence.py`** and **`docs/ai-intelligence/AI_CONTENT_INTELLIGENCE.md`**: **0 verbatim collected video titles remain in `HEAD`.** `dab842b` replaced all 9 collected test titles (+9/-9) and all 5 doc title fragments (+5/-5) with invented equivalents.
- **`tests/test_batch5_followup.py`**: 100% synthetic (`@synthetic`, `http://nf.test`).
- **`tests/fixtures/niche_finder/*.json`**, **`tests/test_*.py`**, **`web/src/**/*.ts(x)`**: synthetic IDs/handles only (except §3.3 below).

### 3.3 Remaining non-collected public IDs & references (owner decision D3)

| Location | Content | Classification | Action Taken |
|---|---|---|---|
| `tests/test_youtube_provider.py:302` | `[redacted-public-test-id]`, `[redacted-public-channel-id]` | Well-known public format-test IDs (replaced with synthetic IDs under D3) | Replaced |
| `docs/phase-0/LOCAL_TEST_RESULTS.md:123` | `[redacted-public-test-id]` | oEmbed HTTP 200 smoke-probe URL note (Phase 0) | Redacted under D3 |
| `docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md:41,133`, `docs/phase-3/D2_IMPLEMENTATION_REPORT.md:97`, `tests/test_collect_period_upstream.py:182-183` | `home espresso` / `home-espresso` | Generic search keyword / niche slug (not a creator or video identifier) | Kept |
| Git history (`8395427` → parent of `dab842b`) | Replaced real video titles | Exposed in local & public GitHub Git history | **Not modified** (no history rewrite authorized) — Owner Decision D2 |

### 3.4 Tracked references to local database names

- `vt_real`: `docs/ai-intelligence/{LIVE_VALIDATION_PLAN,LIVE_VALIDATION_PROPOSAL_2,RETENTION_COMPLIANCE_REPORT}.md`, `docs/ai-intelligence/evidence/2026-11-25-live-validation.md`, `docs/phase-1/DATA_RETENTION_POLICY.md`.
- `vt_b5`: `docs/phase-2/PHASE_2_BATCH_5_REAL_DATA_VALIDATION.md`, `docs/phase-2/evidence/batch5_evidence.json`.
- `vt_synth`: `docs/ai-intelligence/LIVE_VALIDATION_PROPOSAL_2.md`.

---

## 4. Verified Test & Lint Baseline (2027-01-02)

Executed offline (no `VT_TEST_DATABASE_URL`, no `VT_TEST_UPSTREAM_PYTHON`, no `VT_TEST_FOUNDATION_URL`, no network/YouTube calls):

| Command / Suite | Environment | Result | Notes |
|---|---|---|---|
| `python -m pytest -q` | System Python 3.12 | Collection error (2 files) | Expected per README: `psycopg2` missing in system Python |
| `D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m pytest -q` | ViralTrack venv, default Windows PATH | 1,393 total: **1,246 passed, 143 skipped, 4 failed, 0 errors, 0 xfailed** (46s) | All 4 failures are in `tests/test_ci_checks.py` because `C:\WINDOWS\system32\bash.EXE` invokes an empty WSL stub (`execvpe(/bin/bash) failed`) |
| `$env:PATH = "C:\Program Files\Git\bin;" + $env:PATH; D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m pytest -q --tb=short` | ViralTrack venv + Git Bash | 1,393 total: **1,250 passed, 143 skipped, 0 failed, 0 errors, 0 xfailed** (45s) | **Clean offline baseline.** 143 skipped = DB/upstream/POSIX/live-foundation tests not run locally |
| `D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m ruff check .` | ViralTrack venv | **Exit 0 — All checks passed** | — |
| `tsc -b` + `eslint .` (`web/`) | Node 24.23.0 | **Exit 0 — 0 errors** (12s) | — |
| `vitest run` (`web/`) | Chromium headless | **17 files, 228 passed, 0 failed** (27.85s) | Vite config emits non-fatal `__dirname` deprecation warning |
| `vite build` (`web/`) | Node 24.23.0 | **Exit 0 — built in 576ms** | Built with **vite v8.3.6** (lockfile specifies `8.3.7` — see §1 drift finding) |

**Honest coverage gap:** The 143 skipped Python tests (PostgreSQL 16 + pgvector retention/DB/upstream-backed tests, 3 POSIX-only tests, 2 live-foundation smoke tests) were **not executed** in this offline baseline.

*Warning observed:* `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (non-blocking, dev/test only).
