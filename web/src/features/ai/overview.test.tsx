/**
 * The AI Overview's breakdowns: sample size, distributions, music and video breakdowns and the first
 * opportunities. Real router and components; `fetch` answered by synthetic API responses.
 */
import { json, renderApp } from '@/test-utils/render-app'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { page as browserPage, userEvent } from 'vitest/browser'
import type { AiOpportunities, AiSummary } from '@/lib/api/client'
import {
  OPPS,
  SUMMARY,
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

function summary(over: Partial<AiSummary> = {}) {
  return api({ '/api/v1/ai/summary': json({ ...SUMMARY, ...over }) })
}

const OPP = OPPS.data[0]
const FOUR_OPPS: AiOpportunities = {
  ...OPPS,
  data: [
    OPP,
    {
      ...OPP,
      key: 'b',
      summary: 'Second group summary',
      language_code: 'en',
      country: null,
      assessment: {
        ...OPP.assessment,
        freshness: { ...OPP.assessment.freshness, level: 'established' },
        evidence_confidence: {
          ...OPP.assessment.evidence_confidence,
          level: 'high',
        },
      },
    },
    { ...OPP, key: 'c', summary: 'Third group summary' },
    { ...OPP, key: 'd', summary: 'Fourth group summary' },
  ],
}

describe('AI overview breakdowns', () => {
  it('states the sample size, the window and the collection dates', async () => {
    const { screen } = await renderApp('/ai', api())
    const line = screen.getByTestId('overview-sample')
    await expect.element(line).toHaveTextContent(/14 items examined/)
    await expect.element(line).toHaveTextContent(/window Last 30 days/)
    await expect.element(line).toHaveTextContent(/collected \w{3} \d+, \d{4}/)
    await expect.element(line).not.toHaveTextContent(/limit reached/i)
  })

  it('warns when the candidate limit was reached and says when collection time is unknown', async () => {
    const { screen } = await renderApp(
      '/ai',
      summary({
        meta: meta({
          candidate_limit_reached: true,
          collected_from: null,
          collected_to: null,
        }),
      })
    )
    const line = screen.getByTestId('overview-sample')
    await expect
      .element(line)
      .toHaveTextContent(/Sample limit reached: the 500 most viewed/)
    await expect.element(line).toHaveTextContent(/collection time not reported/)
  })

  it('shows creator country with Unknown kept, and the discovery market as a separate list', async () => {
    const { screen } = await renderApp('/ai', api())
    const creator = screen.getByRole('list', {
      name: 'Creator country (declared)',
    })
    await expect.element(creator.getByText('India')).toBeInTheDocument()
    await expect
      .element(creator.getByText('Unknown', { exact: true }))
      .toBeInTheDocument()
    expect(creator.element().querySelectorAll('li')).toHaveLength(3)
    const market = screen.getByRole('list', { name: 'Discovery market' })
    await expect.element(market.getByText('South Korea')).toBeInTheDocument()
    await expect
      .element(screen.getByText(/declared by the channel, unverified/))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/the country ViralTrack collected in/))
      .toBeInTheDocument()
  })

  it('shows the language distribution with readable names', async () => {
    const { screen } = await renderApp('/ai', api())
    const lang = screen.getByRole('list', { name: 'Language' })
    await expect.element(lang.getByText('Kannada')).toBeInTheDocument()
    await expect.element(lang.getByText('English')).toBeInTheDocument()
  })

  it('shows the format distribution with the verified-Shorts note, and draws no bar for a format not counted', async () => {
    const { screen } = await renderApp('/ai', api())
    const format = screen.getByRole('region', { name: 'Format' })
    const bars = format.getByRole('list', { name: 'Format' })
    await expect
      .element(bars.getByText('Short-form by duration (≤ 3 min)'))
      .toBeInTheDocument()
    await expect.element(bars.getByText('Long-form')).toBeInTheDocument()
    expect(bars.element().textContent).not.toMatch(/Live|Length unknown/)
    await expect.element(format.getByText(/no Shorts flag/)).toBeInTheDocument()
    await expect
      .element(format.getByText('Unavailable', { exact: true }))
      .toBeInTheDocument()
  })

  it('shows the classification evidence distribution', async () => {
    const { screen } = await renderApp('/ai', api())
    const conf = screen.getByRole('list', { name: 'Classification evidence' })
    await expect.element(conf.getByText('Medium evidence')).toBeInTheDocument()
  })

  it('says "No matching items" for an empty list instead of drawing zero bars', async () => {
    const { screen } = await renderApp(
      '/ai',
      summary({ by_language: [], by_confidence: [] })
    )
    await expect
      .element(screen.getByText('Classification evidence'))
      .toBeInTheDocument()
    await expect
      .poll(() => screen.getByText('No matching items').elements().length)
      .toBe(2)
    await expect
      .element(screen.getByRole('list', { name: 'Language' }))
      .not.toBeInTheDocument()
  })

  it('breaks AI music down by category, style and vocals, with "not stated" shown honestly', async () => {
    const { screen } = await renderApp('/ai', api())
    const music = screen.getByRole('region', { name: 'AI music breakdown' })
    await expect
      .element(music.getByText(/"Not stated" means the wording does not say/))
      .toBeInTheDocument()
    const counts = music.getByRole('definition')
    await expect.element(counts.nth(0)).toHaveTextContent('3')
    await expect.element(counts.nth(1)).toHaveTextContent('1')
    await expect.element(music.getByText('AI music video')).toBeInTheDocument()
    const style = music.getByRole('list', { name: 'Music style' })
    await expect
      .element(style.getByText('Romantic / emotional'))
      .toBeInTheDocument()
    await expect
      .element(style.getByText('Style not stated'))
      .toBeInTheDocument()
    const vocal = music.getByRole('list', { name: 'Vocals' })
    await expect
      .element(vocal.getByText('Vocal', { exact: true }))
      .toBeInTheDocument()
    await expect
      .element(vocal.getByText('Vocals not stated'))
      .toBeInTheDocument()
  })

  it('shows an empty state, not zeros, when no AI music matches', async () => {
    const { screen } = await renderApp(
      '/ai',
      summary({
        by_category: [{ key: 'AI_NORMAL_VIDEO', count: 2 }],
        by_music_style: [],
        by_vocal: [],
      })
    )
    const music = screen.getByRole('region', { name: 'AI music breakdown' })
    await expect
      .element(music.getByText('No AI music matches these filters'))
      .toBeInTheDocument()
    expect(music.element().querySelector('dd')).toBeNull()
    expect(music.element().textContent).not.toMatch(/\b0\b/)
  })

  it('breaks AI video down into soundtrack and story / explainer', async () => {
    const { screen } = await renderApp(
      '/ai',
      summary({
        by_category: [
          { key: 'AI_VIDEO_WITH_MUSIC', count: 4 },
          { key: 'AI_NORMAL_VIDEO', count: 2 },
        ],
      })
    )
    const video = screen.getByRole('region', { name: 'AI video breakdown' })
    await expect
      .element(video.getByText('AI video with soundtrack'))
      .toBeInTheDocument()
    await expect
      .element(video.getByText('AI story / explainer'))
      .toBeInTheDocument()
    const counts = video.getByRole('definition')
    await expect.element(counts.nth(0)).toHaveTextContent('4')
    await expect.element(counts.nth(1)).toHaveTextContent('2')
  })

  it('shows an empty state when no AI video matches', async () => {
    const { screen } = await renderApp('/ai', api())
    const video = screen.getByRole('region', { name: 'AI video breakdown' })
    await expect
      .element(video.getByText('No AI video matches these filters'))
      .toBeInTheDocument()
  })

  it('lists the top 3 opportunities with their levels and links to all of them keeping the filters', async () => {
    const { screen, router, calls } = await renderApp(
      '/ai?language=%5B%22kn%22%5D',
      api({ '/api/v1/ai/opportunities': json(FOUR_OPPS) })
    )
    const opps = screen.getByRole('region', {
      name: 'Recently discovered opportunities',
    })
    await expect.element(opps.getByText(/3 short-form/)).toBeInTheDocument()
    await expect
      .element(opps.getByText('Third group summary'))
      .toBeInTheDocument()
    await expect
      .element(opps.getByText('Fourth group summary'))
      .not.toBeInTheDocument()
    expect(opps.getByRole('listitem').elements()).toHaveLength(3)
    await expect.element(opps.getByText('Fresh').first()).toBeInTheDocument()
    await expect.element(opps.getByText('Established')).toBeInTheDocument()
    await expect
      .element(opps.getByText('High', { exact: true }))
      .toBeInTheDocument()
    await expect
      .element(opps.getByText('Country unknown (creator)'))
      .toBeInTheDocument()
    await expect
      .element(opps.getByText('AI music video').first())
      .toBeInTheDocument()
    await expect
      .element(opps.getByText('3 supporting videos').first())
      .toBeInTheDocument()
    expect(
      params(calls, '/api/v1/ai/opportunities').getAll('language')
    ).toEqual(['kn'])
    expect(sent(calls, '/api/v1/ai/opportunities')).toHaveLength(1)
    await userEvent.click(opps.getByRole('link', { name: /All opportunities/ }))
    await expect
      .poll(() => router.state.location.pathname)
      .toBe('/ai/opportunities')
    expect(router.state.location.search).toMatchObject({ language: ['kn'] })
  })

  it('orders the opportunities by their newest supporting video, unknown dates last', async () => {
    const at = (key: string, date: string | null) => ({
      ...OPP,
      key,
      summary: `Group ${key}`,
      newest_published_at: date,
    })
    const { screen } = await renderApp(
      '/ai',
      api({
        '/api/v1/ai/opportunities': json({
          ...OPPS,
          data: [
            at('undated', null),
            at('old', '2026-11-01T00:00:00Z'),
            at('new', '2026-11-20T00:00:00Z'),
            at('mid', '2026-11-10T00:00:00Z'),
          ],
        }),
      })
    )
    const opps = screen.getByRole('region', {
      name: 'Recently discovered opportunities',
    })
    await expect.element(opps.getByText('Group new')).toBeInTheDocument()
    expect(
      opps
        .getByText(/^Group /)
        .elements()
        .map((e) => e.textContent)
    ).toEqual(['Group new', 'Group mid', 'Group old'])
  })

  it('explains when there is no opportunity yet', async () => {
    const { screen } = await renderApp(
      '/ai',
      api({ '/api/v1/ai/opportunities': json({ ...OPPS, data: [] }) })
    )
    await expect
      .element(screen.getByText('No opportunity yet'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText(/No group of at least 3 matching AI videos/))
      .toBeInTheDocument()
  })

  it('shows an opportunity error with a retry while the rest of the overview stays', async () => {
    const { screen } = await renderApp(
      '/ai',
      api({
        '/api/v1/ai/opportunities': () =>
          json({ error: { code: 'internal', message: 'boom' } }, 500),
      })
    )
    const opps = screen.getByRole('region', {
      name: 'Recently discovered opportunities',
    })
    await expect
      .element(opps.getByRole('button', { name: /Retry/ }))
      .toBeInTheDocument()
    await expect
      .element(screen.getByText('Classification funnel'))
      .toBeInTheDocument()
  })

  it('never shows market share or a combined score', async () => {
    const { screen } = await renderApp('/ai', api())
    await expect.element(screen.getByText(/3 short-form/)).toBeInTheDocument()
    const text = document.body.textContent ?? ''
    expect(text).not.toMatch(/market share/i)
    expect(text).not.toMatch(/viral score/i)
    expect(text).not.toMatch(/\bscore\b/i)
  })
})

describe('AI overview accessibility and layout', () => {
  it.each(['light', 'dark'])(
    'has no serious accessibility violation in the %s theme',
    async (theme) => {
      if (theme === 'dark') document.cookie = 'vite-ui-theme=dark; path=/'
      try {
        const { screen } = await renderApp('/ai', api())
        await expect
          .element(screen.getByText(/3 short-form/))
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

  it('fits a 375px wide screen without horizontal scrolling', async () => {
    await browserPage.viewport(375, 800)
    const { screen } = await renderApp(
      '/ai',
      api({ '/api/v1/ai/opportunities': json(FOUR_OPPS) })
    )
    await expect.element(screen.getByText(/3 short-form/)).toBeInTheDocument()
    expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(375)
  })
})
