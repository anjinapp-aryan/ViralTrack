# Upstream Issue Draft: Optionally expose stored `videos.description` on `GET /api/inspect/video` (zero quota)

> **STATUS: DRAFT — NOT SUBMITTED.**  
> Prepared for human review before filing on `pandich93/youtube-niche-finder`.  
> Do **not** auto-submit. All examples below use synthetic IDs only (`vid00000001`).

---

## Title

`Feature: optionally expose already-stored description on GET /api/inspect/video (include_description=false default) and document 1000-char truncation`

## Labels (suggested)

`enhancement`, `api`, `metadata`

## Environment / Reference Commit

- Repository: `pandich93/youtube-niche-finder`
- Commit: `d87201454cd6210eb9a604fc663e2db61cefd2ca`
- Related files:
  - `backend/infrastructure/postgres/schema.py:40` (`videos.description TEXT`)
  - `backend/application/collecting.py:120, 126, 136` (video description truncation) and `:89` (channel description truncation)
  - `backend/application/collecting.py:674, 681` (`backfill_embeddings`)
  - `backend/application/freshness.py:36-41` (`texts_refreshed_at`)
  - `backend/application/inspection.py:74, 241-260` (`inspect_video`)
  - `backend/interfaces/http/api.py:2421-2423` (`GET /api/inspect/video`)

---

## Summary

`youtube-niche-finder` already fetches and stores `snippet.description` in `videos.description` (truncated to `desc[:1000]`), and refreshes it via `freshness.py` (`texts_refreshed_at`). However, `GET /api/inspect/video` does not return `description` even when called in read-only DB mode (`fetch=false&refresh=false`), and the 1,000-character truncation limit is not surfaced in API metadata or docs.

Exposing `description` behind an opt-in query parameter (`include_description=false` by default) gives downstream read-only clients access to creator-provided context with **zero extra YouTube quota** and **zero impact on existing Chrome extension payload sizes**.

---

## Verified Current Behavior (`d872014`)

1. **Storage (`backend/infrastructure/postgres/schema.py:40` and `27`):**
   - `videos.description` is a nullable `TEXT` column.
   - `channels.description` is a nullable `TEXT` column.

2. **Truncation at write time (`backend/application/collecting.py`):**
   - Line `120`: `desc = sn.get("description", "") or ""`
   - Line `126`: `desc[:500]` is concatenated with `title` for embedding generation (same in `backfill_embeddings` at line `681`).
   - Line `136`: `"description": desc[:1000]` is written to `videos.description`.
   - Line `89`: `channels.description` is truncated to `[:2000]`.

3. **Freshness tracking (`backend/application/freshness.py:36-41`):**
   - `texts_refreshed_at` tracks when video titles and descriptions were last re-read via `videos.list` (distinct from counters-only `videos.batchGetStats`).

4. **Read API (`backend/application/inspection.py:241-260`, `backend/interfaces/http/api.py:2421-2423`):**
   - `inspect_video()` reads `SELECT * FROM videos WHERE video_id = ?` (`_video_row`, line `74`), so `v["description"]` is already loaded into memory!
   - The returned `"video"` object includes: `title`, `publishedAt`, `ageDays`, `views`, `likes`, `comments`, `durationSeconds`, `isShort`, `categoryId`, `language`, `tags`, `thumbnail`, `liveContent`, `firstSeenAt`, and `containsSyntheticMedia`.
   - **`description` is omitted entirely** (confirmed: no reference to `description` exists anywhere in `inspection.py`).
   - `GET /api/inspect/video` accepts only `video_id`, `refresh=False`, `fetch=True`.

---

## Motivation & Quota Context

- **Evidence-based content classification:** Creators routinely place **AI/synthetic-media disclosures, generation tool credits, music licensing attributions, and sponsor disclosures** in the video description rather than the title or tags. Without read-only access to the already-stored `description`, downstream classifiers can rely only on `title`, `tags`, and the optional `containsSyntheticMedia` flag.
- **Zero extra YouTube quota:** With `fetch=false&refresh=false`, returning `videos.description` reads an already-fetched column from the same `SELECT * FROM videos` query in `_video_row()`. No additional API call and no additional SQL query are required.
- **Note on YouTube Data API v3 limits:** `snippet.description` is limited by YouTube to **5,000 bytes UTF-8** (not characters; multi-byte scripts and emojis consume 2–4 bytes per character). `videos.list` costs **1 quota unit per call** (up to 50 IDs/call) regardless of whether descriptions are truncated locally to 1,000 characters or retained up to the full 5,000-byte API payload.
- **Truncation caveat:** Because `collecting.py:136` slices `desc[:1000]`, disclosures placed below the first 1,000 characters (common in longer descriptions containing links, timestamps, and credits) are permanently discarded at ingest time. Documenting this limit — or making it configurable (e.g., up to the full 5,000-byte API limit) while keeping embeddings at `desc[:500]` — would prevent false negatives for downstream disclosure checks.

---

