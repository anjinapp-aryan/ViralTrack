/**
 * Phase 3D Creative Studio unit & browser-mode integration tests.
 * Uses synthetic `data_origin: 'test'` fixtures matching `src/lib/api/schema.d.ts`.
 */
import { json, renderApp } from '@/test-utils/render-app'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { page as browserPage, userEvent } from 'vitest/browser'
import type {
  AiCreativePackageResponse,
  ChecklistItem,
  CreativeDirection,
  ProductionManifest,
} from '@/lib/api/client'
import {
  MANIFEST_SCHEMA_VERSION,
  MAX_MANIFEST_BYTES,
  REQUIRED_CHECKLIST_IDS,
  clearLocalDraft,
  loadLocalDraft,
  manifestToMarkdown,
  parseImportedManifestJson,
  saveLocalDraft,
  validateManifestClient,
} from './manifest-schema'
import {
  NOW,
  api,
  meta,
  seriousViolations,
  structureViolations,
} from './test-fixtures'

const TEST_OPP_KEY = 'AI_MUSIC_VIDEO|short_form|kn|IN|creator'

function makeChecklist(
  status: ChecklistItem['status'] = 'pending'
): ChecklistItem[] {
  return REQUIRED_CHECKLIST_IDS.map((id, i) => ({
    id,
    statement: `Check ${i + 1}: verify ${id} before publishing.`,
    status,
    risk_level: i < 2 ? 'high' : 'moderate',
    requires_human_review: true,
    review_guidance: `Human reviewer confirms ${id}.`,
  }))
}

function makeDirection(
  id: string,
  title: string,
  overrides: Partial<CreativeDirection> = {}
): CreativeDirection {
  return {
    direction_id: id,
    slug: id,
    title,
    core_premise: `An original premise for ${title}.`,
    audience_need: 'Emotional connection in a concise format.',
    intended_audience: 'Viewers who appreciate short-form musical stories.',
    content_objective: 'Tell a self-contained visual story.',
    opportunity_relevance: 'Aligns with recurring Kannada family themes.',
    originality_thesis: 'New melody, lyrics, and original visual scenes.',
    differentiation_strategy: 'Warm lantern lighting and intimate framing.',
    genre: 'Acoustic family ballad',
    mood: 'Warm and nostalgic',
    tone: 'Sincere',
    format_kind: 'music_video',
    format_type: 'short_form',
    language_code: 'kn',
    production_complexity: 'moderate',
    required_assets: ['keyframe_image', 'audio_track', 'captions'],
    observed_patterns: ['short-form duration <= 180s', 'vocal music cues'],
    assumptions: ['Hypothesis only — not audience data.'],
    evidence_limitations: ['Small collected corpus; no multi-point history.'],
    is_cautious_fallback: false,
    template_version: 'direction-template/1.0.0',
    ...overrides,
  }
}

