# ViralTrack — Phase 3B-2 Architecture Plan: Batch Historical Observation Engine

> **Status:** PROVIDER-LEVEL IMPLEMENTATION COMPLETE (LOCAL / MOCK-VERIFIED) — **Upstream `POST /api/videos/history` PR still pending at pin `d872014`.** No submodule edit, no upstream PR submission, no public ViralTrack `POST` route, no CORS change, no database access, and no live YouTube API call has been performed. See [PHASE_3B2_IMPLEMENTATION_REPORT.md](PHASE_3B2_IMPLEMENTATION_REPORT.md) for the implemented module details.

**Date:** 2027-01-02  
**Branch:** `feat/ai-content-intelligence`  
**Base HEAD verified before documentation edits:** `8c8076f64352d148c95aa5603be877db05ac0394` (`docs(phase-3): add implementation and QA sign-off reports`)  
**Local tracking ref:** `origin/feat/ai-content-intelligence` at `8c8076f64352d148c95aa5603be877db05ac0394` *(live `git ls-remote` unverified in offline sandbox; `github.com` returned HTTP `403`)*  
**Submodule pin:** `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unchanged)  
**Related upstream proposal:** [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md) (draft, **not submitted**; **not merged** at `d872014`)
**Implementation report:** [PHASE_3B2_IMPLEMENTATION_REPORT.md](PHASE_3B2_IMPLEMENTATION_REPORT.md)

---

## 1. Recorded Owner Decisions

| # | Area | Approved Decision |
|---|---|---|
| **1** | **Batch execution path (D4)** | **Option A APPROVED** — upstream `POST /api/videos/history` is the permanent architecture. Pure HTTP boundary preserved; no direct PostgreSQL access outside `viraltrack/retention/`. |
| **2** | **ViralTrack public API scope** | **Provider-only initially.** Do **not** add a public `POST /api/v1/content/observations/batch` route in the initial Phase 3B-2 slice. |
| **3** | **Upstream proposal contract** | **Approved all 4 corrections** in [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md): (1) align `CONTENT_HISTORY` wording, (2) specify newest-first `limitPerVideo` truncation returned ascending UTC, (3) include nullable `publishedAt`, (4) explicitly distinguish missing metrics (`null`) from numeric zero (`0`). |
| **4** | **CORS policy** | Keep current `GET`-only policy (`CORSMiddleware(allow_methods=["GET"])`). No `POST` CORS changes. |
| **5** | **Architecture report** | Save this report as documentation-only at `docs/phase-3/PHASE_3B2_ARCHITECTURE_PLAN.md`. |

**Explicitly NOT authorized:** Upstream PR/issue submission, submodule pin bump, public `POST` batch API route, CORS `POST` expansion, Opportunity Radar / Phase 3C integration, `vt_real` / Neon / production access, live YouTube calls, or changes to 30-day retention / restricted metric policies. *(Provider-level offline implementation has been completed locally and verified with mocks; see [PHASE_3B2_IMPLEMENTATION_REPORT.md](PHASE_3B2_IMPLEMENTATION_REPORT.md).)*

---

## 2. Audit Summary of Existing Implementation

### 2.1 ViralTrack Components (Verified at `8c8076f`)

| Component | File | Verified Behavior & Phase 3B-2 Implications |
|---|---|---|
| **Domain models** | [`viraltrack/domain/models.py`](../../viraltrack/domain/models.py) | `ObservationStatus`, `TimestampSemantics`, `ObservationPoint`, and `ObservationSeries` are platform-neutral, immutable (`frozen=True`), raw-only (`MetricKind.RAW`), policy-checked (`Exposure.ALLOWED`), UTC-aware (naive timestamps refused), and enforce non-negative non-bool `int` or `None` plus single-origin/single-metric/single-item invariants. Reusable with **no breaking changes**. |
| **Capability** | [`viraltrack/domain/capabilities.py`](../../viraltrack/domain/capabilities.py), [`viraltrack/providers/youtube/provider.py`](../../viraltrack/providers/youtube/provider.py), [`viraltrack/api/app.py`](../../viraltrack/api/app.py) | `Capability.CONTENT_HISTORY = "content_history"` is **already declared** in domain, provider `CAPABILITIES`, and API `PUBLIC_CAPABILITIES`. Only the descriptive note changes once `POST /api/videos/history` is adopted. |
| **HTTP client** | [`viraltrack/providers/youtube/client.py`](../../viraltrack/providers/youtube/client.py) | `FoundationClient` limits `post()` to quota-spending `WRITE_ROUTES` (`/api/collect/channel`, `/api/collect/niche`, `/api/refresh`). `get()` uses `timeout_seconds=20`, sends `Accept: application/json` and `X-NF-Locale: en`, has **no retry/backoff**, and raises `RateLimited` on `429` without participating in provider cooldown (only `_post()` sets `YouTubeProvider._cooldown_until`). |
| **Mapping** | [`viraltrack/providers/youtube/mapping.py`](../../viraltrack/providers/youtube/mapping.py) | `OBSERVATION_METRICS = frozenset({"views"})`. `map_video_observations()` targets `/api/videos/trajectory`, discards derived/text fields (`expected`, `baselineMedianViews`, `marks`, `ageHours`, `title`, `channelTitle`), preserves `None` as `MISSING_METRIC`, flags `0` as `UNKNOWN_ZERO_AMBIGUITY`, flags naive/malformed timestamps as `AMBIGUOUS_TIMESTAMP`, marks points `< now - window_days` as `EXPIRED`, and sets `PROVIDER_WRITE_BATCH_UTC`. |
| **Provider** | [`viraltrack/providers/youtube/provider.py`](../../viraltrack/providers/youtube/provider.py) | `get_content_observations()` delegates to `get_content_observations_with_meta()` calling `GET /api/videos/trajectory?ids=<single_id>`. **Gaps found:** (1) `self._observations` is an **unbounded** in-memory `dict[tuple[str, str], tuple[float, dict]]`; (2) it caches the **raw upstream JSON dict** (retaining discarded derived/text fields in RAM); (3) read-side `429` does not trigger cooldown; (4) `limit` trimming properly runs *after* `clean_observations()`. |
| **Single-video API** | [`viraltrack/api/app.py`](../../viraltrack/api/app.py), [`viraltrack/api/schemas.py`](../../viraltrack/api/schemas.py) | `GET /api/v1/content/{content_id}/observations` uses `_Strict` (`extra="forbid"`), `guard.check()`, injected `clock`, `window <= 30` (without amendment), `limit <= 500`, and `momentum-rules/0.1.0`. `CORSMiddleware` currently enforces `allow_methods=["GET"]`. |
| **Momentum engine** | [`viraltrack/intelligence/momentum.py`](../../viraltrack/intelligence/momentum.py) | `momentum-rules/0.1.0`: 30-day default retention, `VIEW_COUNT_CHANGE_AT = 2026-08-24T00:00:00Z`, exact-duplicate collapse, conflicting-duplicate exclusion (drops all disagreeing rows at same instant), anchored non-chaining keep-latest 1h burst buckets (`[bucket_start, bucket_start + 1h)`), zero-drop ambiguity preservation across bursts, signed negative deltas, `MIN_OBSERVATIONS = 2`, `MIN_SPAN_HOURS = 24.0`, `MAX_STALE_GAP_DAYS = 14.0`, `CLOCK_SKEW_TOLERANCE_SECONDS = 300.0`, and `compute_group_momentum()` (`MIN_GROUP_ELIGIBLE = 3`, `MIN_GROUP_COVERAGE = 0.5`). |
| **Offline tests** | [`tests/test_observations_and_momentum.py`](../../tests/test_observations_and_momentum.py) | Deterministic synthetic suite using `httpx.MockTransport` and synthetic IDs (`VTsynth0001`, `UCVTsynth...`): domain invariants, mapping, burst boundary semantics (`3599s` vs `3600s`, non-chaining, `0.4h` cross-bucket gap), clean-before-limit, injected clock without `_clock`, guard leak checks, and `2026-08-24` break. |

### 2.2 Upstream Ground Truth (`upstream/youtube-niche-finder` at `d872014`)

- **Sole raw-snapshot route:** `GET /api/videos/trajectory` (`backend/interfaces/http/api.py:1219-1226`, `backend/application/trajectory.py:1-89`) is the only upstream HTTP endpoint returning per-video snapshot arrays. (`POST /api/inspect/videos` reads `video_stats_history` via `_history_map()` internally only to emit derived `vph24h`.)
- **Verified constraints:** `MAX_VIDEOS = 5`, omits `like_count`/`comment_count`, no time bounds or pagination, drops all snapshots when `videos.published_at` is missing/unparseable, reports orphan history rows without a `videos` row as `missing`, computes discarded `baselineMedianViews`/`expected`/`marks` on every call, orders `TEXT` `captured_at` lexicographically, writes batch DB-write UTC timestamps (`collecting.py:111, 509`), and coerces missing `viewCount` to `0` (`collecting.py:130, 514`).
- **Rate limiter & auth:** Sliding 60s window at `RATE_LIMIT_PER_MINUTE=600` per IP or `user:{id}` (`api.py:121, 179-212`). `local_only_guard` (`api.py:479-497`) accepts `POST` with `Content-Type: application/json` or `X-NF-Client`. `session_guard` (`api.py:361-368`, `370-376`) requires `write` scope for non-safe methods and blocks non-safe methods during admin read-only impersonation (`_VIEW_WRITES`, `api.py:274`) unless upstream adds a `_READ_ONLY_POSTS` allowlist (and updates `_VIEW_WRITES` or shares the allowlist) for `/api/videos/history`.

---

## 3. Architecture & Data Flow (Option A — Pure HTTP, Provider-Only Initially)

```text
Caller (existing API layer or future separately-approved Phase 3C / Opportunity Radar)
   |
   |  get_content_observations_batch(content_ids, metric="views", window_days=30,
   |                                 limit_per_video=100, now=eval_now)
   v
