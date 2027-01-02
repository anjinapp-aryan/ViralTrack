/**
 * Opportunity Radar (Phase 3C): overview KPIs & distribution charts, search & dimension filters,
 * card/table toggle, pagination, detail drawer with 4 Radar questions and raw observation trend chart,
 * forbidden-word policy scan, light/dark accessibility, and responsive overflow checks.
 */
import { FORBIDDEN_TEXT } from '@/test-utils/fixtures'
import { json, renderApp } from '@/test-utils/render-app'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { page as browserPage, userEvent } from 'vitest/browser'
import type {
  AiOpportunityDetail,
  ObservationSeriesOut,
} from '@/lib/api/client'
import {
  OPPS,
  api,
  meta,
  params,
  sent,
  seriousViolations,
  structureViolations,
} from './test-fixtures'

afterEach(async () => {
  vi.unstubAllGlobals()
  document.documentElement.className = ''
  await browserPage.viewport(1280, 900)
})

const RADAR_FORBIDDEN = [
  ...FORBIDDEN_TEXT,
  /\bscore\b/i,
  /\bviral\b/i,
  /market share/i,
  /\d+\s*\/\s*100/,
]

const OBS_SERIES_OK: ObservationSeriesOut = {
  content_id: 'aiKnMusic01',
  platform: 'youtube',
  metric: 'views',
  data_origin: 'test',
  demo: true,
  retention_window_days: 30,
  timestamp_semantics: 'provider_read_utc',
  regularity: 'regular',
  age_bucket: '1_7d',
  momentum_status: 'observed_delta',
  momentum_method_version: 'momentum-rules/0.1.0',
  momentum_reason: 'Computed from 3 raw timestamped observations.',
  views_delta: 4500,
  views_per_day: 2250,
  span_hours: 48,
  negative_delta_detected: false,
  duplicates_collapsed: 0,
  conflicting_duplicates_excluded: 0,
  ambiguous_timestamps_excluded: 0,
  missing_metric_excluded: 1,
  expired_excluded: 0,
  definition_break_dropped: 0,
  notes: ['Raw observations only.'],
  observations: [
    {
      observed_at: '2026-11-18T00:00:00Z',
      value: 1000,
      status: 'observed',
      source: 'youtube-data-api',
      retention_expires_at: null,
      note: null,
    },
    {
      observed_at: '2026-11-19T00:00:00Z',
      value: null,
      status: 'missing_metric',
      source: 'youtube-data-api',
      retention_expires_at: null,
      note: 'Value absent',
    },
    {
      observed_at: '2026-11-20T00:00:00Z',
      value: 5500,
      status: 'observed',
      source: 'youtube-data-api',
      retention_expires_at: null,
      note: null,
    },
  ],
}

const OBS_SERIES_INSUFFICIENT: ObservationSeriesOut = {
  ...OBS_SERIES_OK,
  momentum_status: 'not_enough_data',
  momentum_reason: 'Only 1 valid observation available.',
  views_delta: null,
  views_per_day: null,
  span_hours: null,
  regularity: null,
  missing_metric_excluded: 0,
  observations: [OBS_SERIES_OK.observations[0]],
}

const DETAIL_OK: AiOpportunityDetail = {
  meta: meta(),
  basis: 'creator',
  min_items: 3,
  data: OPPS.data[0],
  observation_previews: [],
  observation_notes: [],
}

describe('Opportunity Radar overview & charts', () => {
  it('renders KPI cards and accessible distribution tables', async () => {
    const { screen } = await renderApp('/ai/opportunities', api())
    const overview = screen.getByRole('region', { name: 'Radar overview' })
    await expect
      .element(overview.getByText('Qualifying opportunities'))
      .toBeInTheDocument()
    await expect
      .element(overview.getByText('Supporting video references'))
      .toBeInTheDocument()
    await expect
      .element(overview.getByText('Distinct creators (evidence)'))
      .toBeInTheDocument()
    await expect
      .element(overview.getByText('Minimum group size'))
      .toBeInTheDocument()
    await expect
      .element(overview.getByText(/Corpus-only counts/))
      .toBeInTheDocument()

    const tables = overview.element().querySelectorAll('table.sr-only')
    expect(tables.length).toBe(6)

    for (const heading of [
      'Countries',
      'Languages',
      'Evidence confidence',
      'Historical evidence',
    ]) {
      const card = overview
        .getByRole('heading', { level: 3, name: heading })
        .element()
        .closest('[aria-labelledby]')
      expect(card).not.toBeNull()
      expect(card!.textContent).toContain('100%')
      expect(card!.textContent).not.toContain('50%')
    }
  })

  it('handles responses without summary gracefully', async () => {
    const { screen } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities': json({ ...OPPS, summary: null }),
      })
    )
    await expect
      .element(screen.getByText('3 supporting videos'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByRole('region', { name: 'Radar overview' }))
      .not.toBeInTheDocument()
  })
})