function makeManifest(
  overrides: Partial<ProductionManifest> = {}
): ProductionManifest {
  const dir = makeDirection('dir_lantern', 'Lantern Song Story')
  return {
    schema_version: MANIFEST_SCHEMA_VERSION,
    package_id: 'pkg_test_001',
    package_version: '1.0.0',
    generation_method: 'deterministic_template',
    generated_at: NOW,
    opportunity_key: TEST_OPP_KEY,
    opportunity_theme: 'family warmth, lantern light',
    category: 'AI_MUSIC_VIDEO',
    format_type: 'short_form',
    language_code: 'kn',
    country_basis: 'creator',
    creator_country: 'IN',
    discovery_country: null,
    aspect_ratio: '9:16',
    target_duration_seconds: 30,
    creative_direction_id: dir.direction_id,
    creative_direction_title: dir.title,
    status: 'needs_review',
    template_versions: {
      package: '1.0.0',
      script: '1.0.0',
      audio: '1.0.0',
      visual: '1.0.0',
    },
    assumptions_and_limitations: [
      'Deterministic template — no language model was used.',
      'Drafts stay local to this browser only.',
    ],
    evidence_and_provenance: {
      opportunity_key: TEST_OPP_KEY,
      opportunity_title: 'Kannada AI music videos on amma, emotional',
      category: 'AI_MUSIC_VIDEO',
      format_type: 'short_form',
      format_note: 'Duration tag <= 180s — not a verified YouTube Short.',
      language_code: 'kn',
      country_basis: 'creator',
      creator_country: 'IN',
      discovery_country: null,
      country_note: 'Creator-declared channel country; unverified.',
      data_origin: 'test',
      supporting_item_count: 3,
      distinct_creator_count: 3,
      lifecycle_stage: 'emerging',
      lifecycle_method_version: 'lifecycle-rules/0.1.0',
      classifier_version: 'ai-content-rules/1.1.0',
      assessment_method_version: 'opportunity-dimensions/1.0.0',
      music_rules_version: 'ai-music-rules/1.1.0',
      observation_source_status: 'not_requested',
      recurring_themes: [{ term: 'amma', items: 3 }],
      limitations: ['Audience location is unavailable.'],
      evidence_retention_note:
        'Evidence snapshot contains aggregate counts only.',
      validation_note: 'Structural checks only.',
      dimensions: {
        momentum: {
          level: 'not_enough_data',
          evidence_label: 'insufficient_evidence',
          eligible_items: 0,
          total_items: 3,
          reason: 'No historical observations loaded.',
        },
        freshness: {
          level: 'fresh',
          reason: 'Earliest supporting item published 2 days ago.',
        },
        competition: {
          level: 'low',
          group_items: 3,
          distinct_creators: 3,
          reason: 'Counted in collected corpus only.',
        },
        evidence_confidence: {
          level: 'low',
          supporting_items: 3,
          strong_ai_evidence: 3,
          completeness_ratio: 1,
          factors: ['3 supporting items in corpus'],
        },
        reproducibility: {
          level: 'owner_assessment_required',
          production_difficulty: 'moderate',
          difficulty_basis: 'music plus consistent visual scenes',
          reason: 'Depends on your own tools and budget.',
        },
      },
    },
    script: {
      format_type: 'short_form',
      target_duration_seconds: 30,
      narrative_structure: 'hook_story_resolve',
      hook_window_seconds: 3,
      hook_concept: 'Close-up of a clay lantern glowing in dusk rain.',
      synopsis: 'An original quiet evening tribute built around lantern light.',
      ending: 'Lantern light settles on an open windowsill.',
      cta: 'Share a quiet evening memory.',
      language_code: 'kn',
      language_note: 'Native speaker review recommended before recording.',
      native_quality_verified: false,
      creator_country: 'IN',
      discovery_country: null,
      beats: [
        {
          beat_number: 1,
          scene_number: 1,
          name: 'Hook',
          purpose: 'Draw attention softly.',
          start_second: 0,
          end_second: 10,
          duration_seconds: 10,
        },
        {
          beat_number: 2,
          scene_number: 2,
          name: 'Resolve',
          purpose: 'Close with warmth.',
          start_second: 10,
          end_second: 30,
          duration_seconds: 20,
        },
      ],
      scenes: [
        {
          scene_number: 1,
          label: 'Opening Lantern',
          purpose: 'Visual hook',
          start_second: 0,
          end_second: 10,
          duration_seconds: 10,
          voiceover: 'Soft rain begins outside.',
          dialogue: null,
          visual_action: 'Hands shelter a warm clay lantern.',
          audio_music_cue: 'Gentle acoustic pluck intro.',
          transition: 'Cross dissolve',
          notes: 'Keep motion slow.',
        },
        {
          scene_number: 2,
          label: 'Evening Window',
          purpose: 'Emotional payoff',
          start_second: 10,
          end_second: 30,
          duration_seconds: 20,
          voiceover: 'Light stays steady until morning.',
          dialogue: null,
          visual_action: 'Camera pulls back from window frame.',
          audio_music_cue: 'Vocal hum swells then fades.',
          transition: 'Fade to black',
          notes: 'Hold final frame 2s.',
        },
      ],
      originality_note: 'Written from scratch with no copied lyrics.',
      template_version: 'script-template/1.0.0',
    },
    audio_direction: {
      applicable: true,
      vocal_target: 'VOCAL',
      vocal_direction: 'Original soft vocal performance with consent.',
      style_targets: ['ROMANTIC_EMOTIONAL'],
      observed_vocal_counts: { VOCAL: 3 },
      observed_style_counts: { ROMANTIC_EMOTIONAL: 3 },
      mood: 'Warm and nostalgic',
      genre_direction: 'Acoustic ballad',
      tempo_bpm_min: 72,
      tempo_bpm_max: 86,
      instrumentation: ['acoustic guitar', 'soft keys'],
      emotional_progression: ['quiet', 'warm swell', 'calm resolve'],
      arrangement_sections: [
        {
          section: 'Intro',
          start_second: 0,
          end_second: 10,
          energy: 'low',
          description: 'Sparse acoustic notes.',
        },
        {
          section: 'Chorus / Resolve',
          start_second: 10,
          end_second: 30,
          energy: 'moderate',
          description: 'Warm sustained melody.',
        },
      ],
      scene_music_cues: [
        {
          scene_number: 1,
          start_second: 0,
          end_second: 10,
          cue_type: 'intro',
          energy_level: 'low',
          music_cue: 'Single guitar motif.',
          sfx_cue: 'Soft rain ambience.',
        },
        {
          scene_number: 2,
          start_second: 10,
          end_second: 30,
          cue_type: 'resolve',
          energy_level: 'moderate',
          music_cue: 'Gentle vocal phrase.',
          sfx_cue: 'Rain fades gently.',
        },
      ],
      sound_effects_and_ambience: ['soft evening rain'],
      voiceover_requirements: 'Original voice or consented actor.',
      mixing_considerations: ['Keep target loudness near -14 LUFS.'],
      rights_note: 'Verify rights for every composition and sound tool.',
      music_rules_version: 'ai-music-rules/1.1.0',
      template_version: 'audio-template/1.0.0',
    },
    visual_direction: {
      aspect_ratio: '9:16',
      style_summary: 'Warm painterly dusk cinematography.',
      color_script: 'Indigo rain shadows contrasted with amber lantern glow.',
      character_consistency_note: 'Keep wardrobe and lighting consistent.',
      visual_identity_note: 'Avoid copying frames from reference videos.',
      typography_and_captions: 'Clean high-contrast bottom captions.',
      disclosure_reminder: 'Apply synthetic media disclosure where required.',
      scenes: [
        {
          scene_number: 1,
          duration_seconds: 10,
          purpose: 'Visual hook',
          shot_type: 'Close-up',
          camera_movement: 'Slow push in',
          composition_and_framing: 'Centered lantern in lower third.',
          subject_and_action: 'Hands shielding clay lamp.',
          visual_description: 'Rain droplets glowing beside wick.',
          lighting_and_atmosphere: 'Warm practical key light.',
          color_palette: 'Amber, deep indigo',
          animation_or_motion: 'Subtle flicker and rain streaks.',
          required_asset_types: ['keyframe_image', 'video_clip'],
          text_or_captions: 'Soft rain begins outside.',
          transition_to_next: 'Cross dissolve',
          audio_sync_cue: 'Sync pluck to first droplet.',
        },
        {
          scene_number: 2,
          duration_seconds: 20,
          purpose: 'Emotional payoff',
          shot_type: 'Medium wide',
          camera_movement: 'Slow pull back',
          composition_and_framing: 'Window framed symmetrically.',
          subject_and_action: 'Lantern resting steadily.',
          visual_description: 'Warm interior against dusk rain.',
          lighting_and_atmosphere: 'Soft golden bounce.',
          color_palette: 'Gold, slate blue',
          animation_or_motion: 'Gentle zoom out.',
          required_asset_types: ['keyframe_image', 'video_clip', 'captions'],
          text_or_captions: 'Light stays steady until morning.',
          transition_to_next: 'Fade to black',
          audio_sync_cue: 'Hold fade on final chord.',
        },
      ],
      asset_requirements: [
        {
          asset_id: 'asset_kf_01',
          asset_type: 'keyframe_image',
          specification: '9:16 high-resolution dusk keyframes.',
          aspect_ratio: '9:16',
          scene_numbers: [1, 2],
          quantity: 2,
          license_check_required: true,
        },
      ],
      rights_note: 'Check tool terms for every generated asset.',
      template_version: 'visual-template/1.0.0',
    },
    voice_requirements: {
      required: true,
      mode: 'human_or_authorized_tts',
      language_code: 'kn',
      native_review_required: true,
      authorized_consent_required: true,
      notes: ['Never clone a real person’s voice without written consent.'],
    },
    asset_requirements: [
      {
        asset_id: 'asset_kf_01',
        asset_type: 'keyframe_image',
        specification: '9:16 high-resolution dusk keyframes.',
        aspect_ratio: '9:16',
        scene_numbers: [1, 2],
        quantity: 2,
        license_check_required: true,
      },
    ],
    originality_and_rights: {
      overall_status: 'needs_review',
      legal_clearance_claimed: false,
      human_review_required: true,
      automated_similarity_checked: false,
      disclaimer:
        'Not legal advice. A completed checklist is not proof of copyright clearance.',
      checklist: makeChecklist('pending'),
      risk_warnings: ['No automated audio/visual similarity scan was run.'],
    },
    generation_instructions: {
      phase4_execution_only: true,
      vendor_neutral: true,
      music_audio: {
        enabled: true,
        applicable: true,
        vocal_target: 'VOCAL',
        style_targets: ['ROMANTIC_EMOTIONAL'],
        tempo_bpm_min: 72,
        tempo_bpm_max: 86,
        guidance: 'Compose original acoustic track.',
      },
      image_generation: {
        enabled: true,
        aspect_ratio: '9:16',
        keyframe_count: 2,
        guidance: 'Generate original keyframes.',
      },
      video_generation: {
        enabled: true,
        aspect_ratio: '9:16',
        scene_count: 2,
        target_duration_seconds: 30,
        guidance: 'Animate scenes smoothly.',
      },
      voice_tts: {
        enabled: true,
        required: true,
        mode: 'human_or_authorized_tts',
        language_code: 'kn',
        guidance: 'Use consented speaker only.',
      },
      motion_graphics: {
        enabled: true,
        captions_required: true,
        language_code: 'kn',
        guidance: 'Burn in readable captions.',
      },
      ffmpeg_render: {
        enabled: true,
        aspect_ratio: '9:16',
        target_duration_seconds: 30,
        container: 'mp4',
        loudness_target_lufs: -14,
        true_peak_dbtp: -1,
        guidance: 'Final render with H.264/AAC.',
      },
    },
    ...overrides,
  }
}