YouTubeProvider (viraltrack/providers/youtube/provider.py)
   |-- 1. Validate inputs fail-closed before any HTTP call:
   |      - non-empty sequence, no commas/dot segments/control chars
   |      - 11-char YouTube video ID regex in REAL_PROVIDER_DATA origin
   |      - deduplicate preserving first-seen order
   |      - metric in OBSERVATION_METRICS ("views" only)
   |      - window_days in 1..max_observation_window_days() (30 by default)
   |      - limit_per_video in 1..OBSERVATIONS_MAX_LIMIT (500)
   |      - timezone-aware UTC `now` if supplied
   |-- 2. Check bounded LRU ObservationCache (viraltrack/providers/youtube/cache.py; max=2,000):
   |      - key: (provider_id, origin_value, content_id, metric, window_days)
   |      - hit (TTL 600s, raw ObservationSeries + published_at, sufficient fetched_limit) -> rebind_series_window()
   |      - negative hit (TTL 120s) -> missing[]
   |      - miss -> todo[]
   |-- 3. Check read-side 429 cooldown (_read_cooldown_until)
   |-- 4. Chunk todo[] sequentially into batches of <= 100 IDs
   |      - POST /api/videos/history (in READ_POST_ROUTES, JSON body, X-NF-Client header)
   v
