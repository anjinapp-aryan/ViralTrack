# Momentum Methodology & Opportunity Radar Architecture

Date: 2027-01-02 · Method drafts: `momentum-rules/0.1.0` (proposed), `opportunity-dimensions/1.1.0` (proposed evolution of `1.0.0`) · Status: **Design only — no composite score, no live implementation.**

---

## Part 1: Transparent Momentum Methodology (`momentum-rules/0.1.0`)

### 1.1 Core Principle

**Momentum measures observed change in a single permitted raw metric (`views`) between real, verified observation timestamps.**

- Momentum is **never** inferred from a single view count.
- Momentum is **never** inferred from `published_at` or video age alone.
- Momentum **never** uses `engagement_rate`, `outlier_score`, `viral_score`, `acceleration`, `views_per_follower`, `projected_30d_views`, `estimated_rpm`, or upstream `vph24h`/`viewsGained24h`.
- When observation history is insufficient or invalid, momentum **must return `NOT_ENOUGH_DATA` (`not_enough_data`)** with the exact reason.

### 1.2 Permitted Input & Pre-filtering

Input: an ordered list of `ObservationPoint` records for a single `(platform, content_id)` where `metric_name == "views"`, `kind == RAW`, `exposure == ALLOWED`, and `origin` matches the request (never mix `demo`, `test`, and `real_provider_data`).

Before calculating any delta, apply deterministic cleaning and **record every count dropped**:

1. **Retention expiry filter:** Drop points with `observed_at < now - retention_window` (default 30 days). Count as `expired_excluded`.
2. **Timestamp validation:** Drop points with `observed_at is None`, naive timezone, or `observed_at > now + 5 min` (clock skew guard). Count as `ambiguous_timestamps_excluded`.
3. **2026-08-24 upstream view-count definition break:** Consistent with `upstream` `domain/metrics.py:300` (`VIEW_COUNT_CHANGE_AT = 2026-08-24T00:00:00Z`), **do not mix observations from before and after this boundary in the same delta**. Keep only the post-cutoff segment when any post-cutoff observation exists; record `definition_break_dropped`.
4. **Missing values (`None`):** Never convert `None` to `0`. Drop points with `value is None` from delta endpoints and record `missing_metric_excluded`.
5. **Duplicate / near-duplicate observations:**
   - Exact same `observed_at`: keep one only if values agree; if values disagree for the exact same timestamp, mark the timestamp as conflicting and exclude it (`conflicting_duplicates_excluded`).
   - Near-duplicate burst (`Δt < MIN_PAIR_INTERVAL_HOURS = 1.0 h`): collapse consecutive points inside a 1-hour bucket to the **latest** valid point in the bucket so rapid manual refreshes cannot inflate observation count or produce noisy spikes from batch jitter. Record `duplicates_collapsed`.
6. **Zero-ambiguity check:** Because `youtube/niche-finder-http` coerces omitted `viewCount` to `0`, treat a sudden drop to `0` (`v_new == 0` when `v_prev > 0`) as `UNKNOWN_ZERO_AMBIGUITY` rather than a `-100%` view crash.

### 1.3 Minimum Observation Requirements (Per Video)

A video is **eligible** for a raw view-change observation only if ALL hold:

| Requirement | Proposed Default | Rationale |
|---|---|---|
| Minimum distinct valid observations | `>= 2` (after dedup) | At least one pair `(t_0, v_0)` → `(t_1, v_1)` is required |
| Minimum interval between earliest & latest valid observation | `>= 24.0 h` | Avoids batch-write jitter and intra-day timezone noise |
| Minimum consecutive-pair interval (for multi-point series) | `>= 1.0 h` | Prevents burst refreshes from masquerading as time series |
| Maximum allowed gap for "recent" momentum | `<= 14 days` since latest observation | Stale snapshot cannot represent current momentum |
| Zero ambiguity | Latest observation not `0` following positive prior | Protects against upstream omitted-`viewCount` → `0` coercion |
| Maximum single-window age | All endpoints within 30 days (retention cutoff) | Honors YouTube III.E.4 non-authorized policy |

*(For **trend/acceleration** claims — not in v1 — at least `>= 3` distinct observations spanning `>= 72 h` across two non-overlapping intervals would be required; v1 does NOT claim acceleration.)*

### 1.4 Exact Calculation (No Composite, No Smoothing, No Extrapolation)

