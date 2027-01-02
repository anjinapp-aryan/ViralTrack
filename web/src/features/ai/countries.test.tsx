/**
 * Country Explorer: basis switch, the kept 'unknown' group, a selected country's breakdowns and supporting
 * videos, the comparison wording, the day strip, the empty state, accessibility and narrow layouts.
 * `fetch` is answered by synthetic API responses; nothing leaves the test.
 */
import { json, renderApp } from '@/test-utils/render-app'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { page as browserPage, userEvent } from 'vitest/browser'
import type { AiCountries } from '@/lib/api/client'
import { COUNTRY_SOURCE_LABEL } from './labels'
import {
  COUNTRIES,
  api,
  meta,
  params,
  sent,
  seriousViolations,
} from './test-fixtures'

afterEach(async () => {
  vi.unstubAllGlobals()
  document.documentElement.className = ''
  await browserPage.viewport(1280, 900)
})

const UNKNOWN_ROW = {
  country: 'unknown',
  items: 1,
  by_status: [{ key: 'POSSIBLY_AI', count: 1 }],
  by_confidence: [{ key: 'low', count: 1 }],
  by_vocal: [],
  by_music_style: [],
  newest_published_at: null,
  by_category: [{ key: 'AI_NORMAL_VIDEO', count: 1 }],
  by_format: [{ key: 'unknown', count: 1 }],
  by_language: [{ key: 'unknown', count: 1 }],
  by_published_day: [{ key: 'unknown', count: 1 }],
} satisfies AiCountries['data'][number]

const CREATOR: AiCountries = {
  ...COUNTRIES,
  total_items: 6,
  data: [...COUNTRIES.data, UNKNOWN_ROW],
}

const DISCOVERY: AiCountries = {
  ...COUNTRIES,
  basis: 'discovery',
  country_source: 'viraltrack_regional_collection',
  data: [
    {
      ...COUNTRIES.data[0],
      by_published_day: [
        { key: '2026-11-19', count: 1 },
        { key: '2026-11-21', count: 2 },
        { key: 'unknown', count: 1 },
      ],
    },
    { ...UNKNOWN_ROW, items: 2 },
  ],
}

/** Answers /ai/countries by the basis of the request just made. */
function byBasis(holder: { calls?: string[] }) {
  return () => {
    const last = holder.calls
      ?.filter((c) => c.startsWith('/api/v1/ai/countries'))
      .slice(-1)[0]
    const discovery = last?.includes('basis=discovery')
    return json(discovery ? DISCOVERY : CREATOR)
  }
}

describe('Country Explorer basis', () => {
  it('switches to the discovery basis, sends basis=discovery and explains the source', async () => {
    const holder: { calls?: string[] } = {}
    const r = await renderApp(
      '/ai/countries',
      api({ '/api/v1/ai/countries': byBasis(holder) })
    )
    holder.calls = r.calls
    const { screen, calls } = r
    await expect
      .element(
        screen.getByText(COUNTRY_SOURCE_LABEL.creator_declared_channel_country)
      )
      .toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('radio', { name: 'Discovery market' })
    )
    await expect
      .poll(() => params(calls, '/api/v1/ai/countries').get('basis'))
      .toBe('discovery')
    await expect
      .element(
        screen.getByText(COUNTRY_SOURCE_LABEL.viraltrack_regional_collection)
      )
      .toBeInTheDocument()
    const list = screen.getByRole('complementary', { name: 'Countries' })
    await expect
      .element(
        list.getByRole('button', {
          name: /Outside ViralTrack's regional collections/,
        })
      )
      .toBeInTheDocument()
    await expect
      .element(
        screen.getByText('Counting by discovery market.', { exact: false })
      )
      .toBeInTheDocument()
  })

  it('keeps the unknown creator country as its own labelled row', async () => {
    const { screen } = await renderApp(
      '/ai/countries',
      api({ '/api/v1/ai/countries': json(CREATOR) })
    )
    const list = screen.getByRole('complementary', { name: 'Countries' })
    const unknown = list.getByRole('button', {
      name: /Unknown \(not declared\)/,
    })
    await expect.element(unknown).toHaveTextContent('1')
    await userEvent.click(unknown)
    await expect
      .element(
        screen.getByRole('heading', {
          level: 2,
          name: 'Unknown (not declared)',
          exact: true,
        })
      )
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/Publication day not reported: 1 items/))
      .toBeInTheDocument()
  })
})