FoundationClient.post_read() (viraltrack/providers/youtube/client.py)
   |-- Separate from quota-spending WRITE_ROUTES
   |-- Read timeout = timeout_seconds (20s/chunk; never 120s collect timeout)
   |-- Max 1 retry on HTTP 503 or httpx.ConnectTimeout ONLY (0.5s * (1 + jitter))
   |-- No retry on ReadTimeout/WriteTimeout/PoolTimeout/TransportError/429/4xx/500/502
   |-- Retry-After supports integer seconds + RFC 9110 HTTP-date (cap 3600s; malformed -> 30s default cooldown)
   v
youtube-niche-finder HTTP API (local Postgres read-only; 0 YouTube quota; no ViralTrack DB access)
   |
   v
mapping.map_history_entry() (viraltrack/providers/youtube/mapping.py)
   |-- Strict allow-list: discards any unexpected, derived, or text field
   |-- UTC offset enforcement -> naive/malformed become AMBIGUOUS_TIMESTAMP
   |-- null -> MISSING_METRIC (never 0); 0 -> UNKNOWN_ZERO_AMBIGUITY
   |-- Optional nullable publishedAt preserved for age_bucket context (never drops points)
   |-- Cache mapped raw series + published_at + truncated flag (never raw JSON dict)
   v
