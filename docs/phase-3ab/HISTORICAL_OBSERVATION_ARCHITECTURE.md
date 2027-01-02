# Historical Observation Architecture & Proposed Schema/API Changes

Date: 2027-01-02 · Branch: `feat/ai-content-intelligence` (base `b359e98`) · Status: **Design only — no code, migration, or submodule change applied.**

Adopted foundation submodule: `upstream/youtube-niche-finder` pinned at `d87201454cd6210eb9a604fc663e2db61cefd2ca` (unmodified).

---

## 1. Ground-Truth Audit of Existing Foundation Storage

Before proposing any new structure, we audited `upstream/youtube-niche-finder/backend/infrastructure/postgres/schema.py`, `repositories.py`, `application/collecting.py`, `application/freshness.py`, `application/worker_cycle.py`, and `interfaces/http/api.py`.

### Existing tables (do NOT duplicate)

| Table | Primary Key | Key Columns | Indexes |
|---|---|---|---|
| `videos` | `video_id TEXT` | `channel_id`, `title`, `description`, `published_at`, `duration_seconds`, `view_count`, `like_count`, `comment_count`, `thumbnail`, `tags`, `default_language`, `category_id`, `region`, `is_short`, `first_seen_at`, `updated_at`, `texts_refreshed_at`, `contains_synthetic_media`, `live_content` | `idx_videos_channel`, `idx_videos_published` |
| `video_stats_history` | `(video_id, captured_at)` | `view_count BIGINT`, `like_count BIGINT`, `comment_count BIGINT`, `title TEXT`, `thumbnail TEXT` | `idx_vsh_video(video_id, captured_at)` |
| `channel_stats_history` | `(channel_id, captured_at)` | `subscriber_count BIGINT`, `video_count BIGINT`, `view_count BIGINT` | `idx_csh_channel(channel_id, captured_at)` |
| `chart_snapshots` / `chart_entries` | `snapshot_id` / `(snapshot_id, video_id)` | `captured_at`, `region`, `category_id`, `source` / `rank`, `view_count` | `idx_chart_snap` |
| `video_changes` | `(video_id, changed_at, field)` | `field`, `old_value`, `new_value` | PK |
| `gone_items` | `(kind, ref_id)` | `first_missing_at`, `last_missing_at`, `miss_count`, `confirmed_at` | PK |

**Finding:** The foundation already has `video_stats_history` and `channel_stats_history`. ViralTrack **must NOT create duplicate `videos`, `metrics`, or `video_stats_history` tables**.

### Existing foundation HTTP routes exposing snapshot history

| Route | Params / Limits | Returns `captured_at`? | Known Limitations |
|---|---|---|---|
| `GET /api/videos/trajectory` | `ids` (max `5` per call) | Yes (`points[].t`) | No `like_count`/`comment_count`; no point pagination/limit; returns derived `expected` and `baselineMedianViews` (must be discarded) |
| `GET /api/channels/{id}/history` | `limit=400` (unbounded) | Yes (`points[].t`) | Channel-level only; upstream coerces omitted non-hidden counters to `0` |
| `GET /api/channels/{id}/velocity` | `period="30d"`, `limit=25` | No (`snapshots` count only) | N+1 query per video; returns 200 empty for unknown channel |
| `GET /api/inspect/video` | `fetch=true` default (TRAP) | `history.since` only | No raw points, no latest snapshot time; must always pass `fetch=false&refresh=false` |
| `POST /api/inspect/videos` | `ids` (max `100`), `fetch=true` default | No | No history points |
| `GET /api/viral`, `GET /api/search` | existing | No (`firstSeenAt` only) | Neither `updated_at` nor `captured_at` is exposed |

### Ten verified upstream traps to design around

