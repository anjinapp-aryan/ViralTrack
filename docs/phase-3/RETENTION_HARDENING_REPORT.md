# Retention Hardening Report (Phase 3A)

Date: 2027-01-02 · Branch: `feat/ai-content-intelligence` · Scope: Agent A — Retention Security

**Safety declaration:** No connection was opened to `vt_real`, Neon, `D:\WORK_SPACE\_vt_phase0_sandbox\pgdata`, or any existing database during this work. No rows were inspected or deleted from any live or historical database. No Git commit, push, or history rewrite was performed. `upstream/` was not modified.

---

## 1. Remediated Findings (`DATA_INTEGRITY_AND_RETENTION_REMEDIATION.md` §2.2)

All 8 code-level findings in `viraltrack/retention/job.py` and `viraltrack/retention/__main__.py` have been fixed with minimal, fail-safe changes:

| # | Finding | Root Cause | Fix Applied | Tests Added |
|---|---|---|---|---|
| 1 | Invalid date regex values aborting transactions | `_ts()` matched only `^[0-9]{4}-[0-9]{2}-[0-9]{2}`, letting values like `'2026-99-99'`, `'2026-02-30T00:00:00Z'`, or `'2026-11-03 garbage'` reach `::timestamptz` and abort the entire transaction | Tightened `_ISO_TS_RE` to strict full-string ISO-8601 (`^...$`, optional time/fractional/offset) and nested `CASE WHEN <regex> THEN CASE WHEN pg_input_is_valid(<expr>, 'timestamptz') THEN (<expr>)::timestamptz END END` (PG16+). Nesting avoids relying on `AND` short-circuit order | `test_sql_helpers_guard_invalid_dates_and_json_safely` (offline), `test_invalid_dates_and_malformed_json_do_not_abort` (`postgres`) |
| 2 | Missing UTC timezone in retention transaction | `run()` set `search_path` but not `TimeZone`, so direct calls without `prepare_transaction()` parsed offset-free ISO strings in the DB session timezone | Added `SET LOCAL TIME ZONE INTERVAL '+00:00' HOUR TO MINUTE` immediately after `SET LOCAL search_path TO {schema}` (matching `viraltrack/database.py:98`, avoiding `'UTC'` because some Windows PG16.2 builds lack tzdata `'UTC'`) | `test_run_sets_utc_offset_checks_channel_stats_and_cleans_orphans` (offline), `test_offset_free_timestamps_are_parsed_in_utc` (`postgres`) |
| 3 | `COALESCE` masking valid fallback clocks | `COALESCE(texts_refreshed_at, first_seen_at, updated_at)` picked the first non-NULL string even if unparseable, causing `_ts(...)` to return `NULL` and leaving rows stuck in `unknown_age` | Added `_coalesce_ts(cols)` to parse each column with `_ts(...)` **before** coalescing: `COALESCE(_ts(c1), _ts(c2), ...)`. Applied to `videos`, `channels`, and `own_channels` (both delete predicates and `unknown_age` counts) | `test_sql_helpers_guard_invalid_dates_and_json_safely` (offline), `test_coalesce_falls_back_past_unparseable_primary_clock` (`postgres`) |
| 4 | Uncounted `unknown_age` on all rules | Only `videos` and `channels` populated `report.unknown_age`; `chart_snapshots`, `own_channels`, `meta`, and all 15 `AGE_RULES` silently skipped NULL/unparseable timestamps | Kept `unknown_age["videos"]` and `unknown_age["channels"]` and added `unknown_age` counts for `chart_snapshots`, `own_channels`, `meta.<key>`, and every active `AGE_RULES` rule (scoped by `({rule.where})` so already-stripped rows are not miscounted) | `test_run_sets_utc_offset_checks_channel_stats_and_cleans_orphans` (offline), `test_invalid_dates_and_malformed_json_do_not_abort` (`postgres`) |
| 5 | Unsafe JSONB cast on `meta` | `value ~ '^\s*\{'` matched malformed JSON like `'{not json'`, causing `value::jsonb` to abort the transaction; field name was interpolated | Added `_json_field(expr, param)` using nested `CASE` + `pg_input_is_valid(expr, 'jsonb')` (PG16+) and bound field name via named parameter `%(meta_field)s`. Also guarded `meta` column existence | `test_sql_helpers_guard_invalid_dates_and_json_safely` (offline), `test_run_sets_utc_offset_checks_channel_stats_and_cleans_orphans` (offline), `test_invalid_dates_and_malformed_json_do_not_abort` (`postgres`) |
| 6 | Missing `stale_channel` statistics guard | `stale_channel` checked only `text_cutoff`, omitting `OR _ts('updated_at') < %(stats)s` (unlike `stale_video`) | Added `OR {_ts('updated_at')} < %(stats)s` when `'updated_at'` exists in `channels`, matching `stale_video` | `test_run_sets_utc_offset_checks_channel_stats_and_cleans_orphans` (offline), `test_stale_channel_respects_stats_cutoff` (`postgres`) |
| 7 | Orphan cascade rows never purged | Cascade-only tables (`video_niches`, `video_tags`, `sponsor_scan`, `chart_entries`) have no FK constraints upstream; rows without a parent survived indefinitely | Added post-step-3 orphan cleanup using `NOT EXISTS` against `videos(video_id)` for `video_niches`, `video_tags`, `sponsor_scan`, and against `videos(video_id)` **or** `chart_snapshots(snapshot_id)` for `chart_entries`. Reported under `orphan.<table>`. Did **not** touch `channel_stats_history` (covered by `AGE_RULES`, not cascade-only) | `test_run_sets_utc_offset_checks_channel_stats_and_cleans_orphans` (offline), `test_orphan_cascade_rows_are_purged` (`postgres`) |
| 8 | `VT_RETENTION_APPLY=true` overriding omitted `--apply` | `run_once()` passed `apply=apply or settings.retention.apply`, so invoking `python -m viraltrack.retention` without `--apply` still deleted rows whenever `VT_RETENTION_APPLY=true` was in the environment | Changed `run_once()` to pass `apply=apply` unconditionally. When `not apply and settings.retention.apply`, emits an explicit warning to both stderr and logs stating the run is report-only. Also wrapped `run()` in `try ... except BaseException: conn.rollback(); raise` so errors always roll back before propagating | `test_env_apply_does_not_override_omitted_cli_flag` (offline), `test_main_without_apply_stays_report_only_when_env_apply_true` (offline), `test_run_once_closes_connection_on_schema_error` (offline), `test_run_rolls_back_inside_run_on_exception` (offline) |