Given cleaned observations sorted ascending by `observed_at`:
`p_0 = (t_0, v_0)` (earliest valid) and `p_k = (t_k, v_k)` (latest valid).

- **Elapsed interval (hours):** `Δh = (t_k - t_0).total_seconds() / 3600.0`
- **Elapsed interval (days):** `Δd = Δh / 24.0`
- **Raw view delta:** `Δv = v_k - v_0` (**signed!** Do NOT silently clamp negative deltas to `0`; a real downward audit adjustment by YouTube must be surfaced as `negative_delta_detected`, unless `v_k == 0` and `v_0 > 0`, which is flagged `UNKNOWN_ZERO_AMBIGUITY`.)
- **Observed average rate (views/day over observed span):**
  `r_obs = Δv / Δd` (reported strictly with `Δd` and `[t_0, t_k]`; **never** extrapolated to 30 days and **never** called `projected_30d_views`).
- **Irregular intervals:** When `k >= 2` (3+ points), compute consecutive pair rates `r_i = (v_i - v_{i-1}) / Δd_i` and report:
  - `min_pair_hours`, `max_pair_hours`, `regularity = "regular"` if `max_pair_hours / min_pair_hours <= 1.5` else `"irregular"`.
  - Never assume uniform 24h spacing (explicitly avoids upstream's `prev24 = v48 * 2 - v24` assumption).
- **Group-level aggregation (for Opportunity Radar):**
  - Only aggregate over **eligible** videos in the group.
  - Require `eligible_items >= MIN_ELIGIBLE_ITEMS = 3` **and** `eligible_items / total_items >= 0.5`.
  - Otherwise report `MOMENTUM = NOT_ENOUGH_DATA` with exact breakdown (`"1 of 5 videos have >= 2 observations spanning >= 24h"`).
  - Report **descriptive raw summaries only**: `median_views_delta`, `median_views_per_day`, `median_span_hours`, `eligible_items / total_items`, and `freshness_age_bucket`.
  - Do **NOT** assign qualitative labels like `"viral"`, `"breakout"`, or `"rapid_growth"` until owner calibrates thresholds on approved real observations.

### 1.5 Freshness and Age Effects

Raw `views_per_day` naturally decays with video age (a 2-day-old video gains views faster than a 25-day-old evergreen track):

- **Rule:** Never compare `r_obs` across videos of wildly different ages without reporting their age bucket alongside it.
- **Age buckets (from `published_at` at `t_k`, `unknown` if undated):**
  - `0–2 days` (launch window)
  - `3–7 days` (first week)
  - `8–21 days` (early tail)
  - `22–30 days` (mature window)
  - `>30 days` (evergreen; outside standard hot/full refresh)
- **Unknown `published_at`:** Still eligible for raw `Δv / Δd` if observation timestamps are valid, but age bucket is `"unknown"` (never substituted with `first_seen_at`).

### 1.6 Explicit Limitations (Must Appear in API & UI)

1. `captured_at` is the foundation's batch DB-write time, not YouTube's internal counter read time.
2. YouTube view counts update asynchronously and can occasionally adjust downward during spam audits.
3. Missing `viewCount` is coerced to `0` by upstream before ViralTrack sees it.
4. Standard retention purges snapshots after 30 days, so momentum is strictly short-window unless the Analytics & Reporting amendment is approved.
5. Observed change describes past views inside `[t_0, t_k]` only — **it does not predict future views.**

---

## Part 2: Opportunity Radar Architecture (`opportunity-dimensions/1.1.0`)

### 2.1 Mission & Non-Composite Guarantee

The Opportunity Radar helps creators spot **promising, reproducible original AI music & AI video opportunity clusters across countries and languages** — without collapsing unrelated signals into a misleading single score.

**Invariant:** The five dimensions are always computed, returned, and rendered **independently**. No composite score, weighted average, letter grade, or "opportunity rank #1" claim is produced.

**Dimension separation:**
- `creator_country` (channel-declared, unverified) and `discovery_countries` (ViralTrack regional collection markets) remain separate bases — **never merged**.
- `language_code` remains a separate dimension — **never used to infer country**.
- Audience country is unavailable from any approved source and stays explicitly absent.
- Gaming remains excluded from AI Opportunity Radar counts (with `excluded_gaming` reported).

### 2.2 The Five Independent Dimensions

| # | Dimension | Permitted Inputs ONLY | Exact Calculation / Levels | Current vs Phase 3B |
|---|---|---|---|---|
| 1 | **Momentum** | Raw `views` `ObservationPoint`s (`t`, `v`), `published_at` (for age bucket) | Phase 3A/current: always `not_enough_data`. Phase 3B (when `CONTENT_HISTORY` enabled): `observed_delta` with `eligible_items`, `total_items`, `median_views_delta`, `median_views_per_day`, `median_span_hours`, `regularity`, `age_buckets`, or `not_enough_data` if `<3` eligible or `<50%` coverage | `not_enough_data` today → descriptive observed delta in 3B (no prediction labels until calibrated) |
| 2 | **Freshness** | `published_at` of group members, `now` (UTC), examined `period` | Age of earliest supporting item: `<= 7d` → `fresh`; `<= 21d` → `recent`; `> 21d` → `established`; no dated items → `unknown`. Also reports `newest_published_at` and `period` truncation note | Already implemented (`assessment.py:94-116`) |
| 3 | **Competition** | Group item count `n`, distinct `creator_id`s `c`, count of examined items sharing `(category, format)` | `n >= 15 OR c >= 10` → `high`; `n >= 6 OR c >= 4` → `moderate`; else `low`. **Mandatory disclaimer:** *"Measured in the collected corpus only (capped at 500 examined items); does NOT measure total YouTube market saturation."* | Already implemented (`assessment.py:119-143`); Phase 3B adds `corpus_limit_reached` flag directly on competition object |
| 4 | **Reproducibility** | `category`, `format_type`, `duration_seconds`, owner-configurable tool/skill profile (future optional input) | Level stays `owner_assessment_required` (system does not know user's tools/budget). Provides rule-based heuristic `production_difficulty` (`lower` / `moderate` / `higher` / `unknown`), `difficulty_basis`, and generic `tool_requirements` | Already implemented (`assessment.py:169-185`) |
| 5 | **Evidence Confidence** | `n` (supporting items), `strong` count (`CONFIRMED_AI` or `LIKELY_AI` with medium/high confidence), `c` (distinct creators), `signals_missing` count | `n >= 10 AND strong/n >= 0.8 AND c >= 3` → `high`; `n < 5 OR strong/n < 0.5 OR c < 2` → `low`; else `medium`. Phase 3B also exposes `missing_signals_count` and `classifier_version` | Implemented (`assessment.py:153-166`); Phase 3B adds `signals_missing` visibility |

### 2.3 Radar Filtering & Sorting (Policy-Compliant)

- **Filters:** `basis` (`creator` | `discovery`), `country[]`, `language[]`, `category[]` (`AI_MUSIC_VIDEO`, `AI_MUSIC_AUDIO`, `AI_VIDEO_WITH_MUSIC`, `AI_NORMAL_VIDEO`), `format[]`, `vocal[]` & `music_style[]` (music items only, clearly flagged if unapplied), `min_items` (`2..50`, default `3`), `status[]` (default `CONFIRMED_AI`, `LIKELY_AI`).
- **Sorting (transparent, non-composite):**
  - Default: `item_count` descending, then `newest_published_at` descending, then `key` (existing behavior).
  - Optional future views: allow filtering/sorting by a **single user-chosen dimension** (e.g., `newest_published_at`, `evidence_confidence_level`, or `eligible_momentum_items` — never a blended score).
- **UI Concept (Phase 3B/4):** Radar table/card showing 5 clearly separated badges/columns with hoverable exact factor breakdowns and corpus-scope banner (`"500 most viewed collected videos examined — not the entire YouTube market"`). Zero star ratings, zero "92/100 Opportunity Score", zero shaded world-map claims of market share.

### 2.4 Data Flow

```text
GET /api/v1/ai/opportunities (+ optional observations via CONTENT_HISTORY)
  ├─ CorpusCache (60s TTL, single-flight, 429 Pause)
  ├─ discover_content(limit=500, sort="views") + get_content_signals(fetch=false) + discovery_markets()
  ├─ viraltrack.intelligence.corpus (build -> exclude Gaming -> filter)
  ├─ [Phase 3B] provider.get_content_observations(member_ids, window=30d)  (read-only, raw only)
  ├─ viraltrack.intelligence.momentum (clean -> eligibility -> descriptive delta or NOT_ENOUGH_DATA)
  ├─ viraltrack.intelligence.assessment (5 independent dimensions)
  └─ viraltrack.intelligence.opportunities (group + themes + creative brief template)
        └─ GuardedJSONResponse (blocks restricted keys/wording, extra=forbid)
```