1. **`captured_at` is batch DB-write time, not YouTube read time.** YouTube Data API v3 provides no per-item "as-of" timestamp. `collecting.py` generates `datetime.now(timezone.utc).isoformat()` once per batch after the HTTP response returns and assigns it to every row in the batch (up to 500–3,000 videos).
2. **Missing `viewCount` is coerced to `0`.** Both `store_videos()` (`collecting.py:129`) and `refresh_stats()` (`collecting.py:517`) run `int(stt.get("viewCount", 0) or 0)`. Omitted `viewCount` is indistinguishable from genuinely zero views. `likeCount`/`commentCount` preserve `NULL`.
3. **No interval or value-change deduplication.** PK is exact `(video_id, captured_at)` microsecond string equality. Two writes 1 ms apart create two rows even with unchanged counters.
4. **All timestamps are `TEXT` with no `NOT NULL` or FK constraints.** Ordering/range queries rely on lexicographic string comparison (mixed `Z` vs `+00:00` or naive timestamps break ordering).
5. **`GET /api/videos/trajectory` caps at 5 IDs/request.** Reading history for a 500-video AI corpus via HTTP would take 100 sequential calls against the foundation's 600 req/min limiter.
6. **`videos` vs `video_stats_history` divergence on hidden likes/comments.** `refresh_stats()` coalesces `videos.like_count`/`comment_count` (preserving stale old numbers), while `video_stats_history` records `NULL`.
7. **2026-08-24 view-count definition break (`domain/metrics.py:300`).** Upstream's `vph_from_history()` drops pre-cutoff snapshots when a post-`2026-08-24T00:00:00Z` snapshot exists and clamps negative deltas to `0.0`.
8. **Recent-only refresh scope.** `worker_cycle.py` refreshes only `7d` hot (`HOT_LIMIT=1000`, every 3 h) and `30d` full (`FULL_LIMIT=3000`, every 24 h); older videos fall back to the 25-day `freshness.py` cadence.
9. **Naive timestamp parsing gap in ViralTrack's `map_channel_point()`.** `mapping.py:350-358` uses `parse_time()` without rejecting naive timestamps (unlike `published_time()` and `foundation_first_seen_time()`).
10. **Default `fetch=true` on inspect routes.** Always send `fetch=false&refresh=false` for read-only calls to avoid spending quota and mutating history.

### Worker refresh cadence and quota economics (read-only audit)

- Per-video counter refresh via `videos:batchGetStats` (or `videos.list` fallback): `1 unit / 50 videos` (`0.02 units/video`, rounded up) against the 10,000-unit daily pool (`WORKER_RESERVE_UNITS=1500`).
- Current defaults: `hot refresh` every `180 min` (up to 1,000 videos, `7d`), `full refresh` every `1,440 min` (up to 3,000 videos, `30d`), `freshness` every `1,440 min` (`>25d` stale, cap 2,500).
- **Implication:** For any approved AI-corpus tracking set of ≤ 500 videos, refreshing twice daily costs ~20 units/day (10 units/run) — well within quota, **without** building a second scheduler or quota manager.

---

## 2. Minimal Observation Domain Model (`viraltrack/domain/`)

Reuse `Platform`, `DataOrigin`, `MetricKind`, `Exposure`, and `Provenance`. Add one immutable domain model (platform-neutral, stdlib only) and one capability:

- **New capability** in `viraltrack/domain/capabilities.py`:
  `CONTENT_HISTORY = "content_history"` — declares whether a provider can return timestamped raw snapshots for a content item. Providers without it raise `UnsupportedCapability`.
- **New immutable dataclasses** in `viraltrack/domain/models.py` (no YouTube field names):