`docker-compose.yml` was checked (read-only): the `retention` service already passes explicit `["python", "-m", "viraltrack.retention", "--apply", "--loop"]`.

---

## 2. Files Changed

- [job.py](file:///D:/WORK_SPACE/ViralTrack/viraltrack/retention/job.py)
- [__main__.py](file:///D:/WORK_SPACE/ViralTrack/viraltrack/retention/__main__.py)
- [test_retention_job.py](file:///D:/WORK_SPACE/ViralTrack/tests/test_retention_job.py)
- [test_retention_batch3.py](file:///D:/WORK_SPACE/ViralTrack/tests/test_retention_batch3.py)
- [test_retention_interval.py](file:///D:/WORK_SPACE/ViralTrack/tests/test_retention_interval.py)
- [RETENTION_HARDENING_REPORT.md](file:///D:/WORK_SPACE/ViralTrack/docs/phase-3/RETENTION_HARDENING_REPORT.md)

No other files were edited.

---

## 3. Verification Results

Executed offline (no `VT_TEST_DATABASE_URL`, no database connection, no network access):

```text
Command: D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m pytest tests\test_retention_interval.py tests\test_retention_policy.py tests\test_retention_batch3.py tests\test_retention_job.py --tb=short -o addopts=
Result:  36 passed, 23 skipped, 0 failed in 0.12s

Command: D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m ruff check viraltrack\retention\job.py viraltrack\retention\__main__.py tests\test_retention_job.py tests\test_retention_batch3.py tests\test_retention_interval.py
Result:  All checks passed! (exit 0)
```

**Skipped breakdown (honest coverage note):** The 23 skipped tests are `@pytest.mark.postgres` tests across `tests/test_retention_job.py` (13 skipped, including the 5 new regression tests for Findings #1–#7) and `tests/test_retention_batch3.py` (10 skipped) because `VT_TEST_DATABASE_URL` was not set in this offline run. They must be executed against an isolated synthetic PostgreSQL 16 + pgvector database (e.g., `vt_synth`) during integration validation.

---

## 4. D1 `vt_real` Retention Remediation Plan (Pending Owner Approval)

> **Status: PLAN ONLY — NOT EXECUTED.** No connection was made to `vt_real`, no row was read or deleted, and no database was dropped.

Per `docs/ai-intelligence/RETENTION_COMPLIANCE_REPORT.md`, the 2026-11-25 `vt_real` collection's 30-day window likely expired on **2026-12-25** with no attached retention service. Both remediation options below require explicit owner approval before any connection or command is run.

### Step 1: Mandatory Database Identity Verification (Abort If Ambiguous)

Before running **either** Option A or Option B, connect read-only to the owner-specified target URL and verify every check below. Abort immediately if any check fails or differs from expectations:

```sql
SELECT current_database(),
       current_schema(),
       inet_server_addr(),
       inet_server_port(),
       current_setting('server_version');
```

1. Confirm `current_database() = 'vt_real'` (never `postgres`, `niches`, `neondb`, or any remote/Neon host).
2. Confirm `inet_server_addr()` is `127.0.0.1` / `::1` / local socket (not a cloud or remote endpoint).
3. Confirm `current_setting('server_version_num')::int >= 160000` (required for `pg_input_is_valid`).
4. Confirm table layout and approximate age window match the 2026-11-25 collection:

```sql
SELECT
    (SELECT count(*) FROM videos) AS videos_count,
    (SELECT min(first_seen_at) FROM videos) AS earliest_video_first_seen,
    (SELECT max(texts_refreshed_at) FROM videos) AS latest_video_refreshed,
    (SELECT count(*) FROM channels) AS channels_count,
    (SELECT count(*) FROM chart_snapshots) AS chart_snapshots_count,
    (SELECT min(captured_at) FROM chart_snapshots) AS earliest_chart_captured;
```

5. If any value does not match expectations, **abort** and report to the owner before making any changes.

### Step 2: Affected Tables and Deletion Scope (`viraltrack/retention/policy.py` + `job.py`)

When the hardened retention job runs against `vt_real` with the default 30-day policy (`VT_RETENTION_YOUTUBE_TEXT_DAYS=30`, `VT_RETENTION_YOUTUBE_STATS_DAYS=30`, `VT_TRANSCRIPTS_APPROVED=false`, `VT_THUMBNAILS_APPROVED=false`):

| Category | Tables / Columns | Action |
|---|---|---|
| Confirmed-gone & stale videos | `videos` | Rows with confirmed `gone_items`, `COALESCE(_ts(texts_refreshed_at), _ts(first_seen_at), _ts(updated_at)) < text_cutoff`, or `_ts(updated_at) < stats_cutoff` are deleted |
| `VIDEO_DEPENDENTS` (cascaded with deleted videos) | `video_niches`, `video_stats_history`, `chart_entries`, `video_changes`, `video_tags`, `video_insights`, `thumbnail_archive`, `video_sponsors`, `sponsor_scan`, `transcripts`, `transcript_chunks` | Deleted for every deleted video |
| Confirmed-gone & stale channels | `channels` | Rows with confirmed `gone_items`, `COALESCE(_ts(texts_refreshed_at), _ts(first_seen_at), _ts(updated_at)) < text_cutoff`, or `_ts(updated_at) < stats_cutoff` are deleted |
| `CHANNEL_DEPENDENTS` (cascaded with deleted channels) | `channel_stats_history` | Deleted for every deleted channel |
| Chart captures | `chart_snapshots`, `chart_entries` | Rows older than `stats_cutoff` are deleted |
| Orphan cascade cleanup (Finding #7) | `video_niches`, `video_tags`, `sponsor_scan`, `chart_entries` | Rows missing a parent in `videos` (or `chart_snapshots` for `chart_entries`) are deleted and reported under `orphan.<table>` |
| Unapproved transcripts (`TRANSCRIPT_TABLES`) | `transcript_chunks`, `transcripts`, `transcript_requests` | All rows deleted regardless of age |
| Unapproved thumbnails (`THUMBNAIL_TABLES` + image vectors) | `thumbnail_archive`; `videos.{thumb_embedding, thumb_embedding_v, thumb_embedded_at}` | All archive rows deleted; image vector columns set to `NULL` |
| Unverified OAuth channels & `OWN_CHANNEL_DEPENDENTS` | `own_channels`, `own_video_metrics`, `own_channel_daily` | Deleted when `COALESCE(_ts(last_synced_at), _ts(connected_at)) < text_cutoff` |
| Derived `meta` (`DERIVED_META_KEYS`) | `meta` rows with `key IN ('maturity_curve', 'maturity_curve_check')` | Deleted when extracted JSON timestamp (`calibratedAt` / `checkedAt`) `< text_cutoff` |
| Age-rule tables (`AGE_RULES`) | `video_stats_history`, `channel_stats_history`, `video_changes`, `thumbnail_archive`, `video_categories`, `video_insights`, `video_sponsors`, `niche_clusters`, `llm_cache`, `events`, `alert_deliveries`, `gone_items` | Rows older than their window (`stats` or `text`) are deleted |
| `video_stats_history.text` | `video_stats_history.{title, thumbnail}` | Stripped to `NULL` after 30 days under the 36-month amendment; whole rows deleted at 30 days under default policy |
| Stripped snapshots on user tables | `saved_items.payload`, `drafts.review` | Columns set to `NULL` when `created_at < text_cutoff`; user rows themselves are preserved |
| Preserved (`USER` / `KEEP`) | `niches` (including `vt-market-<cc> <query>`), `tracked_channels`, operational `meta` keys (`schema_version`, quota counters, etc.), account/auth/billing tables | Untouched |

### Step 3: Remediation Options (Owner Decision D1)

#### Option A — Report-Only Run → Owner Review → `--apply` Run

1. Run report-only (always rolls back even if `VT_RETENTION_APPLY=true` is set in env):
   ```powershell
   D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m viraltrack.retention
   ```
   Confirm JSON output shows `"applied": false`.
2. Review `affected`, `skipped`, and `unknownAge` counts:
   - Any non-zero `unknownAge` entries must be inspected manually, because unparseable timestamps are left untouched by design.
   - Confirm no unexpected table is listed in `skipped`.
3. Only after explicit owner sign-off on the report output, run with `--apply`:
   ```powershell
   D:\WORK_SPACE\_vt_venv\Scripts\python.exe -m viraltrack.retention --apply
   ```
   Confirm JSON output shows `"applied": true`.
4. Immediately re-run report-only (`python -m viraltrack.retention`) and confirm `"total": 0` (and confirm `unknownAge` counts are explained/0).

#### Option B — Drop `vt_real` (If No Longer Needed)

1. Confirm with the owner that no data in `vt_real` needs to be retained (note: user-created `niches` and `tracked_channels` rows are also removed by a drop).
2. Re-run Step 1 identity verification and verify no active client connections remain.
3. Terminate active connections if any, then drop the database from the local PostgreSQL instance:
   ```sql
   DROP DATABASE vt_real;
   ```
4. Verify with `\l` or `SELECT datname FROM pg_database WHERE datname = 'vt_real'` (0 rows).
5. Also remind the owner that any local backups/pgdata snapshots containing deleted rows are outside the database job's reach; if `vt_real` is ever restored from backup, Option A must be run immediately afterward.

### Step 4: Follow-Up Note

- This plan covers the database only. Git history (`8395427` → parent of `dab842b`) and local ignored `.pytest_cache/v/cache/nodeids` remain separate owner decisions (see `DATA_INTEGRITY_AND_RETENTION_REMEDIATION.md` §2.1).
