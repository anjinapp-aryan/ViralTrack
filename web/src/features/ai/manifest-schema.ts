/**
 * Client-side schema validation, safe import/export, Markdown formatting and browser-local
 * draft helpers for Phase 3D production manifests (`production-manifest/1.0.0`).
 *
 * Uses Zod v4 directly (no extra dependencies). All checks are read-only / local to the browser;
 * nothing is transmitted to a server. Validation confirms structural integrity only — never
 * legal clearance or copyright safety.
 */
import { z } from 'zod'
import type { ProductionManifest } from '@/lib/api/client'

export const MANIFEST_SCHEMA_VERSION = 'production-manifest/1.0.0' as const
export const MAX_MANIFEST_BYTES = 512 * 1024

export const REQUIRED_CHECKLIST_IDS = [
  'orig_new_work',
  'orig_no_voice_clone',
  'orig_own_identity',
  'rights_tool_terms',
  'rights_disclosure',
  'rights_third_party_assets',
  'rights_legal_review',
] as const

export const FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  '__proto__',
  'constructor',
  'prototype',
  'proto',
  'acceleration',
  'outlierscore',
  'outlierscoreageadjusted',
  'outlierscorenexlev',
  'outlierscorerolling',
  'outlierscoreperiod',
  'outlierband',
  'viralscore',
  'projected30dviews',
  'estimatedrpm',
  'estimatedrpmrange',
  'isshort',
  'semanticscore',
  'shortformlabel',
  'baselinemedianviews',
  'baselinemedianviewsperiod',
  'vsr',
  'scoreband',
  'viewvelocity',
  'breakoutscore',
  'discoveryscore',
  'viewsperfollower',
  'viewsperhour24h',
  'viewspersubscriber',
  'viewsgained24h',
  'vph24h',
  'transcript',
  'rawpayload',
  'apikey',
  'password',
  'secret',
  'accesstoken',
  'cookie',
])

const DRAFT_STORAGE_PREFIX = 'viraltrack:creative-studio-draft:'
const DURATION_TOLERANCE = 0.05

const SCRIPT_INJECTION_PATTERNS: readonly { pattern: RegExp; label: string }[] =
  [
    { pattern: /<\s*script\b/i, label: 'embedded <script> tag' },
    { pattern: /\bjavascript\s*:/i, label: 'javascript: URI' },
    { pattern: /\bvbscript\s*:/i, label: 'vbscript: URI' },
    { pattern: /\bdata\s*:\s*text\/html/i, label: 'data:text/html URI' },
    {
      pattern: /\bon(?:error|load|click|mouseover)\s*=/i,
      label: 'inline HTML event handler',
    },
  ]