```python
class ObservationStatus(str, Enum):
    OBSERVED = "observed"                  # row returned with valid aware UTC timestamp
    MISSING_METRIC = "missing_metric"      # observation exists, requested metric is NULL/absent
    UNKNOWN_ZERO_AMBIGUITY = "unknown_zero_ambiguity"  # upstream stores omitted viewCount as 0
    AMBIGUOUS_TIMESTAMP = "ambiguous_timestamp"        # naive, malformed, or future timestamp
    EXPIRED = "expired"                    # past retention cutoff; excluded from analysis
    UNAVAILABLE = "unavailable"            # provider has no snapshot history for this item

@dataclass(frozen=True)
class ObservationPoint:
    platform: Platform
    content_id: str                        # video identity
    metric_name: str                       # permitted raw metric only (e.g. "views")
    value: int | None                      # raw permitted value; None when missing (never 0)
    observed_at: datetime | None           # aware UTC; NEVER fabricated or copied from published_at
    timestamp_semantics: str               # "provider_write_batch_utc" | "provider_read_utc"
    source: str                            # e.g. "youtube-data-api"
    adapter: str                           # e.g. "youtube/niche-finder-http"
    origin: DataOrigin                     # real_provider_data | demo | test
    kind: MetricKind                       # always MetricKind.RAW for observations
    exposure: Exposure                     # always Exposure.ALLOWED (enforced in __post_init__)
    status: ObservationStatus
    retention_expires_at: datetime | None  # observed_at + retention_window (30d default)
    note: str | None = None
```

### Hard invariants enforced in `__post_init__`

1. `kind` must be `MetricKind.RAW`; `exposure` must be `Exposure.ALLOWED`.
2. Restricted metric names (`outlier_score`, `viral_score`, `acceleration`, `views_per_follower`, `engagement_rate` when unsorted/derived, `projected_30d_views`, `estimated_rpm`, `short_form_label`, `semantic_score`) are rejected via `MetricPolicy`.
3. `observed_at` must be timezone-aware UTC (or `None` with `AMBIGUOUS_TIMESTAMP` / `UNAVAILABLE`). Naive timestamps are rejected.
4. `observed_at` must never be copied from `published_at` or `first_seen_at` or the HTTP response clock (`retrieved_at`).
5. `value=None` stays `None`; negative integer counts are rejected. When the source is known to coerce omitted `viewCount` to `0` (`youtube/niche-finder-http`) and `value == 0`, set `status=ObservationStatus.UNKNOWN_ZERO_AMBIGUITY` (while keeping `value=0` honestly so no data is invented).
6. `retention_expires_at = observed_at + timedelta(days=stats_retention_days)` (30 days by default; 1,095 days only when `VT_YOUTUBE_ANALYTICS_AMENDMENT_ACCEPTED=true`). Expired rows (`observed_at < now - window`) are filtered out even if the retention job has not yet run!

---

## 3. Proposed Schema Changes (Minimal, Additive, Zero Duplication)

### Recommended Option A (Preferred — Zero new tables in ViralTrack)

**Reuse `video_stats_history` directly.** It already stores `(video_id, captured_at, view_count, like_count, comment_count)` and is already governed by `viraltrack/retention/policy.py` (`Window.STATS` for rows, `Window.TEXT` for `title`/`thumbnail` copies, `VIDEO_DEPENDENTS` cascade).

Do **not** create a second ViralTrack `content_observations` table right now because:
- It would duplicate `video_stats_history` storage and require a second retention path.
- ViralTrack's read-only API currently stays stateless with zero migrations.

**Single optional upstream/DB addition (only if Option A HTTP batching becomes a bottleneck — requires owner approval):**

1. **Upstream PR proposal (not applied here):** Add a read-only batch history endpoint to `youtube-niche-finder` (e.g., `POST /api/videos/trajectories` or `GET /api/videos/history?ids=...&since=...&limit=...` accepting up to 100 IDs, returning raw `{videoId, points: [{t, views, likes, comments}]}` with **no** `expected`, **no** `baselineMedianViews`, and **no** `or 0` coercion).
2. **Optional ViralTrack-side read-only Postgres query adapter (only if owner prefers direct read-only DB over upstream PR):** Single parameterized `SELECT video_id, captured_at, view_count, like_count, comment_count FROM video_stats_history WHERE video_id = ANY(%s) AND captured_at >= %s ORDER BY video_id, captured_at ASC` using existing `viraltrack/database.py` connection helper. **Trade-off:** couples ViralTrack directly to `video_stats_history` column names (breaks pure HTTP adapter boundary — requires explicit architecture approval per `AGENTS.md §9`).

