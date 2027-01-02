# Upstream Issue Draft: Preserve missing `statistics.viewCount` as `NULL` instead of coercing to `0`

> **STATUS: DRAFT — NOT SUBMITTED.**  
> Prepared for human review before filing on `pandich93/youtube-niche-finder`.  
> Do **not** auto-submit. All examples below use synthetic IDs only (`vid00000001`).

---

## Title

`Bug: missing statistics.viewCount is coerced to 0 in collecting.py (unlike likeCount/commentCount)`

## Labels (suggested)

`bug`, `data-integrity`, `statistics`

## Environment / Reference Commit

- Repository: `pandich93/youtube-niche-finder`
- Commit: `d87201454cd6210eb9a604fc663e2db61cefd2ca`
- Schema: `backend/infrastructure/postgres/schema.py` (`view_count BIGINT` is already nullable on `videos`, `video_stats_history`, `channels`, `channel_stats_history`, and `chart_entries`)

---

## Summary

When collecting or refreshing videos via the YouTube Data API v3, `collecting.py` preserves missing `likeCount` and `commentCount` as `None` (`NULL` in Postgres), but coerces missing `viewCount` to `0` using `int(stt.get("viewCount", 0) or 0)`. This makes an omitted/unavailable view count indistinguishable from a genuine zero-view video and corrupts historical snapshots, deltas, and derived ratios.

## Exact Locations Verified (`d872014`)

### Video statistics (affected)

1. **`backend/application/collecting.py:127-130` (`store_videos`)**
   ```python
   # likeCount is absent (not zero) when the creator hides likes
   likes = int(stt["likeCount"]) if "likeCount" in stt else None
   comments = int(stt["commentCount"]) if "commentCount" in stt else None
   views = int(stt.get("viewCount", 0) or 0)  # <-- coerces missing/None to 0
   ```
   Lines `128-129` already distinguish absent vs. zero for `likeCount` and `commentCount`, while line `130` silently collapses missing `viewCount` (or missing `statistics` object) to `0`.

2. **`backend/application/collecting.py:514-516` (`refresh_stats`)**
   ```python
   views = int(stt.get("viewCount", 0) or 0)  # <-- coerces missing/None to 0
   likes = int(stt["likeCount"]) if "likeCount" in stt else None
   comments = int(stt["commentCount"]) if "commentCount" in stt else None
   ```
   Also note lines `522-528`:
   ```python
   db.record_video_stats(conn, it["id"], views, likes, comments, title, thumb, now)
   conn.execute(
       "UPDATE videos SET view_count=?, like_count=COALESCE(?, like_count), "
       "comment_count=COALESCE(?, comment_count), title=COALESCE(?, title), "
       "updated_at=? WHERE video_id=?",
       (views, likes, comments, title, now, it["id"]),
   )
   ```
   `like_count` and `comment_count` use `COALESCE(?, ...)` on `videos` while recording raw `NULL` in `video_stats_history`. Using `view_count=COALESCE(?, view_count)` (or intentionally setting `NULL` — see backwards-compatibility notes below) avoids overwriting a last-known count with `0`.

3. **`backend/application/collecting.py:329-330` (`collect_trending`)**
   ```python
   db.add_chart_entry(conn, snap_id, v["id"], rank,
                      int((v.get("statistics") or {}).get("viewCount", 0) or 0))
   ```

### Channel statistics (related — same pattern)

4. **`backend/application/collecting.py:91-93` (`store_channels`)**
   ```python
   "subscriber_count": None if hidden else int(stt.get("subscriberCount", 0) or 0),
   "video_count": int(stt.get("videoCount", 0) or 0),
   "view_count": int(stt.get("viewCount", 0) or 0),
   ```
   `subscriber_count` preserves `None` only when `hiddenSubscriberCount` is truthy; missing non-hidden `subscriberCount`, `videoCount`, and `viewCount` are coerced to `0` and written into both `channels` and `channel_stats_history` (`collecting.py:102-104`).

### Schema check (no migration required)

All target columns in `backend/infrastructure/postgres/schema.py` are already nullable `BIGINT`:
- `channels.view_count` (line `31`), `channels.subscriber_count` (line `29`), `channels.video_count` (line `30`)
- `videos.view_count` (line `43`)
- `video_stats_history.view_count` (line `72`)
- `channel_stats_history.view_count` (line `84`)
- `chart_entries.view_count` (line `106`)

---

## Why This Matters (YouTube Data API v3 Semantics)

In YouTube Data API v3 (`videos.list` / `channels.list`), `statistics.viewCount` is a string-encoded counter that can be legitimately **omitted** (or `statistics` itself omitted) separately from explicitly returning `"0"`:
- Videos restricted by rights/policy settings or certain distributor configurations
- Videos temporarily returning partial/sparse payloads during processing or privacy transitions
- Fallback/custom API callers omitting `statistics` from `part`

By contrast, `"viewCount": "0"` explicitly means YouTube reported zero views (e.g., a brand-new upload with no counted views yet). Coercing absence to `0` destroys that distinction permanently at ingestion time.

## Reproduction

Synthetic `videos.list` / `videos:batchGetStats` item (no real video data):

```python
item_missing = {
    "id": "vid00000001",
    "snippet": {"channelId": "UC0000000000000000000001", "title": "Example Title"},
    "statistics": {},  # viewCount, likeCount, commentCount all omitted
}
```

Observed stored row after `store_videos()` or `refresh_stats()`:
- `like_count`: `NULL` (correct)
- `comment_count`: `NULL` (correct)
- `view_count`: **`0`** (indistinguishable from `"viewCount": "0"`)

