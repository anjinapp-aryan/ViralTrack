/** Synthetic API answers shared by the AI page tests. Shapes follow the OpenAPI contract exactly. */
import { capabilities, ready, video } from '@/test-utils/fixtures'
import { json } from '@/test-utils/render-app'
import axe from 'axe-core'
import type {
  AiCountries,
  AiOpportunities,
  AiSummary,
  AiVideo,
  CorpusMeta,
} from '@/lib/api/client'

export const NOW = new Date().toISOString()

export function meta(overrides: Partial<CorpusMeta> = {}): CorpusMeta {
  return {
    platform: 'youtube',
    data_origin: 'test',
    demo: true,
    period: '30d',
    candidates_examined: 14,
    candidate_limit: 500,
    candidate_limit_reached: false,
    excluded_gaming: 1,
    signals_missing: 1,
    collected_from: NOW,
    collected_to: NOW,
    classifier_version: 'ai-content-rules/1.1.0',
    notes: [
      "Counts describe the collected corpus examined for this answer, not the platform and not any country's market.",
    ],
    ...overrides,
  }
}

export function aiVideo(
  id: string,
  title: string,
  over: Partial<AiVideo> = {}
): AiVideo {
  return {
    video: video({ id, title, url: `https://www.youtube.com/watch?v=${id}` }),
    classification: {
      status: 'LIKELY_AI',
      confidence: 'medium',
      category: 'AI_MUSIC_VIDEO',
      reason: 'a generation tool is named and the content is labelled as AI',
      category_reason: 'music (music video) with AI visuals (music video)',
      evidence_sources: ['title'],
      evidence: [
        'generation tool named: kling (visual)',
        'AI content label: aimusicvideo',
      ],
      classifier_version: 'ai-content-rules/1.1.0',
      classified_at: NOW,
    },
    format: {
      format_type: 'short_form',
      format_confidence: 'medium',
      reason: 'length 50 s (at most 180 s) and the creator tagged it #shorts',
      duration_seconds: 50,
    },
    country: {
      discovery_countries: ['IN'],
      discovery_source: 'viraltrack_regional_collection',
      creator_country: 'IN',
      creator_country_source: 'creator_declared_channel_country',
      creator_country_confidence: 'medium',
      language_code: 'kn',
      language_source: 'platform_metadata_or_data_source_text_detection',
    },
    music: {
      vocal: 'VOCAL',
      vocal_reason: 'vocal wording: "lyrical" in the title',
      styles: ['ROMANTIC_EMOTIONAL'],
      style_evidence: ['ROMANTIC_EMOTIONAL: "emotional" in the title'],
      rules_version: 'ai-music-rules/1.1.0',
    },
    ...over,
  }
}

export const ITEMS = [
  aiVideo('aiKnMusic01', 'Amma Magana Haadu | AI music video'),
  aiVideo('aiEnLofi004', 'Lo-fi beats to study', {
    country: {
      discovery_countries: [],
      discovery_source: null,
      creator_country: null,
      creator_country_source: null,
      creator_country_confidence: 'none',
      language_code: null,
      language_source: null,
    },
  }),
]

export const SUMMARY: AiSummary = {
  meta: meta(),
  matching: 7,
  by_status: [
    { key: 'LIKELY_AI', count: 5 },
    { key: 'UNKNOWN', count: 4 },
    { key: 'CONFIRMED_AI', count: 2 },
    { key: 'NOT_AI', count: 1 },
    { key: 'POSSIBLY_AI', count: 1 },
  ],
  by_category: [
    { key: 'AI_MUSIC_VIDEO', count: 3 },
    { key: 'AI_MUSIC_AUDIO', count: 1 },
  ],
  by_format: [
    { key: 'short_form', count: 5 },
    { key: 'long_form', count: 2 },
  ],
  by_confidence: [{ key: 'medium', count: 4 }],
  by_creator_country: [
    { key: 'IN', count: 3 },
    { key: 'US', count: 2 },
    { key: 'unknown', count: 1 },
  ],
  by_discovery_country: [
    { key: 'IN', count: 3 },
    { key: 'KR', count: 1 },
  ],
  by_language: [
    { key: 'kn', count: 3 },
    { key: 'en', count: 3 },
  ],
  by_vocal: [
    { key: 'VOCAL', count: 3 },
    { key: 'UNKNOWN', count: 1 },
  ],
  by_music_style: [
    { key: 'ROMANTIC_EMOTIONAL', count: 3 },
    { key: 'UNSPECIFIED', count: 1 },
  ],
  recent: [ITEMS[0]],
}

