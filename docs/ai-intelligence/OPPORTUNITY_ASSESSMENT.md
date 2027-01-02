# Opportunity assessment: method `opportunity-dimensions/1.0.0`

Code: `viraltrack/intelligence/assessment.py`. API: `assessment` on each item of `GET /api/v1/ai/opportunities`.

Each opportunity is a group of collected AI items that share a category, a format, a language and a country
(see `opportunities.py`). The group is assessed on five dimensions. **The dimensions are reported separately
and are never combined into a score.** None of them predicts performance, and none promises results.

## Inputs

The inputs are:

- publication time
- item count
- creator id
- the AI classification (status and confidence)
- category and format
- known length

No restricted metric is read. Views are not used by the assessment. Views still order the evidence list, as
before.

## Dimensions

| Dimension | Levels | Rule | Limitation |
|---|---|---|---|
| Momentum | `not_enough_data` | Always this level. Momentum needs repeated measurements of the same videos over time. The data source has no per-video snapshot history for this corpus. | Momentum becomes possible only if a policy-compliant snapshot source is approved. Nothing is estimated in its place. |
| Freshness | `fresh`, `recent`, `established`, `unknown` | Based on the age of the earliest supporting item's publication. `fresh` is 7 days or less. `recent` is 21 days or less. Anything older is `established`. `unknown` means no item has a date. | Only the examined window (the `period`) is visible, so the pattern may have started earlier. |
| Competition | `low`, `moderate`, `high` | `high` means 15 or more items, or 10 or more distinct creators. `moderate` means 6 or more items, or 4 or more creators. Anything less is `low`. Also reported: the count of examined items with the same category and format. | Covers the collected corpus only. It is not market saturation. |
| Evidence confidence | `low`, `medium`, `high` | `high` needs 10 or more items, 80% or more strong AI evidence, and 3 or more creators. It is `low` with fewer than 5 items, under 50% strong evidence, or fewer than 2 creators. Anything else is `medium`. Strong evidence is CONFIRMED_AI, or LIKELY_AI with medium or high confidence. | It depends on the classifier (`ai-content-rules/1.1.0`) and on the corpus limit of 500. |
| Reproducibility | `owner_assessment_required` | The owner decides, because ViralTrack does not know our tools, skills or budget. A rule-based `production_difficulty` (lower, moderate or higher, by category and format) and the tool types involved are given as input to that decision. | The difficulty is a heuristic, not a measurement. |

## Why there is no composite score

A composite would need documented weights, a validation against outcomes, and inputs that comply with the
ViralTrack data policy. The dimensions are not validated yet, so a composite would look more precise than
the evidence allows. Any proposal for a composite must update this file first and be approved by the owner.

## Thresholds

The thresholds are constants at the top of `assessment.py`. Changing one is a method change: bump
`METHOD_VERSION` and update this table.