## Impact

1. **False `-100%` crashes in snapshots:** A video with `12,000` views whose next refresh omits `viewCount` records a snapshot of `0` (`12,000 -> 0`, `-100%`).
2. **Corrupted velocity (`VPH`) and spikes:** In `backend/domain/metrics.py:314-335`, `vph_from_history()` computes `max(0.0, (latest_v - prev[1]) / dt_hours)`. A transient `0` masks real velocity during the drop (`0.0` VPH) and then creates a **fake `+12,000` spike** on the following refresh (`0 -> 12,000`).
3. **Corrupted baselines & ratios:** Artificial zeros pull down channel/niche medians (`baseline_median`) and make `views_per_subscriber` / outlier ratios unreliable.
4. **Silent data loss in downstream consumers:** Downstream read-only consumers (including API clients of `/api/videos/trajectory`) cannot tell whether `0` is a real zero or a missing field.

## Proposed Fix (Minimal Conceptual Diff — NOT Applied)

Helper (avoid repeating parsing across `store_videos`, `refresh_stats`, `collect_trending`, and `store_channels`):

```python
def _opt_int(mapping: dict, key: str) -> int | None:
    raw = mapping.get(key)
    if raw is None or raw == "":
        return None
    return int(raw)
```

Conceptual diff in `backend/application/collecting.py`:

```diff
--- a/backend/application/collecting.py
+++ b/backend/application/collecting.py
@@ -127,7 +127,7 @@ def store_videos(conn, video_items, niche_slug=None, region=None, embed=True,
         # likeCount is absent (not zero) when the creator hides likes
-        likes = int(stt["likeCount"]) if "likeCount" in stt else None
-        comments = int(stt["commentCount"]) if "commentCount" in stt else None
-        views = int(stt.get("viewCount", 0) or 0)
+        likes = _opt_int(stt, "likeCount")
+        comments = _opt_int(stt, "commentCount")
+        views = _opt_int(stt, "viewCount")
@@ -511,9 +511,9 @@ def refresh_stats(api_key: str, scope: str = "recent", period: str = "30d",
         stt = it.get("statistics", {}) or {}
         sn = it.get("snippet", {}) or {}
-        views = int(stt.get("viewCount", 0) or 0)
-        likes = int(stt["likeCount"]) if "likeCount" in stt else None
-        comments = int(stt["commentCount"]) if "commentCount" in stt else None
+        views = _opt_int(stt, "viewCount")
+        likes = _opt_int(stt, "likeCount")
+        comments = _opt_int(stt, "commentCount")
         title = sn.get("title")
         thumb = _thumb(sn) if sn.get("thumbnails") else None
         before = conn.execute(
             "SELECT COUNT(*) FROM video_changes WHERE video_id=?", (it["id"],)
         ).fetchone()[0]
         db.record_video_stats(conn, it["id"], views, likes, comments, title, thumb, now)
         conn.execute(
-            "UPDATE videos SET view_count=?, like_count=COALESCE(?, like_count), "
+            "UPDATE videos SET view_count=COALESCE(?, view_count), like_count=COALESCE(?, like_count), "
             "comment_count=COALESCE(?, comment_count), title=COALESCE(?, title), "
             "updated_at=? WHERE video_id=?",
             (views, likes, comments, title, now, it["id"]),
         )
```

*(Note: apply the same `_opt_int` helper to `collect_trending` line `330` and `store_channels` lines `91-93` if maintainers want full consistency across tables. Also check `if raw is not None` for malformed non-numeric strings if desired.)*

## Backwards-Compatibility Notes

- **No schema migration needed:** All `view_count`, `subscriber_count`, and `video_count` columns are already nullable `BIGINT`.
- **Existing historical rows:** Cannot be retroactively disambiguated (rows already saved as `0` stay `0`). Only new writes benefit going forward.
- **Callers expecting numeric zero:** Several upstream read sites already guard with `or 0`, e.g.:
  - `backend/application/inspection.py:115` (`_prior_views`), `126` (`_history`), `147` (`_history_map`), `204`, `213-214`, `361`, `376`, `388`, `495`, `497`
  - `backend/domain/metrics.py:314-335` (`vph_from_history`): should filter out rows where `view_count is None` (`rows = [(t, v) for t, v in rows if v is not None]`) rather than treating missing snapshots as `0`.
  - Any SQL query ordering/aggregating `view_count` that expects non-null integers can use `COALESCE(view_count, 0)` explicitly.
- **`trajectory.py:64, 86`:** Already passes `h["view_count"]` and `v["view_count"]` through without `or 0`, so callers immediately gain accurate `null` reporting.
- **`videos.view_count` overwrite semantics:** Using `COALESCE(?, view_count)` in `refresh_stats` keeps behavior consistent with `like_count` and `comment_count` on lines `523-524`. If maintainers prefer `videos.view_count` to reflect "currently unknown" as `NULL` instead of keeping the last-known count, both options are reasonable — the primary requirement is that `video_stats_history.view_count` (and initial `store_videos` writes) never fabricate `0`.

## Suggested Regression Tests

1. `store_videos()` with `"viewCount"` omitted stores `videos.view_count IS NULL` and `video_stats_history.view_count IS NULL`.
2. `store_videos()` with `"viewCount": "0"` stores `0` (not `NULL`).
3. `refresh_stats()` with `"viewCount"` omitted inserts `NULL` into `video_stats_history` without overwriting an existing `videos.view_count` with `0`.
4. `vph_from_history()` skips `None` snapshots instead of reporting a `-100%` drop or synthetic recovery spike.