export const CONTENT = {
  data: ITEMS,
  meta: {
    ...meta(),
    sort: 'views' as const,
    page: 1,
    page_size: 24,
    returned: 2,
    total: 2,
    has_more: false,
  },
}

export const COUNTRIES: AiCountries = {
  meta: meta(),
  basis: 'creator',
  country_source: 'creator_declared_channel_country',
  total_items: 6,
  worldwide: {
    items: 6,
    by_status: [
      { key: 'LIKELY_AI', count: 4 },
      { key: 'CONFIRMED_AI', count: 2 },
    ],
    by_confidence: [
      { key: 'medium', count: 4 },
      { key: 'high', count: 2 },
    ],
    by_category: [
      { key: 'AI_MUSIC_VIDEO', count: 4 },
      { key: 'AI_MUSIC_AUDIO', count: 2 },
    ],
    by_format: [
      { key: 'short_form', count: 4 },
      { key: 'long_form', count: 2 },
    ],
    by_language: [
      { key: 'kn', count: 4 },
      { key: 'en', count: 2 },
    ],
    by_vocal: [
      { key: 'VOCAL', count: 4 },
      { key: 'UNKNOWN', count: 2 },
    ],
    by_music_style: [
      { key: 'ROMANTIC_EMOTIONAL', count: 4 },
      { key: 'UNSPECIFIED', count: 2 },
    ],
    by_published_day: [
      { key: '2026-11-18', count: 2 },
      { key: '2026-11-20', count: 4 },
    ],
    newest_published_at: NOW,
  },
  data: [
    {
      country: 'IN',
      items: 3,
      by_status: [{ key: 'LIKELY_AI', count: 3 }],
      by_confidence: [{ key: 'medium', count: 3 }],
      by_vocal: [{ key: 'VOCAL', count: 3 }],
      by_music_style: [{ key: 'ROMANTIC_EMOTIONAL', count: 3 }],
      newest_published_at: NOW,
      by_category: [{ key: 'AI_MUSIC_VIDEO', count: 3 }],
      by_format: [{ key: 'short_form', count: 3 }],
      by_language: [{ key: 'kn', count: 3 }],
      by_published_day: [{ key: '2026-11-20', count: 1 }],
    },
    {
      country: 'US',
      items: 2,
      by_status: [{ key: 'CONFIRMED_AI', count: 2 }],
      by_confidence: [{ key: 'high', count: 2 }],
      by_vocal: [{ key: 'UNKNOWN', count: 1 }],
      by_music_style: [{ key: 'UNSPECIFIED', count: 1 }],
      newest_published_at: NOW,
      by_category: [{ key: 'AI_MUSIC_AUDIO', count: 1 }],
      by_format: [{ key: 'long_form', count: 2 }],
      by_language: [{ key: 'en', count: 2 }],
      by_published_day: [{ key: '2026-11-18', count: 2 }],
    },
  ],
}