momentum.clean_observations() + compute_momentum_from_cleaned() [reused unchanged]
   |-- 30d retention cutoff, 2026-08-24 break, exact-dup collapse, conflict exclusion,
   |   anchored 1h burst buckets, zero-drop preservation, clean-before-limit slicing
   v
ObservationBatchResult (series, missing, failed, truncated, published_at, notes)
```

---

## 4. Provider Contract & Design Evaluation

### 4.1 Provider Contract (No Public ViralTrack `POST` Route Initially)

In [`viraltrack/providers/base.py`](../../viraltrack/providers/base.py):

```python
@dataclass(frozen=True)
class ObservationBatchResult:
    series: dict[str, ObservationSeries]                 # content_id -> mapped raw ObservationSeries
    missing: tuple[str, ...] = ()                        # deduplicated IDs with no matching snapshots
    failed: dict[str, str] = field(default_factory=dict) # content_id -> ViralTrack error code only
    truncated: tuple[str, ...] = ()                      # content_ids truncated by limit_per_video / cap
    published_at: dict[str, datetime | None] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

def get_content_observations_batch(
    self,
    content_ids: Sequence[str],
    *,
    metric: str = "views",
    window_days: int = 30,
    limit_per_video: int = 100,
    now: datetime | None = None,
) -> ObservationBatchResult:
    """Stored raw metric snapshots for multiple content items. Read-only; zero quota."""
    self._unsupported(Capability.CONTENT_HISTORY)
