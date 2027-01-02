"""Response and error schemas of the ViralTrack HTTP API, version 1.

Every model forbids extra fields, so a value that is not part of this contract cannot be added to a response
by accident. Metric fields are named one by one: the contract can only carry what the metric policy allows
(raw views, likes, comments, followers and uploads; derived engagement rate and lifetime views per hour).
A value the platform did not report, or the creator hid, is `null`. It is never 0.
"""

from __future__ import annotations

from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

PlatformName = Literal["youtube", "instagram", "tiktok"]
OriginName = Literal["real_provider_data", "demo", "test"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MetricValue(_Strict):
    """One number from outside ViralTrack, with where it came from."""

    value: float | int
    kind: Literal["raw", "derived"] = Field(description="raw: returned by the platform; derived: calculated")
    source: str = Field(description="who produced the value, e.g. youtube-data-api")
    provider: str
    origin: OriginName = Field(description="real provider data, or synthetic demo or test data")
    collected_at: datetime | None = Field(
        description="when the value was read from the platform; null when the provider does not report it"
    )
    foundation_first_seen_at: datetime | None = Field(
        description="when the foundation first stored the item; not the read time of this value"
    )
    note: str | None = Field(description="formula or caveat; set for derived values")


class VideoMetrics(_Strict):
    views: MetricValue | None
    likes: MetricValue | None = Field(description="null when the creator hides likes or none was reported")
    comments: MetricValue | None


class VideoDerived(_Strict):
    engagement_rate: MetricValue | None = Field(
        description="(likes + comments) / views x 100; null when likes are hidden. Display only: not a sort"
    )
    views_per_hour_lifetime: MetricValue | None = Field(
        description="views / hours since publication; null without a valid publication date. Display only"
    )


class CreatorRef(_Strict):
    id: str
    platform: PlatformName
    name: str | None
    handle: str | None
    url: str | None
    followers: MetricValue | None = Field(description="null when hidden or not reported")
    content_count: MetricValue | None


class Video(_Strict):
    id: str
    platform: PlatformName
    url: str
    title: str | None
    thumbnail_url: str | None = Field(description="the platform's own image URL; ViralTrack stores no image")
    published_at: datetime | None
    duration_seconds: int | None
    content_type: Literal["video", "short", "unknown"]
    category: str | None
    language: str | None
    region: str | None
    creator: CreatorRef
    metrics: VideoMetrics
    derived: VideoDerived
    origin: OriginName
    retrieved_at: datetime | None = Field(description="when ViralTrack read the item from its provider")


class PageMeta(_Strict):
    platform: PlatformName
    sort: Literal["views", "published_at", "relevance"] | None = Field(
        description="the order actually applied: views or published_at when browsing; relevance for topic "
        "search (the data source ranks the collected videos by how closely they match the text); null when "
        "no single order applies"
    )
    page: int
    page_size: int
    returned: int
    has_more: bool | None = Field(description="null when it cannot be known (the 1000-item window is full)")
    total: int | None = Field(
        description="items matching the filters as the provider reports; null if unknown"
    )
    data_origin: OriginName = Field(description="what the provider's corpus contains")
    demo: bool = Field(description="true when the data is synthetic and must be labelled DEMO")
    notes: list[str] = Field(description="caveats the provider attached, e.g. dropped duplicates")


class Page(_Strict, Generic[T]):
    data: list[T]
    meta: PageMeta


class CreatorSummary(_Strict):
    creator: CreatorRef
    videos_in_result: int = Field(description="videos of this creator among the discovered videos considered")


class CreatorDetail(_Strict):
    creator: CreatorRef
    origin: OriginName
    demo: bool
    videos: None = Field(
        default=None, description="always null here; a creator's videos are listed by /creators/{id}/videos"
    )
    notes: list[str]


class Item(_Strict, Generic[T]):
    data: T


class CapabilityOut(_Strict):
    name: str
    supported: bool
    description: str


class FilterOut(_Strict):
    name: str
    type: str
    description: str
    values: list[str] | None = None
    default: str | int | None = None
    minimum: int | None = None
    maximum: int | None = None
    applies_to: list[str]


class SortOut(_Strict):
    name: str
    available: bool
    applies_to: Literal["browse", "topic_search"] = Field(
        description="browse: chosen with the sort parameter; topic_search: applied automatically to text "
        "search"
    )
    reason: str | None = None
    description: str | None = None


class MetricOut(_Strict):
    name: str
    kind: Literal["raw", "derived"]
    sortable: bool
    description: str


class PlatformOut(_Strict):
    platform: PlatformName
    available: bool
    reason: str | None
    data_origin: OriginName | None
    capabilities: list[CapabilityOut]


class CapabilitiesOut(_Strict):
    api_version: Literal["v1"]
    platforms: list[PlatformOut]
    filters: list[FilterOut]
    sorts: list[SortOut]
    metrics: list[MetricOut]
    page_size_max: int
    result_window_max: int


class CheckOut(_Strict):
    status: Literal["ok", "unavailable", "not_configured"]
    required: bool


class HealthOut(_Strict):
    status: Literal["ok", "ready", "not_ready"]
    service: Literal["viraltrack-api"]
    version: str
    checks: dict[str, CheckOut] | None = None


class ErrorDetail(_Strict):
    field: str | None
    message: str


class ErrorBody(_Strict):
    code: str
    message: str
    details: list[ErrorDetail] = []


class ErrorOut(_Strict):
    error: ErrorBody


# ---- AI content intelligence (read-only, computed at request time, nothing stored) ----

AIStatusName = Literal["CONFIRMED_AI", "LIKELY_AI", "POSSIBLY_AI", "NOT_AI", "UNKNOWN"]
CategoryName = Literal[
    "AI_MUSIC_VIDEO", "AI_MUSIC_AUDIO", "AI_VIDEO_WITH_MUSIC", "AI_NORMAL_VIDEO", "NORMAL_NON_AI", "UNKNOWN"
]
FormatName = Literal["short_form", "long_form", "live", "unknown"]
ConfidenceName = Literal["high", "medium", "low", "none"]


class AIClassificationOut(_Strict):
    status: AIStatusName
    confidence: ConfidenceName = Field(description="a label, not a probability; no calibrated model is used")
    category: CategoryName
    reason: str = Field(description="why this status, in words")
    category_reason: str
    evidence_sources: list[str] = Field(
        description="platform_disclosure, title, creator_tags, platform_category"
    )
    evidence: list[str] = Field(description="each piece of evidence found, in words")
    classifier_version: str
    classified_at: datetime


class FormatOut(_Strict):
    format_type: FormatName = Field(
        description="a ViralTrack duration tag (short_form: 1 to 180 s), not the platform's Shorts flag"
    )
    format_confidence: ConfidenceName
    reason: str
    duration_seconds: int | None


class CountryOut(_Strict):
    discovery_countries: list[str] = Field(
        description="markets of ViralTrack's own regional collections that found the item; empty when none"
    )
    discovery_source: str | None
    creator_country: str | None = Field(description="the country the creator declared on the channel")
    creator_country_source: str | None
    creator_country_confidence: ConfidenceName = Field(
        description="medium: self-declared and unverified; none: not declared"
    )
    language_code: str | None
    language_source: str | None = Field(
        description="the data source stores the declared audio or metadata language, else its own text "
        "detection, without saying which"
    )


VocalName = Literal["VOCAL", "INSTRUMENTAL", "UNKNOWN"]
MusicStyleName = Literal["DEVOTIONAL", "ROMANTIC_EMOTIONAL", "CINEMATIC", "BACKGROUND_AMBIENT"]
MusicStyleFilter = Literal[
    "DEVOTIONAL", "ROMANTIC_EMOTIONAL", "CINEMATIC", "BACKGROUND_AMBIENT", "UNSPECIFIED"
]


class MusicOut(_Strict):
    """Music subcategories of an AI music item, from explicit wording only (ai-music-rules)."""

    vocal: VocalName = Field(description="UNKNOWN when no wording says, or the wording contradicts itself")
    vocal_reason: str
    styles: list[MusicStyleName] = Field(description="empty when no style term appears; never guessed")
    style_evidence: list[str] = Field(description="the term that matched each style, and where")
    rules_version: str


class AIVideo(_Strict):
    video: Video
    classification: AIClassificationOut
    format: FormatOut
    country: CountryOut
    music: MusicOut | None = Field(description="null when the item is not AI music (not applicable)")


class Count(_Strict):
    key: str
    count: int


class CorpusMeta(_Strict):
    platform: PlatformName
    data_origin: OriginName
    demo: bool
    period: str
    candidates_examined: int = Field(description="collected items read for this answer")
    candidate_limit: int
    candidate_limit_reached: bool = Field(description="true when more items may exist than were examined")
    excluded_gaming: int = Field(description="items left out because they are Gaming content")
    signals_missing: int = Field(description="items whose stored tags and disclosure could not be read")
    collected_from: datetime | None = Field(description="earliest time the data source first stored an item")
    collected_to: datetime | None = Field(description="latest time the data source first stored an item")
    classifier_version: str
    notes: list[str]


class AIPageMeta(CorpusMeta):
    sort: Literal["views", "published_at"]
    page: int
    page_size: int
    returned: int
    total: int = Field(description="items matching every filter among those examined")
    has_more: bool


class AIPage(_Strict):
    data: list[AIVideo]
    meta: AIPageMeta


class AISummary(_Strict):
    meta: CorpusMeta
    matching: int = Field(description="items matching every filter")
    by_status: list[Count] = Field(description="all examined items except excluded ones, by AI status")
    by_category: list[Count]
    by_format: list[Count]
    by_confidence: list[Count]
    by_creator_country: list[Count]
    by_discovery_country: list[Count]
    by_language: list[Count]
    by_vocal: list[Count] = Field(description="matching AI music items only, by vocal presence")
    by_music_style: list[Count] = Field(
        description="matching AI music items only, by style; an item with several styles counts once in "
        "each, UNSPECIFIED = no style evidence"
    )
    recent: list[AIVideo] = Field(description="the most recently published matching items")


class CorpusBreakdown(_Strict):
    """Counts of one group of matching items. Every list counts the same `items`, never the whole corpus."""

    items: int
    by_status: list[Count]
    by_confidence: list[Count]
    by_category: list[Count]
    by_format: list[Count]
    by_language: list[Count]
    by_vocal: list[Count] = Field(description="AI music items only, by vocal presence")
    by_music_style: list[Count] = Field(
        description="AI music items only; an item with several styles counts once in each"
    )
    by_published_day: list[Count] = Field(description="ISO day, or 'unknown' when not reported")
    newest_published_at: datetime | None


class CountryRow(CorpusBreakdown):
    country: str = Field(description="ISO 3166-1 alpha-2 code, or 'unknown'")


class AICountries(_Strict):
    meta: CorpusMeta
    basis: Literal["creator", "discovery"]
    country_source: str = Field(
        description="creator_declared_channel_country (self-declared, unverified) or "
        "viraltrack_regional_collection (the market ViralTrack collected in); never inferred from language"
    )
    total_items: int = Field(
        description="matching items; with discovery markets one item may be in several rows"
    )
    worldwide: CorpusBreakdown = Field(
        description="every matching item counted once, whatever its country and whatever `country` limits"
    )
    data: list[CountryRow]


class Theme(_Strict):
    term: str
    items: int = Field(description="supporting items that use the term")


class EvidenceItem(_Strict):
    id: str
    url: str
    title: str | None
    creator_name: str | None
    published_at: datetime | None
    views: MetricValue | None
    status: AIStatusName
    category: CategoryName


class CreativeBrief(_Strict):
    opportunity_title: str
    country: str | None
    country_basis: Literal["creator", "discovery"]
    language_code: str | None
    category: CategoryName
    format_type: FormatName
    audience_hypothesis: str
    theme: str
    original_creative_angle: str
    suggested_duration: str
    hook_concept: str
    story_outline: list[str]
    music_direction: str | None
    visual_direction: str
    platform_recommendations: list[str]
    production_difficulty: DifficultyName
    tool_requirements: list[str]
    rights_checklist: list[str]
    generated_by: Literal["template"]
    note: str


MomentumStatusName = Literal["not_enough_data", "observed_delta"]
LifecycleStageName = Literal[
    "emerging", "developing", "established", "cooling", "insufficient_evidence"
]
HistoricalEvidenceLabelName = Literal[
    "strong_historical_evidence",
    "moderate_historical_evidence",
    "limited_historical_evidence",
    "insufficient_evidence",
]
OpportunitySortName = Literal[
    "evidence_and_recency",
    "newest",
    "confidence_then_items",
    "freshness_then_items",
    "momentum_coverage",
]
DifficultyName = Literal["lower", "moderate", "higher", "unknown"]
ThemeStrengthName = Literal["strong", "moderate", "weak"]
ThemeKindName = Literal["word", "phrase", "tag"]
ObservationSourceStatusName = Literal["not_requested", "unavailable", "partial", "available"]


class MomentumOut(_Strict):
    level: MomentumStatusName
    reason: str
    method_version: str = "momentum-rules/0.1.0"
    evidence_label: HistoricalEvidenceLabelName = "insufficient_evidence"
    eligible_items: int = 0
    total_items: int = 0
    coverage_ratio: float = 0.0
    median_views_delta: float | None = None
    median_views_per_day: float | None = None
    median_span_hours: float | None = None
    negative_delta_count: int = 0
    age_buckets: dict[str, int] = Field(default_factory=dict)
    caveats: list[str] = Field(default_factory=list)


class FreshnessOut(_Strict):
    level: Literal["fresh", "recent", "established", "unknown"]
    earliest_published_at: datetime | None
    newest_published_at: datetime | None
    reason: str
    median_age_days: float | None = None
    recent_share: float | None = None
    dated_items: int = 0
    undated_items: int = 0
    total_items: int = 0


class CompetitionOut(_Strict):
    level: Literal["low", "moderate", "high"]
    group_items: int
    distinct_creators: int
    similar_items: int = Field(description="examined items with the same category and format")
    reason: str
    creator_concentration: float = 0.0
    max_creator_share: float = 0.0
    corpus_limit_reached: bool = False


class EvidenceConfidenceOut(_Strict):
    level: Literal["low", "medium", "high"]
    supporting_items: int
    strong_ai_evidence: int
    distinct_creators: int
    factors: list[str]
    strong_evidence_ratio: float = 0.0
    missing_signals_count: int = 0
    unknown_country_count: int = 0
    unknown_language_count: int = 0
    undated_count: int = 0
    completeness_ratio: float = 0.0
    classifier_version: str = ""


class ReproducibilityOut(_Strict):
    level: Literal["owner_assessment_required"]
    production_difficulty: DifficultyName
    difficulty_basis: str
    tool_requirements: list[str]
    reason: str
    originality_requirements: list[str] = Field(default_factory=list)


class Assessment(_Strict):
    """Dimension-level assessment; the dimensions are never combined into a score."""

    method_version: str
    momentum: MomentumOut
    freshness: FreshnessOut
    competition: CompetitionOut
    evidence_confidence: EvidenceConfidenceOut
    reproducibility: ReproducibilityOut
    note: str


class ThemeDetailOut(_Strict):
    term: str
    items: int
    share: float
    strength: ThemeStrengthName
    kind: ThemeKindName
    sources: list[str]


class LifecycleOut(_Strict):
    stage: LifecycleStageName
    reason: str
    method_version: str
    signals_used: list[str]
    limitations: list[str]


class DateRangeOut(_Strict):
    earliest_published_at: datetime | None
    newest_published_at: datetime | None
    dated_items: int
    undated_items: int


class MusicProfileSummaryOut(_Strict):
    vocal_counts: dict[str, int]
    style_counts: dict[str, int]
    profiled_items: int


class ObservationCoverageOut(_Strict):
    requested_items: int
    series_available: int
    eligible_items: int
    missing_items: int
    failed_items: int
    truncated_items: int
    historical_evidence_label: HistoricalEvidenceLabelName
    source_status: ObservationSourceStatusName


class OpportunityExplanationOut(_Strict):
    why_opportunity: str
    supporting_evidence_summary: str
    unknowns_and_limitations: list[str]
    original_creative_directions: list[str]


class RadarSummaryOut(_Strict):
    total_opportunities: int
    total_supporting_items: int
    distinct_evidence_items: int
    distinct_creators: int
    by_lifecycle: list[Count]
    by_category: list[Count]
    by_format: list[Count]
    by_country: list[Count]
    by_language: list[Count]
    by_evidence_confidence: list[Count]
    by_freshness: list[Count]
    by_competition: list[Count]
    by_historical_evidence: list[Count]
    top_themes: list[Count]


class RadarFacetsOut(_Strict):
    lifecycles: list[str]
    categories: list[str]
    formats: list[str]
    countries: list[str]
    languages: list[str]
    themes: list[str]
    momentum_levels: list[str]
    freshness_levels: list[str]
    competition_levels: list[str]
    confidence_levels: list[str]
    evidence_labels: list[str]
    production_difficulties: list[str]


class Opportunity(_Strict):
    key: str
    category: CategoryName
    format_type: FormatName
    language_code: str | None
    country: str | None
    country_basis: Literal["creator", "discovery"]
    item_count: int = Field(description="collected items that support it; the default ordering input")
    newest_published_at: datetime | None
    themes: list[Theme]
    summary: str
    evidence: list[EvidenceItem]
    assessment: Assessment
    brief: CreativeBrief
    title: str = ""
    lifecycle: LifecycleOut | None = None
    theme_details: list[ThemeDetailOut] = Field(default_factory=list)
    music_profile_summary: MusicProfileSummaryOut | None = None
    date_range: DateRangeOut | None = None
    observation_coverage: ObservationCoverageOut | None = None
    explanation: OpportunityExplanationOut | None = None
    ranking_reason: str = ""


class AIOpportunities(_Strict):
    meta: CorpusMeta
    basis: Literal["creator", "discovery"]
    min_items: int
    data: list[Opportunity]
    sort: OpportunitySortName = "evidence_and_recency"
    page: int = 1
    page_size: int = 20
    returned: int = 0
    total: int = 0
    has_more: bool = False
    summary: RadarSummaryOut | None = None
    facets: RadarFacetsOut | None = None


class AIOpportunityFacetsResponse(_Strict):
    meta: CorpusMeta
    basis: Literal["creator", "discovery"]
    min_items: int
    summary: RadarSummaryOut
    facets: RadarFacetsOut


class AIOpportunityObservationPreview(_Strict):
    content_id: str
    momentum_status: MomentumStatusName
    reason: str
    observation_count: int
    span_hours: float | None
    views_delta: int | None
    views_per_day: float | None
    negative_delta_detected: bool
    age_bucket: str


class AIOpportunityDetail(_Strict):
    meta: CorpusMeta
    basis: Literal["creator", "discovery"]
    min_items: int
    data: Opportunity
    observation_previews: list[AIOpportunityObservationPreview] = Field(default_factory=list)
    observation_notes: list[str] = Field(default_factory=list)


# ---- Historical observations (read-only, raw permitted metrics only) ----

ObservationStatusName = Literal[
    "observed",
    "missing_metric",
    "unknown_zero_ambiguity",
    "ambiguous_timestamp",
    "expired",
    "unavailable",
]
TimestampSemanticsName = Literal["provider_write_batch_utc", "provider_read_utc", "unknown"]
RegularityName = Literal["single_pair", "regular", "irregular"]


class ObservationPointOut(_Strict):
    observed_at: datetime | None = Field(
        description="aware UTC timestamp; null when missing, malformed, or lacking timezone offset"
    )
    value: int | None = Field(description="raw permitted metric value; null when missing (never 0)")
    status: ObservationStatusName
    source: str
    retention_expires_at: datetime | None
    note: str | None


class ObservationSeriesOut(_Strict):
    content_id: str
    platform: PlatformName
    data_origin: OriginName
    demo: bool
    metric: Literal["views"]
    timestamp_semantics: TimestampSemanticsName
    retention_window_days: int
    observations: list[ObservationPointOut]
    duplicates_collapsed: int
    conflicting_duplicates_excluded: int
    missing_metric_excluded: int
    expired_excluded: int
    ambiguous_timestamps_excluded: int
    definition_break_dropped: int
    momentum_status: MomentumStatusName
    momentum_method_version: str
    momentum_reason: str
    views_delta: int | None = Field(
        description="signed raw view delta across the observed span; null when insufficient data"
    )
    views_per_day: float | None = Field(
        description="descriptive average views/day over the observed span only; never extrapolated"
    )
    span_hours: float | None
    negative_delta_detected: bool
    regularity: RegularityName | None
    age_bucket: str
    notes: list[str]


# ---- Phase 3D: Intelligence-to-Creation Bridge (read-only GET, strict extra=forbid) ----

AspectRatioName = Literal["16:9", "9:16", "1:1"]
ChecklistStatusName = Literal["pending", "confirmed", "not_applicable"]
RiskLevelName = Literal["low", "moderate", "high"]
PackageStatusName = Literal["draft", "needs_review", "validated", "invalid"]
FormatKindName = Literal[
    "music_video", "music_audio", "soundtrack_video", "story_animation", "explainer", "general_video"
]


class CreativeDirectionOut(_Strict):
    direction_id: str
    slug: str
    title: str
    core_premise: str
    audience_need: str
    intended_audience: str
    opportunity_relevance: str
    observed_patterns: list[str]
    originality_thesis: str
    format_kind: FormatKindName
    language_code: str | None
    format_type: FormatName
    tone: str
    mood: str
    genre: str
    content_objective: str
    differentiation_strategy: str
    production_complexity: DifficultyName
    required_assets: list[str]
    assumptions: list[str]
    evidence_limitations: list[str]
    is_cautious_fallback: bool
    template_version: str


class ScriptBeatOut(_Strict):
    beat_number: int
    scene_number: int
    name: str
    purpose: str
    start_second: int
    end_second: int
    duration_seconds: int


class ScriptSceneOut(_Strict):
    scene_number: int
    label: str
    purpose: str
    duration_seconds: int
    start_second: int
    end_second: int
    voiceover: str
    dialogue: str | None
    visual_action: str
    audio_music_cue: str
    transition: str
    notes: str


class ScriptPlanOut(_Strict):
    synopsis: str
    hook_concept: str
    hook_window_seconds: int
    narrative_structure: str
    beats: list[ScriptBeatOut]
    scenes: list[ScriptSceneOut]
    ending: str
    cta: str | None
    target_duration_seconds: int
    format_type: FormatName
    language_code: str | None
    language_note: str
    native_quality_verified: bool
    creator_country: str | None
    discovery_country: str | None
    originality_note: str
    template_version: str


class ArrangementSectionOut(_Strict):
    section: str
    energy: str
    description: str
    start_second: int
    end_second: int


class SceneMusicCueOut(_Strict):
    scene_number: int
    start_second: int
    end_second: int
    cue_type: str
    music_cue: str
    energy_level: str
    sfx_cue: str


class AudioDirectionOut(_Strict):
    applicable: bool
    vocal_target: VocalName
    style_targets: list[str]
    observed_vocal_counts: dict[str, int]
    observed_style_counts: dict[str, int]
    mood: str
    emotional_progression: list[str]
    genre_direction: str
    tempo_bpm_min: int | None
    tempo_bpm_max: int | None
    instrumentation: list[str]
    vocal_direction: str
    arrangement_sections: list[ArrangementSectionOut]
    scene_music_cues: list[SceneMusicCueOut]
    sound_effects_and_ambience: list[str]
    voiceover_requirements: str
    mixing_considerations: list[str]
    rights_note: str
    music_rules_version: str
    template_version: str


class VisualSceneDirectionOut(_Strict):
    scene_number: int
    duration_seconds: int
    purpose: str
    visual_description: str
    shot_type: str
    camera_movement: str
    subject_and_action: str
    composition_and_framing: str
    lighting_and_atmosphere: str
    color_palette: str
    animation_or_motion: str
    transition_to_next: str
    required_asset_types: list[str]
    text_or_captions: str
    audio_sync_cue: str


class AssetRequirementOut(_Strict):
    asset_id: str
    asset_type: str
    scene_numbers: list[int]
    quantity: int
    aspect_ratio: AspectRatioName
    specification: str
    license_check_required: bool


class VisualDirectionOut(_Strict):
    aspect_ratio: AspectRatioName
    style_summary: str
    visual_identity_note: str
    character_consistency_note: str
    color_script: str
    typography_and_captions: str
    disclosure_reminder: str
    scenes: list[VisualSceneDirectionOut]
    asset_requirements: list[AssetRequirementOut]
    rights_note: str
    template_version: str


class VoiceRequirementsOut(_Strict):
    required: bool
    mode: str
    language_code: str | None
    native_review_required: bool
    authorized_consent_required: bool
    notes: list[str]


class GenVideoInstructionOut(_Strict):
    enabled: bool
    target_duration_seconds: int
    aspect_ratio: AspectRatioName
    scene_count: int
    guidance: str


class GenImageInstructionOut(_Strict):
    enabled: bool
    aspect_ratio: AspectRatioName
    keyframe_count: int
    guidance: str


class GenMotionInstructionOut(_Strict):
    enabled: bool
    captions_required: bool
    language_code: str | None
    guidance: str


class GenVoiceInstructionOut(_Strict):
    enabled: bool
    required: bool
    mode: str
    language_code: str | None
    guidance: str


class GenMusicInstructionOut(_Strict):
    enabled: bool
    applicable: bool
    vocal_target: VocalName
    style_targets: list[str]
    tempo_bpm_min: int | None
    tempo_bpm_max: int | None
    guidance: str


class GenFfmpegInstructionOut(_Strict):
    enabled: bool
    container: str
    aspect_ratio: AspectRatioName
    target_duration_seconds: int
    loudness_target_lufs: float
    true_peak_dbtp: float
    guidance: str


class GenerationInstructionsOut(_Strict):
    phase4_execution_only: bool
    vendor_neutral: bool
    video_generation: GenVideoInstructionOut
    image_generation: GenImageInstructionOut
    motion_graphics: GenMotionInstructionOut
    voice_tts: GenVoiceInstructionOut
    music_audio: GenMusicInstructionOut
    ffmpeg_render: GenFfmpegInstructionOut


class ChecklistItemOut(_Strict):
    id: str
    statement: str
    review_guidance: str
    risk_level: RiskLevelName
    requires_human_review: bool
    status: ChecklistStatusName


class OriginalityReviewOut(_Strict):
    checklist: list[ChecklistItemOut]
    risk_warnings: list[str]
    overall_status: PackageStatusName
    human_review_required: bool
    legal_clearance_claimed: bool
    automated_similarity_checked: bool
    disclaimer: str


class EvidenceDimensionMomentumOut(_Strict):
    level: MomentumStatusName
    evidence_label: HistoricalEvidenceLabelName
    eligible_items: int
    total_items: int
    reason: str


class EvidenceDimensionFreshnessOut(_Strict):
    level: Literal["fresh", "recent", "established", "unknown"]
    reason: str


class EvidenceDimensionCompetitionOut(_Strict):
    level: Literal["low", "moderate", "high"]
    distinct_creators: int
    group_items: int
    reason: str


class EvidenceDimensionConfidenceOut(_Strict):
    level: Literal["low", "medium", "high"]
    strong_ai_evidence: int
    supporting_items: int
    completeness_ratio: float
    factors: list[str]


class EvidenceDimensionReproducibilityOut(_Strict):
    level: Literal["owner_assessment_required"]
    production_difficulty: DifficultyName
    difficulty_basis: str
    reason: str


class EvidenceDimensionsOut(_Strict):
    momentum: EvidenceDimensionMomentumOut
    freshness: EvidenceDimensionFreshnessOut
    competition: EvidenceDimensionCompetitionOut
    evidence_confidence: EvidenceDimensionConfidenceOut
    reproducibility: EvidenceDimensionReproducibilityOut


class EvidenceSnapshotOut(_Strict):
    opportunity_key: str
    opportunity_title: str
    category: CategoryName
    format_type: FormatName
    format_note: str
    language_code: str | None
    creator_country: str | None
    discovery_country: str | None
    country_basis: Literal["creator", "discovery"]
    country_note: str
    supporting_item_count: int
    distinct_creator_count: int
    lifecycle_stage: LifecycleStageName
    recurring_themes: list[Theme]
    dimensions: EvidenceDimensionsOut
    observation_source_status: ObservationSourceStatusName
    data_origin: OriginName
    classifier_version: str
    music_rules_version: str
    assessment_method_version: str
    lifecycle_method_version: str
    validation_note: str
    evidence_retention_note: str
    limitations: list[str]


class ManifestValidationOut(_Strict):
    valid: bool
    errors: list[str]
    warnings: list[str]
    status: PackageStatusName


class ProductionManifestOut(_Strict):
    schema_version: Literal["production-manifest/1.0.0"]
    package_id: str
    package_version: str
    opportunity_key: str
    creative_direction_id: str
    creative_direction_title: str
    generation_method: Literal["deterministic_template"]
    template_versions: dict[str, str]
    generated_at: str | None
    status: PackageStatusName
    category: CategoryName
    format_type: FormatName
    language_code: str | None
    creator_country: str | None
    discovery_country: str | None
    country_basis: Literal["creator", "discovery"]
    opportunity_theme: str
    target_duration_seconds: int
    aspect_ratio: AspectRatioName
    script: ScriptPlanOut
    visual_direction: VisualDirectionOut
    audio_direction: AudioDirectionOut
    voice_requirements: VoiceRequirementsOut
    asset_requirements: list[AssetRequirementOut]
    generation_instructions: GenerationInstructionsOut
    originality_and_rights: OriginalityReviewOut
    evidence_and_provenance: EvidenceSnapshotOut
    assumptions_and_limitations: list[str]


class CreativePackageOut(_Strict):
    schema_version: Literal["creative-package/1.0.0"]
    manifest_schema_version: Literal["production-manifest/1.0.0"]
    package_id: str
    package_version: str
    opportunity_key: str
    category: CategoryName
    format_type: FormatName
    language_code: str | None
    creator_country: str | None
    discovery_country: str | None
    country_basis: Literal["creator", "discovery"]
    opportunity_theme: str
    target_duration_seconds: int
    aspect_ratio: AspectRatioName
    status: PackageStatusName
    generation_method: Literal["deterministic_template"]
    template_versions: dict[str, str]
    generated_at: str | None
    data_origin: OriginName
    evidence_snapshot: EvidenceSnapshotOut
    alternative_directions: list[CreativeDirectionOut]
    selected_direction: CreativeDirectionOut
    script_plan: ScriptPlanOut
    audio_direction: AudioDirectionOut
    visual_direction: VisualDirectionOut
    originality_review: OriginalityReviewOut
    manifest: ProductionManifestOut
    validation: ManifestValidationOut


class AICreativePackageResponse(_Strict):
    meta: CorpusMeta
    basis: Literal["creator", "discovery"]
    min_items: int
    persistence_note: str
    data: CreativePackageOut