describe('Country Explorer worldwide', () => {
  it.each(['creator', 'discovery'] as const)(
    'counts every worldwide list over the matching items, with the trend, on the %s basis',
    async (basis) => {
      const { screen, calls } = await renderApp(
        `/ai/countries?basis=${basis}`,
        api({
          '/api/v1/ai/countries': json(
            basis === 'creator' ? CREATOR : DISCOVERY
          ),
        })
      )
      const world = screen.getByRole('region', { name: /^Worldwide/ })
      // 4 + 2 = the 6 matching items; the summary's corpus-wide 'Unclassified' is not mixed in
      const status = world.getByRole('list', { name: 'AI status' })
      await expect.element(status).toHaveTextContent('Likely AI4')
      await expect.element(status).toHaveTextContent('Confirmed AI2')
      await expect.element(status).not.toHaveTextContent('Unclassified')
      await expect
        .element(world.getByText(/6 collected items with a publication day/))
        .toBeInTheDocument()
      await expect
        .element(
          screen
            .getByRole('complementary', { name: 'Countries' })
            .getByRole('button', { name: /Worldwide/ })
        )
        .toHaveTextContent('6')
      // only the filter options need the summary; the worldwide group comes with the countries
      expect(sent(calls, '/api/v1/ai/summary')).toHaveLength(1)
      expect(sent(calls, '/api/v1/ai/countries')).toHaveLength(1)
    }
  )

  it('says that audience country is unavailable', async () => {
    const { screen } = await renderApp('/ai/countries', api())
    await expect
      .element(screen.getByTestId('country-source'))
      .toHaveTextContent(/Audience country is unavailable/)
  })
})

describe('Country Explorer selection', () => {
  it('shows a selected country with its breakdowns, trend and supporting videos', async () => {
    const { screen, calls } = await renderApp(
      '/ai/countries',
      api({ '/api/v1/ai/countries': json(CREATOR) })
    )
    const list = screen.getByRole('complementary', { name: 'Countries' })
    await userEvent.click(list.getByRole('button', { name: /India/ }))
    const india = screen.getByRole('region', { name: 'India', exact: true })
    for (const title of [
      'AI category',
      'AI status',
      'Language',
      'Format',
      'Music style',
      'Recent discoveries by publication day',
    ])
      await expect
        .element(india.getByRole('heading', { level: 3, name: title }))
        .toBeInTheDocument()
    await expect.element(india.getByText('Kannada')).toBeInTheDocument()
    await expect
      .element(india.getByText('Romantic / emotional'))
      .toBeInTheDocument()
    await expect
      .element(
        india.getByText(
          "3 collected AI items in last 30 days; counts describe ViralTrack's collected corpus, not the country's market."
        )
      )
      .toBeInTheDocument()
    // trend: the day is in the accessible table, with the window and sample size
    await expect
      .element(india.getByRole('cell', { name: '2026-11-20' }))
      .toBeInTheDocument()
    await expect
      .element(india.getByText(/Last 30 days: 1 collected items/))
      .toBeInTheDocument()
    // supporting videos request the same basis, top 12 by views
    await expect
      .poll(() =>
        sent(calls, '/api/v1/ai/content').some(
          (q) =>
            q.getAll('creator_country').includes('IN') &&
            q.get('page_size') === '12' &&
            q.get('sort') === 'views' &&
            !q.has('discovery_country')
        )
      )
      .toBe(true)
    const videos = screen.getByRole('region', { name: /Supporting videos/ })
    await expect
      .element(
        videos.getByText(/declared by the channel, unverified; Medium evidence/)
      )
      .toBeInTheDocument()
    await expect
      .element(videos.getByRole('link', { name: /Browse all in Discover/ }))
      .toHaveAttribute('href', expect.stringContaining('/ai/discover'))
    await expect
      .element(videos.getByRole('link', { name: /Opportunities here/ }))
      .toHaveAttribute(
        'href',
        expect.stringMatching(/^\/ai\/opportunities\?.*IN/)
      )
  })

  it('shows the day strip with several days and the unknown day separately', async () => {
    const { screen } = await renderApp(
      '/ai/countries?basis=discovery&country=%5B%22IN%22%5D',
      api({ '/api/v1/ai/countries': json(DISCOVERY) })
    )
    const india = screen.getByRole('region', { name: 'India', exact: true })
    for (const day of ['2026-11-19', '2026-11-21'])
      await expect
        .element(india.getByRole('cell', { name: day }))
        .toBeInTheDocument()
    // 3 calendar days from the 19th to the 21st, the 20th being a real zero
    await expect.element(india.getByText(/3 days shown/)).toBeInTheDocument()
    await expect
      .element(india.getByText(/Publication day not reported: 1 items/))
      .toBeInTheDocument()
  })

  it('requests discovery_country on the discovery basis', async () => {
    const { calls } = await renderApp(
      '/ai/countries?basis=discovery&country=%5B%22IN%22%5D',
      api({ '/api/v1/ai/countries': json(DISCOVERY) })
    )
    await expect
      .poll(() =>
        sent(calls, '/api/v1/ai/content').some(
          (q) =>
            q.getAll('discovery_country').includes('IN') &&
            !q.has('creator_country')
        )
      )
      .toBe(true)
  })

  it('compares two countries with shares of each country’s own items and no market-share wording', async () => {
    const { screen } = await renderApp('/ai/countries', api())
    const list = screen.getByRole('complementary', { name: 'Countries' })
    await userEvent.click(list.getByRole('button', { name: /India/ }))
    await userEvent.click(list.getByRole('button', { name: /United States/ }))
    const compare = screen.getByRole('region', { name: 'Country comparison' })
    await expect
      .element(
        compare.getByText(/share of this country's collected items/).first()
      )
      .toBeInTheDocument()
    await expect
      .element(compare.getByRole('columnheader', { name: 'United States' }))
      .toBeInTheDocument()
    // India: 3 of 3 short-form; US: 2 of 2 long-form
    await expect
      .element(compare.getByText('(100%)').first())
      .toBeInTheDocument()
    await expect
      .element(screen.getByRole('region', { name: /Supporting videos/ }))
      .toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/market share/i)
  })
})

