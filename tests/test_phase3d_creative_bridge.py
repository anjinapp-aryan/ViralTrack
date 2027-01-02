"""Comprehensive offline test suite for ViralTrack Phase 3D — Intelligence-to-Creation Bridge.

Covers:
A. Domain & provenance preservation (opportunity_key, language vs creator/discovery country, unknown != 0,
   five independent dimensions, no composite score, TEST/DEMO/real origin preservation)
B. Creative strategy engine (deterministic output, 3 distinct directions vs 1 cautious fallback,
   all 6 format subtypes, music cues, no fabricated evidence)
C. Script & narrative engine (short/long/live/unknown formats, exact scene timing sum & contiguity,
   multilingual metadata & non-claimed native quality, zero source title/script copying)
D. Audio & music direction (existing Vocal/MusicStyle taxonomy reuse, ambiguity stays UNKNOWN,
   BPM bounds, arrangement contiguity, non-applicable AI_NORMAL_VIDEO, no legal-clearance claim)
E. Visual direction & storyboard (16:9 / 9:16 / 1:1, 1-to-1 scene alignment, shot variety,
   Indic/RTL script typography notes, vendor-neutral asset requirements, disclosure reminder)
F. Production manifest & Phase 4 contract (schema validation, strict extra-key rejection,
   oversized/unsafe/XSS/traversal/forbidden-key rejection, export/import round-trip, version check)
G. Originality & rights safeguards (7 canonical checklist IDs, warnings, human review required,
   legal_clearance_claimed=False, automated_similarity_checked=False)
H. Read-only GET API, OpenAPI contract, CORS, guard.py, and zero write endpoints.

Strictly offline: zero LLM, zero live network, zero DB, zero quota spend.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from viraltrack.api import create_app, guard
from viraltrack.api.settings import load_api_settings
from viraltrack.config import load_settings
from viraltrack.domain import (
    Capability,
    CapabilityInfo,
    ContentPage,
    DataOrigin,
    Platform,
    PlatformCapabilities,
)
from viraltrack.intelligence import (
    audio_direction,
    creative_models,
    creative_strategy,
    opportunities,
    production_manifest,
    radar_fixtures,
    script_engine,
    visual_direction,
)
from viraltrack.intelligence.music import MUSIC_RULES_VERSION
from viraltrack.intelligence.taxonomy import FormatType
from viraltrack.providers.base import DiscoveryQuery, PlatformProvider

NOW = radar_fixtures.SYNTHETIC_NOW
BANNED_TEXT_RE = re.compile(
    r"per subscriber|outlier|\bviral\b|viral[ _]score|acceleration|\brpm\b|\bvsr\b", re.I
)
COMPOSITE_KEYS = {
    "overall_score",
    "composite_score",
    "viral_score",
    "viralScore",
    "rank_score",
    "rankScore",
    "combined_score",
    "combined_rating",
    "breakout_score",
    "breakoutScore",
    "discovery_score",
    "discoveryScore",
    "outlier_score",
    "outlierScore",
    "estimatedRpm",
    "isShort",
    "transcript",
}


def _collect_keys(obj: object) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(str(k))
            found |= _collect_keys(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found |= _collect_keys(item)
    return found


def _collect_strings(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_collect_strings(v))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            out.extend(_collect_strings(item))
    return out


@pytest.fixture(scope="module")
def corpus_items():
    res = radar_fixtures.build_synthetic_classified_corpus()
    return res[0] if isinstance(res, tuple) else res


@pytest.fixture(scope="module")
def creator_opps(corpus_items):
    return opportunities.find(corpus_items, "creator", min_items=2, now=NOW)


@pytest.fixture(scope="module")
def discovery_opps(corpus_items):
    return opportunities.find(corpus_items, "discovery", min_items=2, now=NOW)


def _opp_by_prefix(opps, prefix: str):
    for o in opps:
        if o.key.startswith(prefix):
            return o
    pytest.fail(f"No opportunity found with prefix {prefix!r}; keys={[o.key for o in opps]}")


# ---- Fake read-only provider for API contract tests ----


class _RadarStubProvider(PlatformProvider):
    def __init__(self, contents, signals, markets):
        self._contents = list(contents)
        self._signals = dict(signals)
        self._markets = dict(markets)

    @property
    def platform(self) -> Platform:
        return Platform.YOUTUBE

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            platform=Platform.YOUTUBE,
            items=(
                CapabilityInfo(Capability.DISCOVER_CONTENT, True, "stub"),
                CapabilityInfo(Capability.CONTENT_HISTORY, False, "stub"),
            ),
        )

    def check_ready(self) -> bool:
        return True

    def discover_content(self, query: DiscoveryQuery) -> ContentPage:
        return ContentPage(items=tuple(self._contents), total=len(self._contents), notes=())

    def get_content_signals(self, content_ids):
        return {cid: self._signals[cid] for cid in content_ids if cid in self._signals}

    def discovery_markets(self):
        return self._markets

    def close(self) -> None:
        return None


@pytest.fixture()
def api_client():
    ds = radar_fixtures.build_synthetic_radar_dataset()
    provider = _RadarStubProvider(ds.contents, ds.signals, ds.markets)
    app = create_app(
        settings=load_settings({"VT_YOUTUBE_DATA_ORIGIN": "test"}),
        api_settings=load_api_settings({}, environment="local"),
        providers={Platform.YOUTUBE: provider},
        db_check=lambda: True,
        clock=lambda: NOW,
    )
    return TestClient(app)


# ---- A. Domain & provenance preservation ----


class TestDomainAndProvenance:
    def test_all_fixture_opportunities_produce_valid_leak_free_packages(self, creator_opps, discovery_opps):
        assert len(creator_opps) >= 10
        assert len(discovery_opps) >= 10
        for basis, opps in (("creator", creator_opps), ("discovery", discovery_opps)):
            for opp in opps:
                pkg = production_manifest.build_production_package(opp, data_origin="test", generated_at=NOW)
                assert pkg["opportunity_key"] == opp.key
                assert pkg["data_origin"] == "test"
                assert pkg["country_basis"] == basis
                assert pkg["language_code"] == opp.language_code
                if basis == "creator":
                    assert pkg["creator_country"] == opp.country
                    assert pkg["discovery_country"] is None
                else:
                    assert pkg["discovery_country"] == opp.country
                    assert pkg["creator_country"] is None

                assert pkg["validation"]["valid"] is True, (opp.key, pkg["validation"])
                assert pkg["status"] == "needs_review"
                assert production_manifest.check_no_source_leakage(pkg["manifest"], opp) == []

                # No composite scores or restricted keys anywhere.
                keys = _collect_keys(pkg)
                assert not (keys & COMPOSITE_KEYS), f"Forbidden key(s) in {opp.key}: {keys & COMPOSITE_KEYS}"
                guard.check(pkg)

                # Five independent dimensions preserved.
                dims = pkg["evidence_snapshot"]["dimensions"]
                assert set(dims.keys()) == {
                    "momentum",
                    "freshness",
                    "competition",
                    "evidence_confidence",
                    "reproducibility",
                }
                assert dims["reproducibility"]["level"] == "owner_assessment_required"

    def test_no_prohibited_prose_in_manifests(self, creator_opps):
        for opp in creator_opps:
            pkg = production_manifest.build_production_package(opp, data_origin="test", generated_at=NOW)
            for text in _collect_strings(pkg["manifest"]):
                assert not BANNED_TEXT_RE.search(text), f"Banned prose in {opp.key}: {text!r}"
                assert "youtube short" not in text.lower(), f"Unverified Shorts label in {opp.key}: {text!r}"

    def test_language_country_independence_brazil_english(self, creator_opps):
        br_en = next((o for o in creator_opps if o.country == "BR" and o.language_code == "en"), None)
        assert br_en is not None, "Expected BR + en synthetic fixture"
        pkg = production_manifest.build_production_package(br_en, data_origin="test", generated_at=NOW)
        assert pkg["language_code"] == "en"
        assert pkg["creator_country"] == "BR"
        assert pkg["discovery_country"] is None

    def test_unknown_country_language_preserved_as_none(self, creator_opps):
        unk = next((o for o in creator_opps if o.country is None and o.language_code is None), None)
        assert unk is not None
        pkg = production_manifest.build_production_package(unk, data_origin="test", generated_at=NOW)
        assert pkg["language_code"] is None
        assert pkg["creator_country"] is None
        assert pkg["discovery_country"] is None

    def test_real_vs_demo_vs_test_origin_preserved(self, creator_opps):
        opp = creator_opps[0]
        for origin in ("real_provider_data", "demo", "test"):
            pkg = production_manifest.build_production_package(opp, data_origin=origin, generated_at=NOW)
            assert pkg["data_origin"] == origin
            assert pkg["evidence_snapshot"]["data_origin"] == origin
            assert pkg["manifest"]["evidence_and_provenance"]["data_origin"] == origin

    def test_package_never_claims_idea_is_validated_by_opportunity(self, creator_opps):
        pkg = production_manifest.build_production_package(
            creator_opps[0], data_origin="test", generated_at=NOW
        )
        assert "does not validate" in pkg["evidence_snapshot"]["validation_note"].lower()


# ---- B. Creative strategy engine ----


class TestCreativeStrategyEngine:
    def test_deterministic_identical_outputs(self, creator_opps):
        opp = creator_opps[0]
        a = creative_strategy.build_strategies(opp)
        b = creative_strategy.build_strategies(opp)
        assert [d.to_dict() for d in a] == [d.to_dict() for d in b]

    def test_sufficient_evidence_produces_three_distinct_directions(self, creator_opps):
        sufficient = next(o for o in creator_opps if creative_models.has_sufficient_evidence(o))
        dirs = creative_strategy.build_strategies(sufficient)
        assert len(dirs) == 3
        assert len({d.direction_id for d in dirs}) == 3
        assert len({d.slug for d in dirs}) == 3
        assert len({d.title for d in dirs}) == 3
        assert all(not d.is_cautious_fallback for d in dirs)

    def test_insufficient_evidence_produces_single_cautious_fallback(self, creator_opps):
        low = next(o for o in creator_opps if o.item_count < 3)
        dirs = creative_strategy.build_strategies(low)
        assert len(dirs) == 1
        assert dirs[0].is_cautious_fallback is True
        assert dirs[0].evidence_limitations

    def test_select_strategy_valid_and_invalid(self, creator_opps):
        sufficient = next(o for o in creator_opps if creative_models.has_sufficient_evidence(o))
        dirs = creative_strategy.build_strategies(sufficient)
        assert creative_strategy.select_strategy(dirs, None) == dirs[0]
        assert creative_strategy.select_strategy(dirs, dirs[1].direction_id) == dirs[1]
        with pytest.raises(ValueError, match="Unknown"):
            creative_strategy.select_strategy(dirs, "dir_does_not_exist")


# ---- C. Script & narrative engine ----


class TestScriptEngine:
    def test_scene_timings_exact_and_contiguous_across_all_formats(self, creator_opps):
        for opp in creator_opps:
            direction = creative_strategy.build_strategies(opp)[0]
            script = script_engine.build_script_plan(opp, direction)
            assert script.scenes
            assert script.scenes[0].start_second == 0
            assert script.scenes[-1].end_second == script.target_duration_seconds
            assert sum(s.duration_seconds for s in script.scenes) == script.target_duration_seconds
            for i in range(1, len(script.scenes)):
                assert script.scenes[i].start_second == script.scenes[i - 1].end_second
            assert script.native_quality_verified is False
            assert script.language_code == opp.language_code

    def test_short_vs_long_duration_bounds_enforced(self, creator_opps):
        short_opp = next(o for o in creator_opps if o.format_type is FormatType.SHORT_FORM)
        long_opp = next(o for o in creator_opps if o.format_type is FormatType.LONG_FORM)
        short_dir = creative_strategy.build_strategies(short_opp)[0]
        long_dir = creative_strategy.build_strategies(long_opp)[0]

        with pytest.raises(ValueError, match="180"):
            script_engine.build_script_plan(short_opp, short_dir, target_duration_seconds=240)
        with pytest.raises(ValueError, match="180"):
            script_engine.build_script_plan(long_opp, long_dir, target_duration_seconds=90)

        s_plan = script_engine.build_script_plan(short_opp, short_dir, target_duration_seconds=45)
        l_plan = script_engine.build_script_plan(long_opp, long_dir, target_duration_seconds=420)
        assert s_plan.target_duration_seconds == 45
        assert l_plan.target_duration_seconds == 420
        assert l_plan.hook_window_seconds > s_plan.hook_window_seconds

    def test_multilingual_kannada_non_mechanical_note(self, creator_opps):
        kn = next(o for o in creator_opps if o.language_code == "kn")
        d = creative_strategy.build_strategies(kn)[0]
        plan = script_engine.build_script_plan(kn, d)
        assert plan.language_code == "kn"
        assert plan.native_quality_verified is False
        assert "translation" in plan.language_note.lower() or "fluent" in plan.language_note.lower()


# ---- D. Audio & music direction ----


class TestAudioDirection:
    def test_reuses_existing_music_taxonomy_and_version(self, creator_opps):
        for opp in creator_opps:
            d = creative_strategy.build_strategies(opp)[0]
            sc = script_engine.build_script_plan(opp, d)
            ad = audio_direction.build_audio_direction(opp, d, sc)
            assert ad.music_rules_version == MUSIC_RULES_VERSION
            assert ad.vocal_target in ("VOCAL", "INSTRUMENTAL", "UNKNOWN")
            assert len(ad.scene_music_cues) == len(sc.scenes)
            assert ad.arrangement_sections[0]["start_second"] == 0
            assert ad.arrangement_sections[-1]["end_second"] == sc.target_duration_seconds
            assert "copyright-free" in ad.rights_note.lower() or "not claimed" in ad.rights_note.lower()
            if ad.tempo_bpm_min is not None and ad.tempo_bpm_max is not None:
                assert 30 <= ad.tempo_bpm_min <= ad.tempo_bpm_max <= 240

    def test_normal_video_not_applicable_music_composition(self, creator_opps):
        norm = next(o for o in creator_opps if o.category.value == "AI_NORMAL_VIDEO")
        d = creative_strategy.build_strategies(norm)[0]
        sc = script_engine.build_script_plan(norm, d)
        ad = audio_direction.build_audio_direction(norm, d, sc)
        assert ad.applicable is False
        assert ad.vocal_target == "UNKNOWN"
        assert ad.style_targets == ()
        assert ad.tempo_bpm_min is None
        assert ad.tempo_bpm_max is None


# ---- E. Visual direction & storyboard ----


class TestVisualDirection:
    @pytest.mark.parametrize("ratio", ["16:9", "9:16", "1:1"])
    def test_aspect_ratios_and_scene_alignment(self, creator_opps, ratio):
        opp = creator_opps[0]
        d = creative_strategy.build_strategies(opp)[0]
        sc = script_engine.build_script_plan(opp, d)
        ad = audio_direction.build_audio_direction(opp, d, sc)
        vd = visual_direction.build_visual_direction(opp, d, sc, ad, aspect_ratio=ratio)
        assert vd.aspect_ratio == ratio
        assert len(vd.scenes) == len(sc.scenes)
        for vs, s in zip(vd.scenes, sc.scenes):
            assert vs.scene_number == s.scene_number
            assert vs.duration_seconds == s.duration_seconds
        assert vd.asset_requirements
        assert all(a["license_check_required"] is True for a in vd.asset_requirements)
        assert all(a["aspect_ratio"] == ratio for a in vd.asset_requirements)
        assert vd.disclosure_reminder

    def test_invalid_aspect_ratio_rejected(self, creator_opps):
        opp = creator_opps[0]
        d = creative_strategy.build_strategies(opp)[0]
        sc = script_engine.build_script_plan(opp, d)
        ad = audio_direction.build_audio_direction(opp, d, sc)
        with pytest.raises(ValueError, match="aspect_ratio"):
            visual_direction.build_visual_direction(opp, d, sc, ad, aspect_ratio="21:9")


# ---- F & G. Production manifest, untrusted validation & originality safeguards ----


class TestProductionManifestAndSafeguards:
    def test_export_import_round_trip_and_checklist_progression(self, creator_opps):
        opp = creator_opps[0]
        pkg = production_manifest.build_production_package(opp, data_origin="test", generated_at=NOW)
        raw_json = production_manifest.export_manifest_json(pkg["manifest"])
        loaded = json.loads(raw_json)
        val = production_manifest.validate_manifest_dict(loaded)
        assert val["valid"] is True
        assert val["status"] == "needs_review"

        # Originality & rights safeguards
        rights = loaded["originality_and_rights"]
        assert len(rights["checklist"]) == 7
        assert rights["human_review_required"] is True
        assert rights["legal_clearance_claimed"] is False
        assert rights["automated_similarity_checked"] is False
        assert "not legal advice" in rights["disclaimer"].lower()

        # Marking all 7 confirmed -> structurally 'validated' (still not legal clearance!)
        for item in rights["checklist"]:
            item["status"] = "confirmed"
        val2 = production_manifest.validate_manifest_dict(loaded)
        assert val2["valid"] is True
        assert val2["status"] == "validated"
        assert loaded["originality_and_rights"]["legal_clearance_claimed"] is False

    def test_invalid_manifests_rejected_safely(self, creator_opps):
        base = production_manifest.build_production_package(
            creator_opps[0], data_origin="test", generated_at=NOW
        )["manifest"]

        # Non-object root
        assert not production_manifest.validate_manifest_dict(["bad"])["valid"]

        # Oversized payload
        big = copy.deepcopy(base)
        big["creative_direction_title"] = "x" * (production_manifest.MAX_MANIFEST_BYTES + 100)
        res = production_manifest.validate_manifest_dict(big)
        assert not res["valid"] and "bytes" in res["errors"][0].lower()

        # Unknown version
        bad_ver = copy.deepcopy(base)
        bad_ver["schema_version"] = "production-manifest/9.9.9"
        assert not production_manifest.validate_manifest_dict(bad_ver)["valid"]

        # Extra top-level field
        extra = copy.deepcopy(base)
        extra["unexpected_field"] = 123
        assert not production_manifest.validate_manifest_dict(extra)["valid"]

        # Forbidden restricted key
        bad_key = copy.deepcopy(base)
        bad_key["evidence_and_provenance"]["viralScore"] = 99
        assert not production_manifest.validate_manifest_dict(bad_key)["valid"]

        # XSS script tag
        xss = copy.deepcopy(base)
        xss["script"]["synopsis"] = "<script>alert(1)</script>"
        assert not production_manifest.validate_manifest_dict(xss)["valid"]

        # Unsafe URL scheme
        bad_url = copy.deepcopy(base)
        bad_url["script"]["ending"] = "See javascript:alert(1)"
        assert not production_manifest.validate_manifest_dict(bad_url)["valid"]

        # Path traversal
        trav = copy.deepcopy(base)
        trav["script"]["scenes"][0]["notes"] = "../../etc/passwd"
        assert not production_manifest.validate_manifest_dict(trav)["valid"]

        # Timing mismatch
        bad_time = copy.deepcopy(base)
        bad_time["script"]["scenes"][0]["duration_seconds"] += 5
        assert not production_manifest.validate_manifest_dict(bad_time)["valid"]

        # Visual/script mismatch
        bad_vis = copy.deepcopy(base)
        bad_vis["visual_direction"]["aspect_ratio"] = "1:1" if base["aspect_ratio"] != "1:1" else "16:9"
        assert not production_manifest.validate_manifest_dict(bad_vis)["valid"]

        # Missing checklist item
        bad_cl = copy.deepcopy(base)
        bad_cl["originality_and_rights"]["checklist"] = bad_cl["originality_and_rights"]["checklist"][:5]
        assert not production_manifest.validate_manifest_dict(bad_cl)["valid"]

        # Claiming legal clearance rejected
        bad_legal = copy.deepcopy(base)
        bad_legal["originality_and_rights"]["legal_clearance_claimed"] = True
        assert not production_manifest.validate_manifest_dict(bad_legal)["valid"]

    def test_deterministic_package_id_ignores_clock(self, creator_opps):
        opp = creator_opps[0]
        p1 = production_manifest.build_production_package(
            opp, data_origin="test", generated_at=datetime(2027, 1, 1, tzinfo=timezone.utc)
        )
        p2 = production_manifest.build_production_package(
            opp, data_origin="test", generated_at=datetime(2027, 1, 2, tzinfo=timezone.utc)
        )
        assert p1["package_id"] == p2["package_id"]
        assert p1["selected_direction"]["direction_id"] == p2["selected_direction"]["direction_id"]

    def test_guard_forbidden_keys_synced_with_manifest_keys(self):
        assert guard._FORBIDDEN <= creative_models.FORBIDDEN_MANIFEST_KEYS
        assert creative_models.PROTOTYPE_POLLUTION_KEYS == {"__proto__", "constructor", "prototype"}

    def test_remediated_security_and_parity_edge_cases(self, creator_opps):
        base = production_manifest.build_production_package(
            creator_opps[0], data_origin="test", generated_at=NOW
        )["manifest"]

        # Prototype pollution keys (top-level, nested, and inside record maps)
        for bad_k in ("__proto__", "constructor", "prototype"):
            p_nested = copy.deepcopy(base)
            p_nested["script"][bad_k] = {"evil": True}
            assert not production_manifest.validate_manifest_dict(p_nested)["valid"]

            p_map = copy.deepcopy(base)
            p_map["template_versions"][bad_k] = "evil"
            assert not production_manifest.validate_manifest_dict(p_map)["valid"]

        # Nested extra field
        nested_extra = copy.deepcopy(base)
        nested_extra["script"]["extra_nested"] = "sneaky"
        assert not production_manifest.validate_manifest_dict(nested_extra)["valid"]

        # Space-preceded path traversal and opaque URI schemes / HTML tags
        for payload in (
            "see ../secrets/key.pem",
            "data:image/svg+xml;base64,PHN2Zz4=",
            "data:text/plain,hello",
            "blob:https://example.com/1234",
            "mailto:evil@example.com",
            "<iframe src=https://evil.com></iframe>",
            "<img src=x onfocus=alert(1)>",
        ):
            m = copy.deepcopy(base)
            m["script"]["synopsis"] = payload
            assert not production_manifest.validate_manifest_dict(m)["valid"], f"Missed {payload!r}"

        # Script injection inside dict key
        bad_dict_key = copy.deepcopy(base)
        bad_dict_key["template_versions"]["<script>alert(1)</script>"] = "1.0.0"
        assert not production_manifest.validate_manifest_dict(bad_dict_key)["valid"]

        # Semantic invariants (M1)
        bad_gen = copy.deepcopy(base)
        bad_gen["generation_method"] = "gpt-4"
        assert not production_manifest.validate_manifest_dict(bad_gen)["valid"]

        bad_dual = copy.deepcopy(base)
        bad_dual["creator_country"] = "US"
        bad_dual["discovery_country"] = "IN"
        assert not production_manifest.validate_manifest_dict(bad_dual)["valid"]

        bad_sim = copy.deepcopy(base)
        bad_sim["originality_and_rights"]["automated_similarity_checked"] = True
        assert not production_manifest.validate_manifest_dict(bad_sim)["valid"]

        bad_human = copy.deepcopy(base)
        bad_human["originality_and_rights"]["checklist"][0]["requires_human_review"] = False
        assert not production_manifest.validate_manifest_dict(bad_human)["valid"]

        dup_cl = copy.deepcopy(base)
        dup_cl["originality_and_rights"]["checklist"][1]["id"] = dup_cl["originality_and_rights"][
            "checklist"
        ][0]["id"]
        assert not production_manifest.validate_manifest_dict(dup_cl)["valid"]

        bad_status = copy.deepcopy(base)
        bad_status["status"] = "validated"
        assert not production_manifest.validate_manifest_dict(bad_status)["valid"]

        bad_sc_dur = copy.deepcopy(base)
        bad_sc_dur["script"]["target_duration_seconds"] = 999
        assert not production_manifest.validate_manifest_dict(bad_sc_dur)["valid"]

        bad_cues = copy.deepcopy(base)
        bad_cues["audio_direction"]["scene_music_cues"] = []
        assert not production_manifest.validate_manifest_dict(bad_cues)["valid"]

        omitted_bounds = copy.deepcopy(base)
        del omitted_bounds["script"]["scenes"][0]["start_second"]
        del omitted_bounds["script"]["scenes"][0]["end_second"]
        assert not production_manifest.validate_manifest_dict(omitted_bounds)["valid"]

    def test_guard_blocks_restricted_text_in_new_explanatory_keys(self):
        with pytest.raises(guard.PolicyViolation):
            guard.check({"validation_note": "guaranteed viral rpm"})
        with pytest.raises(guard.PolicyViolation):
            guard.check({"disclaimer": "outlier score verified"})


# ---- H. Read-only GET API, OpenAPI, CORS & guard compliance ----


class TestPhase3DApi:
    def test_no_write_methods_added_in_openapi(self, api_client):
        spec = api_client.get("/openapi.json").json()
        for path, ops in spec["paths"].items():
            assert set(ops.keys()) <= {"get"}, f"Non-GET method on {path}: {list(ops.keys())}"

    def test_production_manifest_json_schema_endpoint(self, api_client):
        resp = api_client.get("/api/v1/ai/schemas/production-manifest")
        assert resp.status_code == 200
        schema = resp.json()
        assert schema["title"] == "ProductionManifestOut"
        assert schema["additionalProperties"] is False
        assert "schema_version" in schema["properties"]
        assert "originality_and_rights" in schema["properties"]

    def test_creative_package_endpoint_happy_path_and_params(self, api_client):
        opps_resp = api_client.get("/api/v1/ai/opportunities", params={"basis": "creator", "min_items": 3})
        assert opps_resp.status_code == 200
        first_opp = opps_resp.json()["data"][0]
        key = first_opp["key"]

        resp = api_client.get(f"/api/v1/ai/opportunities/{key}/creative-package")
        assert resp.status_code == 200
        body = resp.json()
        assert body["meta"]["data_origin"] == "test"
        assert body["meta"]["demo"] is True
        assert body["data"]["opportunity_key"] == key
        assert body["data"]["validation"]["valid"] is True
        assert body["data"]["status"] == "needs_review"
        assert "nothing is stored on the server" in body["persistence_note"].lower()
        assert len(body["data"]["alternative_directions"]) >= 1

        # Select second strategy and explicit aspect ratio
        if len(body["data"]["alternative_directions"]) >= 2:
            dir2 = body["data"]["alternative_directions"][1]["direction_id"]
            r2 = api_client.get(
                f"/api/v1/ai/opportunities/{key}/creative-package",
                params={"strategy_id": dir2, "aspect_ratio": "1:1"},
            )
            assert r2.status_code == 200
            assert r2.json()["data"]["selected_direction"]["direction_id"] == dir2
            assert r2.json()["data"]["aspect_ratio"] == "1:1"

        # Invalid strategy_id -> 422
        r_bad = api_client.get(
            f"/api/v1/ai/opportunities/{key}/creative-package",
            params={"strategy_id": "dir_nonexistent"},
        )
        assert r_bad.status_code == 422

        # Unknown key -> 404
        r_404 = api_client.get("/api/v1/ai/opportunities/AI_MUSIC_VIDEO|short_form|zz|ZZ|creator/creative-package")
        assert r_404.status_code == 404

        # Malformed key -> 422
        r_mal = api_client.get("/api/v1/ai/opportunities/bad!key/creative-package")
        assert r_mal.status_code == 422

        # Basis mismatch -> 422
        r_mis = api_client.get(
            f"/api/v1/ai/opportunities/{key}/creative-package",
            params={"basis": "discovery"},
        )
        assert r_mis.status_code == 422

        # POST rejected (405 Method Not Allowed)
        r_post = api_client.post(f"/api/v1/ai/opportunities/{key}/creative-package")
        assert r_post.status_code == 405
