# Live validation proposal 2: corpus sharing, the rate-limit pause and opportunity dimensions

**Status: NOT AUTHORIZED.** This proposal needs owner approval. Nothing in it has run.

## What changed and needs real-data checking

1. **Shared corpus load** (`viraltrack/api/ai.py`, `CorpusCache`).
   - One load per platform and period, shared for 60 s.
   - Concurrent requests wait for the load already in progress.
   - Offline tests cover it.
2. **Rate-limit pause.**
   - After a 429 from the data source, AI requests fail at once with the remaining `Retry-After`.
   - They do not ask the data source again until that time has passed.
   - Offline tests cover it.
3. **Opportunity dimensions** (`viraltrack/intelligence/assessment.py`, method `opportunity-dimensions/1.0.0`).
   - The dimensions are momentum, freshness, competition, evidence confidence and reproducibility.
4. **Web.**
   - One sidebar navigation.
   - A compact rate-limit banner with a countdown.
   - An assessment grid on each opportunity card.

## Origin of the 429 seen on `/ai/video`

The investigation used logs and code only.

- The 429 came from the foundation's own per-IP limiter on `/api/*` (600 requests per minute).
- ViralTrack tripped it: each AI view loaded the corpus separately, with up to 500 `/api/inspect/video?fetch=false` reads.
- Three or four concurrent views sent 624 reads in about 12 s.
- No YouTube call was involved and no quota was used.

## Proposed checks (no YouTube quota)

The checks below read only the existing `vt_real` database through the local foundation, with `fetch=false`.

| # | Check | Pass condition |
|---|---|---|
| 1 | Open `/ai/video` with a cold cache and watch the foundation log | at most 1 `/api/viral` read and at most 500 inspect reads in the first minute; no 429 |
| 2 | Switch quickly between Overview, Browse, Video and Opportunities within 60 s | no new `/api/viral` reads |
| 3 | Review the dimensions of each of the 4 current opportunities by hand | every level matches the rule in `OPPORTUNITY_ASSESSMENT.md`; no score is shown |
| 4 | Restricted-key scan of every `/api/v1/ai/*` route | clean |

## Not proposed

- New YouTube collection. Any collection needs a separate budget approval, as in `LIVE_VALIDATION_PLAN.md`.
- Running the foundation worker.
- Production.