describe('Country comparison of music', () => {
  it('takes music shares within AI music items, and shows no zero for a country without any', async () => {
    const { screen } = await renderApp(
      '/ai/countries?country=%5B%22US%22%2C%22unknown%22%5D',
      api({ '/api/v1/ai/countries': json(CREATOR) })
    )
    const table = screen.getByRole('region', { name: 'Comparison table' })
    // US: 1 of its 1 music items (it has 2 items); the unknown group has no music at all
    const row = table.getByRole('row', { name: /^Vocals not stated/ })
    await expect.element(row).toHaveTextContent('1 (100%)')
    await expect.element(row).toHaveTextContent('No AI music items')
    await expect.element(row).not.toHaveTextContent('0 (0%)')
  })
})

describe('Country Explorer states, accessibility and layout', () => {
  it('shows an empty state when no country has items', async () => {
    const { screen } = await renderApp(
      '/ai/countries',
      api({
        '/api/v1/ai/countries': json({
          ...COUNTRIES,
          meta: meta(),
          total_items: 0,
          data: [],
        }),
      })
    )
    await expect
      .element(screen.getByText('No collected AI items match'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByRole('button', { name: 'Reset filters' }))
      .toBeInTheDocument()
  })

  it.each(['light', 'dark'])(
    'has no serious accessibility violation with a comparison in the %s theme',
    async (theme) => {
      if (theme === 'dark') document.cookie = 'vite-ui-theme=dark; path=/'
      try {
        const { screen } = await renderApp(
          '/ai/countries?country=%5B%22IN%22%2C%22US%22%5D',
          api()
        )
        await expect
          .element(screen.getByRole('region', { name: 'Country comparison' }))
          .toBeInTheDocument()
        await expect
          .element(
            screen
              .getByRole('region', { name: /Supporting videos/ })
              .getByText(/most viewed/)
          )
          .toBeInTheDocument()
        if (theme === 'dark')
          await expect
            .poll(() => document.documentElement.classList.contains('dark'))
            .toBe(true)
        expect(await seriousViolations(screen.container)).toEqual([])
      } finally {
        document.cookie = 'vite-ui-theme=; path=/; max-age=0'
      }
    }
  )

  it('fits a 375px screen with a comparison open', async () => {
    await browserPage.viewport(375, 800)
    const { screen } = await renderApp(
      '/ai/countries?country=%5B%22IN%22%2C%22US%22%5D',
      api()
    )
    await expect
      .element(screen.getByRole('region', { name: 'Country comparison' }))
      .toBeInTheDocument()
    await expect
      .element(
        screen
          .getByRole('region', { name: /Supporting videos/ })
          .getByText(/most viewed/)
      )
      .toBeInTheDocument()
    expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(375)
    // the table scrolls inside its own region, which a keyboard can reach
    expect(await seriousViolations(screen.container)).toEqual([])
  })
})
