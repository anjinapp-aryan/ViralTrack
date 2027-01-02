/**
 * The only way the web UI reaches data: the local ViralTrack API (D5), typed from
 * docs/api/openapi-v1.json by openapi-typescript (`pnpm api:types`). No response type is written by hand.
 *
 * Requests are same-origin (`/api/v1/...`): the Vite dev and preview servers proxy `/api` to the API on
 * 127.0.0.1, so CORS stays closed on the API. The foundation is never called from the browser.
 */
import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

type Schemas = components['schemas']
export type Video = Schemas['Video']
export type MetricValue = Schemas['MetricValue']
export type PageMeta = Schemas['PageMeta']
export type VideoPage = Schemas['Page_Video_']
export type Capabilities = Schemas['CapabilitiesOut']
export type PlatformInfo = Schemas['PlatformOut']
export type Readiness = Schemas['HealthOut']
export type DiscoverParams = NonNullable<
  paths['/api/v1/discover']['get']['parameters']['query']
>
export type CreatorRef = Schemas['CreatorRef']
export type CreatorPage = Schemas['Page_CreatorSummary_']
export type CreatorsParams = NonNullable<
  paths['/api/v1/creators']['get']['parameters']['query']
>
export type CreatorVideosParams = NonNullable<
  paths['/api/v1/creators/{creator_id}/videos']['get']['parameters']['query']
>
export type AiVideo = Schemas['AIVideo']
export type AiSummary = Schemas['AISummary']
export type AiCountries = Schemas['AICountries']
export type AiOpportunities = Schemas['AIOpportunities']
export type AiOpportunity = Schemas['Opportunity']
export type AiOpportunityDetail = Schemas['AIOpportunityDetail']
export type AiOpportunityFacetsResponse = Schemas['AIOpportunityFacetsResponse']
export type AiCreativePackageResponse = Schemas['AICreativePackageResponse']
export type CreativePackage = Schemas['CreativePackageOut']
export type CreativeDirection = Schemas['CreativeDirectionOut']
export type ProductionManifest = Schemas['ProductionManifestOut']
export type ScriptPlan = Schemas['ScriptPlanOut']
export type ScriptScene = Schemas['ScriptSceneOut']
export type AudioDirection = Schemas['AudioDirectionOut']
export type VisualDirection = Schemas['VisualDirectionOut']
export type VisualSceneDirection = Schemas['VisualSceneDirectionOut']
export type OriginalityReview = Schemas['OriginalityReviewOut']
export type ChecklistItem = Schemas['ChecklistItemOut']
export type ManifestValidation = Schemas['ManifestValidationOut']
export type ObservationSeriesOut = Schemas['ObservationSeriesOut']
export type RadarSummary = Schemas['RadarSummaryOut']
export type RadarFacets = Schemas['RadarFacetsOut']
export type CorpusMeta = Schemas['CorpusMeta']
export type Count = Schemas['Count']
export type CountryRow = Schemas['CountryRow']
export type CorpusBreakdown = Schemas['CorpusBreakdown']
export type AiContentParams = NonNullable<
  paths['/api/v1/ai/content']['get']['parameters']['query']
>
export type AiSummaryParams = NonNullable<
  paths['/api/v1/ai/summary']['get']['parameters']['query']
>
export type AiCountriesParams = NonNullable<
  paths['/api/v1/ai/countries']['get']['parameters']['query']
>
export type AiOpportunitiesParams = NonNullable<
  paths['/api/v1/ai/opportunities']['get']['parameters']['query']
>
export type OpportunityDetailParams = NonNullable<
  paths['/api/v1/ai/opportunities/{opportunity_key}']['get']['parameters']['query']
>
export type CreativePackageParams = NonNullable<
  paths['/api/v1/ai/opportunities/{opportunity_key}/creative-package']['get']['parameters']['query']
>

// `fetch` is looked up on every request (not captured once), so the page always uses the current one.
export const api = createClient<paths>({
  baseUrl: '',
  fetch: (request) => globalThis.fetch(request),
})

/**
 * A failed API call. `status` 0 means the API could not be reached at all. `retryAfterSeconds` is the
 * server's `Retry-After` (a 429 or 503 asking the client to wait), when it sent one.
 */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly retryAfterSeconds?: number
  /** When the wait ends (epoch ms), fixed when the answer arrived. */
  readonly retryAt?: number

  constructor(
    status: number,
    code: string,
    message: string,
    retryAfterSeconds?: number
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.retryAfterSeconds = retryAfterSeconds
    if (retryAfterSeconds !== undefined)
      this.retryAt = Date.now() + retryAfterSeconds * 1000
  }
}

/** `Retry-After` as whole seconds from now: delay-seconds or an HTTP-date (RFC 9110 §10.2.3). */
export function parseRetryAfter(
  value: string | null | undefined,
  now: number = Date.now()
): number | undefined {
  const v = value?.trim()
  if (!v) return undefined
  if (/^\d+$/.test(v)) return Number(v)
  const at = Date.parse(v)
  if (Number.isNaN(at)) return undefined
  return Math.max(0, Math.ceil((at - now) / 1000))
}

type Result<T> = { data?: T; error?: unknown; response: Response }

/** Returns the data or throws an `ApiError` built from the API's error envelope. Never retries. */
export async function unwrap<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>
  try {
    result = await request
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError')
      throw cause
    throw new ApiError(
      0,
      'api_unreachable',
      'The ViralTrack API is not reachable.'
    )
  }
  if (result.data !== undefined && result.response.ok) return result.data
  const envelope = result.error as
    { error?: { code?: string; message?: string } } | undefined
  throw new ApiError(
    result.response.status,
    envelope?.error?.code ?? 'http_error',
    envelope?.error?.message ?? `Request failed (${result.response.status})`,
    parseRetryAfter(result.response.headers.get('Retry-After'))
  )
}
