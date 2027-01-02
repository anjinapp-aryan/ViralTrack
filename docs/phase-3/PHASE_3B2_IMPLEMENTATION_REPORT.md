# ViralTrack — Phase 3B-2 Implementation Report: Batch Historical Observation Engine (Provider Level)

> **Status:** **PROVIDER-LEVEL IMPLEMENTATION COMPLETE (LOCAL / MOCK-VERIFIED)** — **Live upstream integration is NOT complete.** `POST /api/videos/history` is **NOT merged** in `upstream/youtube-niche-finder` at pinned commit `d87201454cd6210eb9a604fc663e2db61cefd2ca`. No submodule edit, no upstream PR submission, no public ViralTrack `POST` route, no CORS change, no database access, and no live YouTube API call has been performed.

**Date:** 2027-01-02  
**Submodule pin:** `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unchanged)  
**Architecture plan:** [PHASE_3B2_ARCHITECTURE_PLAN.md](PHASE_3B2_ARCHITECTURE_PLAN.md)  
**Upstream contract proposal:** [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md) (draft, **not submitted / not merged**)

---

## 1. Provider-Only Architecture & Request Lifecycle

Phase 3B-2 implements the **Option A** pure-HTTP batch historical observation adapter strictly inside `viraltrack/providers/`. No public ViralTrack `POST` route was added, `CORSMiddleware` remains `GET`-only, and `viraltrack/domain` remains stdlib-only.

```mermaid
flowchart TD
    caller["Caller (internal or future Phase 3C)"]
    validate["YouTubeProvider._validate_content_id + _validate_observation_params (fail-closed)"]
    dedup["Deduplicate IDs preserving first-seen order (1..500 unique)"]
    cache_check["ObservationCache.get (key: provider_id, origin_value, content_id, metric, window_days)"]
    miss_out["Add to missing tuple"]
    hit_rebind["mapping.rebind_series_window + clean_observations (limit trim after clean)"]
    cooldown["Check _read_cooldown_until (429 fail-fast)"]
    chunk["Chunk remaining todo IDs sequentially (max 100/request)"]
    client["FoundationClient.post_read ('/api/videos/history', 20s timeout)"]
    retry["Max 1 retry on HTTP 503 or httpx.ConnectTimeout (0.5s * (1 + jitter))"]
    upstream["youtube-niche-finder POST /api/videos/history (PENDING UPSTREAM MERGE)"]
    map_resp["mapping.map_history_response + map_history_entry (strict allow-list)"]
    cache_put["ObservationCache.put_hit (600s) / put_miss (120s); errors never cached"]
    finalize["rebind_series_window + clean_observations + ObservationBatchResult"]

    caller --> validate --> dedup --> cache_check
    cache_check -->|"negative hit (TTL 120s)"| miss_out
    cache_check -->|"fresh hit & sufficient limit"| hit_rebind
    cache_check -->|"miss, expired, or insufficient truncated limit"| cooldown
    cooldown --> chunk --> client
    client -->|"503 or ConnectTimeout (attempt 0)"| retry --> client
    client --> upstream --> map_resp
    client -->|"429"| abort["Record _read_cooldown_until; abort remaining chunks as rate_limited"]
    client -->|"401/403 auth failure"| auth_abort["Abort remaining chunks as provider_auth_failed"]
    client -->|"other ProviderError"| partial["Mark chunk failed with sanitized code; continue remaining chunks"]
    map_resp --> cache_put --> finalize
    miss_out --> finalize
    hit_rebind --> finalize
    abort --> finalize
    auth_abort --> finalize
    partial --> finalize