function makePackageResponse(): AiCreativePackageResponse {
  const manifest = makeManifest()
  const dirs = [
    makeDirection('dir_lantern', 'Lantern Song Story'),
    makeDirection('dir_courtyard', 'Courtyard Morning Tribute'),
    makeDirection('dir_train', 'Quiet Train Window'),
  ]
  return {
    meta: meta(),
    basis: 'creator',
    min_items: 3,
    persistence_note:
      'API is read-only; no creative packages are stored on the server.',
    data: {
      schema_version: 'creative-package/1.0.0',
      manifest_schema_version: MANIFEST_SCHEMA_VERSION,
      package_id: manifest.package_id,
      package_version: manifest.package_version,
      generation_method: 'deterministic_template',
      generated_at: NOW,
      opportunity_key: TEST_OPP_KEY,
      opportunity_theme: manifest.opportunity_theme,
      category: manifest.category,
      format_type: manifest.format_type,
      language_code: manifest.language_code,
      country_basis: manifest.country_basis,
      creator_country: manifest.creator_country,
      discovery_country: manifest.discovery_country,
      aspect_ratio: manifest.aspect_ratio,
      target_duration_seconds: manifest.target_duration_seconds,
      data_origin: 'test',
      status: 'needs_review',
      template_versions: manifest.template_versions,
      evidence_snapshot: manifest.evidence_and_provenance,
      selected_direction: dirs[0],
      alternative_directions: dirs,
      script_plan: manifest.script,
      audio_direction: manifest.audio_direction,
      visual_direction: manifest.visual_direction,
      originality_review: manifest.originality_and_rights,
      manifest,
      validation: {
        valid: true,
        status: 'needs_review',
        errors: [],
        warnings: ['7 checklist items pending review.'],
      },
    },
  }
}