```

- Default raises `UnsupportedCapability(Capability.CONTENT_HISTORY)` — preserves backward compatibility with minimal/other providers.
- Existing `get_content_observations()` and `get_content_observations_with_meta()` remain unchanged in signature and semantics, sharing the same bounded LRU cache.
- **No** public `POST /api/v1/content/observations/batch` route and **no** CORS `POST` change are included in the initial Phase 3B-2 scope.

### 4.2 Design Decisions Across All 10 Evaluated Criteria

| Criterion | Finalized Design |
|---|---|
| **1. Batch request/response contract** | `POST /api/videos/history` upstream (`ids`, optional `since`/`until`, `limitPerVideo` default `100` max `500`); returns `videos[].{videoId, publishedAt, points[].{capturedAt, timestampSemantics, viewCount, likeCount, commentCount}, truncated}`, `missing[]`, `truncated`. ViralTrack reads only `views` (`OBSERVATION_METRICS = frozenset({"views"})`). |
| **2. Max IDs & per-video limits** | Upstream max **100 IDs/call** (matches `inspection.py:37`). Provider accepts up to **500 IDs** by chunking sequentially at 100 IDs/call (5 calls total for a 500-video corpus). `limitPerVideo` default **100**, max **500**, **newest-first truncation returned ascending UTC**. |
| **3. Partial failures & missing videos** | Invalid input IDs fail closed (`ValueError`) *before* any HTTP call. Duplicate IDs deduplicated first-seen. Missing videos land in `missing[]` (not an error in batch mode). Contradictory entries appearing in both `videos[]` and `missing[]` are isolated in `failed` as `"invalid_response"` and not cached. Partial chunk failures keep succeeded chunks, record failed chunk IDs with sanitized ViralTrack error codes (`"provider_error"` for HTTP `503`/`500`, `"provider_unavailable"` for `TransportError`, `"provider_timeout"`, `"rate_limited"`, `"quota_exhausted"`, `"provider_auth_failed"`, `"provider_credentials_missing"`, `"invalid_response"`), and surface caveats in `notes`. Total outage (0 chunks succeeded and `not series_out`) raises the underlying `ProviderError`/`ProviderTimeout`/`RateLimited`. |
| **4. Duplicates & conflicts** | Handled exclusively by `momentum_rules.clean_observations()` (`momentum-rules/0.1.0`): out-of-order UTC sort, exact agreeing dup collapse, conflicting dup exclusion (all disagreeing points dropped), anchored non-chaining keep-latest 1h burst buckets, zero-drop ambiguity preservation. Upstream `TEXT` mixed-offset timestamps (`Z` vs `+00:00`) are normalized to UTC before comparison. |
| **5. Cache strategy, TTL & invalidation** | Replace unbounded raw-dict `self._observations` with thread-safe `ObservationCache` in `viraltrack/providers/youtube/cache.py` (`collections.OrderedDict` LRU, max **2,000 entries**). Cache **mapped raw `(ObservationSeries, published_at, fetched_limit, truncated)`**, never raw upstream JSON dicts. **Implemented cache key:** `(provider_id, origin_value, content_id, metric, window_days)` (stricter than the initial `(content_id, metric)` sketch to prevent cross-provider, cross-origin, cross-metric, and cross-window leakage). Explicit caller-supplied `now` bypasses cache reads/writes in `get_content_observations_batch()` so historical replay windows never poison default reads. TTL: **600 s** for hits, **120 s** for negative hits (`missing`); transient errors are never cached. Refetch if requested `limit_per_video > fetched_limit` on a truncated entry (or `fetched_limit is None` / `required_limit is None` / `require_untruncated=True`, used by single-video reads). `rebind_series_window()` re-evaluates `EXPIRED` status and `retention_expires_at` at read time on every hit (and preserves `AMBIGUOUS_TIMESTAMP` points untouched). `invalidate_observations(content_ids=None)` hook; zero disk/DB persistence. |
| **6. Timeout, retry & rate limiting** | `timeout_seconds=20` per chunk (never `collect_timeout_seconds=120`). Idempotent read retry: max **1 retry** (2 attempts) on **HTTP `503` and `httpx.ConnectTimeout` only**, with `0.5 s * (1 + jitter)` backoff (`jitter` clamped to `[0.0, 1.0]`). **`ReadTimeout`, `WriteTimeout`, `PoolTimeout`, generic `TransportError`, `429`, and `4xx`/`500`/`502` are NOT retried.** On `429`, set shared `_read_cooldown_until` from `Retry-After` (accepts integer seconds and RFC 9110 HTTP-date from header, plus integer/digit string `retryAfter` in JSON body; capped at `3600 s`; malformed/missing ignored → `30 s` default cooldown), stop remaining chunks immediately, and fail fast while cooling down. Sequential (`max_workers=1`) avoids burst pressure on upstream's 600 req/min limiter. |
| **7. Timestamp semantics & `2026-08-24` break** | Every snapshot carries `TimestampSemantics.PROVIDER_WRITE_BATCH_UTC` (batch DB-write UTC, never YouTube read time). Naive/malformed timestamps become `AMBIGUOUS_TIMESTAMP` (`observed_at=None`). `VIEW_COUNT_CHANGE_AT = 2026-08-24T00:00:00Z` enforced per video in `clean_observations()`. |
| **8. Response size & performance** | 100 videos × 80 pts (typical 30d): ~1.0 MB upstream JSON (~5–20 ms DB scan). 500 videos × 80 pts: ~5.0 MB total across 5 calls (0.83% of 600 req/min limiter; ~25–100 ms DB total). Worst-case dense 100 × 240 pts: ~3.0 MB upstream JSON. Eliminates `load_window()` and `video_changes` queries entirely. |
| **9. Single-video API compatibility** | `GET /api/v1/content/{content_id}/observations` remains 100% unchanged (same route, params, schema, `404` on missing, `422` on invalid/restricted/window>30) and shares the improved LRU cache and UTC mapping helpers with batch reads. |
| **10. Offline testability** | 100% testable using `httpx.MockTransport`, synthetic IDs (`VTsynth0001..VTsynth0500`), synthetic fixtures, and injected UTC clock (`clock=lambda: NOW`). Zero live YouTube calls, zero DB, zero quota. |

---

## 5. Approach Comparison (D4 Rationale)

| Criterion | **Option A: Upstream `POST /api/videos/history`** *(APPROVED)* | **Option B: Direct Read-Only Postgres Adapter** *(REJECTED)* | **Option C: Chunked `GET /api/videos/trajectory` (5 IDs/call)** *(NOT SELECTED)* |
|---|---|---|---|
| **HTTP boundary (`AGENTS.md §4`)** | Yes — pure HTTP | **No** — couples to upstream tables | Yes |
| **500-video cost vs 600 req/min limiter** | **5 calls (0.83%)** | 0 HTTP calls | **100 calls (16.7% solo; 50% w/ ext)** |
| **Avoids discarded derived compute (`load_window`)** | **Yes** | Yes | **No** |
| **Preserves orphan / undated-video snapshots** | **Yes** | Yes | **No** (drops all points if `published_at` missing) |
| **Distinguishes `null` vs `0` in API contract** | **Yes** (`null` ≠ `0`) | Yes | Partially (omits likes/comments; upstream `or 0` write bug still open) |
| **Token scope & RLS safe** | **Yes** (with `_READ_ONLY_POSTS` allowlist) | Must enforce separately | **Yes** |
| **Upstream PR required?** | Yes (external step, requires owner approval) | No | No |

**Why Option A won:** It is the smallest permanent design that preserves ViralTrack's strict HTTP boundary, reduces upstream request pressure by 20×, eliminates wasted derived-analytics queries, handles missing `publishedAt` cleanly, and carries zero direct-database coupling.

---

## 6. File-Level Implementation Map (Implemented Locally; Upstream PR Pending)

> **Implementation note:** Provider-level code was implemented locally and verified against mocked HTTP responses. See [PHASE_3B2_IMPLEMENTATION_REPORT.md](PHASE_3B2_IMPLEMENTATION_REPORT.md) for the complete module-by-module summary, data-flow diagram, and pending upstream merge checklist.

### Stage 1 — Local Provider-Level Implementation *(COMPLETE — mock-verified)*

| File | Implemented Change |
|---|---|
| [`viraltrack/providers/base.py`](../../viraltrack/providers/base.py) | Added `ObservationBatchResult` and `PlatformProvider.get_content_observations_batch()` (default raises `UnsupportedCapability(Capability.CONTENT_HISTORY)`). |
| [`viraltrack/providers/__init__.py`](../../viraltrack/providers/__init__.py) | Re-exported `ObservationBatchResult`. |
| [`viraltrack/providers/youtube/client.py`](../../viraltrack/providers/youtube/client.py) | Added `READ_POST_ROUTES = frozenset({"/api/videos/history"})` (kept strictly separate from quota-spending `WRITE_ROUTES`), `post_read()` with `timeout_seconds` (20s), max-1 retry on HTTP `503` and `httpx.ConnectTimeout` only (`0.5s * (1 + jitter)`), and `Retry-After` parsing (integer seconds + RFC 9110 HTTP-date, capped at `3600s`). |
| [`viraltrack/providers/youtube/cache.py`](../../viraltrack/providers/youtube/cache.py) | Holds `ObservationCache`, `CachedObservation`, and `make_cache_key()` — thread-safe bounded LRU (`max=2,000`), keyed by `(provider_id, origin_value, content_id, metric, window_days)`, TTLs `600s` hit / `120s` miss, rejects raw dicts, no error-caching API, supports `invalidate()`. |
| [`viraltrack/providers/youtube/mapping.py`](../../viraltrack/providers/youtube/mapping.py) | Added `rebind_series_window()`, `map_history_entry()`, `map_history_response()`, and shared `_build_observation_point()`; preserved `map_video_observations()` for single-video compatibility. |
| [`viraltrack/providers/youtube/provider.py`](../../viraltrack/providers/youtube/provider.py) | Wired `ObservationCache`, added `_read_cooldown_until` (`30s` default cooldown), `_finalize_observation_series()` (calling `rebind_series_window()` + `clean_observations()`), `invalidate_observations()`, and `get_content_observations_batch()` (100 IDs/call sequential, up to 500 unique IDs); updated `CAPABILITIES[Capability.CONTENT_HISTORY]` note. |

### Stage 2 — Upstream Coordination & Live Integration *(PENDING)*
1. Submit updated [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md) to `pandich93/youtube-niche-finder` *(external action — requires explicit owner authorization)*.
2. After upstream merges `POST /api/videos/history`, bump `upstream/youtube-niche-finder` from `d87201454cd6210eb9a604fc663e2db61cefd2ca` *(requires explicit owner authorization)* and run live-contract verification.

### Explicitly Deferred (Out of Scope for Initial Phase 3B-2)
- Public `POST /api/v1/content/observations/batch` route, `schemas.py` additions, OpenAPI / TS schema regen, and CORS changes.
- Opportunity Radar momentum integration and Phase 3C features.
- Mapping `likeCount`/`commentCount` into `ObservationPoint` (requires separate metric-scope approval).

---

## 7. Test Strategy & Acceptance Criteria (Offline Synthetic Only)

1. **Input validation (fail-closed before HTTP):** Empty list, invalid IDs (commas, dot segments, control chars, non-11-char in `real` origin), restricted metrics (`outlier_score`, `acceleration`), `window_days > 30` (without amendment), `limit_per_video` outside `1..500`, boolean ints, naive `now`.
2. **Deduplication & chunking:** Duplicate IDs sent once; 250 unique IDs produce exactly 3 calls (`[100, 100, 50]`); `READ_POST_ROUTES` rejects arbitrary POST paths and stays separate from `WRITE_ROUTES`.
3. **Partial failures & missing IDs:** Found + missing + failing chunk returns `missing[]`, `failed{}` (sanitized codes only), partial `series{}` preserved. Total outage (0 succeeded and not all missing) raises underlying provider error.
4. **Truncation semantics:** `truncated: true` from upstream surfaces in `result.truncated` and `notes`; newest-first selection verified by ensuring most recent snapshots are retained and ordered ascending UTC.
5. **Missing vs numeric zero:** `viewCount: null` → `MISSING_METRIC` (`value=None`); `viewCount: 0` → `UNKNOWN_ZERO_AMBIGUITY` (`value=0`); positive-to-zero drop still blocks delta in `momentum-rules/0.1.0`.
6. **Cache invariants:** Batch/single cache sharing (0 duplicate calls), 600s hit TTL vs 120s negative TTL, 2,000-entry LRU eviction, refetch when `limit_per_video > fetched_limit` on truncated entry, no derived/text JSON keys cached, clock advance past 30d expires cached points at read time.
7. **Retry & `429` cooldown:** Transient HTTP `503` and `httpx.ConnectTimeout` retry once (`0.5s * (1 + jitter)`) and succeed; persistent `503` / `ConnectTimeout` stops after 2 attempts; `429` sets `_read_cooldown_until` (integer seconds + RFC 9110 HTTP-date, capped at `3600s`, malformed ignored → `30s` default cooldown), halts remaining chunks, and fails fast until cooldown ends. `ReadTimeout`, `WriteTimeout`, `PoolTimeout`, generic `TransportError`, `429`, and `4xx`/`500`/`502` are never retried.
8. **Single-video compatibility & parity:** Existing `test_observations_and_momentum.py` unchanged and green; single-video and batch return identical `ObservationSeries` and `VideoMomentum` for identical synthetic input.
9. **Static & policy checks:** `ruff check .` clean; 0 new runtime/dev dependencies; 0 live network/DB/quota usage; no banned keys or restricted metric text leaked.

---

## 8. Security, Retention & Privacy Implications

- **Strict layer boundary (`AGENTS.md §4`):** Pure HTTP adapter; zero direct PostgreSQL access outside `viraltrack/retention/`.
- **Untrusted response hygiene (`AGENTS.md §6`):** Allow-list field parsing only; raw upstream error bodies never exposed in `ObservationBatchResult.failed` or logs; strict type/UTC/range checks.
- **30-day retention preserved:** `YOUTUBE_DEFAULT_DAYS = 30` unchanged. Read-time cutoff enforces expiry even before retention sweep runs. In-memory LRU cache is ephemeral, bounded, and never persisted to disk or database.
- **Zero quota & read-only separation:** `READ_POST_ROUTES` is disjoint from quota-spending `WRITE_ROUTES`. Upstream `fetch`/`refresh` flags are never accepted or sent.
- **No restricted metrics:** Only raw `views` enters `ObservationPoint`. Derived fields are never accepted; `likeCount`/`commentCount` remain ignored until separately approved.
- **No CORS expansion:** `CORSMiddleware(allow_methods=["GET"])` stays unchanged.

---

## 9. Risks, Limitations & Rollback Strategy

| Risk / Limitation | Mitigation |
|---|---|
| **Upstream PR review timing** | Keep Option A as target; do not introduce unapproved direct DB workarounds. |
| **Upstream write-side `viewCount` → `0` coercion still open** | Tracked in [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md). ViralTrack continues flagging `0` as `UNKNOWN_ZERO_AMBIGUITY`. |
| **Historical rows with mixed `TEXT` timestamp offsets (`Z` vs `+00:00`)** | Upstream parses/sorts in UTC before truncating; ViralTrack re-validates and re-sorts in UTC. |
| **Orphan history rows (`published_at = null`)** | Upstream returns `points` without dropping them and sets `publishedAt: null`; `age_bucket` honestly reports `"unknown"` unless caller supplies `published_at`. |
| **Shared 600 req/min rate limiter** | Sequential chunking (5 calls/500 videos) + shared `_read_cooldown_until` respecting `Retry-After`. |
| **Process-local cache in multi-worker deployments** | Acceptable for single-process localhost deployment; distributed cache (e.g., Redis) is out of scope. |

**Rollback strategy:** Implementation changes are purely additive and confined to `viraltrack/providers/`. Reverting the Phase 3B-2 commit restores exact Phase 3B-1 single-video behavior with **zero** database migrations, **zero** schema changes, **zero** API contract changes, and **zero** submodule changes.

---

## 10. Open-Source Reuse Audit

No new runtime or development dependencies are proposed (**0 added**).

| Component | Version / Source | License | Decision | Rationale |
|---|---|---|---|---|
| `collections.OrderedDict`, `threading`, `datetime`, `re`, `dataclasses`, `statistics` | Python ≥3.10 stdlib | PSF | **REUSE** | Covers LRU cache, locks, UTC parsing, models, medians. |
| `httpx` | `>=0.27` (existing dep) | BSD-3-Clause | **REUSE** | Existing HTTP client + `MockTransport`. |
| `viraltrack.intelligence.momentum` | Internal (`momentum-rules/0.1.0`) | Internal | **REUSE** | Reused verbatim for cleaning and delta computation. |
| `viraltrack.api.ai.CorpusCache` pattern | Internal | Internal | **ADAPT** | Bounded TTL + `429` pause pattern adapted for `ObservationCache` (`viraltrack/providers/youtube/cache.py`; note: `ObservationCache` uses a lock-protected LRU `OrderedDict` and does **not** perform single-flight request coalescing). |
| `pandich93/youtube-niche-finder` | Pin `d872014` | MIT | **REUSE** (over HTTP) | Existing foundation; no replacement found in [OPEN_SOURCE_REUSE_AUDIT.md](OPEN_SOURCE_REUSE_AUDIT.md). |
| `cachetools`, `diskcache`, `redis`, `tenacity`, `backoff` | — | MIT/Apache-2.0/BSD | **REJECT** | Unnecessary dependencies for a bounded in-memory LRU and single retry. |

---

## 11. Remaining Decisions / Gates Before Live Integration

1. **Upstream PR submission:** Explicit owner approval to open the `POST /api/videos/history` PR on `pandich93/youtube-niche-finder` (using the refined [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md), including `_VIEW_WRITES` / `_READ_ONLY_POSTS`, explicit `tzinfo` checks, and `NULL` vs `0` guards).
2. **Submodule pin bump:** Explicit owner approval to bump `upstream/youtube-niche-finder` from `d87201454cd6210eb9a604fc663e2db61cefd2ca` after upstream merges.
3. **Separate draft issues:** Decision on submitting [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) and [UPSTREAM_ISSUE_DESCRIPTION_METADATA.md](UPSTREAM_ISSUE_DESCRIPTION_METADATA.md).
4. **Commit/push:** Explicit owner approval to commit and push the Phase 3B-2 provider-level implementation and updated documentation.
5. **Public API / Phase 3C scope (deferred):** Any future public ViralTrack `POST` batch route, CORS expansion, or Opportunity Radar integration requires separate explicit approval.
