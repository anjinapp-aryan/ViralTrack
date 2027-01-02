# Live validation proposal 2: corpus sharing, the rate-limit pause and opportunity dimensions

**Status: NOT AUTHORIZED.** This proposal needs owner approval. Nothing in it has run.

Revision 2, 2026-12-26. Revision 1 proposed four checks against `vt_real` and called them read-only. A review of the
foundation's code at `d872014` showed that starting the foundation writes to the database, and the data has probably
passed its 30-day limit. This revision moves three checks to synthetic data and separates the fourth.

## What needs checking

1. **Shared corpus load** (`viraltrack/api/ai.py`, `CorpusCache`): one load per platform and period, shared for 60 s.
2. **Rate-limit pause**: after a 429 from the data source, AI requests fail at once with the remaining `Retry-After`.
3. **Opportunity dimensions** (`viraltrack/intelligence/assessment.py`, `opportunity-dimensions/1.0.0`).
4. **Web**: a compact rate-limit banner with a countdown, and an assessment grid on each opportunity card.

Offline tests cover all four. The open question is how they behave against the running foundation.

The 429 that led to this work came from the foundation's own limiter (600 requests per minute on `/api/*`). Several
AI views each loaded the corpus separately. No YouTube call was involved.

## What revision 1 would have touched

**Target.** The local PostgreSQL 16 database `vt_real`, through the foundation on `127.0.0.1`. Not Neon and not
production. Revision 1 did not state the schema, port or start command.

### Writes when the foundation starts

The foundation calls `db.init_db()` and `C.seed_fallback()` when `interfaces/http/api.py` is imported (lines 104-105),
so these happen before any request:

| Operation | Effect on an existing database |
|---|---|
| `CREATE SCHEMA`, `CREATE TABLE` and `CREATE INDEX`, all `IF NOT EXISTS`; `ALTER TABLE ... ADD COLUMN` for missing columns | None if the schema is current |
| `CREATE EXTENSION IF NOT EXISTS vector`, vector columns and indexes | None if present |
| Copy of older embeddings into `videos.embedding_v` | Updates rows that lack the vector copy |
| `meta.schema_version` upsert | Always writes one row |
| `users` (local user), `plans` (base plan), `event_reads`, `events.channel_id` | Inserts or fills only what is missing |
| `admin_actions` copied to `audit_log`, then dropped | Only if that old table exists |
| Row-level security: signing key, policies, a database **role**, grants and default privileges | Creates only what is missing. The role belongs to the whole server, not to one database |
| `video_categories` upsert of the built-in names | **Always** writes, and sets `updated_at` to now, which restarts the retention clock of those rows |

`get_conn()` also issues `CREATE SCHEMA IF NOT EXISTS` for every connection it hands out. A read-only database login is
therefore expected to fail rather than make the check safe. This was read from the code, not tested.

### Reads for each ViralTrack request

| Foundation route | Tables and columns read |
|---|---|
| `GET /api/viral` (once per corpus load) | `videos`: `video_id`, `channel_id`, `title`, `tags`, `published_at`, `first_seen_at`, `view_count`, `like_count`, `comment_count`, `duration_seconds`, `thumbnail`, `category_id`, `region`, `default_language`, `is_short`, `contains_synthetic_media`. `channels`: `title`, `custom_url`, `subscriber_count`, `video_count`, `view_count`, `country`. Then `videos` again for channel baselines, `video_stats_history` (`video_id`, `captured_at`, `view_count`), `video_categories.title` |
| `GET /api/inspect/video` with `fetch=false&refresh=false` (up to 500 per corpus load) | **All columns** of one `videos` row and one `channels` row, including the description and embeddings. Also `videos` (previous view counts of the channel, stored count and dates), `video_stats_history`, `tracked_channels` |
| `GET /api/niches` | All columns of `niches`, and a count from `video_niches` |
| `GET /api/niches/{slug}/videos` (once per collected market) | As `/api/viral`, joined to `video_niches` |
| Any `/api/*` route | May read `user_prefs.locale`, `meta` (the maturity curve) and the row-level security key |

All of these are `SELECT` statements. With `fetch=false&refresh=false` the inspect route does not call YouTube and
stores nothing. The routes return restricted values such as outlier scores; ViralTrack discards them.

### Does the 30-day rule apply?

Yes. The rows are YouTube titles, tags, descriptions, names and statistics collected on 2026-11-25, so the limit passed
on 2026-12-25 unless they were refreshed. Reading them to validate a feature does not refresh them. See
`RETENTION_COMPLIANCE_REPORT.md`.

### Was real data needed?

Not for checks 1, 2 and 4: they measure request counts, caching and response keys. Check 3 compares levels with
written rules, which synthetic groups can also do. Only one question needs real data: whether the levels look sensible
for real opportunities.

## Revised proposal

### Part A: synthetic data (recommended)

| Item | Value |
|---|---|
| Database | A new empty local database `vt_synth`, created for this and dropped afterwards. Never `vt_real` |
| Server | A throwaway PostgreSQL 16 instance or container, because the foundation can create a server-wide role |
| Data | At least 600 invented videos, so the 500-item limit is reached, with invented AI titles, tags, countries and `vt-market-*` niches. The foundation's `backend/tests/seed_demo.py` creates about 200 videos and few AI titles, so a small extra script is needed |
| Foundation | Unmodified at `d872014`, API only, `YOUTUBE_API_KEY` empty, `LLM_PROVIDER=none`, no worker |
| ViralTrack | Collection disabled, data origin `test` |
| Quota | 0 units. Without a key the foundation cannot call YouTube |

| # | Check | Pass condition |
|---|---|---|
| A1 | Open `/ai/video` with a cold cache and count requests in the foundation log | 1 `/api/viral`, at most 500 inspect reads, 1 `/api/niches`, 1 read per market; no 429 |
| A2 | Switch between Overview, Browse, Video and Opportunities within 60 s, with the same date range | no new `/api/viral` read |
| A3 | Set `RATE_LIMIT_PER_MINUTE` low, cause a 429, and reload | the banner counts down; no further read until the time has passed |
| A4 | Compare every opportunity level with the rule in `OPPORTUNITY_ASSESSMENT.md` | all match; no score is shown |
| A5 | Restricted-key scan of every `/api/v1/ai/*` route, including the new `worldwide` object | clean |

### Part B: real data (not recommended now)

Whether the levels and music rules 1.1.0 look sensible on real videos can only be judged on current real data.
`vt_real` is not suitable, because applying the retention job would probably leave it empty. Part B would need:

1. an owner decision on `vt_real` (retention run or drop);
2. a new collection into a fresh database, with its own quota budget and approval, as in `LIVE_VALIDATION_PLAN.md`;
3. review results recorded as counts only, with no titles, ids or tags;
4. the database dropped, or the retention job run, within 30 days of the collection.

## Not proposed

- Any access to `vt_real`, Neon or production.
- Running the foundation worker.
- New YouTube collection. Part B describes what it would need and does not request it.

## Approval needed

Part A alone is requested. Part B is recorded for a later decision.
