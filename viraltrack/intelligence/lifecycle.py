"""Pure, deterministic, explainable opportunity lifecycle classification.

Assigns a cluster of collected items to one lifecycle stage using explicit rules over item counts,
distinct creator counts, publication timestamps, freshness, evidence confidence, and (when present)
verified historical raw-view deltas. Reports exact signals used and known limitations without any
composite rating, prediction, or restricted metric.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

LIFECYCLE_METHOD_VERSION = "opportunity-lifecycle/1.0.0"

# Minimum collected items required before attempting lifecycle placement.
MIN_LIFECYCLE_ITEMS = 3
# Upper bounds for a compact, newly appearing cluster to be treated as emerging.
EMERGING_MAX_ITEMS = 7
EMERGING_MAX_CREATORS = 5
# Thresholds for a broad, sustained cluster to be treated as established even if earliest <= 21d.
ESTABLISHED_MIN_ITEMS = 10
ESTABLISHED_MIN_CREATORS = 4
ESTABLISHED_MIN_SPAN_DAYS = 14.0
# Publication-age cutoffs (in days relative to evaluation time `now`).
RECENT_CUTOFF_DAYS = 21.0
FRESH_CUTOFF_DAYS = 7.0
# Minimum eligible items with verified historical deltas to classify cooling from observations.
MIN_OBSERVED_DECLINE_ITEMS = 3

_CORPUS_WINDOW_LIMITATION = (
    "Only the examined corpus window is visible; activity outside this window is not observed."
)
_NO_HISTORY_LIMITATION = (
    "No repeated historical view observations are available; stage reflects publication timing and "
    "cluster breadth only."
)
_RECENCY_ONLY_COOLING_LIMITATION = (
    "Based on publication recency only (no new items inside the last 21 days); insufficient historical "
    "observations do not prove declining view interest."
)
_AUDIT_ADJUSTMENT_LIMITATION = (
    "Negative deltas can reflect platform audit adjustments rather than reduced viewer interest."
)
_SMALL_SAMPLE_LIMITATION = (
    "Early clusters with few items or creators may reflect brief sampling rather than sustained activity."
)


class LifecycleStage(str, Enum):
    EMERGING = "emerging"
    DEVELOPING = "developing"
    ESTABLISHED = "established"
    COOLING = "cooling"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


@dataclass(frozen=True)
class LifecycleAssessment:
    """Explainable lifecycle stage assignment with provenance and limitations."""

    stage: LifecycleStage
    reason: str
    method_version: str = LIFECYCLE_METHOD_VERSION
    signals_used: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage.value,
            "reason": self.reason,
            "method_version": self.method_version,
            "signals_used": list(self.signals_used),
            "limitations": list(self.limitations),
        }


def _require_utc(dt: datetime, name: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware UTC datetime")
    return dt.astimezone(timezone.utc)


def classify_lifecycle(
    *,
    item_count: int,
    distinct_creators: int,
    freshness_level: str,
    earliest_published_at: datetime | None,
    newest_published_at: datetime | None,
    now: datetime,
    momentum_level: str = "not_enough_data",
    median_views_delta: float | None = None,
    negative_delta_count: int = 0,
    eligible_momentum_items: int = 0,
    evidence_confidence_level: str = "low",
) -> LifecycleAssessment:
    """Classify an opportunity cluster into a deterministic lifecycle stage.

    Precedence:
    1. ``insufficient_evidence`` — too few items, missing newest publication timestamp, or unknown
       freshness paired with low evidence confidence.
    2. ``cooling`` — verified observed decline across enough items, or no newly published items
       within the last 21 days.
    3. ``established`` — earliest item older than 21 days (with recent activity), or broad cluster
       (>= 10 items, >= 4 creators, >= 14-day publication span).
    4. ``emerging`` — fresh cluster (<= 7 days) with at most 7 items and 5 distinct creators.
    5. ``developing`` — remaining active clusters within the 21-day recency window.
    """
    now_utc = _require_utc(now, "now")
    earliest_utc = (
        _require_utc(earliest_published_at, "earliest_published_at")
        if earliest_published_at is not None
        else None
    )
    newest_utc = (
        _require_utc(newest_published_at, "newest_published_at")
        if newest_published_at is not None
        else None
    )

    # 1. Insufficient evidence
    missing_reasons: list[str] = []
    missing_signals: list[str] = []
    if item_count < MIN_LIFECYCLE_ITEMS:
        missing_reasons.append(
            f"only {item_count} collected items (at least {MIN_LIFECYCLE_ITEMS} required)"
        )
        missing_signals.append(f"item_count={item_count}")
    if newest_utc is None:
        missing_reasons.append("newest publication timestamp is missing")
        missing_signals.append("newest_published_at=missing")
    if freshness_level == "unknown" and evidence_confidence_level == "low":
        missing_reasons.append("freshness is unknown and evidence confidence is low")
        missing_signals.append("freshness_level=unknown")
        missing_signals.append(f"evidence_confidence_level={evidence_confidence_level}")

    if missing_reasons:
        return LifecycleAssessment(
            stage=LifecycleStage.INSUFFICIENT_EVIDENCE,
            reason="Cannot place lifecycle stage: " + "; ".join(missing_reasons) + ".",
            signals_used=tuple(missing_signals),
            limitations=(_CORPUS_WINDOW_LIMITATION,),
        )

    assert newest_utc is not None
    newest_age_days = max(0.0, (now_utc - newest_utc).total_seconds() / 86400.0)
    span_days = (
        max(0.0, (newest_utc - earliest_utc).total_seconds() / 86400.0)
        if earliest_utc is not None
        else 0.0
    )

    base_signals = [
        f"item_count={item_count}",
        f"distinct_creators={distinct_creators}",
        f"freshness_level={freshness_level}",
        f"newest_age_days={newest_age_days:.1f}",
        f"span_days={span_days:.1f}",
        f"momentum_level={momentum_level}",
        f"evidence_confidence_level={evidence_confidence_level}",
    ]

    # 2. Cooling (Case A: verified negative deltas; Case B: publication recency gap)
    has_observed_decline = (
        momentum_level == "observed_delta"
        and eligible_momentum_items >= MIN_OBSERVED_DECLINE_ITEMS
        and (
            (median_views_delta is not None and median_views_delta < 0)
            or (negative_delta_count * 2 > eligible_momentum_items)
        )
    )
    has_recency_gap = newest_age_days > RECENT_CUTOFF_DAYS

    if has_observed_decline or has_recency_gap:
        signals = list(base_signals)
        reasons: list[str] = []
        limitations: list[str] = []

        if has_observed_decline:
            signals.append(f"eligible_momentum_items={eligible_momentum_items}")
            signals.append(f"negative_delta_count={negative_delta_count}")
            if median_views_delta is not None:
                signals.append(f"median_views_delta={median_views_delta:.1f}")
            detail_parts: list[str] = []
            if median_views_delta is not None and median_views_delta < 0:
                detail_parts.append(f"median observed view delta is negative ({median_views_delta:.1f})")
            if negative_delta_count * 2 > eligible_momentum_items:
                detail_parts.append(
                    f"{negative_delta_count} of {eligible_momentum_items} tracked items show negative view deltas"
                )
            reasons.append("observed historical view decline (" + "; ".join(detail_parts) + ")")
            limitations.append(_AUDIT_ADJUSTMENT_LIMITATION)

        if has_recency_gap:
            reasons.append(
                f"no newly published items in the last {int(RECENT_CUTOFF_DAYS)} days "
                f"(newest item is {newest_age_days:.1f} days old)"
            )
            if momentum_level != "observed_delta":
                limitations.append(_RECENCY_ONLY_COOLING_LIMITATION)

        limitations.append(_CORPUS_WINDOW_LIMITATION)
        return LifecycleAssessment(
            stage=LifecycleStage.COOLING,
            reason="Classified as cooling due to " + " and ".join(reasons) + ".",
            signals_used=tuple(signals),
            limitations=tuple(limitations),
        )

    # 3. Established
    is_broad_sustained = (
        item_count >= ESTABLISHED_MIN_ITEMS
        and distinct_creators >= ESTABLISHED_MIN_CREATORS
        and span_days >= ESTABLISHED_MIN_SPAN_DAYS
    )
    if freshness_level == "established" or is_broad_sustained:
        if freshness_level == "established" and is_broad_sustained:
            why = (
                f"earliest items exceed {int(RECENT_CUTOFF_DAYS)} days with continued recent publishing "
                f"({newest_age_days:.1f} days old), and breadth spans {item_count} items across "
                f"{distinct_creators} creators over {span_days:.1f} days"
            )
        elif freshness_level == "established":
            why = (
                f"earliest items exceed {int(RECENT_CUTOFF_DAYS)} days while the newest item is "
                f"{newest_age_days:.1f} days old"
            )
        else:
            why = (
                f"cluster spans {item_count} items across {distinct_creators} creators over "
                f"{span_days:.1f} days (thresholds: {ESTABLISHED_MIN_ITEMS}+ items, "
                f"{ESTABLISHED_MIN_CREATORS}+ creators, {int(ESTABLISHED_MIN_SPAN_DAYS)}+ days)"
            )
        limitations = []
        if momentum_level != "observed_delta":
            limitations.append(_NO_HISTORY_LIMITATION)
        limitations.append(_CORPUS_WINDOW_LIMITATION)
        return LifecycleAssessment(
            stage=LifecycleStage.ESTABLISHED,
            reason=f"Classified as established: {why}.",
            signals_used=tuple(base_signals),
            limitations=tuple(limitations),
        )

    # 4. Emerging
    is_fresh_window = freshness_level == "fresh" or (
        newest_age_days <= FRESH_CUTOFF_DAYS and span_days <= FRESH_CUTOFF_DAYS
    )
    if is_fresh_window and item_count <= EMERGING_MAX_ITEMS and distinct_creators <= EMERGING_MAX_CREATORS:
        limitations = [_SMALL_SAMPLE_LIMITATION]
        if momentum_level != "observed_delta":
            limitations.append(_NO_HISTORY_LIMITATION)
        limitations.append(_CORPUS_WINDOW_LIMITATION)
        return LifecycleAssessment(
            stage=LifecycleStage.EMERGING,
            reason=(
                f"Classified as emerging: active within the last {int(FRESH_CUTOFF_DAYS)} days with a "
                f"compact footprint ({item_count} items, {distinct_creators} creators, "
                f"{span_days:.1f}-day span)."
            ),
            signals_used=tuple(base_signals),
            limitations=tuple(limitations),
        )

    # 5. Developing
    limitations = []
    if momentum_level != "observed_delta":
        limitations.append(_NO_HISTORY_LIMITATION)
    limitations.append(_CORPUS_WINDOW_LIMITATION)
    return LifecycleAssessment(
        stage=LifecycleStage.DEVELOPING,
        reason=(
            f"Classified as developing: active within the last {int(RECENT_CUTOFF_DAYS)} days "
            f"(newest item {newest_age_days:.1f} days old) with {item_count} items from "
            f"{distinct_creators} creators over {span_days:.1f} days, outside emerging and "
            "established thresholds."
        ),
        signals_used=tuple(base_signals),
        limitations=tuple(limitations),
    )