const PATH_TRAVERSAL_PATTERN = /\.\.(?:\/|\\)/
const SCHEME_PATTERN = /(?:^|[\s"'`(])([a-zA-Z][a-zA-Z0-9+.-]*):\/\//g
const OPAQUE_UNSAFE_SCHEME_PATTERN =
  /(?:^|[\s"'`(])(file|ftp|ftps|blob|mailto|javascript|vbscript|data)(?=(?<!data):|:\s*(?:[a-z0-9.+-]+\/[a-z0-9.+-]+|;|base64\b))/i

const ASPECT_RATIO_VALUES = ['16:9', '9:16', '1:1'] as const
const CATEGORY_VALUES = [
  'AI_MUSIC_VIDEO',
  'AI_MUSIC_AUDIO',
  'AI_VIDEO_WITH_MUSIC',
  'AI_NORMAL_VIDEO',
] as const
const FORMAT_VALUES = ['short_form', 'long_form', 'live', 'unknown'] as const
const COUNTRY_BASIS_VALUES = ['creator', 'discovery'] as const
const DATA_ORIGIN_VALUES = ['real_provider_data', 'demo', 'test'] as const
const LIFECYCLE_VALUES = [
  'emerging',
  'developing',
  'established',
  'cooling',
  'insufficient_evidence',
] as const
const OBS_SOURCE_VALUES = [
  'not_requested',
  'unavailable',
  'partial',
  'available',
] as const
const VOCAL_VALUES = ['VOCAL', 'INSTRUMENTAL', 'UNKNOWN'] as const
const RISK_VALUES = ['low', 'moderate', 'high'] as const
const CHECKLIST_STATUS_VALUES = [
  'pending',
  'confirmed',
  'not_applicable',
] as const
const MANIFEST_STATUS_VALUES = [
  'draft',
  'needs_review',
  'validated',
  'invalid',
] as const

const themeSchema = z
  .object({
    term: z.string(),
    items: z.number().int().min(0),
  })
  .strict()

const evidenceSnapshotSchema = z
  .object({
    opportunity_key: z.string().min(1),
    opportunity_title: z.string().min(1),
    category: z.enum(CATEGORY_VALUES),
    format_type: z.enum(FORMAT_VALUES),
    format_note: z.string(),
    language_code: z.string().nullable(),
    country_basis: z.enum(COUNTRY_BASIS_VALUES),
    creator_country: z.string().nullable(),
    discovery_country: z.string().nullable(),
    country_note: z.string(),
    data_origin: z.enum(DATA_ORIGIN_VALUES),
    supporting_item_count: z.number().int().min(0),
    distinct_creator_count: z.number().int().min(0),
    lifecycle_stage: z.enum(LIFECYCLE_VALUES),
    lifecycle_method_version: z.string(),
    classifier_version: z.string(),
    assessment_method_version: z.string(),
    music_rules_version: z.string(),
    observation_source_status: z.enum(OBS_SOURCE_VALUES),
    recurring_themes: z.array(themeSchema),
    limitations: z.array(z.string()),
    evidence_retention_note: z.string(),
    validation_note: z.string(),
    dimensions: z
      .object({
        momentum: z
          .object({
            level: z.enum(['not_enough_data', 'observed_delta']),
            evidence_label: z.enum([
              'strong_historical_evidence',
              'moderate_historical_evidence',
              'limited_historical_evidence',
              'insufficient_evidence',
            ]),
            eligible_items: z.number().int().min(0),
            total_items: z.number().int().min(0),
            reason: z.string(),
          })
          .strict(),
        freshness: z
          .object({
            level: z.enum(['fresh', 'recent', 'established', 'unknown']),
            reason: z.string(),
          })
          .strict(),
        competition: z
          .object({
            level: z.enum(['low', 'moderate', 'high']),
            group_items: z.number().int().min(0),
            distinct_creators: z.number().int().min(0),
            reason: z.string(),
          })
          .strict(),
        evidence_confidence: z
          .object({
            level: z.enum(['low', 'medium', 'high']),
            supporting_items: z.number().int().min(0),
            strong_ai_evidence: z.number().int().min(0),
            completeness_ratio: z.number().min(0).max(1),
            factors: z.array(z.string()),
          })
          .strict(),
        reproducibility: z
          .object({
            level: z.literal('owner_assessment_required'),
            production_difficulty: z.enum([
              'lower',
              'moderate',
              'higher',
              'unknown',
            ]),
            difficulty_basis: z.string(),
            reason: z.string(),
          })
          .strict(),
      })
      .strict(),
  })
  .strict()

const scriptBeatSchema = z
  .object({
    beat_number: z.number().int().min(1),
    scene_number: z.number().int().min(1),
    name: z.string(),
    purpose: z.string(),
    start_second: z.number().min(0),
    end_second: z.number().min(0),
    duration_seconds: z.number().int().min(1),
  })
  .strict()

const scriptSceneSchema = z
  .object({
    scene_number: z.number().int().min(1),
    label: z.string().min(1),
    purpose: z.string(),
    start_second: z.number().min(0),
    end_second: z.number().min(0),
    duration_seconds: z.number().int().min(1),
    voiceover: z.string(),
    dialogue: z.string().nullable(),
    visual_action: z.string(),
    audio_music_cue: z.string(),
    transition: z.string(),
    notes: z.string(),
  })
  .strict()

const scriptPlanSchema = z
  .object({
    format_type: z.enum(FORMAT_VALUES),
    target_duration_seconds: z.number().int().min(15).max(3600),
    narrative_structure: z.string(),
    hook_window_seconds: z.number().min(0),
    hook_concept: z.string(),
    synopsis: z.string(),
    ending: z.string(),
    cta: z.string().nullable(),
    language_code: z.string().nullable(),
    language_note: z.string(),
    native_quality_verified: z.boolean(),
    creator_country: z.string().nullable(),
    discovery_country: z.string().nullable(),
    beats: z.array(scriptBeatSchema),
    scenes: z.array(scriptSceneSchema).min(1),
    originality_note: z.string(),
    template_version: z.string(),
  })
  .strict()

const arrangementSectionSchema = z
  .object({
    section: z.string(),
    start_second: z.number().min(0),
    end_second: z.number().min(0),
    energy: z.string(),
    description: z.string(),
  })
  .strict()

const sceneMusicCueSchema = z
  .object({
    scene_number: z.number().int().min(1),
    start_second: z.number().min(0),
    end_second: z.number().min(0),
    cue_type: z.string(),
    energy_level: z.string(),
    music_cue: z.string(),
    sfx_cue: z.string(),
  })
  .strict()

const audioDirectionSchema = z
  .object({
    applicable: z.boolean(),
    vocal_target: z.enum(VOCAL_VALUES),
    vocal_direction: z.string(),
    style_targets: z.array(z.string()),
    observed_vocal_counts: z.record(z.string(), z.number()),
    observed_style_counts: z.record(z.string(), z.number()),
    mood: z.string(),
    genre_direction: z.string(),
    tempo_bpm_min: z.number().nullable(),
    tempo_bpm_max: z.number().nullable(),
    instrumentation: z.array(z.string()),
    emotional_progression: z.array(z.string()),
    arrangement_sections: z.array(arrangementSectionSchema),
    scene_music_cues: z.array(sceneMusicCueSchema),
    sound_effects_and_ambience: z.array(z.string()),
    voiceover_requirements: z.string(),
    mixing_considerations: z.array(z.string()),
    rights_note: z.string(),
    music_rules_version: z.string(),
    template_version: z.string(),
  })
  .strict()

const assetRequirementSchema = z
  .object({
    asset_id: z.string().min(1),
    asset_type: z.string().min(1),
    specification: z.string(),
    aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
    scene_numbers: z.array(z.number().int().min(1)),
    quantity: z.number().int().min(1),
    license_check_required: z.boolean(),
  })
  .strict()

const visualSceneDirectionSchema = z
  .object({
    scene_number: z.number().int().min(1),
    duration_seconds: z.number().int().min(1),
    purpose: z.string(),
    shot_type: z.string(),
    camera_movement: z.string(),
    composition_and_framing: z.string(),
    subject_and_action: z.string(),
    visual_description: z.string(),
    lighting_and_atmosphere: z.string(),
    color_palette: z.string(),
    animation_or_motion: z.string(),
    required_asset_types: z.array(z.string()),
    text_or_captions: z.string(),
    transition_to_next: z.string(),
    audio_sync_cue: z.string(),
  })
  .strict()

const visualDirectionSchema = z
  .object({
    aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
    style_summary: z.string(),
    color_script: z.string(),
    character_consistency_note: z.string(),
    visual_identity_note: z.string(),
    typography_and_captions: z.string(),
    disclosure_reminder: z.string(),
    scenes: z.array(visualSceneDirectionSchema).min(1),
    asset_requirements: z.array(assetRequirementSchema),
    rights_note: z.string(),
    template_version: z.string(),
  })
  .strict()

const checklistItemSchema = z
  .object({
    id: z.string().min(1),
    statement: z.string().min(1),
    status: z.enum(CHECKLIST_STATUS_VALUES),
    risk_level: z.enum(RISK_VALUES),
    requires_human_review: z.boolean(),
    review_guidance: z.string(),
  })
  .strict()

const originalityReviewSchema = z
  .object({
    overall_status: z.enum(MANIFEST_STATUS_VALUES),
    legal_clearance_claimed: z.boolean(),
    human_review_required: z.boolean(),
    automated_similarity_checked: z.boolean(),
    disclaimer: z.string(),
    checklist: z.array(checklistItemSchema),
    risk_warnings: z.array(z.string()),
  })
  .strict()

const voiceRequirementsSchema = z
  .object({
    required: z.boolean(),
    mode: z.string(),
    language_code: z.string().nullable(),
    native_review_required: z.boolean(),
    authorized_consent_required: z.boolean(),
    notes: z.array(z.string()),
  })
  .strict()

const generationInstructionsSchema = z
  .object({
    phase4_execution_only: z.boolean(),
    vendor_neutral: z.boolean(),
    music_audio: z
      .object({
        enabled: z.boolean(),
        applicable: z.boolean(),
        vocal_target: z.enum(VOCAL_VALUES),
        style_targets: z.array(z.string()),
        tempo_bpm_min: z.number().nullable(),
        tempo_bpm_max: z.number().nullable(),
        guidance: z.string(),
      })
      .strict(),
    image_generation: z
      .object({
        enabled: z.boolean(),
        aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
        keyframe_count: z.number().int().min(0),
        guidance: z.string(),
      })
      .strict(),
    video_generation: z
      .object({
        enabled: z.boolean(),
        aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
        scene_count: z.number().int().min(0),
        target_duration_seconds: z.number().min(0),
        guidance: z.string(),
      })
      .strict(),
    voice_tts: z
      .object({
        enabled: z.boolean(),
        required: z.boolean(),
        mode: z.string(),
        language_code: z.string().nullable(),
        guidance: z.string(),
      })
      .strict(),
    motion_graphics: z
      .object({
        enabled: z.boolean(),
        captions_required: z.boolean(),
        language_code: z.string().nullable(),
        guidance: z.string(),
      })
      .strict(),
    ffmpeg_render: z
      .object({
        enabled: z.boolean(),
        aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
        target_duration_seconds: z.number().min(0),
        container: z.string(),
        loudness_target_lufs: z.number(),
        true_peak_dbtp: z.number(),
        guidance: z.string(),
      })
      .strict(),
  })
  .strict()

export const productionManifestSchema = z
  .object({
    schema_version: z.literal(MANIFEST_SCHEMA_VERSION),
    package_id: z.string().min(1),
    package_version: z.string().min(1),
    generation_method: z.literal('deterministic_template'),
    generated_at: z.string().nullable(),
    opportunity_key: z.string().min(1),
    opportunity_theme: z.string(),
    category: z.enum(CATEGORY_VALUES),
    format_type: z.enum(FORMAT_VALUES),
    language_code: z.string().nullable(),
    country_basis: z.enum(COUNTRY_BASIS_VALUES),
    creator_country: z.string().nullable(),
    discovery_country: z.string().nullable(),
    aspect_ratio: z.enum(ASPECT_RATIO_VALUES),
    target_duration_seconds: z.number().int().min(15).max(3600),
    creative_direction_id: z.string().min(1),
    creative_direction_title: z.string().min(1),
    status: z.enum(MANIFEST_STATUS_VALUES),
    template_versions: z.record(z.string(), z.string()),
    assumptions_and_limitations: z.array(z.string()),
    evidence_and_provenance: evidenceSnapshotSchema,
    script: scriptPlanSchema,
    audio_direction: audioDirectionSchema,
    visual_direction: visualDirectionSchema,
    voice_requirements: voiceRequirementsSchema,
    asset_requirements: z.array(assetRequirementSchema),
    originality_and_rights: originalityReviewSchema,
    generation_instructions: generationInstructionsSchema,
  })
  .strict()

export type ClientManifestValidation = {
  valid: boolean
  errors: string[]
  warnings: string[]
  status: 'validated' | 'needs_review' | 'invalid'
  manifest?: ProductionManifest
}

function normalizeKey(key: string): string {
  return key.toLowerCase().replace(/[_-]/g, '')
}

function utf8ByteLength(text: string): number {
  if (typeof TextEncoder !== 'undefined') {
    return new TextEncoder().encode(text).byteLength
  }
  return text.length * 2
}

function scanSafetyIssues(
  value: unknown,
  path: string,
  errors: string[],
  seen = new WeakSet<object>()
): void {
  if (value === null || value === undefined) return
  if (typeof value === 'string') {
    for (const { pattern, label } of SCRIPT_INJECTION_PATTERNS) {
      if (pattern.test(value)) {
        errors.push(`Unsafe content at ${path}: ${label} is not allowed.`)
      }
    }
    if (PATH_TRAVERSAL_PATTERN.test(value)) {
      errors.push(`Unsafe path traversal sequence at ${path}.`)
    }
    SCHEME_PATTERN.lastIndex = 0
    let match: RegExpExecArray | null
    while ((match = SCHEME_PATTERN.exec(value)) !== null) {
      const scheme = match[1].toLowerCase()
      if (scheme !== 'http' && scheme !== 'https') {
        errors.push(
          `Unsupported URL scheme "${scheme}://" at ${path}; only http:// and https:// are permitted.`
        )
      }
    }
    const opaque = OPAQUE_UNSAFE_SCHEME_PATTERN.exec(value)
    if (opaque) {
      const scheme = opaque[1].toLowerCase()
      if (scheme !== 'javascript' && scheme !== 'vbscript') {
        errors.push(
          `Unsupported URL scheme "${scheme}:" at ${path}; only http:// and https:// are permitted.`
        )
      }
    }
    return
  }
  if (typeof value !== 'object') return
  if (seen.has(value)) {
    errors.push(`Circular reference detected at ${path}.`)
    return
  }
  seen.add(value)
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      scanSafetyIssues(value[i], `${path}[${i}]`, errors, seen)
    }
    return
  }
  for (const k of Object.getOwnPropertyNames(value)) {
    const childPath = path ? `${path}.${k}` : k
    if (
      FORBIDDEN_KEYS.has(k.toLowerCase()) ||
      FORBIDDEN_KEYS.has(normalizeKey(k))
    ) {
      errors.push(
        `Forbidden key "${k}" at ${childPath} is not permitted in a production manifest.`
      )
    }
    const v = Object.getOwnPropertyDescriptor(value, k)?.value
    scanSafetyIssues(k, `${childPath} (key)`, errors, seen)
    scanSafetyIssues(v, childPath, errors, seen)
  }
}

function roundSec(value: number): number {
  return Math.round(value * 100) / 100
}

/**
 * Recomputes contiguous `start_second` / `end_second` values from each scene's duration.
 * Does not mutate the input array.
 */
export function recomputeSceneTimings<
  T extends {
    duration_seconds: number
    start_second: number
    end_second: number
  },
>(scenes: readonly T[]): T[] {
  let cursor = 0
  return scenes.map((scene) => {
    const dur =
      Number.isFinite(scene.duration_seconds) && scene.duration_seconds > 0
        ? roundSec(scene.duration_seconds)
        : 0
    const start = roundSec(cursor)
    const end = roundSec(cursor + dur)
    cursor = end
    return {
      ...scene,
      start_second: start,
      end_second: end,
    }
  })
}

export function validateManifestClient(
  data: unknown
): ClientManifestValidation {
  const errors: string[] = []
  const warnings: string[] = []

  // Byte-size guard before deep processing
  let serialized: string
  try {
    serialized = JSON.stringify(data)
    if (typeof serialized !== 'string') {
      return {
        valid: false,
        errors: ['Manifest must be a JSON object.'],
        warnings: [],
        status: 'invalid',
      }
    }
  } catch {
    return {
      valid: false,
      errors: ['Manifest could not be serialized to JSON.'],
      warnings: [],
      status: 'invalid',
    }
  }

  const byteSize = utf8ByteLength(serialized)
  if (byteSize > MAX_MANIFEST_BYTES) {
    return {
      valid: false,
      errors: [
        `Manifest exceeds maximum size (${byteSize} bytes > ${MAX_MANIFEST_BYTES} bytes).`,
      ],
      warnings: [],
      status: 'invalid',
    }
  }

  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    return {
      valid: false,
      errors: ['Manifest root must be a JSON object.'],
      warnings: [],
      status: 'invalid',
    }
  }

  // Recursive security & forbidden-key scan across the raw payload first
  scanSafetyIssues(data, 'manifest', errors)

  // Strict Zod v4 schema validation
  const parsed = productionManifestSchema.safeParse(data)
  if (!parsed.success) {
    for (const issue of parsed.error.issues) {
      const path = issue.path.length > 0 ? issue.path.join('.') : 'root'
      errors.push(`${path}: ${issue.message}`)
    }
    return {
      valid: false,
      errors: [...new Set(errors)],
      warnings,
      status: 'invalid',
    }
  }

  const manifest = parsed.data as ProductionManifest

  if (manifest.generation_method !== 'deterministic_template') {
    errors.push(`generation_method must equal "deterministic_template".`)
  }

  // Country basis mutual exclusivity
  if (
    manifest.country_basis === 'creator' &&
    manifest.discovery_country !== null
  ) {
    errors.push(
      'discovery_country must be null when country_basis is "creator".'
    )
  }
  if (
    manifest.country_basis === 'discovery' &&
    manifest.creator_country !== null
  ) {
    errors.push(
      'creator_country must be null when country_basis is "discovery".'
    )
  }

  // Format duration bounds
  if (
    manifest.format_type === 'short_form' &&
    manifest.target_duration_seconds > 180
  ) {
    errors.push(
      `short_form target_duration_seconds (${manifest.target_duration_seconds}s) must be <= 180s.`
    )
  }
  if (
    manifest.format_type === 'long_form' &&
    manifest.target_duration_seconds <= 180
  ) {
    errors.push(
      `long_form target_duration_seconds (${manifest.target_duration_seconds}s) must be > 180s.`
    )
  }

  // Aspect ratio consistency
  if (manifest.visual_direction.aspect_ratio !== manifest.aspect_ratio) {
    errors.push(
      `visual_direction.aspect_ratio (${manifest.visual_direction.aspect_ratio}) must match manifest aspect_ratio (${manifest.aspect_ratio}).`
    )
  }

  // Script & visual scene timing contiguity
  const scriptScenes = manifest.script.scenes
  const visualScenes = manifest.visual_direction.scenes
  if (
    manifest.script.target_duration_seconds !== manifest.target_duration_seconds
  ) {
    errors.push(
      `script.target_duration_seconds (${manifest.script.target_duration_seconds}s) must match target_duration_seconds (${manifest.target_duration_seconds}s).`
    )
  }

  if (
    manifest.audio_direction.scene_music_cues.length !== scriptScenes.length
  ) {
    errors.push(
      `audio_direction.scene_music_cues count (${manifest.audio_direction.scene_music_cues.length}) must match script.scenes count (${scriptScenes.length}).`
    )
  }

  let cursor = 0
  let durationSum = 0
  for (let i = 0; i < scriptScenes.length; i += 1) {
    const s = scriptScenes[i]
    durationSum += s.duration_seconds
    if (Math.abs(s.start_second - cursor) > DURATION_TOLERANCE) {
      errors.push(
        `Scene ${s.scene_number} start_second (${s.start_second}s) is not contiguous with expected ${roundSec(cursor)}s.`
      )
    }
    const span = s.end_second - s.start_second
    if (Math.abs(span - s.duration_seconds) > DURATION_TOLERANCE) {
      errors.push(
        `Scene ${s.scene_number} span (${roundSec(span)}s) does not match duration_seconds (${s.duration_seconds}s).`
      )
    }
    cursor = s.end_second
  }
  if (
    Math.abs(durationSum - manifest.target_duration_seconds) >
    DURATION_TOLERANCE
  ) {
    errors.push(
      `Total script scene duration (${roundSec(durationSum)}s) does not match target_duration_seconds (${manifest.target_duration_seconds}s).`
    )
  }

  if (visualScenes.length !== scriptScenes.length) {
    errors.push(
      `visual_direction.scenes count (${visualScenes.length}) must match script.scenes count (${scriptScenes.length}).`
    )
  } else {
    for (let i = 0; i < scriptScenes.length; i += 1) {
      const s = scriptScenes[i]
      const v = visualScenes[i]
      if (v.scene_number !== s.scene_number) {
        errors.push(
          `visual_direction.scenes[${i}].scene_number (${v.scene_number}) must match script.scenes[${i}].scene_number (${s.scene_number}).`
        )
      }
      if (
        Math.abs(v.duration_seconds - s.duration_seconds) > DURATION_TOLERANCE
      ) {
        errors.push(
          `visual_direction scene ${v.scene_number} duration (${v.duration_seconds}s) must match script scene ${s.scene_number} duration (${s.duration_seconds}s).`
        )
      }
    }
  }

  // Originality & rights guardrails
  const rights = manifest.originality_and_rights
  if (rights.legal_clearance_claimed !== false) {
    errors.push('originality_and_rights.legal_clearance_claimed must be false.')
  }
  if (rights.human_review_required !== true) {
    errors.push('originality_and_rights.human_review_required must be true.')
  }
  if (rights.automated_similarity_checked !== false) {
    errors.push(
      'originality_and_rights.automated_similarity_checked must be false.'
    )
  }
  if (rights.disclaimer.trim().length === 0) {
    errors.push('originality_and_rights.disclaimer must not be empty.')
  }
  if (rights.checklist.length < REQUIRED_CHECKLIST_IDS.length) {
    errors.push(
      `originality_and_rights.checklist must contain at least ${REQUIRED_CHECKLIST_IDS.length} items.`
    )
  }
  const seenIds = new Set<string>()
  for (let i = 0; i < rights.checklist.length; i += 1) {
    const item = rights.checklist[i]
    if (seenIds.has(item.id)) {
      errors.push(
        `originality_and_rights.checklist contains duplicate id "${item.id}".`
      )
    } else {
      seenIds.add(item.id)
    }
    if (item.requires_human_review !== true) {
      errors.push(
        `originality_and_rights.checklist[${i}].requires_human_review must be true.`
      )
    }
  }
  const missingIds = REQUIRED_CHECKLIST_IDS.filter((id) => !seenIds.has(id))
  if (missingIds.length > 0) {
    errors.push(
      `originality_and_rights.checklist is missing required IDs: ${missingIds.join(', ')}.`
    )
  }

  const pendingItems = rights.checklist.filter(
    (item) => item.status === 'pending'
  )
  if (manifest.status === 'validated' && pendingItems.length > 0) {
    errors.push(
      'status cannot be "validated" while originality_and_rights checklist items remain pending.'
    )
  }

  const dedupedErrors = [...new Set(errors)]
  if (dedupedErrors.length > 0) {
    return {
      valid: false,
      errors: dedupedErrors,
      warnings,
      status: 'invalid',
      manifest,
    }
  }

  if (pendingItems.length > 0) {
    warnings.push(
      `${pendingItems.length} originality/rights checklist item${pendingItems.length === 1 ? ' is' : 's are'} still pending human review.`
    )
    return {
      valid: true,
      errors: [],
      warnings,
      status: 'needs_review',
      manifest,
    }
  }

  warnings.push(
    'Structurally valid manifest with all checklist items acknowledged. Not legal advice or proof of copyright clearance.'
  )
  return {
    valid: true,
    errors: [],
    warnings,
    status: 'validated',
    manifest,
  }
}

/**
 * Safely parses and validates an imported JSON manifest string.
 * Enforces `MAX_MANIFEST_BYTES` BEFORE calling `JSON.parse`.
 */
export function parseImportedManifestJson(
  rawText: string
): ClientManifestValidation {
  if (typeof rawText !== 'string') {
    return {
      valid: false,
      errors: ['Imported manifest content must be text.'],
      warnings: [],
      status: 'invalid',
    }
  }
  const byteSize = utf8ByteLength(rawText)
  if (byteSize > MAX_MANIFEST_BYTES) {
    return {
      valid: false,
      errors: [
        `Imported JSON exceeds maximum size (${byteSize} bytes > ${MAX_MANIFEST_BYTES} bytes).`,
      ],
      warnings: [],
      status: 'invalid',
    }
  }
  const trimmed = rawText.trim()
  if (!trimmed) {
    return {
      valid: false,
      errors: ['Imported file is empty.'],
      warnings: [],
      status: 'invalid',
    }
  }
  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch (err) {
    return {
      valid: false,
      errors: [
        `Malformed JSON: ${err instanceof Error ? err.message : 'parse error'}.`,
      ],
      warnings: [],
      status: 'invalid',
    }
  }
  return validateManifestClient(parsed)
}

export function formatTagNote(
  formatType: ProductionManifest['format_type'],
  formatNote?: string
): string {
  if (formatType === 'short_form') {
    return 'Duration tag ≤ 180 s — not a verified YouTube Short'
  }
  const trimmed = formatNote?.trim()
  if (trimmed) return trimmed
  if (formatType === 'long_form') {
    return 'Duration tag > 180 s — verify final publishing specs manually'
  }
  if (formatType === 'live') {
    return 'Live format tag from collected metadata'
  }
  return 'Format unknown from collected metadata'
}

function mdCell(value: string): string {
  return value
    .replace(/\\/g, '\\\\')
    .replace(/\|/g, '\\|')
    .replace(/\r?\n/g, ' ')
}

/**
 * Renders a human-readable Markdown Phase 4 handoff document.
 * Intentionally excludes source video titles, creator names, or raw view counts.
 */
export function manifestToMarkdown(manifest: ProductionManifest): string {
  const ev = manifest.evidence_and_provenance
  const s = manifest.script
  const a = manifest.audio_direction
  const v = manifest.visual_direction
  const r = manifest.originality_and_rights

  const lines: string[] = [
    `# Production Manifest: ${manifest.creative_direction_title}`,
    '',
    `- **Schema version:** \`${manifest.schema_version}\``,
    `- **Package ID:** \`${manifest.package_id}\` (${manifest.package_version})`,
    `- **Status:** ${manifest.status}`,
    `- **Opportunity key:** \`${manifest.opportunity_key}\``,
    `- **Data origin:** ${ev.data_origin}`,
    `- **Category / Format:** ${manifest.category} / ${manifest.format_type} (${formatTagNote(manifest.format_type, ev.format_note)})`,
    `- **Aspect ratio:** ${manifest.aspect_ratio} · **Target duration:** ${manifest.target_duration_seconds}s`,
    `- **Language:** ${manifest.language_code ?? 'unspecified'} · **Country basis:** ${manifest.country_basis} · **Creator country:** ${manifest.creator_country ?? '—'} · **Discovery country:** ${manifest.discovery_country ?? '—'}`,
    `- **Generation method:** ${manifest.generation_method}`,
    '',
    '> **Originality & Legal Notice:** ' + r.disclaimer,
    '',
    '## Evidence Summary (Aggregate Only — Source Titles/Creators/Views Omitted)',
    '',
    `- **Supporting items:** ${ev.supporting_item_count} · **Distinct creators:** ${ev.distinct_creator_count}`,
    `- **Lifecycle stage:** ${ev.lifecycle_stage}`,
    `- **Momentum:** ${ev.dimensions.momentum.level} (${ev.dimensions.momentum.evidence_label})`,
    `- **Freshness:** ${ev.dimensions.freshness.level}`,
    `- **Competition:** ${ev.dimensions.competition.level}`,
    `- **Evidence confidence:** ${ev.dimensions.evidence_confidence.level}`,
    `- **Reproducibility:** ${ev.dimensions.reproducibility.level} (difficulty: ${ev.dimensions.reproducibility.production_difficulty})`,
    ...(ev.recurring_themes.length > 0
      ? [
          `- **Recurring themes:** ${ev.recurring_themes.map((t) => `${t.term} (×${t.items})`).join(', ')}`,
        ]
      : []),
    ...ev.limitations.map((lim) => `- *Limitation:* ${lim}`),
    '',
    '## Script Plan',
    '',
    `- **Structure:** ${s.narrative_structure}`,
    `- **Hook (${s.hook_window_seconds}s):** ${s.hook_concept}`,
    `- **Synopsis:** ${s.synopsis}`,
    `- **Ending:** ${s.ending}`,
    ...(s.cta ? [`- **CTA:** ${s.cta}`] : []),
    '',
    '### Scenes',
    '',
    ...s.scenes.flatMap((scene) => [
      `#### Scene ${scene.scene_number}: ${scene.label} (${scene.start_second}s – ${scene.end_second}s, ${scene.duration_seconds}s)`,
      `- **Voiceover:** ${scene.voiceover || '—'}`,
      ...(scene.dialogue ? [`- **Dialogue:** ${scene.dialogue}`] : []),
      `- **Visual action:** ${scene.visual_action}`,
      `- **Audio / music cue:** ${scene.audio_music_cue}`,
      `- **Transition:** ${scene.transition}`,
      '',
    ]),
    '## Audio / Music Direction',
    '',
    `- **Vocal target:** ${a.vocal_target}`,
    `- **Mood:** ${a.mood}`,
    `- **Genre direction:** ${a.genre_direction}`,
    `- **Style targets:** ${a.style_targets.join(', ') || 'none specified'}`,
    `- **BPM range:** ${a.tempo_bpm_min ?? '—'} – ${a.tempo_bpm_max ?? '—'}`,
    `- **Voiceover requirements:** ${a.voiceover_requirements}`,
    `- **Rights note:** ${a.rights_note}`,
    '',
    '## Visual Direction & Storyboard',
    '',
    `- **Aspect ratio:** ${v.aspect_ratio}`,
    `- **Style summary:** ${v.style_summary}`,
    `- **Color script:** ${v.color_script}`,
    `- **Character consistency:** ${v.character_consistency_note}`,
    `- **Disclosure reminder:** ${v.disclosure_reminder}`,
    '',
    '| Scene | Duration | Shot | Camera | Lighting | Assets |',
    '| --- | --- | --- | --- | --- | --- |',
    ...v.scenes.map(
      (vs) =>
        `| ${vs.scene_number} | ${vs.duration_seconds}s | ${mdCell(vs.shot_type)} | ${mdCell(vs.camera_movement)} | ${mdCell(vs.lighting_and_atmosphere)} | ${mdCell(vs.required_asset_types.join(', '))} |`
    ),
    '',
    '## Originality & Rights Checklist',
    '',
    ...r.checklist.map((item) => {
      const box =
        item.status === 'confirmed'
          ? '[x]'
          : item.status === 'not_applicable'
            ? '[-]'
            : '[ ]'
      return `- ${box} **${item.id}** (${item.risk_level} risk, status: \`${item.status}\`): ${item.statement}`
    }),
    '',
    '---',
    '_Generated locally from a ViralTrack production manifest. Not legal advice._',
  ]

  return lines.join('\n')
}

export function saveLocalDraft(
  oppKey: string,
  manifest: ProductionManifest
): boolean {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return false
    const serialized = JSON.stringify(manifest)
    if (utf8ByteLength(serialized) > MAX_MANIFEST_BYTES) return false
    window.localStorage.setItem(`${DRAFT_STORAGE_PREFIX}${oppKey}`, serialized)
    return true
  } catch {
    return false
  }
}

export function loadLocalDraft(oppKey: string): ProductionManifest | null {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return null
    const raw = window.localStorage.getItem(`${DRAFT_STORAGE_PREFIX}${oppKey}`)
    if (!raw || utf8ByteLength(raw) > MAX_MANIFEST_BYTES) return null
    const parsed: unknown = JSON.parse(raw)
    const result = validateManifestClient(parsed)
    if (!result.valid || !result.manifest) return null
    return result.manifest
  } catch {
    return null
  }
}

export function clearLocalDraft(oppKey: string): boolean {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return false
    window.localStorage.removeItem(`${DRAFT_STORAGE_PREFIX}${oppKey}`)
    return true
  } catch {
    return false
  }
}