describe('Opportunity Radar controls, filters, table & pagination', () => {
  it('searches opportunities, sorts, toggles Radar filters and clears them', async () => {
    const { screen, calls, router } = await renderApp(
      '/ai/opportunities',
      api()
    )
    await expect
      .element(screen.getByText('3 supporting videos'))
      .toBeInTheDocument()

    const searchInput = screen.getByRole('searchbox', {
      name: 'Search opportunities',
    })
    await userEvent.fill(searchInput, 'amma')
    await userEvent.click(
      screen.getByRole('button', { name: 'Search', exact: true })
    )
    await expect
      .poll(() => params(calls, '/api/v1/ai/opportunities').get('q'))
      .toBe('amma')

    await userEvent.click(
      screen.getByRole('button', { name: 'Radar filters', exact: true })
    )
    await userEvent.click(screen.getByRole('button', { name: 'Emerging' }))
    await expect
      .poll(() => params(calls, '/api/v1/ai/opportunities').getAll('lifecycle'))
      .toEqual(['emerging'])

    await userEvent.click(
      screen.getByRole('button', { name: 'Moderate' }).first()
    )
    await expect
      .poll(() => sent(calls, '/api/v1/ai/opportunities').length)
      .toBeGreaterThan(2)

    await userEvent.click(
      screen.getByRole('button', { name: 'Clear Radar filters' })
    )
    await expect
      .poll(() => router.state.location.search)
      .not.toHaveProperty('q')
    expect(router.state.location.search).not.toHaveProperty('lifecycle')
    await expect.element(searchInput).toHaveValue('')
    await expect
      .element(screen.getByRole('button', { name: 'Emerging' }))
      .toHaveAttribute('aria-pressed', 'false')
  })

  it('switches sort order using approved explainable sorts', async () => {
    const { screen, calls } = await renderApp('/ai/opportunities', api())
    await expect
      .element(screen.getByText('3 supporting videos'))
      .toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('combobox', { name: 'Sort opportunities' })
    )
    await userEvent.click(
      screen.getByRole('option', { name: 'Newest published' })
    )
    await expect
      .poll(() => params(calls, '/api/v1/ai/opportunities').get('sort'))
      .toBe('newest')
  })

  it('toggles between Cards and Table view', async () => {
    const { screen } = await renderApp('/ai/opportunities', api())
    await expect
      .element(screen.getByText('3 supporting videos'))
      .toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Table' }))
    const table = screen.getByRole('table', {
      name: 'Opportunity groups table',
    })
    await expect.element(table).toBeInTheDocument()
    await expect.element(table.getByText('Emerging')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Cards' }))
    await expect.element(table).not.toBeInTheDocument()
  })

  it('paginates with Previous and Next buttons', async () => {
    const { screen, calls } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          total: 40,
          page: 1,
          page_size: 20,
          returned: 1,
          has_more: true,
        }),
      })
    )
    const nav = screen.getByRole('navigation', { name: 'Opportunity pages' })
    await expect.element(nav).toBeInTheDocument()
    await expect
      .element(nav.getByRole('button', { name: 'Previous' }))
      .toBeDisabled()
    await userEvent.click(nav.getByRole('button', { name: 'Next' }))
    await expect
      .poll(() => params(calls, '/api/v1/ai/opportunities').get('page'))
      .toBe('2')
  })

  it('offers Reset filters when no opportunity group qualifies', async () => {
    const { screen, router } = await renderApp(
      '/ai/opportunities?q=nonexistent',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          data: [],
          total: 0,
          returned: 0,
        }),
      })
    )
    await expect
      .element(screen.getByText(/No group of at least 3 matching AI videos/))
      .toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Reset filters' }))
    await expect.poll(() => router.state.location.search).toEqual({})
  })

  it('shows return-to-page-1 card when opp_page exceeds filtered results', async () => {
    const { screen, router } = await renderApp(
      '/ai/opportunities?opp_page=2',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          data: [],
          total: 1,
          page: 2,
          returned: 0,
          has_more: false,
        }),
      })
    )
    await expect
      .element(screen.getByText('Page is beyond filtered results'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/No group of at least 3 matching AI videos/))
      .not.toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('button', { name: 'Return to page 1' })
    )
    await expect
      .poll(() => router.state.location.search)
      .not.toHaveProperty('opp_page')
  })

  it('preserves opp_page when inspecting details and resets it when shared filters change', async () => {
    const { screen, router } = await renderApp(
      '/ai/opportunities?opp_page=2',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          total: 25,
          page: 2,
          returned: 1,
          has_more: false,
        }),
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(DETAIL_OK),
      })
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Inspect details' })
    )
    await expect.element(screen.getByRole('dialog')).toBeInTheDocument()
    expect(
      (router.state.location.search as { opp_page?: number }).opp_page
    ).toBe(2)

    await userEvent.keyboard('{Escape}')
    await expect.element(screen.getByRole('dialog')).not.toBeInTheDocument()
    expect(
      (router.state.location.search as { opp_page?: number }).opp_page
    ).toBe(2)

    await userEvent.click(
      screen.getByRole('radio', { name: 'Discovery market' })
    )
    await expect
      .poll(() => router.state.location.search)
      .not.toHaveProperty('opp_page')
  })
})

