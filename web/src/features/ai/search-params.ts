/**
 * AI Content Intelligence state lives in the URL, so a view can be reloaded or shared. Values are limited to
 * what the API accepts; anything else falls back to the default instead of reaching the API.
 */
import { z } from 'zod'
import type {
  AiVideo,
  AiContentParams,
  AiCountriesParams,
  AiOpportunitiesParams,
  AiSummaryParams,
} from '@/lib/api/client'
import { PERIODS } from '@/features/discover/search-params'

export const STATUSES = [
  'CONFIRMED_AI',
  'LIKELY_AI',
  'POSSIBLY_AI',
  'NOT_AI',
  'UNKNOWN',
] as const
export const DEFAULT_STATUSES = ['CONFIRMED_AI', 'LIKELY_AI'] as const
export const CATEGORIES = [
  'AI_MUSIC_VIDEO',
  'AI_MUSIC_AUDIO',
  'AI_VIDEO_WITH_MUSIC',
  'AI_NORMAL_VIDEO',
  'NORMAL_NON_AI',
  'UNKNOWN',
] as const
export const VOCALS = ['VOCAL', 'INSTRUMENTAL', 'UNKNOWN'] as const
/** UNSPECIFIED = an AI music item whose wording names no style. */
export const MUSIC_STYLES = [
  'DEVOTIONAL',
  'ROMANTIC_EMOTIONAL',
  'CINEMATIC',
  'BACKGROUND_AMBIENT',
  'UNSPECIFIED',
] as const
/** URL format choices. live_other = a live or upcoming broadcast, or no usable length. */
export const FORMAT_CHOICES = ['short_form', 'long_form', 'live_other'] as const
const FORMAT_PARAM: Record<
  (typeof FORMAT_CHOICES)[number],
  ('short_form' | 'long_form' | 'live' | 'unknown')[]
> = {
  short_form: ['short_form'],
  long_form: ['long_form'],
  live_other: ['live', 'unknown'],
}

export const DEFAULT_PERIOD = '30d'
const OPPORTUNITY_PAGE_SIZE = 20
export const DEFAULT_OPPORTUNITY_SORT = 'evidence_and_recency'
export const LIFECYCLE_STAGES = [
  'emerging',
  'developing',
  'established',
  'cooling',
  'insufficient_evidence',
] as const
export const FRESHNESS_LEVELS = [
  'fresh',
  'recent',
  'established',
  'unknown',
] as const
export const COMPETITION_LEVELS = ['low', 'moderate', 'high'] as const
export const CONFIDENCE_LEVELS = ['low', 'medium', 'high'] as const
export const EVIDENCE_LABELS = [
  'strong_historical_evidence',
  'moderate_historical_evidence',
  'limited_historical_evidence',
  'insufficient_evidence',
] as const
export const DIFFICULTIES = ['lower', 'moderate', 'higher', 'unknown'] as const
export const OPPORTUNITY_SORTS = [
  'evidence_and_recency',
  'newest',
  'confidence_then_items',
  'freshness_then_items',
  'momentum_coverage',
] as const
const PAGE_SIZE = 24
const CODE = /^([A-Z]{2}|unknown)$/
const LANG = /^([a-z]{2,3}|unknown)$/
const OPP_KEY = /^[A-Za-z0-9_|]{3,160}$/
const periodValues = PERIODS.map((p) => p.value) as [string, ...string[]]

const list = <T extends z.ZodTypeAny>(item: T) =>
  z.array(item).max(20).optional().catch(undefined)

export const aiSearchSchema = z.object({
  period: z.enum(periodValues).optional().catch(undefined),
  status: list(z.enum(STATUSES)),
  category: list(z.enum(CATEGORIES)),
  format: z.enum(FORMAT_CHOICES).optional().catch(undefined),
  basis: z.enum(['creator', 'discovery']).optional().catch(undefined),
  country: list(z.string().regex(CODE)),
  language: list(z.string().regex(LANG)),
  vocal: list(z.enum(VOCALS)),
  style: list(z.enum(MUSIC_STYLES)),
  sort: z.enum(['views', 'published_at']).optional().catch(undefined),
  page: z.number().int().min(1).max(20).optional().catch(undefined),
  q: z.string().max(100).optional().catch(undefined),
  lifecycle: list(z.enum(LIFECYCLE_STAGES)),
  freshness: list(z.enum(FRESHNESS_LEVELS)),
  competition: list(z.enum(COMPETITION_LEVELS)),
  confidence: list(z.enum(CONFIDENCE_LEVELS)),
  evidence_label: list(z.enum(EVIDENCE_LABELS)),
  difficulty: list(z.enum(DIFFICULTIES)),
  opp_sort: z.enum(OPPORTUNITY_SORTS).optional().catch(undefined),
  min_items: z.number().int().min(2).max(50).optional().catch(undefined),
  opp_page: z.number().int().min(1).max(50).optional().catch(undefined),
  opp: z.string().regex(OPP_KEY).optional().catch(undefined),
  view: z.enum(['cards', 'table']).optional().catch(undefined),
  include_obs: z.boolean().optional().catch(undefined),
})

export type AiSearch = z.infer<typeof aiSearchSchema>
export type Category = (typeof CATEGORIES)[number]

type Common = {
  period: string
  status?: AiSummaryParams['status']
  category?: AiSummaryParams['category']
  format?: AiSummaryParams['format']
  language?: string[]
  vocal?: AiSummaryParams['vocal']
  music_style?: AiSummaryParams['music_style']
  platform: 'youtube'
}