### Rejected Option B (Not recommended)

Creating a new `viraltrack_observations` table mirroring `video_stats_history`. Rejected because it duplicates raw YouTube statistics, doubles retention enforcement surface, and adds schema migration complexity without fixing the root upstream traps (YouTube still provides no per-item read time and upstream still stores omitted `viewCount` as `0`).

### Retention alignment if `ObservationPoint` metadata is ever persisted

| Field | Data Class | Retention Window | Deletion Action |
|---|---|---|---|
| `video_stats_history` rows (existing) | `RAW_PROVIDER_DATA` | 30 days default (36 mo only with amendment) | `PURGE` by `captured_at` (`viraltrack/retention/job.py`) |
| `video_stats_history.{title,thumbnail}` (existing) | `RAW_PROVIDER_DATA` | Always 30 days | `UPDATE ... SET NULL` |
| `ObservationPoint` (in-memory only in Phase 3B) | Derived envelope over `RAW_PROVIDER_DATA` | Process memory TTL ≤ 10 min (matching `SIGNALS_TTL_SECONDS`) | Cleared on expiry/restart; never persisted |

---

## 4. Proposed Additive HTTP API Changes (Read-Only, `extra=forbid`)

All routes remain `GET`-only, localhost-bound, validated by `GuardedJSONResponse`, and expose only `Exposure.ALLOWED` raw metrics.

### Route 1 (New, opt-in): `GET /api/v1/content/{content_id}/observations`

- **Query params:** `platform=youtube`, `metric=views` (enum: `views` only in v1; `likes`/`comments` optional later if needed), `window=30d` (strict `1..30d`, capped to retention window; up to `1095d` only if amendment accepted), `limit=100` (`1..500`).
- **Response (`ObservationSeriesOut`, `_Strict`):**
  - `content_id: str`
  - `platform: PlatformName`
  - `data_origin: OriginName`
  - `demo: bool`
  - `metric: Literal["views"]`
  - `timestamp_semantics: Literal["provider_write_batch_utc"]`
  - `retention_window_days: int`
  - `observations: list[ObservationPointOut]` (`observed_at`, `value`, `status`, `source`, `retention_expires_at`, `note`)
  - `duplicates_collapsed: int`
  - `expired_excluded: int`
  - `ambiguous_timestamps_excluded: int`
  - `notes: list[str]` (always notes batch-write timestamp semantics, zero-ambiguity caveat, and retention cutoff)

### Route 2 (Additive evolution on existing `GET /api/v1/ai/opportunities`):

Extend `MomentumOut` (`viraltrack/api/schemas.py:420-422`) **only after** `CONTENT_HISTORY` is implemented and approved (keep `Literal["not_enough_data"]` until then):

```python
class MomentumOut(_Strict):
    level: Literal[
        "not_enough_data",
        "declining_or_flat",
        "slow_growth",
        "steady_growth",
        "rapid_growth",
    ]
    method_version: str                 # e.g. "momentum-rules/0.1.0"
    eligible_items: int                 # items in group meeting min observations & span
    total_items: int
    observation_span_hours: float | None
    median_views_delta: int | None
    median_views_per_day: float | None  # raw delta / exact elapsed days; NOT a composite score
    caveats: list[str]                  # e.g. batch-write timestamp, 2026-08-24 break, zero ambiguity
    reason: str
```

*(Note: exact thresholds must be calibrated against real approved data or stay `not_enough_data` until owner approves the methodology in [MOMENTUM_AND_OPPORTUNITY_RADAR.md](MOMENTUM_AND_OPPORTUNITY_RADAR.md).)*

### OpenAPI impact

- One new path (`/api/v1/content/{content_id}/observations`), additive optional fields on `MomentumOut` only when Phase 3B ships.
- `docs/api/openapi-v1.json` and `web/src/lib/api/schema.d.ts` regenerated together in the same PR.
- No existing endpoint removed or renamed.