describe('Opportunity Detail Drawer & observation trend chart', () => {
  it('opens drawer via Inspect details, answers all 4 questions, renders observation trend SVG, and copies brief without network call', async () => {
    const writeText = vi.fn(async (_text: string) => {})
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })

    const { screen, calls } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(DETAIL_OK),
        '/api/v1/content/aiKnMusic01/observations': json({
          data: OBS_SERIES_OK,
        }),
      })
    )

    await userEvent.click(
      screen.getByRole('button', { name: 'Inspect details' })
    )
    const dialog = screen.getByRole('dialog')
    await expect.element(dialog).toBeInTheDocument()

    // All 4 Radar questions
    for (const heading of [
      '1. Why this is an opportunity',
      '2. Supporting evidence',
      '3. What is still unknown & limitations',
      '4. Original creative directions',
    ]) {
      await expect
        .element(
          dialog.getByRole('heading', { level: 3, name: new RegExp(heading) })
        )
        .toBeInTheDocument()
    }

    // Observations are NOT auto-fetched on drawer open
    expect(
      calls.filter((c) =>
        c.startsWith('/api/v1/content/aiKnMusic01/observations')
      )
    ).toEqual([])

    // Load series intentionally triggers observation fetch
    await userEvent.click(dialog.getByRole('button', { name: 'Load series' }))

    // Observation SVG polyline + excluded missing metric legend + sr-only table
    await expect
      .element(dialog.getByText(/Observed delta: \+4,500 views/))
      .toBeInTheDocument()
    await expect
      .element(dialog.getByText(/Missing metric: 1/))
      .toBeInTheDocument()
    const polyline = dialog.element().querySelector('svg polyline')
    expect(polyline).not.toBeNull()
    const svg = polyline!.closest('svg')
    expect(svg).not.toBeNull()
    expect(svg!.getAttribute('role')).toBeNull()
    expect(dialog.element().querySelector('table.sr-only')).not.toBeNull()

    // Copy brief without triggering extra requests
    const beforeCopy = calls.length
    await userEvent.click(
      dialog.getByRole('button', { name: 'Copy brief as text' })
    )
    await expect
      .element(dialog.getByRole('button', { name: 'Copied' }))
      .toBeInTheDocument()
    expect(calls.length).toBe(beforeCopy)
    expect(writeText).toHaveBeenCalledWith(
      expect.stringContaining('Rights and originality checklist:')
    )

    // Forbidden words scan across the entire page + open drawer
    const text = document.body.textContent ?? ''
    for (const pattern of RADAR_FORBIDDEN) expect(text).not.toMatch(pattern)
  })

  it('shows honest insufficient-data state when fewer than 2 valid observations exist', async () => {
    const { screen } = await renderApp(
      '/ai/opportunities?opp=AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(DETAIL_OK),
        '/api/v1/content/aiKnMusic01/observations': json({
          data: OBS_SERIES_INSUFFICIENT,
        }),
      })
    )
    const dialog = screen.getByRole('dialog')
    await userEvent.click(dialog.getByRole('button', { name: 'Load series' }))
    await expect
      .element(dialog.getByText('Not enough data to draw an observed trend'))
      .toBeInTheDocument()
    expect(dialog.element().querySelector('svg polyline')).toBeNull()
  })

  it('shows unavailable state on observation endpoint error without fabricating data', async () => {
    const { screen } = await renderApp(
      '/ai/opportunities?opp=AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(DETAIL_OK),
        '/api/v1/content/aiKnMusic01/observations': json(
          { error: { code: 'not_implemented', message: 'nope', details: [] } },
          501
        ),
      })
    )
    const dialog = screen.getByRole('dialog')
    await userEvent.click(dialog.getByRole('button', { name: 'Load series' }))
    await expect
      .element(dialog.getByText('Observation history unavailable'))
      .toBeInTheDocument()
  })

  it('renders observation previews and notes, deduplicates limitations, and shows non-fatal notice on detail error', async () => {
    const dupText = 'Audience location is not reported by the platform API.'
    const detailWithDup: AiOpportunityDetail = {
      ...DETAIL_OK,
      data: {
        ...OPPS.data[0],
        lifecycle: {
          ...OPPS.data[0].lifecycle!,
          limitations: [
            dupText,
            'Descriptive label only; does not predict future views.',
          ],
        },
        explanation: {
          ...OPPS.data[0].explanation!,
          unknowns_and_limitations: [
            dupText,
            'No multi-point view history is loaded yet.',
          ],
        },
      },
      observation_previews: [
        {
          content_id: 'aiKnMusic01',
          age_bucket: '1_7d',
          momentum_status: 'observed_delta',
          negative_delta_detected: false,
          observation_count: 3,
          reason: 'Three raw snapshots available.',
          span_hours: 48,
          views_delta: 4500,
          views_per_day: 2250,
        },
      ],
      observation_notes: ['Previews reflect collected raw observations only.'],
    }

    const ok = await renderApp(
      '/ai/opportunities?opp=AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(detailWithDup),
      })
    )
    const dialog = ok.screen.getByRole('dialog')
    await expect
      .element(dialog.getByText('Three raw snapshots available.'))
      .toBeInTheDocument()
    await expect
      .element(
        dialog.getByText('Previews reflect collected raw observations only.')
      )
      .toBeInTheDocument()
    const matches = Array.from(dialog.element().querySelectorAll('li')).filter(
      (li) => li.textContent?.trim() === dupText
    )
    expect(matches.length).toBe(1)
    vi.unstubAllGlobals()

    const fallback = await renderApp(
      '/ai/opportunities?opp=AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(
            { error: { code: 'not_found', message: 'missing', details: [] } },
            404
          ),
      })
    )
    await expect
      .element(
        fallback.screen
          .getByRole('dialog')
          .getByText(/Full details could not be refreshed from the API/)
      )
      .toBeInTheDocument()
  })

  it('renders unsafe javascript: evidence URL as plain text in list and drawer', async () => {
    const unsafeOpp = {
      ...OPPS.data[0],
      evidence: [
        {
          ...OPPS.data[0].evidence[0],
          url: 'javascript:alert(1)',
          title: 'Untrusted evidence item',
        },
      ],
    }
    const { screen } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities': json({ ...OPPS, data: [unsafeOpp] }),
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json({ ...DETAIL_OK, data: unsafeOpp }),
      })
    )
    await userEvent.click(screen.getByText(/Supporting evidence \(1\)/))
    await expect
      .element(screen.getByText('Untrusted evidence item'))
      .toBeInTheDocument()
    expect(document.querySelector('a[href^="javascript:"]')).toBeNull()

    await userEvent.click(
      screen.getByRole('button', { name: 'Inspect details' })
    )
    const dialog = screen.getByRole('dialog')
    await expect
      .element(dialog.getByText('Untrusted evidence item').first())
      .toBeInTheDocument()
    expect(dialog.element().querySelector('a[href^="javascript:"]')).toBeNull()
  })

  it('shows Copy failed when clipboard API is unavailable or rejects', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: vi.fn(async () => {
          throw new Error('denied')
        }),
      },
      configurable: true,
    })
    const { screen } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json(DETAIL_OK),
      })
    )
    await userEvent.click(screen.getByRole('button', { name: 'Copy brief' }))
    await expect
      .element(screen.getByRole('button', { name: 'Copy failed' }))
      .toBeInTheDocument()

    await userEvent.click(
      screen.getByRole('button', { name: 'Inspect details' })
    )
    const dialog = screen.getByRole('dialog')
    await userEvent.click(
      dialog.getByRole('button', { name: 'Copy brief as text' })
    )
    await expect
      .element(dialog.getByRole('button', { name: 'Copy failed' }))
      .toBeInTheDocument()
  })

  it('renders neutral observed_delta indicator, distinct y-axis ticks at maxV=1, and custom min_items option', async () => {
    const observedDeltaOpp = {
      ...OPPS.data[0],
      assessment: {
        ...OPPS.data[0].assessment,
        momentum: {
          ...OPPS.data[0].assessment.momentum,
          level: 'observed_delta' as const,
        },
      },
    }
    const maxOneSeries: ObservationSeriesOut = {
      ...OBS_SERIES_OK,
      views_delta: 1,
      views_per_day: 0.5,
      missing_metric_excluded: 0,
      observations: [
        { ...OBS_SERIES_OK.observations[0], value: 0 },
        { ...OBS_SERIES_OK.observations[2], value: 1 },
      ],
    }
    const { screen } = await renderApp(
      '/ai/opportunities?min_items=7',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          min_items: 7,
          data: [observedDeltaOpp],
        }),
        '/api/v1/ai/opportunities/AI_MUSIC_VIDEO%7Cshort_form%7Ckn%7CIN%7Ccreator':
          json({ ...DETAIL_OK, min_items: 7, data: observedDeltaOpp }),
        '/api/v1/content/aiKnMusic01/observations': json({
          data: maxOneSeries,
        }),
      })
    )
    await expect
      .element(screen.getByText('3 supporting videos'))
      .toBeInTheDocument()
    expect(
      document.querySelector('[data-indicator="observed-delta"]')
    ).not.toBeNull()

    const minSelect = screen.getByRole('combobox', {
      name: 'Minimum group size',
    })
    await expect.element(minSelect).toHaveValue('7')

    await userEvent.click(
      screen.getByRole('button', { name: 'Inspect details' })
    )
    const dialog = screen.getByRole('dialog')
    await userEvent.click(dialog.getByRole('button', { name: 'Load series' }))
    await expect
      .element(dialog.getByText(/Observed delta: \+1 views/))
      .toBeInTheDocument()
    const yTickTexts = Array.from(
      dialog.element().querySelectorAll('svg text[text-anchor="end"]')
    ).map((el) => el.textContent?.trim())
    const oneTicks = yTickTexts.filter((t) => t === '1')
    expect(oneTicks.length).toBe(1)
  })

  it('renders cleanly when evidence views and lifecycle are missing', async () => {
    const sparse = {
      ...OPPS.data[0],
      lifecycle: null,
      music_profile_summary: null,
      observation_coverage: null,
      explanation: null,
      evidence: [
        {
          ...OPPS.data[0].evidence[0],
          views: null,
          published_at: null,
        },
      ],
    }
    const { screen } = await renderApp(
      '/ai/opportunities',
      api({
        '/api/v1/ai/opportunities': json({ ...OPPS, data: [sparse] }),
      })
    )
    await userEvent.click(screen.getByText(/Supporting evidence \(1\)/))
    await expect
      .element(screen.getByText(/views not reported/))
      .toBeInTheDocument()
  })
})