/** Vocal and style select AI music items only, so a page without a music category cannot apply them. */
export function musicFiltersApply(scope?: readonly Category[]): boolean {
  return (
    !scope ||
    scope.includes('AI_MUSIC_VIDEO') ||
    scope.includes('AI_MUSIC_AUDIO')
  )
}

/**
 * `scope`: the categories a focused page is limited to; the user's choice narrows it further. A choice the
 * page cannot apply stays in the URL for the other pages but is not sent, so it never yields a false zero.
 */
function common(s: AiSearch, scope?: readonly Category[]): Common {
  const p: Common = { period: s.period ?? DEFAULT_PERIOD, platform: 'youtube' }
  if (s.status?.length) p.status = s.status
  const chosen = scope
    ? (s.category ?? []).filter((c) => scope.includes(c))
    : (s.category ?? [])
  if (chosen.length) p.category = chosen
  else if (scope) p.category = [...scope]
  if (s.format) p.format = FORMAT_PARAM[s.format]
  if (s.language?.length) p.language = s.language
  if (musicFiltersApply(scope)) {
    if (s.vocal?.length) p.vocal = s.vocal
    if (s.style?.length) p.music_style = s.style
  }
  return p
}

function withCountry<T extends Common>(
  p: T,
  s: AiSearch
): T & { creator_country?: string[]; discovery_country?: string[] } {
  if (!s.country?.length) return p
  return (s.basis ?? 'creator') === 'creator'
    ? { ...p, creator_country: s.country }
    : { ...p, discovery_country: s.country }
}

export function summaryParams(
  s: AiSearch,
  scope?: readonly Category[]
): AiSummaryParams {
  return withCountry(common(s, scope), s)
}

/** The same window without country or language filters: the options the pickers offer. */
export function optionParams(s: AiSearch): AiSummaryParams {
  const { language: _language, ...rest } = common(s)
  return rest
}

export function contentParams(
  s: AiSearch,
  scope?: readonly Category[]
): AiContentParams {
  return {
    ...withCountry(common(s, scope), s),
    sort: s.sort ?? 'views',
    page: s.page ?? 1,
    page_size: PAGE_SIZE,
  }
}

/** Every country of the window (the explorer lists them all and selects locally). */
export function countriesParams(s: AiSearch): AiCountriesParams {
  return { ...common(s), basis: s.basis ?? 'creator' }
}

export function opportunitiesParams(s: AiSearch): AiOpportunitiesParams {
  const p: AiOpportunitiesParams = {
    ...withCountry(common(s), s),
    basis: s.basis ?? 'creator',
  }
  const q = s.q?.trim()
  if (q) p.q = q
  if (s.lifecycle?.length) p.lifecycle = s.lifecycle
  if (s.freshness?.length) p.freshness = s.freshness
  if (s.competition?.length) p.competition = s.competition
  if (s.confidence?.length) p.evidence_confidence = s.confidence
  if (s.evidence_label?.length) p.evidence_label = s.evidence_label
  if (s.difficulty?.length) p.production_difficulty = s.difficulty
  if (s.opp_sort && s.opp_sort !== DEFAULT_OPPORTUNITY_SORT) p.sort = s.opp_sort
  if (s.min_items !== undefined) p.min_items = s.min_items
  if (s.opp_page !== undefined && s.opp_page > 1) p.page = s.opp_page
  if (s.opp_page !== undefined || activeRadarFilters(s) > 0)
    p.page_size = OPPORTUNITY_PAGE_SIZE
  if (s.include_obs) p.include_observations = true
  return p
}

/** Filters specific to Opportunity Radar (excluding shared AI workspace filters). */
export function activeRadarFilters(s: AiSearch): number {
  return [
    s.q?.trim(),
    s.lifecycle?.length,
    s.freshness?.length,
    s.competition?.length,
    s.confidence?.length,
    s.evidence_label?.length,
    s.difficulty?.length,
    s.min_items !== undefined,
    s.include_obs,
  ].filter(Boolean).length
}

/** The filters the page applies; a choice kept only for other pages is not counted. */
export function activeFilters(
  s: AiSearch,
  scope?: readonly Category[]
): number {
  const music = musicFiltersApply(scope)
  return [
    s.period && s.period !== DEFAULT_PERIOD,
    s.status?.length,
    s.category?.some((c) => !scope || scope.includes(c)),
    s.format,
    s.country?.length,
    s.language?.length,
    music && s.vocal?.length,
    music && s.style?.length,
  ].filter(Boolean).length
}

export const AI_CATEGORY_SET = new Set<string>(CATEGORIES.slice(0, 4))

/** The opportunity group this video would belong to: same category, format, language and creator country. */
export function opportunitySearch(item: AiVideo): Partial<AiSearch> {
  const { classification: c, format, country } = item
  const fmt = format.format_type
  const search: Partial<AiSearch> = {
    basis: 'creator',
    status: [...new Set([...DEFAULT_STATUSES, c.status])].filter(
      (s) => s !== 'NOT_AI' && s !== 'UNKNOWN'
    ) as AiSearch['status'],
    format: fmt === 'short_form' || fmt === 'long_form' ? fmt : 'live_other',
  }
  if (AI_CATEGORY_SET.has(c.category))
    search.category = [c.category as Category]
  if (country.language_code) search.language = [country.language_code]
  if (country.creator_country) search.country = [country.creator_country]
  return search
}
