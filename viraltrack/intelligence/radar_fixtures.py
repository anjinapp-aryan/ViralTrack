"""Deterministic synthetic fixture dataset for ViralTrack Phase 3C Opportunity Radar.

All records are explicitly tagged ``DataOrigin.TEST`` and use synthetic ``VTsynthR*`` /
``UCVTsynthR*`` identifiers and synthetic creator names. These fixtures MUST NEVER be mixed with
``DataOrigin.REAL_PROVIDER_DATA`` or presented as real platform performance.

Covers 14 scenarios exercising taxonomy classification, country/language separation, creator vs
discovery markets, momentum data quality & cleaning, negative-delta vs recency cooling, low
sample sizes, missing/ambiguous metrics, live format handling, Gaming exclusion, and high
competition clusters.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from viraltrack.domain import (
    Content,
    ContentType,
    Creator,
    DataOrigin,
    Exposure,
    Metric,
    MetricKind,
    ObservationPoint,
    ObservationSeries,
    ObservationStatus,
    Platform,
    Provenance,
    TimestampSemantics,
)
from viraltrack.intelligence import corpus
from viraltrack.intelligence.corpus import ClassifiedItem
from viraltrack.intelligence.taxonomy import ContentSignals

SYNTHETIC_NOW = datetime(2027, 1, 2, 12, 0, 0, tzinfo=timezone.utc)
SYNTHETIC_PROVIDER = "synthetic_radar_fixture"
SYNTHETIC_SOURCE = "synthetic-radar-fixture"
SYNTHETIC_ADAPTER = "radar-fixture/synthetic-v1"
SYNTHETIC_RETENTION_DAYS = 30
SYNTHETIC_NOTE = (
    "Synthetic DataOrigin.TEST fixture data only for Phase 3C Opportunity Radar testing. "
    "Never real platform data, never mixed with DataOrigin.REAL_PROVIDER_DATA, and never "
    "representative of real creator or market performance."
)

# Pre-2026-08-24 upstream view-count definition break date (Scenario 11).
_PRE_CUTOFF_OBSERVED_AT = datetime(2026, 8, 20, 12, 0, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class SyntheticRadarDataset:
    now: datetime
    contents: tuple[Content, ...]
    signals: dict[str, ContentSignals]
    markets: dict[str, tuple[str, ...]]
    observations: dict[str, ObservationSeries]
    note: str = SYNTHETIC_NOTE


def _require_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("now must be timezone-aware (UTC)")
    return dt.astimezone(timezone.utc)


def _creator(num: int) -> Creator:
    cid = f"UCVTsynthR{num:02d}"
    return Creator(
        platform=Platform.YOUTUBE,
        creator_id=cid,
        name=f"Synthetic creator R{num:02d}",
        handle=f"@synthetic_r{num:02d}",
        url=f"https://www.youtube.com/channel/{cid}",
    )


def _make_content(
    idx: int,
    *,
    creator_num: int,
    title: str,
    now: datetime,
    published_at: datetime | None,
    duration_seconds: int | None,
    language: str | None,
    platform_category: str | None,
    views: int | None,
    content_type: ContentType = ContentType.VIDEO,
) -> Content:
    cid = f"VTsynthR{idx:03d}"
    metrics: tuple[Metric, ...] = ()
    if views is not None:
        metrics = (
            Metric(
                name="views",
                value=views,
                provenance=Provenance(
                    provider=SYNTHETIC_PROVIDER,
                    source=SYNTHETIC_SOURCE,
                    collected_at=now,
                    kind=MetricKind.RAW,
                    origin=DataOrigin.TEST,
                    adapter=SYNTHETIC_ADAPTER,
                    exposure=Exposure.ALLOWED,
                    note="Synthetic test fixture raw view count; not real platform data.",
                ),
            ),
        )
    return Content(
        platform=Platform.YOUTUBE,
        content_id=cid,
        content_type=content_type,
        url=f"https://www.youtube.com/watch?v={cid}",
        creator=_creator(creator_num),
        origin=DataOrigin.TEST,
        title=title,
        published_at=published_at,
        duration_seconds=duration_seconds,
        language=language,
        category=platform_category,
        metrics=metrics,
        derived=(),
        retrieved_at=now,
        provider=SYNTHETIC_PROVIDER,
    )


def _obs_point(
    content_id: str,
    value: int | None,
    observed_at: datetime | None,
    *,
    status: ObservationStatus = ObservationStatus.OBSERVED,
    retention_days: int = SYNTHETIC_RETENTION_DAYS,
    note: str | None = None,
) -> ObservationPoint:
    expires_at = (
        observed_at + timedelta(days=retention_days)
        if observed_at is not None
        else None
    )
    return ObservationPoint(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name="views",
        value=value,
        observed_at=observed_at,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        source=SYNTHETIC_SOURCE,
        adapter=SYNTHETIC_ADAPTER,
        origin=DataOrigin.TEST,
        kind=MetricKind.RAW,
        exposure=Exposure.ALLOWED,
        status=status,
        retention_expires_at=expires_at,
        note=note,
    )


def _obs_series(
    content_id: str,
    points: tuple[ObservationPoint, ...],
    *,
    notes: tuple[str, ...] = (),
) -> ObservationSeries:
    return ObservationSeries(
        platform=Platform.YOUTUBE,
        content_id=content_id,
        metric_name="views",
        origin=DataOrigin.TEST,
        timestamp_semantics=TimestampSemantics.PROVIDER_WRITE_BATCH_UTC,
        retention_window_days=SYNTHETIC_RETENTION_DAYS,
        points=points,
        notes=notes,
    )


def _clean_series(
    content_id: str,
    now: datetime,
    samples: list[tuple[float, int]],
    *,
    notes: tuple[str, ...] = (),
) -> ObservationSeries:
    """Build clean OBSERVED points from `(hours_before_now, value)` tuples."""
    pts = tuple(
        _obs_point(content_id, val, now - timedelta(hours=hours_ago))
        for hours_ago, val in samples
    )
    return _obs_series(content_id, pts, notes=notes)


def build_synthetic_radar_dataset(now: datetime = SYNTHETIC_NOW) -> SyntheticRadarDataset:
    """Build the 14-scenario deterministic synthetic dataset labelled ``DataOrigin.TEST``."""
    anchor = _require_utc(now)
    contents: list[Content] = []
    signals: dict[str, ContentSignals] = {}
    markets: dict[str, tuple[str, ...]] = {}
    observations: dict[str, ObservationSeries] = {}

    next_id = 1

    def add_item(
        *,
        creator_num: int,
        title: str,
        days_ago: float | None,
        duration_seconds: int | None,
        language: str | None,
        platform_category: str | None,
        views: int | None,
        tags: tuple[str, ...] = (),
        synthetic_disclosure: bool | None = True,
        creator_country: str | None = None,
        discovery_countries: tuple[str, ...] = (),
        live_status: str | None = "none",
        content_type: ContentType = ContentType.VIDEO,
        obs_series: ObservationSeries | None = None,
    ) -> str:
        nonlocal next_id
        idx = next_id
        next_id += 1
        pub = anchor - timedelta(days=days_ago) if days_ago is not None else None
        content = _make_content(
            idx,
            creator_num=creator_num,
            title=title,
            now=anchor,
            published_at=pub,
            duration_seconds=duration_seconds,
            language=language,
            platform_category=platform_category,
            views=views,
            content_type=content_type,
        )
        cid = content.content_id
        contents.append(content)
        signals[cid] = ContentSignals(
            found=True,
            tags=tags,
            synthetic_disclosure=synthetic_disclosure,
            creator_country=creator_country,
            live_status=live_status,
        )
        if discovery_countries:
            markets[cid] = discovery_countries
        if obs_series is not None:
            observations[cid] = obs_series
        return cid

    # ------------------------------------------------------------------
    # Scenario 1: Emerging Kannada AI Music Videos
    # (IN, kn, AI_MUSIC_VIDEO, short_form, 4 items, 3 creators)
    # 2-5d old, strong/moderate historical evidence (4/4 items, 4 clean points over 96h)
    # 2 items discovered in ("IN", "AE") vs creator_country="IN"
    # ------------------------------------------------------------------
    s1_specs = [
        (
            1, 2.0, 52, ("IN", "AE"),
            "AI generated music video bhakti monsoon Bengaluru #ದೇವರ #aimusicvideo #shorts",
            ("ದೇವರ", "bhakti", "monsoon", "bengaluru", "aimusicvideo"),
            [(99, 1200), (67, 1620), (35, 2110), (3, 2740)],
        ),
        (
            1, 3.0, 64, ("IN", "AE"),
            "AI generated music video devotional monsoon Bengaluru #ದೇವರ #bhakti #shorts",
            ("ದೇವರ", "bhakti", "monsoon", "bengaluru", "aimusicvideo"),
            [(99, 900), (67, 1340), (35, 1890), (3, 2410)],
        ),
        (
            2, 4.0, 48, ("IN",),
            "AI generated music video bhakti evening rain Bengaluru #ದೇವರ #monsoon #shorts",
            ("ದೇವರ", "bhakti", "monsoon", "bengaluru", "aimusicvideo"),
            [(99, 750), (67, 1080), (35, 1460), (3, 1980)],
        ),
        (
            3, 5.0, 72, ("IN",),
            "AI generated music video temple bells monsoon dawn #ದೇವರ #bhakti #shorts",
            ("ದೇವರ", "bhakti", "monsoon", "aimusicvideo"),
            [(99, 600), (67, 860), (35, 1200), (3, 1650)],
        ),
    ]
    for cnum, dage, dur, disc, title, tags, samples in s1_specs:
        cid = f"VTsynthR{next_id:03d}"
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="kn",
            platform_category="Music",
            views=samples[-1][1],
            tags=tags,
            synthetic_disclosure=True,
            creator_country="IN",
            discovery_countries=disc,
            content_type=ContentType.SHORT,
            obs_series=_clean_series(cid, anchor, samples),
        )

    # ------------------------------------------------------------------
    # Scenario 2: Developing Hindi AI Music / Audio
    # (IN, hi, AI_MUSIC_AUDIO, long_form, 6 items, 4 creators)
    # 4-16d old, devotional & ambient/instrumental mix
    # Limited historical evidence: 3/6 eligible over 36h span (50% threshold)
    # ------------------------------------------------------------------
    s2_specs = [
        (
            4, 4.0, 260,
            "AI generated bhajan official audio devotional meditation #भक्ति #aiaudio",
            ("भक्ति", "devotional", "meditation", "bhajan"),
            [(38, 1800), (20, 2050), (2, 2320)],  # eligible, 36h span
            2320,
        ),
        (
            4, 6.0, 300,
            "AI generated flute instrumental official audio meditation music #flute #meditation",
            ("flute", "meditation", "instrumental", "ambient"),
            [(38, 1400), (20, 1590), (2, 1810)],  # eligible, 36h span
            1810,
        ),
        (
            5, 8.0, 340,
            "AI generated devotional bhajan meditation music official audio #भक्ति #flute",
            ("भक्ति", "meditation", "flute", "devotional"),
            [(38, 1100), (20, 1290), (2, 1500)],  # eligible, 36h span
            1500,
        ),
        (
            5, 11.0, 280,
            "AI generated ambient flute instrumental sleep music official audio #flute",
            ("flute", "ambient", "instrumental", "meditation"),
            [(10, 950)],  # ineligible: single point
            950,
        ),
        (
            6, 13.0, 390,
            "AI generated bhajan devotional official audio peaceful chant #भक्ति",
            ("भक्ति", "devotional", "meditation"),
            [(14, 1200), (2, 1280)],  # ineligible: 12h span < 24h
            1280,
        ),
        (
            7, 16.0, 420,
            "AI generated ambient instrumental relaxing music official audio #meditation #flute",
            ("meditation", "flute", "ambient", "instrumental"),
            [],  # ineligible: no history
            870,
        ),
    ]
    for cnum, dage, dur, title, tags, samples, view_val in s2_specs:
        cid = f"VTsynthR{next_id:03d}"
        series = _clean_series(cid, anchor, samples) if samples else None
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="hi",
            platform_category="Music",
            views=view_val,
            tags=tags,
            synthetic_disclosure=True,
            creator_country="IN",
            discovery_countries=("IN",),
            obs_series=series,
        )

    # ------------------------------------------------------------------
    # Scenario 3: Established Tamil AI Videos with Soundtrack
    # (IN, ta, AI_VIDEO_WITH_MUSIC, short_form, 11 items, 6 creators)
    # 6-28d old (>14d span), high evidence confidence (10/11 strong),
    # incomplete historical observations (only 2/11 eligible -> not_enough_data)
    # ------------------------------------------------------------------
    s3_days = [6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 19.0, 22.0, 24.0, 26.0, 28.0]
    s3_creators = [8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13]
    for k, (dage, cnum) in enumerate(zip(s3_days, s3_creators), start=1):
        cid = f"VTsynthR{next_id:03d}"
        if k <= 6:
            disclosure: bool | None = True
            title = (
                f"AI generated temple history story part {k} with background music "
                "#கதை #aistory #bgm #shorts"
            )
            tags = ("கதை", "temple", "history", "bgm", "soundtrack", "aistory")
        elif k <= 10:
            disclosure = False
            title = (
                f"Temple history story episode {k} with background music "
                "#கதை #aistory #aivideo #bgm #shorts"
            )
            tags = ("கதை", "temple", "history", "bgm", "soundtrack", "aistory", "aivideo")
        else:
            # 11th item: single weak label -> POSSIBLY_AI (low) so 10/11 strong (90.9% >= 80%).
            disclosure = False
            title = (
                f"Temple history story episode {k} with background music "
                "#கதை #aistory #bgm #shorts"
            )
            tags = ("கதை", "temple", "history", "bgm", "soundtrack")

        view_val = 4200 + k * 250
        if k in (1, 2):
            series: ObservationSeries | None = _clean_series(
                cid, anchor, [(50, view_val - 420), (26, view_val - 210), (2, view_val)]
            )
        elif k in (3, 4):
            series = _clean_series(cid, anchor, [(18, view_val)])
        elif k == 5:
            series = _clean_series(cid, anchor, [(12, view_val - 90), (2, view_val)])
        else:
            series = None

        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=60 + (k % 5) * 10,
            language="ta",
            platform_category="Entertainment",
            views=view_val,
            tags=tags,
            synthetic_disclosure=disclosure,
            creator_country="IN",
            discovery_countries=("IN",),
            content_type=ContentType.SHORT,
            obs_series=series,
        )

    # ------------------------------------------------------------------
    # Scenario 4: Cooling Telugu AI Normal Video / Stories
    # (IN, te, AI_NORMAL_VIDEO, long_form, 4 items, 3 creators)
    # 23-28d old (cooling by recency gap) + 1 negative delta + 1 UNKNOWN_ZERO_AMBIGUITY
    # ------------------------------------------------------------------
    s4_specs = [
        (14, 23.0, 320, "AI generated river village folklore tale 1 #aivideo #aistory", "neg_delta", 1380),
        (14, 25.0, 360, "AI generated river village folklore tale 2 #aivideo #aistory", "zero_drop", 0),
        (15, 26.0, 410, "AI generated river village folklore tale 3 #aivideo #aistory", "up_small_a", 2640),
        (16, 28.0, 450, "AI generated river village folklore tale 4 #aivideo #aistory", "up_small_b", 1825),
    ]
    for cnum, dage, dur, title, mode, view_val in s4_specs:
        cid = f"VTsynthR{next_id:03d}"
        if mode == "neg_delta":
            obs = _obs_series(
                cid,
                (
                    _obs_point(cid, 1500, anchor - timedelta(hours=50)),
                    _obs_point(cid, 1440, anchor - timedelta(hours=26)),
                    _obs_point(cid, 1380, anchor - timedelta(hours=2)),
                ),
                notes=("Synthetic downward audit adjustment (-120 views over 48h).",),
            )
        elif mode == "zero_drop":
            obs = _obs_series(
                cid,
                (
                    _obs_point(cid, 920, anchor - timedelta(hours=50)),
                    _obs_point(
                        cid,
                        0,
                        anchor - timedelta(hours=2),
                        status=ObservationStatus.UNKNOWN_ZERO_AMBIGUITY,
                        note="Synthetic zero drop after positive reading (coerced missing viewCount).",
                    ),
                ),
            )
        elif mode == "up_small_a":
            obs = _clean_series(cid, anchor, [(50, 2600), (26, 2620), (2, 2640)])
        else:
            obs = _clean_series(cid, anchor, [(50, 1800), (26, 1815), (2, 1825)])

        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="te",
            platform_category="Entertainment",
            views=view_val,
            tags=("river", "village", "folklore", "aistory", "aivideo"),
            synthetic_disclosure=True,
            creator_country="IN",
            discovery_countries=("IN",),
            obs_series=obs,
        )

    # ------------------------------------------------------------------
    # Scenario 5: Cooling by Observed Negative Delta
    # (US, en, AI_MUSIC_VIDEO, long_form, 4 items, 4 creators)
    # 8-12d old (recent!), 3/4 eligible with signed negative raw deltas
    # ------------------------------------------------------------------
    s5_specs = [
        (17, 8.0, 215, "AI generated music video winter harbor lights #aimusicvideo", [(50, 3200), (26, 3140), (2, 3080)]),
        (18, 9.0, 235, "AI generated music video midnight harbor echoes #aimusicvideo", [(50, 2400), (26, 2355), (2, 2315)]),
        (19, 10.0, 250, "AI generated music video quiet harbor drift #aimusicvideo", [(50, 1900), (26, 1870), (2, 1840)]),
        (20, 12.0, 270, "AI generated music video harbor lantern ode #aimusicvideo", [(6, 1500)]),  # ineligible
    ]
    for cnum, dage, dur, title, samples in s5_specs:
        cid = f"VTsynthR{next_id:03d}"
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="en",
            platform_category="Music",
            views=samples[-1][1],
            tags=("harbor", "winter", "lights", "aimusicvideo"),
            synthetic_disclosure=True,
            creator_country="US",
            discovery_countries=("US",),
            obs_series=_clean_series(
                cid,
                anchor,
                samples,
                notes=("Synthetic negative audit delta test series.",) if len(samples) >= 2 else (),
            ),
        )

    # ------------------------------------------------------------------
    # Scenario 6: International English AI Explainer / Stories
    # (US, en, AI_NORMAL_VIDEO, long_form, 5 items, 4 creators)
    # 3-18d old, explainer themes ("space", "timeline", "history"), 5/5 over 96h
    # ------------------------------------------------------------------
    s6_specs = [
        (21, 3.0, 360, "AI generated space timeline chronicle part 1 #aivideo #aistory", [(98, 2200), (66, 2750), (34, 3380), (2, 4120)]),
        (21, 7.0, 420, "AI generated space history visual explainer part 2 #aivideo #aistory", [(98, 1900), (66, 2380), (34, 2890), (2, 3410)]),
        (22, 11.0, 480, "AI generated orbital timeline history explainer #aivideo #aistory", [(98, 1600), (66, 1960), (34, 2310), (2, 2740)]),
        (23, 14.0, 540, "AI generated deep space history timeline overview #aivideo #aistory", [(98, 1400), (66, 1710), (34, 2050), (2, 2400)]),
        (24, 18.0, 600, "AI generated cosmic timeline history story #aivideo #aistory", [(98, 1250), (66, 1520), (34, 1800), (2, 2120)]),
    ]
    for cnum, dage, dur, title, samples in s6_specs:
        cid = f"VTsynthR{next_id:03d}"
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="en",
            platform_category="Education",
            views=samples[-1][1],
            tags=("space", "timeline", "history", "aivideo", "aistory"),
            synthetic_disclosure=True,
            creator_country="US",
            discovery_countries=("US",),
            obs_series=_clean_series(cid, anchor, samples),
        )

    # ------------------------------------------------------------------
    # Scenario 7: International Japanese / Korean Short-form AI Music
    # JP/ja: 3 items, 2 creators, discovery=("JP",)
    # KR/ko: 3 items, 3 creators, discovery=("US",) (differs from creator_country="KR")
    # ------------------------------------------------------------------
    s7_jp = [
        (25, 4.0, 54, "AI generated music video neon night drift #東京 #aimusicvideo #shorts", [(74, 1100), (38, 1490), (2, 1920)]),
        (25, 6.0, 62, "AI generated music video neon night echo #東京 #aimusicvideo #shorts", [(74, 980), (38, 1320), (2, 1690)]),
        (26, 9.0, 58, "AI generated music video neon night pulse #東京 #aimusicvideo #shorts", [(74, 840), (38, 1150), (2, 1480)]),
    ]
    for cnum, dage, dur, title, samples in s7_jp:
        cid = f"VTsynthR{next_id:03d}"
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="ja",
            platform_category="Music",
            views=samples[-1][1],
            tags=("東京", "neon", "night", "aimusicvideo"),
            synthetic_disclosure=True,
            creator_country="JP",
            discovery_countries=("JP",),
            content_type=ContentType.SHORT,
            obs_series=_clean_series(cid, anchor, samples),
        )

    s7_kr = [
        (27, 5.0, 48, "AI generated music video city rain walk #서울 #aimusicvideo #shorts", [(74, 1300), (38, 1780), (2, 2290)]),
        (28, 8.0, 55, "AI generated music video city rain glow #서울 #aimusicvideo #shorts", [(74, 1020), (38, 1410), (2, 1840)]),
        (29, 11.0, 65, "AI generated music video city rain dusk #서울 #aimusicvideo #shorts", [(74, 880), (38, 1210), (2, 1570)]),
    ]
    for cnum, dage, dur, title, samples in s7_kr:
        cid = f"VTsynthR{next_id:03d}"
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="ko",
            platform_category="Music",
            views=samples[-1][1],
            tags=("서울", "city", "rain", "aimusicvideo"),
            synthetic_disclosure=True,
            creator_country="KR",
            discovery_countries=("US",),
            content_type=ContentType.SHORT,
            obs_series=_clean_series(cid, anchor, samples),
        )

    # ------------------------------------------------------------------
    # Scenario 8: Unknown Country & Unknown Language group
    # (None, None, AI_NORMAL_VIDEO, unknown, 3 items, 2 creators, published_at=None)
    # ------------------------------------------------------------------
    s8_specs = [
        (30, "AI generated abstract sketch 1 #aivideo #aistory", 410),
        (30, "AI generated abstract sketch 2 #aivideo #aistory", 320),
        (31, "AI generated abstract sketch 3 #aivideo #aistory", 290),
    ]
    for cnum, title, view_val in s8_specs:
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=None,
            duration_seconds=None,
            language=None,
            platform_category="Entertainment",
            views=view_val,
            tags=("abstract", "sketch", "aivideo", "aistory"),
            synthetic_disclosure=True,
            creator_country=None,
            discovery_countries=(),
            content_type=ContentType.UNKNOWN,
        )

    # ------------------------------------------------------------------
    # Scenario 9: Creator-language independence test
    # BR creator speaking en (3 items, 2 creators); DE creator speaking en (1 item)
    # ------------------------------------------------------------------
    s9_specs = [
        (32, 4.0, 62, "BR", "AI generated coast acoustic instrumental official audio #aiaudio #shorts", 1120),
        (32, 6.0, 78, "BR", "AI generated coast sunset instrumental official audio #aiaudio #shorts", 980),
        (33, 8.0, 88, "BR", "AI generated coast breeze instrumental official audio #aiaudio #shorts", 870),
        (34, 5.0, 75, "DE", "AI generated alpine ambient instrumental official audio #aiaudio #shorts", 1340),
    ]
    for cnum, dage, dur, cc, title, view_val in s9_specs:
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="en",
            platform_category="Music",
            views=view_val,
            tags=("coast" if cc == "BR" else "alpine", "instrumental", "ambient"),
            synthetic_disclosure=True,
            creator_country=cc,
            discovery_countries=(cc,),
            content_type=ContentType.SHORT,
        )

    # ------------------------------------------------------------------
    # Scenario 10: Low sample size groups (<3 items)
    # FR/fr AI_MUSIC_AUDIO long_form (2 items); ES/es AI_VIDEO_WITH_MUSIC short_form (1 item)
    # ------------------------------------------------------------------
    add_item(
        creator_num=35,
        title="AI generated piano nocturnal instrumental official audio #piano #ambient",
        days_ago=6.0,
        duration_seconds=225,
        language="fr",
        platform_category="Music",
        views=760,
        tags=("piano", "nocturnal", "instrumental"),
        synthetic_disclosure=True,
        creator_country="FR",
        discovery_countries=("FR",),
    )
    add_item(
        creator_num=36,
        title="AI generated piano rain instrumental official audio #piano #ambient",
        days_ago=9.0,
        duration_seconds=255,
        language="fr",
        platform_category="Music",
        views=640,
        tags=("piano", "rain", "instrumental"),
        synthetic_disclosure=True,
        creator_country="FR",
        discovery_countries=("FR",),
    )
    add_item(
        creator_num=37,
        title="AI generated desert tale with background music #aistory #bgm #shorts",
        days_ago=7.0,
        duration_seconds=65,
        language="es",
        platform_category="Entertainment",
        views=510,
        tags=("desert", "bgm", "soundtrack", "aistory"),
        synthetic_disclosure=True,
        creator_country="ES",
        discovery_countries=("ES",),
        content_type=ContentType.SHORT,
    )

    # ------------------------------------------------------------------
    # Scenario 11: Missing & ambiguous metrics
    # views=None, duration_seconds=None; series contain MISSING_METRIC,
    # AMBIGUOUS_TIMESTAMP (observed_at=None), pre-2026-08-24 point,
    # exact duplicates, conflicting duplicates, and burst duplicates (<1h).
    # ------------------------------------------------------------------
    cid_11a = f"VTsynthR{next_id:03d}"
    obs_11a = _obs_series(
        cid_11a,
        (
            _obs_point(
                cid_11a,
                None,
                anchor - timedelta(hours=72),
                status=ObservationStatus.MISSING_METRIC,
                note="Synthetic omitted viewCount.",
            ),
            _obs_point(
                cid_11a,
                120,
                None,
                status=ObservationStatus.AMBIGUOUS_TIMESTAMP,
                note="Synthetic missing timestamp.",
            ),
            _obs_point(cid_11a, 200, anchor - timedelta(hours=48)),
            _obs_point(cid_11a, 200, anchor - timedelta(hours=48)),  # exact duplicate
            _obs_point(cid_11a, 250, anchor - timedelta(hours=24)),  # burst start
            _obs_point(cid_11a, 260, anchor - timedelta(hours=23, minutes=30)),  # burst dup (<1h)
            _obs_point(cid_11a, 310, anchor - timedelta(hours=2)),
        ),
        notes=("Exercises missing metric, ambiguous timestamp, exact and burst duplicates.",),
    )
    add_item(
        creator_num=38,
        title="AI generated archive test 1 #aivideo #aistory",
        days_ago=5.0,
        duration_seconds=None,
        language="en",
        platform_category="Entertainment",
        views=None,
        tags=("archive", "quality", "aivideo"),
        synthetic_disclosure=True,
        creator_country="GB",
        discovery_countries=("GB",),
        content_type=ContentType.UNKNOWN,
        obs_series=obs_11a,
    )

    cid_11b = f"VTsynthR{next_id:03d}"
    obs_11b = _obs_series(
        cid_11b,
        (
            _obs_point(
                cid_11b,
                500,
                _PRE_CUTOFF_OBSERVED_AT,
                retention_days=180,
                note=(
                    "Synthetic pre-2026-08-24 observation: expired under the default 30d window, "
                    "and triggers definition_break_dropped under a >=180d window."
                ),
            ),
            _obs_point(cid_11b, 800, anchor - timedelta(hours=48)),
            _obs_point(cid_11b, 860, anchor - timedelta(hours=2)),
            _obs_point(
                cid_11b,
                None,
                anchor - timedelta(hours=1),
                status=ObservationStatus.MISSING_METRIC,
            ),
        ),
        notes=("Includes pre-2026-08-24 definition-break point and missing metric.",),
    )
    add_item(
        creator_num=38,
        title="AI generated archive test 2 #aivideo #aistory",
        days_ago=7.0,
        duration_seconds=None,
        language="en",
        platform_category="Entertainment",
        views=None,
        tags=("archive", "quality", "aivideo"),
        synthetic_disclosure=True,
        creator_country="GB",
        discovery_countries=("GB",),
        content_type=ContentType.UNKNOWN,
        obs_series=obs_11b,
    )

    cid_11c = f"VTsynthR{next_id:03d}"
    obs_11c = _obs_series(
        cid_11c,
        (
            _obs_point(
                cid_11c,
                None,
                None,
                status=ObservationStatus.AMBIGUOUS_TIMESTAMP,
                note="Synthetic missing value and missing timestamp.",
            ),
            _obs_point(cid_11c, 400, anchor - timedelta(hours=30)),  # conflicting dup A
            _obs_point(cid_11c, 450, anchor - timedelta(hours=30)),  # conflicting dup B
            _obs_point(cid_11c, 500, anchor - timedelta(hours=2)),
        ),
        notes=("Exercises conflicting exact-timestamp duplicates and ambiguous timestamp.",),
    )
    add_item(
        creator_num=39,
        title="AI generated archive test 3 #aivideo #aistory",
        days_ago=10.0,
        duration_seconds=None,
        language="en",
        platform_category="Entertainment",
        views=None,
        tags=("archive", "quality", "aivideo"),
        synthetic_disclosure=True,
        creator_country="GB",
        discovery_countries=("GB",),
        content_type=ContentType.UNKNOWN,
        obs_series=obs_11c,
    )

    # ------------------------------------------------------------------
    # Scenario 12: Live format items
    # (3 LIVE items, AI_MUSIC_AUDIO, en, US, 2 creators)
    # ------------------------------------------------------------------
    s12_specs = [
        (40, 2.0, "AI generated lo-fi study music relaxing stream official audio #lofi #ambient", 2150),
        (40, 4.0, "AI generated lo-fi calm music focus stream official audio #lofi #ambient", 1890),
        (41, 6.0, "AI generated lo-fi sleep music night stream official audio #lofi #ambient", 1620),
    ]
    for cnum, dage, title, view_val in s12_specs:
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=None,
            language="en",
            platform_category="Music",
            views=view_val,
            tags=("lofi", "ambient", "study"),
            synthetic_disclosure=True,
            creator_country="US",
            discovery_countries=("US",),
            live_status="live",
        )

    # ------------------------------------------------------------------
    # Scenario 13: Gaming items (MUST be excluded from AI views)
    # ------------------------------------------------------------------
    add_item(
        creator_num=42,
        title="AI generated gaming highlight reel 1 #aivideo #shorts",
        days_ago=3.0,
        duration_seconds=55,
        language="hi",
        platform_category="Gaming",
        views=5400,
        tags=("gaming", "aivideo"),
        synthetic_disclosure=True,
        creator_country="IN",
        discovery_countries=("IN",),
        content_type=ContentType.SHORT,
    )
    add_item(
        creator_num=43,
        title="AI generated gaming highlight reel 2 #aivideo #shorts",
        days_ago=5.0,
        duration_seconds=60,
        language="hi",
        platform_category="Gaming",
        views=4900,
        tags=("gaming", "aivideo"),
        synthetic_disclosure=True,
        creator_country="IN",
        discovery_countries=("IN",),
        content_type=ContentType.SHORT,
    )

    # ------------------------------------------------------------------
    # Scenario 14: Competing high-competition cluster
    # (IN, hi, AI_MUSIC_VIDEO, short_form, 15 items, 10 creators)
    # competition.level == "high", evidence_confidence.level == "high" (13/15 strong)
    # ------------------------------------------------------------------
    s14_creators = [44, 44, 45, 45, 46, 46, 47, 47, 48, 48, 49, 50, 51, 52, 53]
    for k, cnum in enumerate(s14_creators, start=1):
        cid = f"VTsynthR{next_id:03d}"
        dage = float(3 + (k % 15))
        dur = 45 + (k % 6) * 12
        if k <= 10:
            disclosure = True
            title = f"AI generated music video city rain dream {k} #aimusicvideo #shorts"
            tags = ("city", "rain", "dream", "aimusicvideo")
        elif k <= 13:
            disclosure = False
            title = f"Suno AI music video city rain dream {k} #aimusicvideo #shorts"
            tags = ("city", "rain", "dream", "aimusicvideo", "sunoai")
        else:
            disclosure = False
            title = f"City rain dream music video {k} #aimusicvideo #shorts"
            tags = ("city", "rain", "dream")

        view_val = 3000 + k * 180
        obs = (
            _clean_series(cid, anchor, [(74, view_val - 600), (38, view_val - 300), (2, view_val)])
            if k <= 8
            else None
        )
        add_item(
            creator_num=cnum,
            title=title,
            days_ago=dage,
            duration_seconds=dur,
            language="hi",
            platform_category="Music",
            views=view_val,
            tags=tags,
            synthetic_disclosure=disclosure,
            creator_country="IN",
            discovery_countries=("IN",),
            content_type=ContentType.SHORT,
            obs_series=obs,
        )

    return SyntheticRadarDataset(
        now=anchor,
        contents=tuple(contents),
        signals=signals,
        markets=markets,
        observations=observations,
        note=SYNTHETIC_NOTE,
    )


def build_synthetic_classified_corpus(
    now: datetime = SYNTHETIC_NOW,
) -> tuple[list[ClassifiedItem], dict[str, ObservationSeries]]:
    """Build and classify the synthetic dataset, returning ``corpus.included(...)`` items and observations."""
    ds = build_synthetic_radar_dataset(now=now)
    built = corpus.build(ds.contents, ds.signals, ds.markets, ds.now)
    return corpus.included(built), ds.observations
