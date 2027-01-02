# Upstream Proposal: Read-Only Batch Video History Endpoint

**Status:** Refined draft — **NOT merged in `upstream/youtube-niche-finder` at `d872014`; NO submodule edit made, NO PR submitted, NO database touched, NO live YouTube call made.**
**Target upstream repository:** `pandich93/youtube-niche-finder` (MIT)  
**Pinned commit audited:** `d87201454cd6210eb9a604fc663e2db61cefd2ca` (2026-10-25, PR #47)  
**ViralTrack decision context:** **D4 — Historical batch read architecture (Option A APPROVED by owner; ViralTrack provider-level implementation is complete and mock-verified; external PR submission NOT yet authorized).** See [PHASE_3B2_ARCHITECTURE_PLAN.md](PHASE_3B2_ARCHITECTURE_PLAN.md), [PHASE_3B2_IMPLEMENTATION_REPORT.md](PHASE_3B2_IMPLEMENTATION_REPORT.md), [REUSE_SECURITY_AND_ROADMAP.md](../phase-3ab/REUSE_SECURITY_AND_ROADMAP.md), and [HISTORICAL_OBSERVATION_ARCHITECTURE.md](../phase-3ab/HISTORICAL_OBSERVATION_ARCHITECTURE.md).

---

## 1. Ground-Truth Audit of `GET /api/videos/trajectory`

Verified directly against `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca`:

### Verified limitations in current code

| Issue | Exact Location | Observed Behavior | Impact on ViralTrack |
|---|---|---|---|
| **Hard cap of 5 videos/request** | `backend/application/trajectory.py:14`, `29-30` | `MAX_VIDEOS = 5`; raises `ValueError("at most 5 videos at once")` (HTTP `400` in `api.py:1224-1225`) | Forces 100 HTTP calls to read a 500-video corpus |
| **Omits `like_count` and `comment_count`** | `backend/application/trajectory.py:40` | Selects only `video_id, captured_at, view_count FROM video_stats_history` | Cannot inspect historical engagement counters even though `video_stats_history` already stores them (`schema.py:72-74`) |
| **No time bounds or pagination** | `backend/application/trajectory.py:39-42` | No `since`, `until`, `LIMIT`, or cursor on `video_stats_history` | Unbounded response size as snapshot count grows |
| **Silently drops points without `published_at`** | `backend/application/trajectory.py:63-66` | `if pub:` (line `63`) guards building `points`; rows with missing/unparseable `published_at` return `points: []` | Loses valid raw snapshots when publication date is absent or malformed |
| **Mixes raw snapshots with derived analytics** | `backend/application/trajectory.py:51-54`, `68-75`, `86-88` | Calls `trends.load_window(period="all", ...)` to attach `baselineMedianViews` and `expected` (`base * M.maturity(d)`) | Violates ViralTrack's strict raw/derived boundary; forces wasted DB and compute work for every call |
| **Lexicographic `TEXT` timestamp ordering** | `backend/application/trajectory.py:41`; `schema.py:71` | `captured_at TEXT` ordered with plain `ORDER BY captured_at` | Mixed offsets (e.g., `Z` vs `+00:00` vs non-UTC) or naive strings sort incorrectly |
| **Batch DB-write timestamp semantics** | `backend/application/collecting.py:111`, `509` | `now = now or db.now_iso()` computed once per batch after the YouTube HTTP response returns | `captured_at` is batch write time (UTC), **not** per-item YouTube read time; API does not declare this explicitly |
| **Missing `viewCount` coerced to `0`** | `backend/application/collecting.py:130`, `514` | `int(stt.get("viewCount", 0) or 0)` on write; `trajectory.py:64, 86` passes stored value through | Omitted `viewCount` is indistinguishable from real zero views (tracked separately in [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md)) |
| **Route location** | `backend/interfaces/http/api.py:1219-1226` | `GET /api/videos/trajectory?ids=...` | Only route in `api.py` returning per-video snapshot arrays |

### Request cost for a 500-video corpus vs. the 600 req/min rate limiter

The foundation's HTTP rate limiter (`backend/interfaces/http/api.py:121`, `179-212`) enforces a sliding 60-second window of **600 requests/minute** (`RATE_LIMIT_PER_MINUTE=600`) per client IP (or `user:{id}` in multi-user mode), returning HTTP `429` with a `Retry-After` header. Upstream's own comment (`api.py:116-119`) notes that the Chrome extension already generates ~120–200 req/min during scrolling.

| Metric | Current `GET /api/videos/trajectory` (`MAX_VIDEOS = 5`) | Proposed `POST /api/videos/history` (`MAX_BATCH_IDS = 100`) | Reduction |
|---|---:|---:|---:|
| HTTP requests per 500-video pass | **100** | **5** | **20× fewer** |
| Share of 600 req/min window (1 pass) | **16.7%** | **0.83%** | **20× less** |
| Share alongside 200 req/min extension burst | **50.0%** (300/600) | **34.2%** (205/600) | Headroom preserved |
| Concurrent 500-video reads before `429` (same IP/token) | **6** (or 4 w/ extension) | **120** (or 80 w/ extension) | **20× headroom** |
| `video_stats_history` SQL queries per pass | **100** | **5** | **20× fewer** |
| Optional `published_at` lookup (`videos`) per pass | **100** (`videos`+`channels` join) | **5** (lightweight PK lookup) | **20× fewer** |
| `video_changes` + `load_window()` calls | **200** extra queries | **0** | **Eliminated** |

---

## 2. Proposed Read-Only Endpoint Contract

### Route and method

**Preferred:** `POST /api/videos/history`  
Matches upstream's existing batch-ID convention (`POST /api/inspect/videos`, `api.py:2431-2436`, `MAX_BATCH_IDS = 100` in `inspection.py:37`) so up to 100 IDs travel cleanly in a JSON body without URL length limits. **Do not copy** `inspect_videos()`'s silent slicing `[:MAX_BATCH_IDS]` (`backend/application/inspection.py:442`): `POST /api/videos/history` must return `400 Bad Request` when `len(unique_ids) > 100` instead of silently truncating the request list.

> **Important upstream middleware & implementation pitfalls (audit of `d872014`):**
> 1. **`local_only_guard` (`api.py:479-497`):** Accepts `POST` when `Content-Type: application/json` (or `X-NF-Client`) is present. No change needed.
> 2. **`session_guard` — token scopes (`api.py:361-368`):** Currently checks `read` scope for `GET`/`HEAD`/`OPTIONS` and **`write` scope for all other methods**. Because `POST /api/videos/history` is strictly read-only and spends zero quota, the upstream PR should add a small `_READ_ONLY_POSTS = frozenset({"/api/videos/history"})` allowlist so read-only API tokens (`scopes=["read"]`) can call it without requiring `write` scope.
> 3. **`session_guard` — admin read-only impersonation (`api.py:370-376`, `_VIEW_WRITES` at `api.py:274`):** `session_guard` *also* blocks non-`GET`/`HEAD`/`OPTIONS` requests during admin read-only impersonation unless the path is listed in `_VIEW_WRITES` (`api.py:274`). Update `_VIEW_WRITES` or share the `_READ_ONLY_POSTS` allowlist so `POST /api/videos/history` does not return `403 ReadOnlyView`.
> 4. **Naive timestamps in `periods.parse_utc()` (`backend/domain/periods.py:72-80`):** Upstream's helper silently attaches UTC (`d.replace(tzinfo=timezone.utc)`) to naive timestamps. `POST /api/videos/history` must check `tzinfo` explicitly (before or instead of calling `parse_utc()`) so naive `publishedAt` serializes as `null` and naive `capturedAt` gets `timestampSemantics: "unknown"`.
> 5. **Do NOT copy `inspection.py:147`'s read-side `view_count or 0` coercion:** `_history_map()` (`backend/application/inspection.py:147`) coerces `r["view_count"]` with `r["view_count"] or 0`. `POST /api/videos/history` must serialize SQL `NULL` as JSON `null` and numeric `0` as JSON `0`.
> 6. **No writer/source column on `video_stats_history`:** `video_stats_history` (`schema.py:69-77`) has no writer/source column to prove which code path inserted a row. When populating `timestampSemantics`, only emit `"batch_write_utc"` for rows attributable to `collecting.py`'s batch writer; emit `"unknown"` whenever timestamp parsing fails, lacks `tzinfo`, or write provenance cannot be confirmed (consider adding a nullable source column only if non-batch writers are introduced later).
> 7. *Alternative:* If upstream maintainers prefer preserving strict HTTP-method semantics for token scopes and impersonation without an allowlist, `GET /api/videos/history?ids=id1,id2,...` (up to 100 × 11 chars ≈ 1.2 KB query string, well under typical 8 KB proxy limits) is an acceptable fallback.

### Guarantees

- **Zero YouTube quota:** Reads local Postgres (`video_stats_history`, plus optional nullable `published_at` lookup on `videos`) only. Never calls YouTube.
- **No mutation:** Always read-only (`fetch=false` is implicit and non-configurable; `refresh` is not accepted).
- **Raw snapshots only:** Never returns `expected`, `baselineMedianViews`, `outlierScore`, `vph*`, `acceleration`, `ageHours`, `marks`, or any derived curve/score.
- **Missing vs. numeric zero strictly preserved:** SQL `NULL` values MUST serialize as JSON `null` (never coerced with `or 0`). Numeric `0` values MUST serialize as JSON `0` (never collapsed to `null`).
- **No silent row drop on missing `published_at`:** Snapshot rows in `video_stats_history` are returned even when `videos.published_at` is `null`/unparseable or when no matching `videos` row exists.

### Request body (JSON)

```json
{
  "ids": ["vid00000001", "vid00000002", "vid00000099"],
  "since": "2026-12-03T00:00:00Z",
  "until": "2027-01-02T00:00:00Z",
  "limitPerVideo": 100
}
```

| Field | Required | Validation | Default |
|---|---|---|---|
| `ids` | Yes | JSON array of non-empty strings; deduplicated preserving first-seen order; `1 <= len(unique_ids) <= 100`; each ID matches `^[A-Za-z0-9_-]{1,64}$` (or YouTube 11-char ID regex if upstream prefers stricter validation) | — |
| `since` | No | Strict ISO-8601 timestamp with timezone offset (`Z` or `±HH:MM`), inclusive lower bound (`>=`) | `null` (no lower bound) |
| `until` | No | Strict ISO-8601 timestamp with timezone offset (`Z` or `±HH:MM`), inclusive upper bound (`<=`); must be `>= since` when both set | `null` (no upper bound) |
| `limitPerVideo` | No | Integer `1..500`. When a video has more matching snapshots than `limitPerVideo`, apply **newest-first truncation** (keep the **`limitPerVideo` most recent** matching snapshots by parsed UTC timestamp), then return those retained points sorted **ascending by UTC timestamp**. Set `truncated: true` when older matching snapshots were omitted. | `100` |

*Compatibility note:* Upstream API bodies commonly accept camelCase with snake_case fallback (`limitPerVideo` / `limit_per_video`, per `docs/http-api.md`). Using Pydantic `BaseModel` with `Field(alias=...)` keeps this clean with zero new dependency.

### Response body (JSON, `200 OK`)

```json
{
  "videos": [
    {
      "videoId": "vid00000001",
      "publishedAt": "2026-12-01T00:00:00+00:00",
      "points": [
        {
          "capturedAt": "2026-12-20T12:00:00.123456+00:00",
          "timestampSemantics": "batch_write_utc",
          "viewCount": 14200,
          "likeCount": 0,
          "commentCount": null
        },
        {
          "capturedAt": "2026-12-21T12:00:00.456789+00:00",
          "timestampSemantics": "batch_write_utc",
          "viewCount": 15850,
          "likeCount": 680,
          "commentCount": null
        }
      ],
      "truncated": false
    },
    {
      "videoId": "vid00000002",
      "publishedAt": null,
      "points": [
        {
          "capturedAt": "2026-12-21T12:00:00.456789+00:00",
          "timestampSemantics": "batch_write_utc",
          "viewCount": null,
          "likeCount": null,
          "commentCount": null
        }
      ],
      "truncated": false
    }
  ],
  "missing": ["vid00000099"],
  "truncated": false
}
```

| Field | Semantics |
|---|---|
| `videos` | One object per requested ID (deduplicated, preserving request order) that has **at least one** snapshot row in `video_stats_history` matching the optional `since`/`until` window. Rows are **not** dropped when `publishedAt` is `null` or when no row exists in `videos`. |
| `videos[].videoId` | Requested video ID. |
| `videos[].publishedAt` | Nullable raw publication timestamp normalized to ISO-8601 UTC (`+00:00`) when known and timezone-aware; `null` when missing, unparseable, lacking timezone offset, or when no matching `videos` row exists. Informational metadata only (e.g., for caller age-bucket context): **never** substituted for `capturedAt`, **never** replaced with `first_seen_at`, and **never** used to gate snapshot inclusion. |
| `videos[].points` | Up to the **`limitPerVideo` most recent** matching snapshots (newest-first truncation), **returned sorted strictly ascending by parsed UTC timestamp** (`capturedAt` normalized to ISO-8601 UTC with explicit `+00:00`). |
| `videos[].points[].timestampSemantics` | `"batch_write_utc"` for rows written by `collecting.py`'s batch `now_iso()`, or `"unknown"` when a row's timestamp is missing/ambiguous or its write source cannot be confirmed. |
| `videos[].points[].viewCount` / `likeCount` / `commentCount` | Exact non-negative integer or `null`. **Missing vs. numeric zero contract:** SQL `NULL` (missing/omitted/hidden) MUST serialize as JSON `null` — **never** coerced with `or 0`. Numeric `0` (explicitly reported zero) MUST serialize as JSON `0` — **never** collapsed to `null`. *(Caveat: historical rows ingested before [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) is fixed may still contain write-side coerced `0`s; this read endpoint cannot retroactively distinguish those.)* |
| `videos[].truncated` | `true` if more matching snapshots existed for that video and older snapshots were omitted by newest-first `limitPerVideo` truncation. |
| `missing` | Requested IDs (deduplicated, preserving request order) with zero matching snapshot rows in `video_stats_history` for the requested window (does **not** indicate an error or database failure). |
| `truncated` | Top-level `true` if **any** object in `videos` has `truncated: true`. |

*(Explicit exclusions: no `expected`, no `baselineMedianViews`, no `ageHours`, no `marks`, no `title`, no `thumbnail`, no `description` — keeping the payload small and avoiding exposing 30-day text columns from `video_stats_history.{title,thumbnail}` or `videos`.)*

### Error behavior

| Status | Condition | Body / Header |
|---|---|---|
| `400 Bad Request` | Missing/empty/non-list `ids`, `len(unique_ids) > 100` (must **not** silently slice `[:MAX_BATCH_IDS]` like `inspection.py:442`), invalid ID format, malformed/naive `since`/`until`, `until < since`, invalid `limitPerVideo` | `{"detail": "..."}` |
| `401 Unauthorized` | Multi-user mode (`NF_MULTI_USER=1`) without valid session or bearer token | Existing `session_guard` response |
| `403 Forbidden` | Missing JSON content-type and `X-NF-Client` (`local_only_guard`), token lacks `read` scope, or impersonation guard fires if path is missing from `_VIEW_WRITES` / `_READ_ONLY_POSTS` | Existing guard response |
| `429 Too Many Requests` | Sliding 60s window (`RATE_LIMIT_PER_MINUTE`) exceeded | Existing `rate_limit` JSON + `Retry-After: <seconds>` |
| `503 Service Unavailable` | Database connection/pool unavailable or transient operational error | Proposed `{"error": "DatabaseUnavailable", "detail": "..."}` (note: today `api.py:596-600` catches unhandled exceptions and returns `500`; catching `psycopg2.OperationalError` / `pool.PoolError` specifically for `503` improves retry semantics for clients) |

---

## 3. Query Performance & Index Considerations (`TEXT` vs. `timestamptz`)

Existing table and index (`backend/infrastructure/postgres/schema.py:69-77`, `139`):

```sql
CREATE TABLE IF NOT EXISTS video_stats_history (
    video_id TEXT,
    captured_at TEXT,
    view_count BIGINT,
    like_count BIGINT,
    comment_count BIGINT,
    title TEXT,
    thumbnail TEXT,
    PRIMARY KEY (video_id, captured_at)
);
CREATE INDEX IF NOT EXISTS idx_vsh_video ON video_stats_history(video_id, captured_at);
```

*(Note: `PRIMARY KEY (video_id, captured_at)` already creates a B-tree index identical in column order to `idx_vsh_video`; no new table is needed.)*

### Recommended query pattern

Use parameterized queries with `ANY(%(ids)s)` via `conn._conn.cursor()` (same pattern as `repositories.py:40-41`):

```sql
SELECT video_id, captured_at, view_count, like_count, comment_count
FROM video_stats_history
WHERE video_id = ANY(%(ids)s)
ORDER BY video_id, captured_at DESC;
```

Optional nullable `published_at` lookup (kept separate so orphan `video_stats_history` rows are never dropped and no `title`/`thumbnail`/`description` columns are read):

```sql
SELECT video_id, published_at
FROM videos
WHERE video_id = ANY(%(ids)s);
```

When bounding per-video inside SQL (only safe when all stored `captured_at` strings use canonical `+00:00` UTC; see pitfalls below — otherwise filter/sort/truncate in Python):

```sql
WITH ranked AS (
    SELECT video_id, captured_at, view_count, like_count, comment_count,
           ROW_NUMBER() OVER (PARTITION BY video_id ORDER BY captured_at DESC) AS rn
    FROM video_stats_history
    WHERE video_id = ANY(%(ids)s)
      AND (%(since)s IS NULL OR captured_at >= %(since)s)
      AND (%(until)s IS NULL OR captured_at <= %(until)s)
)
SELECT video_id, captured_at, view_count, like_count, comment_count, rn
FROM ranked
WHERE rn <= %(limit_plus_one)s
ORDER BY video_id, captured_at ASC;
```

*(Caller check: if a video returns more than `limitPerVideo` rows, set `truncated = true` and slice `rows_for_video[-limitPerVideo:]` to drop the extra oldest row while preserving ascending UTC order.)*

### Critical `TEXT` vs. `timestamptz` pitfalls (verify with `EXPLAIN ANALYZE` in upstream PR)

1. **Do NOT wrap `captured_at` in `captured_at::timestamptz` inside `WHERE` without checking index usage and invalid rows:**
   - Casting `captured_at::timestamptz` prevents Postgres from using the second key column of `idx_vsh_video(video_id, captured_at)` for range scans (though the leading `video_id = ANY(...)` still uses the index!).
   - Worse, **a single malformed `TEXT` string aborts the entire query** with `InvalidDatetimeFormat`. On Postgres 16, guard casts with `pg_input_is_valid(captured_at, 'timestamptz')` (or parse/filter safely in Python after fetching by `video_id = ANY(%s)`).
2. **Canonical UTC comparison:**
   - Upstream writes `datetime.now(timezone.utc).isoformat()`, which always uses `+00:00`, e.g. `2026-12-20T12:00:00.123456+00:00`.
   - Mixed `Z` vs `+00:00` breaks plain `TEXT` ordering (`"2026-12-20T12:00:00Z" > "2026-12-20T12:00:00+00:00"` because ASCII `'Z'` (90) > `'+'` (43)).
   - Recommended approach for minimal schema impact:
     - Fetch matching rows using `WHERE video_id = ANY(%(ids)s)` — hits `idx_vsh_video` on `video_id` directly.
     - Parse each `captured_at` in Python with `datetime.fromisoformat(...)` **checking `tzinfo is not None` explicitly** (do **not** rely on `backend/domain/periods.py:72-80` `parse_utc()`, which silently attaches UTC to naive strings). Convert offset-aware timestamps to UTC; mark unparseable or naive timestamps `timestampSemantics="unknown"`.
     - Apply `since` / `until` filtering, sort parsed points strictly ascending by UTC timestamp, apply **newest-first truncation** (`truncated = len(matching) > limitPerVideo`; keep `matching[-limitPerVideo:]` so retained points remain ordered **ascending UTC**), and preserve `NULL` vs `0` untouched (do **not** copy `inspection.py:147`'s `view_count or 0`).
   - *Optional longer-term improvement:* Add a `timestamptz` column or expression index only if `video_stats_history` grows into millions of rows beyond the 30-day retention window.

### Expected cost (at 500 videos × 30-day window)

With twice-daily or every-3-hour refreshes, 100 videos have ~1,000–8,000 rows total in `video_stats_history`. A single `video_id = ANY(%s)` index scan completes in a few milliseconds and transfers no `title`/`thumbnail` text blobs.

---

## 4. Comparison of Options (D4 Decision)

| Criterion | **Option A: Upstream PR (`POST /api/videos/history`)** *(Recommended)* | **Option B: Temporary Read-Only Postgres Adapter** | **Option C: 100 Calls to `GET /api/videos/trajectory`** |
|---|---|---|---|
| **HTTP boundary preserved?** | Yes — pure HTTP adapter in `YouTubeProvider` | **No** — couples ViralTrack directly to upstream table names (`AGENTS.md §4`) | Yes |
| **Modifies `upstream/` submodule?** | No in this repo; PR merged upstream, then submodule SHA bumped | No | No |
| **Requires architecture exception (`AGENTS.md §9`)?** | No | **Yes** (temporary exception required) | No |
| **500-video read cost vs 600 req/min limiter** | **5 requests** (0.83%) | 0 HTTP requests (1 SQL query) | **100 requests** (16.7% — 50% w/ extension burst) |
| **Preserves `like_count` / `comment_count` & `NULL`?** | Yes | Yes | **No** (omits likes/comments) |
| **Avoids derived `expected` / `baselineMedianViews`?** | Yes (never computed) | Yes | **No** (computed every call, discarded by ViralTrack) |
| **Works if `published_at` missing?** | Yes | Yes | **No** (drops all points!) |
| **Token scope & RLS safe?** | Yes (goes through `session_guard` / RLS; requires `_READ_ONLY_POSTS` + `_VIEW_WRITES` allowlist) | Must enforce read-only DB role separately | Yes |
| **Effort & time to unblock** | Medium (upstream PR review cycle) | Low (if approved as interim bridge) | Zero, but operationally unsuitable |

**Decision (owner-approved D4):** **Option A is APPROVED as the permanent architecture.** Option B (direct read-only Postgres) is **not** approved (violates `AGENTS.md §4` HTTP boundary). Option C (`GET /api/videos/trajectory`) is **not** selected for batch corpus reads (keep it only for backward-compatible single-video reads / small ≤5-item debugging). See [PHASE_3B2_ARCHITECTURE_PLAN.md](PHASE_3B2_ARCHITECTURE_PLAN.md) for the full Phase 3B-2 design.

---

## 5. Security & ViralTrack Integration Design

Once the upstream PR merges and the owner approves bumping the `upstream/youtube-niche-finder` submodule pin:

1. **Submodule discipline:** `upstream/` stays untouched inside ViralTrack — updated only via normal submodule pin bump. No permanent direct Postgres reads outside `viraltrack/retention/`.
2. **HTTP client allowlist (`viraltrack/providers/youtube/client.py`):**
   - Keep `WRITE_ROUTES` strictly limited to quota-spending routes (`/api/collect/channel`, `/api/collect/niche`, `/api/refresh`).
   - Add a separate `READ_POST_ROUTES = frozenset({"/api/videos/history"})` (or use `GET` if upstream chooses `GET`), with normal read timeout (20s) and safe retry behavior for `503`/`429` (`Retry-After`).
3. **Domain boundary & `CONTENT_HISTORY` capability:**
   - `Capability.CONTENT_HISTORY = "content_history"` is **already declared** in `viraltrack/domain/capabilities.py`, `viraltrack/providers/youtube/provider.py`, and `viraltrack/api/app.py` (Phase 3B-1). Once `POST /api/videos/history` is adopted, **update the capability note** to reflect batch read support (up to 100 IDs/call, newest-first truncation returned ascending UTC, nullable `publishedAt`, `null` vs. `0` preserved, 30-day default retention) — no new capability enum entry is needed.
   - Map responses strictly into immutable `ObservationPoint` instances (`MetricKind.RAW`, `Exposure.ALLOWED`), keeping `OBSERVATION_METRICS = frozenset({"views"})` until `likeCount`/`commentCount` are explicitly approved for observation tracking.
   - Validate response keys against an allowlist; reject/drop any unexpected derived or text field.
   - Enforce `MISSING_METRIC` for `viewCount: null` (never `0`) and keep `UNKNOWN_ZERO_AMBIGUITY` for `viewCount: 0` until write-side coercion in [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) is fixed upstream.
   - Enforce 30-day retention window cutoff at read time (filtering out any expired points even before the retention sweep runs).
   - Never fabricate `observed_at` from `publishedAt` or HTTP response clock.
4. **Backward compatibility & initial ViralTrack API scope:**
   - Upstream `GET /api/videos/trajectory` remains untouched for existing upstream callers and ViralTrack's existing single-video `GET /api/v1/content/{content_id}/observations`.
   - ViralTrack Phase 3B-2 is **provider-only initially** (no public ViralTrack `POST` batch route; `CORSMiddleware` stays `GET`-only).
5. **Input & output hygiene:**
   - Validate all video IDs against `^[A-Za-z0-9_-]{11}$` before sending (in `REAL_PROVIDER_DATA` origin).
   - Treat upstream JSON as untrusted data (`AGENTS.md §6`): validate types, reject negative counts, booleans, floats, and naive timestamps, and do not propagate raw error bodies containing secrets.

---

## 6. Fresh License & Ecosystem Reuse Note

No new runtime dependency is needed for this proposal (upstream or ViralTrack):

| Component | Version / Pin | License | Commercial Use | Maintenance / Notes |
|---|---|---|---|---|
| `pandich93/youtube-niche-finder` | `d87201454cd6210eb9a604fc663e2db61cefd2ca` | MIT (`LICENSE`, © 2026 Fozil Umarov) | Compatible | Actively maintained (commit dated 2026-10-25); already adopted |
| `pydantic` | `2.13.5` (in upstream `backend/requirements.txt:156`) | MIT | Compatible | Already transitive dep of `fastapi==0.158.1` and `mcp==2.3.0`; actively maintained |
| `httpx` | `>=0.27` (ViralTrack `pyproject.toml:12`) / `0.28.1` (upstream) | BSD-3-Clause | Compatible | Already adopted HTTP client |
| `psycopg2-binary` | `>=2.9` / `2.9.13` | LGPL-3.0 (+ exception) | Compatible unmodified | Already reviewed & accepted in `docs/phase-1/OPEN_SOURCE_ADOPTION_AUDIT.md` |
| Python stdlib (`datetime`, `re`, `statistics`) | Python ≥ 3.10 | PSF | Compatible | Zero external dependency |

**Total new runtime dependencies added:** **0**.