afterEach(async () => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.localStorage.clear()
  document.documentElement.className = ''
  await browserPage.viewport(1280, 900)
})

describe('manifest-schema validation & security', () => {
  it('accepts a valid manifest with pending items as needs_review', () => {
    const manifest = makeManifest()
    const result = validateManifestClient(manifest)
    expect(result.valid).toBe(true)
    expect(result.status).toBe('needs_review')
    expect(result.errors).toEqual([])
  })

  it('marks structurally valid manifest as validated when all checklist items are acknowledged', () => {
    const manifest = makeManifest()
    manifest.originality_and_rights.checklist = makeChecklist('confirmed')
    const result = validateManifestClient(manifest)
    expect(result.valid).toBe(true)
    expect(result.status).toBe('validated')
    expect(result.warnings.join(' ')).toMatch(/Not legal advice/i)
  })

  it('rejects unknown top-level keys', () => {
    const bad = { ...makeManifest(), surpriseExtraKey: 'nope' }
    const result = validateManifestClient(bad)
    expect(result.valid).toBe(false)
    expect(result.status).toBe('invalid')
  })

  it('rejects forbidden restricted keys such as viralScore and estimatedRpm', () => {
    const bad = {
      ...makeManifest(),
      viralScore: 99,
      estimatedRpm: 12.5,
    }
    const result = validateManifestClient(bad)
    expect(result.valid).toBe(false)
    expect(result.errors.join(' ')).toContain('viralScore')
    expect(result.errors.join(' ')).toContain('estimatedRpm')
  })

  it('rejects script injection, unsafe URLs, and path traversal', () => {
    const withScript = makeManifest()
    withScript.script.synopsis = '<script>alert(1)</script>'
    expect(validateManifestClient(withScript).valid).toBe(false)

    const withJsUrl = makeManifest()
    withJsUrl.script.hook_concept = 'javascript:alert(1)'
    expect(validateManifestClient(withJsUrl).valid).toBe(false)

    const withFileUrl = makeManifest()
    withFileUrl.visual_direction.style_summary = 'file:///etc/passwd'
    expect(validateManifestClient(withFileUrl).valid).toBe(false)

    const withTraversal = makeManifest()
    withTraversal.audio_direction.voiceover_requirements = '../secrets/key.pem'
    expect(validateManifestClient(withTraversal).valid).toBe(false)
  })

  it('rejects oversized manifest JSON before JSON.parse and malformed JSON', () => {
    const huge = ' '.repeat(MAX_MANIFEST_BYTES + 10)
    const bigRes = parseImportedManifestJson(huge)
    expect(bigRes.valid).toBe(false)
    expect(bigRes.errors[0]).toMatch(/maximum size/)

    const malformed = parseImportedManifestJson('{ not valid json')
    expect(malformed.valid).toBe(false)
    expect(malformed.errors[0]).toMatch(/Malformed JSON/)
  })

  it('rejects scene timing sum mismatch and non-contiguous timestamps', () => {
    const mismatch = makeManifest()
    mismatch.script.scenes[0].duration_seconds = 15
    mismatch.script.scenes[0].end_second = 15
    mismatch.script.scenes[1].start_second = 15
    mismatch.script.scenes[1].end_second = 35
    const res = validateManifestClient(mismatch)
    expect(res.valid).toBe(false)
    expect(res.errors.join(' ')).toMatch(
      /does not match target_duration_seconds/
    )

    const gap = makeManifest()
    gap.script.scenes[1].start_second = 12
    expect(validateManifestClient(gap).valid).toBe(false)
  })

  it('enforces short_form <= 180s and required checklist IDs & disclaimers', () => {
    const tooLong = makeManifest({
      format_type: 'short_form',
      target_duration_seconds: 200,
    })
    tooLong.script.target_duration_seconds = 200
    tooLong.script.scenes[1].duration_seconds = 190
    tooLong.script.scenes[1].end_second = 200
    tooLong.visual_direction.scenes[1].duration_seconds = 190
    expect(validateManifestClient(tooLong).errors.join(' ')).toMatch(/<= 180s/)

    const missingCheck = makeManifest()
    missingCheck.originality_and_rights.checklist =
      missingCheck.originality_and_rights.checklist.slice(0, 6)
    expect(validateManifestClient(missingCheck).errors.join(' ')).toMatch(
      /missing required IDs/i
    )

    const badLegal = makeManifest()
    badLegal.originality_and_rights.legal_clearance_claimed = true
    expect(validateManifestClient(badLegal).errors.join(' ')).toMatch(
      /legal_clearance_claimed must be false/
    )
  })

  it('exports Markdown without source video titles, creator names, or raw view counts', () => {
    const md = manifestToMarkdown(makeManifest())
    expect(md).toContain('# Production Manifest: Lantern Song Story')
    expect(md).not.toContain('Amma Magana Haadu')
    expect(md).not.toContain('Synthetic channel a1')
    expect(md).toContain('Not legal advice')
  })

  it('rejects __proto__, constructor, and prototype keys including inside template_versions', () => {
    const withProtoInTemplates = JSON.stringify(makeManifest()).replace(
      '"package":"1.0.0"',
      '"package":"1.0.0","__proto__":{"polluted":"yes"}'
    )
    const protoRes = parseImportedManifestJson(withProtoInTemplates)
    expect(protoRes.valid).toBe(false)
    expect(protoRes.status).toBe('invalid')
    expect(protoRes.errors.join(' ')).toContain('__proto__')

    const withConstructor = JSON.stringify(makeManifest()).replace(
      '"package":"1.0.0"',
      '"package":"1.0.0","constructor":"bad"'
    )
    const ctorRes = parseImportedManifestJson(withConstructor)
    expect(ctorRes.valid).toBe(false)
    expect(ctorRes.errors.join(' ')).toContain('constructor')

    const withPrototype = JSON.stringify(makeManifest()).replace(
      '"package":"1.0.0"',
      '"package":"1.0.0","prototype":"bad"'
    )
    const prototypeRes = parseImportedManifestJson(withPrototype)
    expect(prototypeRes.valid).toBe(false)
    expect(prototypeRes.errors.join(' ')).toContain('prototype')

    const withExtraForbidden = {
      ...makeManifest(),
      acceleration: 1.5,
      vph24h: 120,
      viewsPerSubscriber: 4,
    }
    const extraRes = validateManifestClient(withExtraForbidden)
    expect(extraRes.valid).toBe(false)
    expect(extraRes.errors.join(' ')).toContain('acceleration')
    expect(extraRes.errors.join(' ')).toContain('vph24h')
    expect(extraRes.errors.join(' ')).toContain('viewsPerSubscriber')
  })

  it('enforces backend category enum, integer durations, and semantic invariants', () => {
    const badCat = {
      ...makeManifest(),
      category: 'NORMAL_NON_AI',
    }
    expect(validateManifestClient(badCat).valid).toBe(false)

    const floatDur = makeManifest()
    floatDur.script.scenes[0].duration_seconds = 10.5
    floatDur.script.scenes[0].end_second = 10.5
    floatDur.script.scenes[1].start_second = 10.5
    floatDur.script.scenes[1].duration_seconds = 19.5
    floatDur.visual_direction.scenes[0].duration_seconds = 10.5
    floatDur.visual_direction.scenes[1].duration_seconds = 19.5
    expect(validateManifestClient(floatDur).valid).toBe(false)

    const badCountry = makeManifest({
      country_basis: 'creator',
      creator_country: 'IN',
      discovery_country: 'US',
    })
    expect(validateManifestClient(badCountry).errors.join(' ')).toMatch(
      /discovery_country must be null/
    )

    const badSim = makeManifest()
    badSim.originality_and_rights.automated_similarity_checked = true
    expect(validateManifestClient(badSim).errors.join(' ')).toMatch(
      /automated_similarity_checked must be false/
    )

    const badStatus = makeManifest({ status: 'validated' })
    expect(validateManifestClient(badStatus).errors.join(' ')).toMatch(
      /status cannot be "validated"/
    )

    const dupChecklist = makeManifest()
    dupChecklist.originality_and_rights.checklist[1].id =
      dupChecklist.originality_and_rights.checklist[0].id
    expect(validateManifestClient(dupChecklist).errors.join(' ')).toMatch(
      /duplicate id/
    )

    const badCueCount = makeManifest()
    badCueCount.audio_direction.scene_music_cues =
      badCueCount.audio_direction.scene_music_cues.slice(0, 1)
    expect(validateManifestClient(badCueCount).errors.join(' ')).toMatch(
      /scene_music_cues count/
    )

    const badHumanReview = makeManifest()
    badHumanReview.originality_and_rights.checklist[0].requires_human_review = false
    expect(validateManifestClient(badHumanReview).errors.join(' ')).toMatch(
      /requires_human_review must be true/
    )
  })

  it('saves, loads, and clears local drafts safely', () => {
    const manifest = makeManifest()
    expect(saveLocalDraft(TEST_OPP_KEY, manifest)).toBe(true)
    const loaded = loadLocalDraft(TEST_OPP_KEY)
    expect(loaded?.package_id).toBe(manifest.package_id)

    // Semantically invalid draft is rejected by full validateManifestClient check
    const invalidDraft = makeManifest({ status: 'validated' })
    window.localStorage.setItem(
      `viraltrack:creative-studio-draft:${TEST_OPP_KEY}`,
      JSON.stringify(invalidDraft)
    )
    expect(loadLocalDraft(TEST_OPP_KEY)).toBeNull()

    expect(clearLocalDraft(TEST_OPP_KEY)).toBe(true)
    expect(loadLocalDraft(TEST_OPP_KEY)).toBeNull()
  })

  it('formats long_form Markdown without short-form label and escapes table pipes/newlines', () => {
    const longManifest = makeManifest({
      format_type: 'long_form',
      target_duration_seconds: 240,
      creator_country: null,
      discovery_country: 'US',
      country_basis: 'discovery',
    })
    longManifest.evidence_and_provenance.format_type = 'long_form'
    longManifest.evidence_and_provenance.format_note =
      'Long-form metadata duration tag.'
    longManifest.script.format_type = 'long_form'
    longManifest.script.target_duration_seconds = 240
    longManifest.script.scenes[0].duration_seconds = 100
    longManifest.script.scenes[0].end_second = 100
    longManifest.script.scenes[1].start_second = 100
    longManifest.script.scenes[1].duration_seconds = 140
    longManifest.script.scenes[1].end_second = 240
    longManifest.visual_direction.scenes[0].duration_seconds = 100
    longManifest.visual_direction.scenes[1].duration_seconds = 140
    longManifest.visual_direction.scenes[0].shot_type = 'Wide | Low\nAngle'
    const md = manifestToMarkdown(longManifest)
    expect(md).not.toContain('Duration tag ≤ 180 s')
    expect(md).not.toContain('not a verified YouTube Short')
    expect(md).toContain('Long-form metadata duration tag.')
    expect(md).toContain('**Discovery country:** US')
    expect(md).toContain('Wide \\| Low Angle')
  })
})