export const OPPS: AiOpportunities = {
  meta: meta(),
  basis: 'creator',
  min_items: 3,
  total: 1,
  page: 1,
  page_size: 20,
  returned: 1,
  has_more: false,
  sort: 'evidence_and_recency',
  summary: {
    total_opportunities: 1,
    total_supporting_items: 3,
    distinct_evidence_items: 1,
    distinct_creators: 1,
    by_lifecycle: [{ key: 'emerging', count: 1 }],
    by_category: [{ key: 'AI_MUSIC_VIDEO', count: 1 }],
    by_format: [{ key: 'short_form', count: 1 }],
    by_country: [{ key: 'IN', count: 1 }],
    by_language: [{ key: 'kn', count: 1 }],
    by_freshness: [{ key: 'fresh', count: 1 }],
    by_competition: [{ key: 'low', count: 1 }],
    by_evidence_confidence: [{ key: 'low', count: 1 }],
    by_historical_evidence: [{ key: 'insufficient_evidence', count: 1 }],
    top_themes: [
      { key: 'amma', count: 1 },
      { key: 'emotional', count: 1 },
    ],
  },
  facets: {
    categories: ['AI_MUSIC_VIDEO'],
    formats: ['short_form'],
    countries: ['IN'],
    languages: ['kn'],
    lifecycles: ['emerging'],
    momentum_levels: ['not_enough_data'],
    freshness_levels: ['fresh'],
    competition_levels: ['low'],
    confidence_levels: ['low'],
    evidence_labels: ['insufficient_evidence'],
    production_difficulties: ['moderate'],
    themes: ['amma', 'emotional'],
  },
  data: [
    {
      key: 'AI_MUSIC_VIDEO|short_form|kn|IN|creator',
      title: 'Kannada AI music videos on amma, emotional',
      ranking_reason: 'Ordered by supporting evidence count and recency.',
      category: 'AI_MUSIC_VIDEO',
      format_type: 'short_form',
      language_code: 'kn',
      country: 'IN',
      country_basis: 'creator',
      item_count: 3,
      newest_published_at: NOW,
      date_range: {
        earliest_published_at: NOW,
        newest_published_at: NOW,
        dated_items: 3,
        undated_items: 0,
      },
      themes: [
        { term: 'amma', items: 3 },
        { term: 'emotional', items: 3 },
      ],
      theme_details: [
        {
          term: 'amma',
          items: 3,
          share: 1,
          kind: 'word',
          strength: 'strong',
          sources: ['title'],
        },
        {
          term: 'emotional',
          items: 3,
          share: 1,
          kind: 'word',
          strength: 'strong',
          sources: ['title'],
        },
      ],
      lifecycle: {
        stage: 'emerging',
        method_version: 'lifecycle-rules/0.1.0',
        reason: 'Recent group with small supporting count in the corpus.',
        signals_used: ['freshness', 'item_count'],
        limitations: ['Descriptive label only; does not predict future views.'],
      },
      music_profile_summary: {
        profiled_items: 3,
        vocal_counts: { VOCAL: 3 },
        style_counts: { ROMANTIC_EMOTIONAL: 3 },
      },
      observation_coverage: {
        source_status: 'not_requested',
        historical_evidence_label: 'insufficient_evidence',
        requested_items: 3,
        eligible_items: 0,
        series_available: 0,
        missing_items: 3,
        failed_items: 0,
        truncated_items: 0,
      },
      explanation: {
        why_opportunity:
          'Three recent Kannada short-form AI music videos share consistent themes.',
        supporting_evidence_summary:
          '3 supporting items from the collected corpus published in the last 30 days.',
        unknowns_and_limitations: [
          'Audience location is not reported by the platform API.',
          'No multi-point view history is loaded yet.',
        ],
        original_creative_directions: [
          'Compose an original family narrative melody in Kannada.',
          'Build distinct vertical visual scenes with consistent lighting.',
        ],
      },
      summary:
        '3 short-form (up to 3 min) AI music videos in Kannada from creators who list India as their country appear in the collected corpus; recurring themes: amma, emotional.',
      evidence: [
        {
          id: 'aiKnMusic01',
          url: 'https://www.youtube.com/watch?v=aiKnMusic01',
          title: 'Amma Magana Haadu',
          creator_name: 'Synthetic channel a1',
          published_at: NOW,
          views: ITEMS[0].video.metrics.views,
          status: 'LIKELY_AI',
          category: 'AI_MUSIC_VIDEO',
        },
      ],
      assessment: {
        method_version: 'opportunity-dimensions/1.0.0',
        momentum: {
          level: 'not_enough_data',
          evidence_label: 'insufficient_evidence',
          coverage_ratio: 0,
          eligible_items: 0,
          total_items: 3,
          negative_delta_count: 0,
          method_version: 'momentum-rules/0.1.0',
          caveats: ['No historical snapshots were requested.'],
          reason: 'Not enough data: no per-video history is available.',
        },
        freshness: {
          level: 'fresh',
          dated_items: 3,
          undated_items: 0,
          total_items: 3,
          median_age_days: 2,
          recent_share: 1,
          earliest_published_at: NOW,
          newest_published_at: NOW,
          reason: 'The earliest supporting item was published 2 days ago.',
        },
        competition: {
          level: 'low',
          group_items: 3,
          distinct_creators: 3,
          similar_items: 3,
          creator_concentration: 0.33,
          max_creator_share: 0.33,
          corpus_limit_reached: false,
          reason: 'Counted in the collected corpus only.',
        },
        evidence_confidence: {
          level: 'low',
          supporting_items: 3,
          strong_ai_evidence: 3,
          distinct_creators: 3,
          completeness_ratio: 1,
          strong_evidence_ratio: 1,
          missing_signals_count: 0,
          undated_count: 0,
          unknown_country_count: 0,
          unknown_language_count: 0,
          classifier_version: 'ai-content-rules/1.1.0',
          factors: ['3 supporting items (high needs 10+; fewer than 5 is low)'],
        },
        reproducibility: {
          level: 'owner_assessment_required',
          production_difficulty: 'moderate',
          difficulty_basis:
            'music or narration plus several consistent visual scenes',
          tool_requirements: ['video editor for timing scenes to the song'],
          originality_requirements: [
            'Write original lyrics, melody and visual story.',
          ],
          reason: 'Depends on your own tools, skills and budget.',
        },
        note: 'Dimensions are reported separately and are never combined into a single rating.',
      },
      brief: {
        opportunity_title:
          'Original Kannada music video (short-form (up to 3 min)) on amma, emotional',
        country: 'IN',
        country_basis: 'creator',
        language_code: 'kn',
        category: 'AI_MUSIC_VIDEO',
        format_type: 'short_form',
        audience_hypothesis: 'A hypothesis to test, not audience data.',
        theme: 'amma, emotional',
        original_creative_angle: 'Tell a new story about amma, emotional.',
        suggested_duration: 'about 50 s',
        hook_concept: 'Show the emotional core in the first two seconds.',
        story_outline: ['Opening image', 'Verse', 'Chorus'],
        music_direction: 'An original composition in Kannada.',
        visual_direction: 'A visual style you define; vertical 9:16.',
        platform_recommendations: ['YouTube Shorts (vertical, up to 3 min)'],
        production_difficulty: 'moderate',
        tool_requirements: ['video editor for timing scenes to the song'],
        rights_checklist: [
          'Lyrics, melody, arrangement and script are newly written; nothing is taken from the supporting videos.',
          'No cloned voice of a real singer or person without their written consent.',
        ],
        generated_by: 'template',
        note: 'Written from fixed templates and the collected metadata; no language model was used.',
      },
    },
  ],
}