```

**Total-outage vs. partial-failure rule:** If **zero** chunks succeeded, no series were served from cache (`not series_out`), and `last_error` is set, `get_content_observations_batch()` raises `last_error`. Otherwise it returns a partial `ObservationBatchResult` preserving cached/succeeded `series`, `missing`, sanitized `failed` error codes, `truncated`, `published_at`, and deduplicated `notes`.

---

## 2. Upstream Contract & Pending Merge Checklist

ViralTrack's batch reader targets the proposed `POST /api/videos/history` endpoint documented in [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md). **That endpoint does not exist yet in `upstream/youtube-niche-finder` at `d87201454cd6210eb9a604fc663e2db61cefd2ca`.**

### Request & response contract implemented against

- **Request (`POST /api/videos/history`, JSON body + `X-NF-Client: viraltrack`):**
  - `ids`: 1..100 deduplicated video IDs (ViralTrack chunks up to 500 unique IDs sequentially).
  - `since`: ISO-8601 UTC string (`effective_now - timedelta(days=window_days)`).
  - `until`: ISO-8601 UTC string (`effective_now`).
  - `limitPerVideo`: integer `1..500` (default `100`).
- **Response (`200 OK`, JSON):**
  - `videos[]`: `{videoId, publishedAt (nullable UTC ISO-8601), points[{capturedAt, timestampSemantics, viewCount, ...}], truncated}`.
  - `missing[]`: IDs with no matching snapshots in the requested window.
  - `truncated`: top-level boolean.
  - Truncation semantics: **newest-first selection**, returned sorted **ascending UTC**.
  - Missing vs. zero: SQL `NULL` serializes as JSON `null`; numeric `0` serializes as JSON `0`.

### Pending owner checklist to unblock live integration

1. **Authorize and open the upstream PR** on `pandich93/youtube-niche-finder` implementing `POST /api/videos/history` per [UPSTREAM_BATCH_READ_PROPOSAL.md](UPSTREAM_BATCH_READ_PROPOSAL.md), ensuring:
   - `_READ_ONLY_POSTS` allowlist is added in `session_guard` (`api.py:361-368`) so read-only tokens (`scopes=["read"]`) do not get `403 TokenScope`.
   - `_VIEW_WRITES` (`api.py:274`) is updated or shares `_READ_ONLY_POSTS` so admin read-only impersonation (`api.py:370-376`) does not return `403 ReadOnlyView`.
   - Explicit `tzinfo` checks are performed instead of `backend/domain/periods.py:72-80` `parse_utc()`, so naive `publishedAt` becomes `null` and naive `capturedAt` gets `timestampSemantics: "unknown"`.
   - `NULL` vs `0` is preserved (do **not** copy `backend/application/inspection.py:147`'s `view_count or 0`).
   - `len(unique_ids) > 100` returns `400 Bad Request` (do **not** copy `backend/application/inspection.py:442`'s silent `[:MAX_BATCH_IDS]` slice).
   - `timestampSemantics` accounts for `video_stats_history` (`schema.py:69-77`) having no writer/source column (`"unknown"` whenever provenance cannot be confirmed).
   - Transient DB pool/connection failures return `503` rather than `_unhandled`'s generic `500` (`api.py:596-600`).
2. **Wait for upstream merge** and obtain explicit owner approval to bump `upstream/youtube-niche-finder` from `d87201454cd6210eb9a604fc663e2db61cefd2ca`.
3. **Run contract verification** against the merged upstream endpoint (local test instance / fixture parity check) before enabling live batch reads.
4. **Decide separately** on submitting [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) and [UPSTREAM_ISSUE_DESCRIPTION_METADATA.md](UPSTREAM_ISSUE_DESCRIPTION_METADATA.md).

---

## 3. Module-by-Module Summary

| File | Responsibility & Key Additions |
|---|---|
| [`viraltrack/providers/base.py`](../../viraltrack/providers/base.py) | Added frozen dataclass `ObservationBatchResult` (`series`, `missing`, `failed`, `truncated`, `published_at`, `notes`) and `PlatformProvider.get_content_observations_batch()` defaulting to `UnsupportedCapability(Capability.CONTENT_HISTORY)`. |
| [`viraltrack/providers/__init__.py`](../../viraltrack/providers/__init__.py) | Re-exported `ObservationBatchResult` in package `__all__`. |
| [`viraltrack/providers/youtube/client.py`](../../viraltrack/providers/youtube/client.py) | Added `READ_POST_ROUTES = frozenset({"/api/videos/history"})` (strictly disjoint from quota-spending `WRITE_ROUTES`), `READ_RETRY_BACKOFF_SECONDS = 0.5`, `MAX_RETRY_AFTER_SECONDS = 3600`, `post_read()` (20s default read timeout, max 1 retry on HTTP `503` or `httpx.ConnectTimeout` only), `_is_retryable_read_error()`, and hardened `_retry_after()` supporting integer seconds and RFC 9110 HTTP-date headers. |
| [`viraltrack/providers/youtube/cache.py`](../../viraltrack/providers/youtube/cache.py) | New module containing `ObservationCache`, `CachedObservation`, `make_cache_key()`, `OBSERVATIONS_CACHE_MAX_ENTRIES = 2000`, `OBSERVATIONS_TTL_SECONDS = 600`, and `OBSERVATIONS_MISS_TTL_SECONDS = 120`. |
| [`viraltrack/providers/youtube/mapping.py`](../../viraltrack/providers/youtube/mapping.py) | Extracted shared `_build_observation_point()`, `_validate_retention_window()`, and `_utc_now()`. Added `rebind_series_window()`, `map_history_entry()`, and `map_history_response()` with strict field allow-lists and UTC sorting. Preserved `map_video_observations()` for single-video `/api/videos/trajectory` compatibility. |
| [`viraltrack/providers/youtube/provider.py`](../../viraltrack/providers/youtube/provider.py) | Replaced the legacy unbounded raw-dict cache with `ObservationCache`; added thread-safe `_read_cooldown_until` (`READ_COOLDOWN_DEFAULT_SECONDS = 30`), `invalidate_observations()`, `_validate_content_id()`, `_validate_observation_params()`, `_finalize_observation_series()`, `_sanitized_error_code()`, and `get_content_observations_batch()`. Updated `CAPABILITIES[Capability.CONTENT_HISTORY]` note to accurately state that batch reads target `POST /api/videos/history` pending upstream merge. |

---

## 4. Cache Design (`ObservationCache`)

Implemented in [`viraltrack/providers/youtube/cache.py`](../../viraltrack/providers/youtube/cache.py):

- **Data structure & thread safety:** `collections.OrderedDict` guarded by `threading.Lock`, using `time.monotonic` (injectable for deterministic tests).
- **Isolated cache key:** `(provider_id, origin_value, content_id, metric, window_days)` via `make_cache_key()`. Prevents cross-provider, cross-origin, cross-metric, and cross-window leakage.
- **Stored value (never raw JSON):** `CachedObservation` stores only a validated domain `ObservationSeries` (or `is_miss=True` with `series=None`), normalized UTC `published_at`, `fetched_limit`, `truncated`, and monotonic `expires_at`. `put_hit()` explicitly raises `TypeError` if passed anything other than an `ObservationSeries`.
- **No error caching:** There is intentionally **no** `put_error()` API; transient upstream failures are never cached as misses.
- **Capacity & eviction:** Bounded at `max_entries = 2,000`. Hits and writes call `move_to_end()`; overflow evicts least-recently-used entries via `popitem(last=False)`.
- **TTLs:**
  - Positive hit: `600 s` (`OBSERVATIONS_TTL_SECONDS`).
  - Negative miss: `120 s` (`OBSERVATIONS_MISS_TTL_SECONDS`).
  - Non-positive TTLs remove any existing entry rather than caching.
- **Truncation refetch semantics:** On a hit where `entry.truncated` is `True`, `get()` returns `None` (forcing a refetch) if `required_limit is None` or `required_limit > entry.fetched_limit`.
- **Expiry & invalidation:** Expired entries are deleted lazily on read (`entry.expires_at <= monotonic()`). `YouTubeProvider.invalidate_observations(content_ids=None)` clears all entries or only entries matching the supplied `content_id`s (`key[2]`).
- **Persistence:** Strictly process-local and ephemeral in RAM; zero disk or database writes.

---

## 5. Retry Policy, `429` Cooldown & Sanitized Error Classification

### Retry scope (`FoundationClient.post_read()`)

- **Timeout:** Uses `timeout_seconds` (`20 s` default, validated as positive finite non-bool number), never `collect_timeout_seconds` (`120 s`).
- **Max attempts:** `2` (1 initial request + max 1 retry).
- **Retryable ONLY:**
  - HTTP **`503`** (`type(exc) is ProviderError and exc.status == 503`).
  - **`httpx.ConnectTimeout`** (`isinstance(exc, ProviderTimeout) and not exc.outcome_unknown and isinstance(exc.__cause__, httpx.ConnectTimeout)`).
- **NOT retried:**
  - `httpx.ReadTimeout`
  - `httpx.WriteTimeout`
  - `httpx.PoolTimeout`
  - Generic `httpx.TransportError`
  - HTTP `429` (`RateLimited` / `QuotaExhausted`)
  - HTTP `4xx`, `500`, `502`
- **Backoff:** `retry_backoff_seconds * (1.0 + jitter)` where `retry_backoff_seconds = 0.5` and `jitter` is clamped to `[0.0, 1.0]` (`0.5 s` to `1.0 s`). `sleep`, `jitter`, and `clock` are injectable for deterministic offline tests.
- **Quota-spending `WRITE_ROUTES` unchanged:** `FoundationClient.post()` remains single-attempt only and strictly disjoint from `READ_POST_ROUTES`.

### `429` cooldown & `Retry-After` parsing

- On HTTP `429` (non-`QuotaExceeded`), `_retry_after()` inspects:
  1. `Retry-After` response header: accepts non-negative integer seconds (ASCII digits) **or** RFC 9110 HTTP-date via `email.utils.parsedate_to_datetime()` (naive HTTP-date treated as UTC, delta rounded up with `math.ceil`, floored at `0`).
  2. JSON body `retryAfter`: accepts non-negative `int` (non-bool) or ASCII digit string.
  3. All accepted values are **capped at `3600 s`** (`MAX_RETRY_AFTER_SECONDS`).
  4. Malformed, negative, boolean, or missing values are ignored (`None`), falling back to `READ_COOLDOWN_DEFAULT_SECONDS = 30` in `YouTubeProvider._record_read_cooldown()`.
- `_read_cooldown_until` is monotonic-extending under `_read_cooldown_lock` (a shorter `Retry-After` never shortens an active longer cooldown).
- While cooling down, both single-video and batch reads fail fast with `RateLimited(429, retry_after=wait)`. During a batch, hitting `429` records cooldown and marks the failing chunk plus all remaining chunks `"rate_limited"` without issuing further HTTP calls.

### Sanitized error codes (`_sanitized_error_code()`)

Raw upstream error bodies and exception messages are never placed in `ObservationBatchResult.failed`:

| Exception | Code in `failed` |
|---|---|
| `RateLimited` | `"rate_limited"` |
| `QuotaExhausted` | `"quota_exhausted"` |
| `ProviderAuthFailed` | `"provider_auth_failed"` |
| `ProviderTimeout` | `"provider_timeout"` |
| `ProviderUnavailable` | `"provider_unavailable"` |
| Any other `ProviderError` | `"provider_error"` |
| Invalid entry / unusable batch JSON | `"invalid_response"` |

---

## 6. Observation Mapping Rules

Implemented in [`viraltrack/providers/youtube/mapping.py`](../../viraltrack/providers/youtube/mapping.py):

- **Strict allow-list:**
  - `OBSERVATION_METRICS = frozenset({"views"})`.
  - Top-level batch entry keys read: `videoId`, `publishedAt`, `points`, `truncated`.
  - Point keys read: `capturedAt`, `timestampSemantics`, `viewCount`.
  - Ignored/discarded: `likeCount`, `commentCount`, `expected`, `baselineMedianViews`, `marks`, `ageHours`, `title`, `channelTitle`, and any unexpected fields.
- **UTC normalization & timestamp semantics:**
  - Naive or malformed `capturedAt` becomes `ObservationStatus.AMBIGUOUS_TIMESTAMP` with `observed_at=None` and `TimestampSemantics.UNKNOWN`.
  - Offset-aware timestamps are converted to UTC via `.astimezone(timezone.utc)`.
  - `timestampSemantics == "batch_write_utc"` maps to `TimestampSemantics.PROVIDER_WRITE_BATCH_UTC`; any other value maps to `TimestampSemantics.UNKNOWN`.
  - Timed points are sorted ascending by UTC timestamp using Python's stable Timsort (preserving relative order of equal timestamps so conflicts remain visible to `clean_observations()`). Untimed points follow at the end.
- **Truncation ordering:** Upstream applies newest-first truncation and returns points sorted ascending UTC. ViralTrack also runs `momentum_rules.clean_observations()` **before** slicing `pts[-limit:]`, ensuring trailing invalid, expired, missing, or duplicate snapshots cannot displace valid ones.
- **`null` vs. numeric `0`:**
  - Missing or `None` `viewCount` → `value=None`, `ObservationStatus.MISSING_METRIC`.
  - Invalid (negative, bool, float, string) `viewCount` → `value=None`, `ObservationStatus.MISSING_METRIC` (with invalid-value note).
  - Numeric `0` → `value=0`, `ObservationStatus.UNKNOWN_ZERO_AMBIGUITY` (preserving upstream write-side coercion caveat until [UPSTREAM_ISSUE_VIEWCOUNT_NULL.md](UPSTREAM_ISSUE_VIEWCOUNT_NULL.md) is fixed).
- **Nullable `publishedAt`:** Parsed via `published_time()` requiring an explicit timezone offset; missing/naive/malformed becomes `None`. Never drops snapshots and never substitutes for `capturedAt`.
- **Read-time window re-evaluation (`rebind_series_window()`):** Called on every cache hit and fresh write via `YouTubeProvider._finalize_observation_series()`. Recomputes `EXPIRED` status and `retention_expires_at` against `effective_now` and `window_days`, un-expires points if evaluated with a wider window or earlier clock, preserves `AMBIGUOUS_TIMESTAMP` untouched, and retains original notes.
- **Batch hygiene (`map_history_response()`):** Unexpected `videoId`s, duplicate `videoId`s (first kept), and malformed entries are ignored with count-only sanitized notes (never leaking unexpected IDs or raw payloads). Per-entry `ProviderError` marks only that item `"invalid_response"`; missing requested IDs (deduplicated, first-seen order) are returned in `missing`.

---

## 7. Security, Privacy, API Boundary & Reuse Summary

- **No public batch API route:** No `POST /api/v1/content/observations/batch` route was added. Existing `GET /api/v1/content/{content_id}/observations` remains unchanged.
- **No CORS change:** `CORSMiddleware` stays `allow_methods=["GET"]`.
- **No raw payload retention:** Only validated `ObservationSeries` domain objects enter `ObservationCache`; raw upstream JSON dicts are discarded immediately after mapping.
- **Zero quota & layer boundary (`AGENTS.md §4`):** `READ_POST_ROUTES` is disjoint from `WRITE_ROUTES`. Zero direct Postgres access outside `viraltrack/retention/`. `upstream/` was not modified.
- **Open-source reuse (0 new dependencies):**
  - Python ≥3.10 stdlib (`collections.OrderedDict`, `threading`, `time`, `math`, `random`, `email.utils.parsedate_to_datetime`, `datetime`, `re`, `dataclasses`, `unicodedata`).
  - Existing `httpx` (`>=0.27`, BSD-3-Clause) and internal `viraltrack.intelligence.momentum` (`momentum-rules/0.1.0`).
  - Adapted bounded TTL / `429` cooldown pattern from internal `viraltrack.api.ai.CorpusCache` (without single-flight request coalescing).

---

## 8. Verification Results

**Verdict: PASS WITH LIMITATIONS** *(all locally achievable requirements implemented, independently reviewed, remediated, and mock-verified; upstream `POST /api/videos/history` is not yet merged in `upstream/youtube-niche-finder` at pin `d87201454cd6210eb9a604fc663e2db61cefd2ca`).*

### Automated tests
- `pytest tests/test_observations_batch.py -o addopts="" -p no:cacheprovider`
  - **111 passed, 0 failed, 0 skipped (0.62s)**
- `pytest -o addopts="-q" -p no:cacheprovider --ignore=tests/test_database.py --ignore=tests/test_retention_interval.py --ignore=tests/test_ci_checks.py --ignore=tests/test_compose_safety.py -rs --tb=no`
  - **1,256 passed, 0 failed, 141 skipped (10.85s)** (`VT_TEST_DATABASE_URL` / `VT_TEST_FOUNDATION_URL` unset)
- Pre-existing environment-blocked baseline files (unrelated to Phase 3B-2, untouched):
  - `tests/test_database.py`, `tests/test_retention_interval.py`: `ModuleNotFoundError: No module named 'psycopg2'` (system Python has `psycopg` 3.3.4, not `psycopg2`).
  - `tests/test_ci_checks.py`: 4 tests failed on Windows `C:\WINDOWS\system32\bash.EXE` (`Bash/E_ACCESSDENIED`).
  - `tests/test_compose_safety.py`: 15 tests failed (`docker compose` exit status 125 — Docker unavailable in sandbox).

### Static / lint / git checks
- `python -m py_compile` on all modified/new Python modules: **exit 0**.
- `ruff check .`: **not executed** (`ruff` is not installed in the system Python environment). Manually verified Python 3.10+ compatibility, sorted imports, and line length `<= 110` across all modified/new Python files (`LONG_LINES: []`).
- `git diff --check`: **clean** (0 whitespace errors).
- Upstream submodule pin: `d87201454cd6210eb9a604fc663e2db61cefd2ca` (**unchanged**, working tree clean).

### Independent review & remediation
An independent read-only review found **0 BLOCKER**, **1 HIGH**, **4 MEDIUM**, and **6 LOW** items — all resolved and covered by regression tests before final test run:
- **HIGH #1:** Explicit `now` bypasses cache reads/writes in `get_content_observations_batch()` so historical replay windows never poison default reads.
- **MEDIUM #2:** `map_history_response()` now validates `body["missing"]` elements and isolates contradictory entries listed in both `videos[]` and `missing[]` as `failed[vid] = "invalid_response"` (uncached).
- **MEDIUM #3:** Aligned `viraltrack/intelligence/momentum.py` exact retention boundary (`retention_expires_at < now_utc`) with `mapping.py` (`obs_utc < cutoff`).
- **MEDIUM #4:** Active read-side `429` cooldown in mixed cached/uncached batches preserves cached hits and returns partial `ObservationBatchResult` (matching live mid-batch `429`); purely uncached calls still fail fast with `RateLimited`.
- **MEDIUM #5:** `get_content_observations_with_meta()` passes `require_untruncated=True` to `ObservationCache.get()`, preventing truncated batch entries from under-delivering cleaned valid points to single-video callers.
- **LOW #6–#11:** Handled `truncated=True, fetched_limit=None` miss guard in `ObservationCache.get()`; aborted remaining chunks on `QuotaExhausted` and `ProviderCredentialsMissing` with sanitized codes; capped huge `Retry-After` digit strings (`> 4300` digits) at `3600s` and validated `retry_backoff_seconds`; fixed doc inaccuracies and trailing whitespace; tightened test assertions and added 11 targeted regression tests.