describe('CreativeStudioWorkspace integration', () => {
  const pkgPath = `/api/v1/ai/opportunities/${encodeURIComponent(TEST_OPP_KEY)}/creative-package`
  const studioRoutes = () =>
    api({
      [pkgPath]: json(makePackageResponse()),
      [`/api/v1/ai/opportunities/${TEST_OPP_KEY}/creative-package`]: json(
        makePackageResponse()
      ),
    })

  it('loads from API, separates evidence from suggestions, edits script & checklist, and rejects bad JSON import', async () => {
    const { screen } = await renderApp(
      `/ai/briefs?opp=${encodeURIComponent(TEST_OPP_KEY)}`,
      studioRoutes()
    )

    // Header badges & local persistence notice
    await expect
      .element(
        screen.getByRole('heading', { level: 2, name: 'Lantern Song Story' })
      )
      .toBeInTheDocument()
    await expect.element(screen.getByText('TEST data')).toBeInTheDocument()
    await expect
      .element(
        screen.getByText(/Drafts are saved locally in this browser only/)
      )
      .toBeInTheDocument()
    await expect
      .element(screen.getByText('Observed evidence (reference)'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText('Creative suggestions (editable)'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/not a verified YouTube Short/i).first())
      .toBeInTheDocument()

    // No serious accessibility or heading/landmark issues
    expect(await seriousViolations(screen.container)).toEqual([])
    expect(await structureViolations(screen.container)).toEqual([])

    // Keyboard tab navigation: Concepts tab
    const evidenceTab = screen.getByRole('tab', {
      name: /Evidence & Dimensions/,
    })
    await userEvent.click(evidenceTab)
    await userEvent.keyboard('{ArrowRight}')
    await expect
      .element(screen.getByText('Creative concepts (3)'))
      .toBeInTheDocument()

    // Edit script voiceover & duration to trigger mismatch alert
    await userEvent.click(
      screen.getByRole('tab', { name: /Script & Storyboard/ })
    )
    const voBox = screen.getByLabelText('Voiceover').first()
    await userEvent.fill(voBox, 'Updated original rain opening line.')
    const durInput = screen
      .getByLabelText('Duration (s)', { exact: true })
      .first()
    await userEvent.fill(durInput, '15')
    await expect
      .element(screen.getByText('Scene duration mismatch'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByTestId('scene-duration-sum'))
      .toHaveTextContent('Total: 35s / 30s')

    // Fix duration back to 10s
    await userEvent.fill(durInput, '10')
    await expect
      .element(screen.getByText('Scene duration mismatch'))
      .not.toBeInTheDocument()

    // Audio & Visual tabs render cleanly
    await userEvent.click(screen.getByRole('tab', { name: /Audio \/ Music/ }))
    await expect
      .element(screen.getByText('Arrangement sections'))
      .toBeInTheDocument()

    await userEvent.click(screen.getByRole('tab', { name: /Visual Direction/ }))
    await expect
      .element(screen.getByText('Aggregated asset requirements (1)'))
      .toBeInTheDocument()

    // Toggle all 7 originality checklist items -> validated status
    await userEvent.click(
      screen.getByRole('tab', { name: /Originality & Rights/ })
    )
    await expect
      .element(
        screen
          .getByText(
            /Not legal advice\. A completed checklist is not proof of copyright clearance\./
          )
          .first()
      )
      .toBeInTheDocument()
    const selects = screen.container.querySelectorAll('select[id^="cs-check-"]')
    expect(selects.length).toBe(7)
    for (const sel of selects) {
      await userEvent.selectOptions(sel as HTMLSelectElement, 'confirmed')
    }
    await expect
      .element(screen.getByText('Validated (structurally)'))
      .toBeInTheDocument()

    // Manifest tab shows updated voiceover and rejects unsafe JSON import
    await userEvent.click(
      screen.getByRole('tab', { name: /Manifest & Export/ })
    )
    await expect
      .element(screen.getByText(/Updated original rain opening line\./))
      .toBeInTheDocument()

    const badFile = new File(
      [JSON.stringify({ ...makeManifest(), viralScore: 99 })],
      'bad.json',
      { type: 'application/json' }
    )
    const fileInput = screen.container.querySelector(
      'input[type="file"]'
    ) as HTMLInputElement
    await userEvent.upload(fileInput, badFile)
    await expect
      .element(screen.getByText('Manifest import rejected'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/viralScore/).first())
      .toBeInTheDocument()
  })

  it('rejects oversized file before calling file.text()', async () => {
    const { screen } = await renderApp(
      `/ai/briefs?opp=${encodeURIComponent(TEST_OPP_KEY)}`,
      studioRoutes()
    )
    await expect
      .element(
        screen.getByRole('heading', { level: 2, name: 'Lantern Song Story' })
      )
      .toBeInTheDocument()

    const oversized = new File(
      ['x'.repeat(MAX_MANIFEST_BYTES + 1)],
      'huge.json',
      { type: 'application/json' }
    )
    const textSpy = vi.spyOn(File.prototype, 'text')
    const fileInput = screen.container.querySelector(
      'input[type="file"]'
    ) as HTMLInputElement
    await userEvent.upload(fileInput, oversized)

    await expect
      .element(screen.getByText('Manifest import rejected'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/exceeds maximum size/i))
      .toBeInTheDocument()
    expect(textSpy).not.toHaveBeenCalled()
  })

  it('preserves saved local draft for oppKey B when switching oppKey A -> B', async () => {
    const oppKeyB = 'AI_MUSIC_VIDEO|short_form|hi|IN|creator'
    const pkgA = makePackageResponse()
    const manifestB = makeManifest({
      package_id: 'pkg_test_002',
      opportunity_key: oppKeyB,
      creative_direction_title: 'Breeze Over River',
    })
    manifestB.evidence_and_provenance.opportunity_key = oppKeyB
    const pkgB: AiCreativePackageResponse = {
      ...pkgA,
      data: {
        ...pkgA.data,
        package_id: manifestB.package_id,
        opportunity_key: oppKeyB,
        selected_direction: makeDirection('dir_b', 'Breeze Over River'),
        alternative_directions: [makeDirection('dir_b', 'Breeze Over River')],
        manifest: manifestB,
      },
    }

    const savedDraftB = makeManifest({
      package_id: 'pkg_test_002',
      opportunity_key: oppKeyB,
      creative_direction_title: 'Breeze Saved Local Draft',
    })
    savedDraftB.evidence_and_provenance.opportunity_key = oppKeyB
    expect(saveLocalDraft(oppKeyB, savedDraftB)).toBe(true)

    const routes = api({
      [`/api/v1/ai/opportunities/${encodeURIComponent(TEST_OPP_KEY)}/creative-package`]:
        json(pkgA),
      [`/api/v1/ai/opportunities/${TEST_OPP_KEY}/creative-package`]: json(pkgA),
      [`/api/v1/ai/opportunities/${encodeURIComponent(oppKeyB)}/creative-package`]:
        json(pkgB),
      [`/api/v1/ai/opportunities/${oppKeyB}/creative-package`]: json(pkgB),
    })

    const { screen, router } = await renderApp(
      `/ai/briefs?opp=${encodeURIComponent(TEST_OPP_KEY)}`,
      routes
    )
    await expect
      .element(
        screen.getByRole('heading', { level: 2, name: 'Lantern Song Story' })
      )
      .toBeInTheDocument()

    await router.navigate({
      to: '/ai/briefs',
      search: { opp: oppKeyB },
    })

    await expect
      .element(
        screen.getByRole('heading', {
          level: 2,
          name: 'Breeze Saved Local Draft',
        })
      )
      .toBeInTheDocument()
    expect(loadLocalDraft(oppKeyB)?.creative_direction_title).toBe(
      'Breeze Saved Local Draft'
    )
  })

  it('preserves local edits when Regenerate duration is invalid', async () => {
    const { screen } = await renderApp(
      `/ai/briefs?opp=${encodeURIComponent(TEST_OPP_KEY)}`,
      studioRoutes()
    )
    await expect
      .element(
        screen.getByRole('heading', { level: 2, name: 'Lantern Song Story' })
      )
      .toBeInTheDocument()

    await userEvent.click(
      screen.getByRole('tab', { name: /Script & Storyboard/ })
    )
    const voBox = screen.getByLabelText('Voiceover').first()
    await userEvent.fill(voBox, 'Keep this local edit intact.')

    const targetDur = screen.getByLabelText('Target duration (s)')
    await userEvent.fill(targetDur, '200')
    await userEvent.click(screen.getByRole('button', { name: 'Regenerate' }))

    await expect
      .element(
        screen.getByText(
          /Short-form target duration must be between 15 and 180 seconds\./
        )
      )
      .toBeInTheDocument()
    await expect.element(voBox).toHaveValue('Keep this local edit intact.')
    expect(loadLocalDraft(TEST_OPP_KEY)?.script.scenes[0].voiceover).toBe(
      'Keep this local edit intact.'
    )
  })

  it('does not display "Duration tag ≤ 180 s" for long_form manifests', async () => {
    const oppKeyLong = 'AI_MUSIC_VIDEO|long_form|kn|IN|creator'
    const longManifest = makeManifest({
      package_id: 'pkg_long_001',
      opportunity_key: oppKeyLong,
      format_type: 'long_form',
      target_duration_seconds: 240,
      creative_direction_title: 'Long Form Dusk Symphony',
    })
    longManifest.evidence_and_provenance.opportunity_key = oppKeyLong
    longManifest.evidence_and_provenance.format_type = 'long_form'
    longManifest.evidence_and_provenance.format_note =
      'Format reflects collected metadata; verify final publishing specs manually.'
    longManifest.script.format_type = 'long_form'
    longManifest.script.target_duration_seconds = 240
    longManifest.script.scenes[0].duration_seconds = 100
    longManifest.script.scenes[0].end_second = 100
    longManifest.script.scenes[1].start_second = 100
    longManifest.script.scenes[1].duration_seconds = 140
    longManifest.script.scenes[1].end_second = 240
    longManifest.visual_direction.scenes[0].duration_seconds = 100
    longManifest.visual_direction.scenes[1].duration_seconds = 140

    const pkg = makePackageResponse()
    const longPkg: AiCreativePackageResponse = {
      ...pkg,
      data: {
        ...pkg.data,
        package_id: longManifest.package_id,
        opportunity_key: oppKeyLong,
        format_type: 'long_form',
        target_duration_seconds: 240,
        manifest: longManifest,
      },
    }

    const { screen } = await renderApp(
      `/ai/briefs?opp=${encodeURIComponent(oppKeyLong)}`,
      api({
        [`/api/v1/ai/opportunities/${encodeURIComponent(oppKeyLong)}/creative-package`]:
          json(longPkg),
        [`/api/v1/ai/opportunities/${oppKeyLong}/creative-package`]:
          json(longPkg),
      })
    )

    await expect
      .element(
        screen.getByRole('heading', {
          level: 2,
          name: 'Long Form Dusk Symphony',
        })
      )
      .toBeInTheDocument()
    expect(screen.container.textContent).not.toContain('Duration tag ≤ 180 s')
    expect(screen.container.textContent).not.toContain(
      'not a verified YouTube Short'
    )
    expect(screen.container.textContent).toContain(
      'Format reflects collected metadata; verify final publishing specs manually.'
    )
  })
})