describe('Opportunity Radar accessibility, themes & responsive layout', () => {
  it('passes axe-core serious/critical and heading/landmark checks in light and dark themes', async () => {
    const light = await renderApp('/ai/opportunities', api())
    await expect
      .element(light.screen.getByText('Radar overview'))
      .toBeInTheDocument()
    expect(await seriousViolations(light.screen.container)).toEqual([])
    expect(await structureViolations(light.screen.container)).toEqual([])
    const text = document.body.textContent ?? ''
    for (const pattern of RADAR_FORBIDDEN) expect(text).not.toMatch(pattern)
    vi.unstubAllGlobals()

    document.cookie = 'vite-ui-theme=dark; path=/'
    try {
      const dark = await renderApp('/ai/opportunities', api())
      await expect
        .element(dark.screen.getByText('Radar overview'))
        .toBeInTheDocument()
      await expect
        .poll(() => document.documentElement.classList.contains('dark'))
        .toBe(true)
      expect(await seriousViolations(dark.screen.container)).toEqual([])
      expect(await structureViolations(dark.screen.container)).toEqual([])
    } finally {
      document.cookie = 'vite-ui-theme=; path=/; max-age=0'
    }
  })

  it.each([
    [375, 800, 'phone'],
    [768, 1024, 'tablet'],
    [1280, 900, 'desktop'],
  ])(
    'fits %ipx wide (%s) screen without horizontal overflow',
    async (width, height) => {
      await browserPage.viewport(width as number, height as number)
      const { screen } = await renderApp('/ai/opportunities', api())
      await expect
        .element(screen.getByText('Radar overview'))
        .toBeInTheDocument()
      expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(
        width as number
      )
    }
  )
})