export function api(
  extra: Record<string, Response | (() => Response) | Error> = {}
) {
  return {
    '/api/v1/capabilities': json(capabilities),
    '/api/v1/health/ready': json(ready),
    '/api/v1/ai/summary': json(SUMMARY),
    '/api/v1/ai/content': json(CONTENT),
    '/api/v1/ai/countries': json(COUNTRIES),
    '/api/v1/ai/opportunities': json(OPPS),
    ...extra,
  }
}

export function params(calls: string[], path: string) {
  const all = calls.filter((c) => c.startsWith(path))
  return new URL(all[all.length - 1], 'http://x').searchParams
}

/** Every request to `path` made after the first `since` calls. */
export function sent(calls: string[], path: string, since = 0) {
  return calls
    .slice(since)
    .filter((c) => c.startsWith(path))
    .map((c) => new URL(c, 'http://x').searchParams)
}

export async function seriousViolations(root: Element) {
  const result = await axe.run(root, { resultTypes: ['violations'] })
  return result.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => `${v.id}: ${v.nodes.length}`)
}

/** Skipped heading levels and repeated landmarks. axe rates both "moderate", so `seriousViolations` omits them. */
export async function structureViolations(root: Element) {
  const result = await axe.run(root, {
    runOnly: { type: 'rule', values: ['heading-order', 'landmark-unique'] },
  })
  return result.violations.flatMap((v) => v.nodes.map((n) => n.html))
}