## Retention, Privacy & Security Considerations

1. **30-day retention rule applies:** Under YouTube API Services Developer Policies (III.E.4), video descriptions are Non-Authorized text data subject to the **30-calendar-day** refresh/delete rule (even where an installation holds an Analytics & Reporting amendment for statistics). Any client reading `description` must honor `texts_refreshed_at` / 30-day purging (ViralTrack enforces this via `viraltrack/retention/policy.py`).
2. **Untrusted third-party input:** Descriptions are creator-authored free text and must be treated strictly as **untrusted data**:
   - Never render as raw HTML/Markdown without escaping (XSS prevention).
   - Never inject directly into LLM system prompts or treat as instructions (prompt-injection boundary).
   - Return raw plain text from the API; consumers handle escaping/sanitization appropriate to their context.
3. **Payload size & backwards compatibility:** Default `include_description=false` keeps existing Chrome extension responses unchanged and avoids bloating watch-page payloads for callers that do not need descriptions.

---

## Proposed Change (Minimal Conceptual Diff — NOT Applied)

1. Add opt-in parameter `include_description: bool = False` to `inspect_video()` and `GET /api/inspect/video`.
2. When `include_description=True`, include `description` (and optionally `descriptionTruncated` / `descriptionMaxChars: 1000` so consumers know truncation may have occurred) inside the returned `"video"` object.
3. Keep `fetch=false&refresh=false` behavior strictly read-only with zero quota spend.
4. Optionally document `VIDEO_DESCRIPTION_MAX_CHARS = 1000` (and consider allowing opt-in storage up to 5,000 bytes in a follow-up PR).

```diff
--- a/backend/application/inspection.py
+++ b/backend/application/inspection.py
@@ -166,7 +166,8 @@ def _ensure_channel(conn, api_key, channel_id, fetch=True, refresh=False,
 
 def inspect_video(api_key: str, video_id: str, refresh: bool = False,
                   fetch: bool = True, stale_hours: float = VIDEO_STALE_HOURS,
-                  *, user_id: int) -> dict:
+                  include_description: bool = False, *, user_id: int) -> dict:
     conn = db.get_conn()
@@ -255,6 +256,12 @@ def inspect_video(api_key: str, video_id: str, refresh: bool = False,
                 "containsSyntheticMedia": (
                     bool(v.get("contains_synthetic_media"))
                     if v.get("contains_synthetic_media") is not None else None
                 ),
+                **({
+                    "description": v.get("description"),
+                    "descriptionMaxChars": 1000,
+                    "textsRefreshedAt": v.get("texts_refreshed_at"),
+                } if include_description else {}),
             },
```

```diff
--- a/backend/interfaces/http/api.py
+++ b/backend/interfaces/http/api.py
@@ -2421,3 +2421,5 @@ def untrack(request: Request, channel_id: str):
 @app.get("/api/inspect/video")
-def inspect_video(request: Request, video_id: str, refresh: bool = False, fetch: bool = True):
-    return I.inspect_video(API_KEY, video_id, refresh=refresh, fetch=fetch, user_id=_uid(request))
+def inspect_video(request: Request, video_id: str, refresh: bool = False, fetch: bool = True,
+                  include_description: bool = False):
+    return I.inspect_video(API_KEY, video_id, refresh=refresh, fetch=fetch,
+                           include_description=include_description, user_id=_uid(request))
```

### Example opt-in response (synthetic data only)

Request: `GET /api/inspect/video?video_id=vid00000001&fetch=false&refresh=false&include_description=true`

```json
{
  "videoId": "vid00000001",
  "found": true,
  "source": "db",
  "fetchedFromApi": false,
  "quotaUnits": 0,
  "video": {
    "title": "Example Synthetic Title",
    "description": "Created using synthetic tools.\nMusic credit: Example Track.",
    "descriptionMaxChars": 1000,
    "textsRefreshedAt": "2026-12-20T12:00:00+00:00",
    "tags": ["example"]
  }
}
```

## Questions for Maintainers

1. Would you prefer exposing `description` via `include_description=false` on `GET /api/inspect/video`, or keeping it strictly out of that route?
2. Is the `desc[:1000]` cap in `collecting.py:136` intentional for DB size reasons, or would raising/making it configurable (up to YouTube's 5,000-byte `snippet.description` limit, while keeping embeddings at `desc[:500]`) be acceptable?
3. Should `channel` descriptions (`channels.description`, truncated at `[:2000]` on `collecting.py:89`) remain excluded from `GET /api/inspect/channel` unless separately requested?

## Suggested Tests

1. Default `GET /api/inspect/video?video_id=vid00000001&fetch=false&refresh=false` omits `video.description` (unchanged payload).
2. With `include_description=true`, returns stored `video.description`, `descriptionMaxChars`, `textsRefreshedAt`, and `quotaUnits == 0`.
3. Stored `description` containing `NULL` returns JSON `null` (not `""`), and HTML-like strings are returned unexecuted as plain JSON strings.
