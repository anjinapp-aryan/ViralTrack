/**
 * AI Music Intelligence: the style and vocal breakdown (also their filter), the music profile on each card,
 * the active-filter pills and their scope, with `fetch` answered by synthetic API responses.
 */
import { json, renderApp } from '@/test-utils/render-app'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { page as browserPage, userEvent } from 'vitest/browser'
import {
  CONTENT,
  SUMMARY,
  aiVideo,
  api,
  params,
  sent,
  seriousViolations,
} from './test-fixtures'

afterEach(async () => {
  vi.unstubAllGlobals()
  document.documentElement.className = ''
  await browserPage.viewport(1280, 900)
})

const STYLE_URL = '?style=%5B%22DEVOTIONAL%22%5D'

function contentWith(...items: ReturnType<typeof aiVideo>[]) {
  return json({
    data: items,
    meta: { ...CONTENT.meta, returned: items.length, total: items.length },
  })
}

describe('AI Music Intelligence breakdown', () => {
  it('shows the style and vocal breakdown with counts, sample size and the rules hint', async () => {
    const { screen } = await renderApp('/ai/music', api())
    const style = screen.getByRole('group', { name: 'Music style' })
    await expect
      .element(style.getByRole('button', { name: 'Romantic / emotional (3)' }))
      .toHaveAttribute('aria-pressed', 'false')
    await expect
      .element(style.getByRole('button', { name: 'Style not stated (1)' }))
      .toBeInTheDocument()
    await expect
      .element(style.getByRole('button', { name: 'Devotional (0)' }))
      .toBeInTheDocument()
    const vocals = screen.getByRole('group', { name: 'Vocals' })
    await expect
      .element(vocals.getByRole('button', { name: 'Vocal (3)' }))
      .toBeInTheDocument()
    await expect
      .element(vocals.getByRole('button', { name: 'Vocals not stated (1)' }))
      .toBeInTheDocument()
    await expect
      .element(screen.getByTestId('music-sample'))
      .toHaveTextContent(`${SUMMARY.matching} AI music items`)
    await expect
      .element(screen.getByText(/From explicit wording in titles/).first())
      .toBeInTheDocument()
  })

  it('is offered on the music page only', async () => {
    const { screen } = await renderApp('/ai/discover', api())
    await expect
      .element(screen.getByText('2 matching videos'))
      .toBeInTheDocument()
    await expect
      .element(screen.getByRole('group', { name: 'Music style' }))
      .not.toBeInTheDocument()
  })

  it('filters by style: sends music_style, adds a removable pill, and Reset clears it', async () => {
    const { screen, calls, router } = await renderApp('/ai/music', api())
    const chip = screen
      .getByRole('group', { name: 'Music style' })
      .getByRole('button', { name: /Romantic \/ emotional/ })
    await expect.element(chip).toBeInTheDocument()
    const before = calls.length
    await userEvent.click(chip)
    await expect.element(chip).toHaveAttribute('aria-pressed', 'true')
    await expect
      .poll(() => params(calls, '/api/v1/ai/content').getAll('music_style'))
      .toEqual(['ROMANTIC_EMOTIONAL'])
    await expect
      .poll(() =>
        sent(calls, '/api/v1/ai/summary', before).some(
          (q) => q.getAll('music_style').join() === 'ROMANTIC_EMOTIONAL'
        )
      )
      .toBe(true)
    const pill = screen.getByRole('button', {
      name: 'Remove filter Music style: Romantic / emotional',
    })
    await expect.element(pill).toBeInTheDocument()
    await userEvent.click(pill)
    await expect.poll(() => router.state.location.search).toEqual({})

    await userEvent.click(chip)
    await userEvent.click(
      screen
        .getByRole('group', { name: 'Vocals' })
        .getByRole('button', { name: /Vocal \(/ })
    )
    await expect
      .poll(() => router.state.location.search)
      .toEqual({ style: ['ROMANTIC_EMOTIONAL'], vocal: ['VOCAL'] })
    await expect
      .element(screen.getByTestId('active-filter-count'))
      .toHaveTextContent('2 active filters')
    await userEvent.click(screen.getByRole('button', { name: 'Reset filters' }))
    await expect.poll(() => router.state.location.search).toEqual({})
    await expect.element(chip).toHaveAttribute('aria-pressed', 'false')
    await expect
      .element(screen.getByTestId('active-filter-count'))
      .toHaveTextContent(/No filters/)
  })

  it('keeps the style filter when the sidebar opens Browse AI Content, and says it limits to AI music', async () => {
    const { screen, router, calls } = await renderApp(
      `/ai/music${STYLE_URL}`,
      api()
    )
    await expect
      .element(
        screen.getByRole('button', {
          name: 'Remove filter Music style: Devotional',
        })
      )
      .toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Primary' })
    await userEvent.click(nav.getByRole('link', { name: 'Browse AI Content' }))
    await expect.poll(() => router.state.location.pathname).toBe('/ai/discover')
    expect(router.state.location.search).toMatchObject({
      style: ['DEVOTIONAL'],
    })
    await expect
      .element(
        screen.getByRole('button', {
          name: 'Remove filter Music style: Devotional (AI music only)',
        })
      )
      .toBeInTheDocument()
    await expect
      .poll(() => params(calls, '/api/v1/ai/content').getAll('music_style'))
      .toEqual(['DEVOTIONAL'])
  })
})

describe('Music filters on the AI video page', () => {
  it('keeps them for the other pages but neither sends them nor shows a false zero', async () => {
    const { screen, router, calls } = await renderApp(
      '/ai/video?style=%5B%22DEVOTIONAL%22%5D&vocal=%5B%22VOCAL%22%5D&category=%5B%22AI_MUSIC_VIDEO%22%5D',
      api()
    )
    await expect
      .element(
        screen.getByRole('button', {
          name: 'Remove filter Music style: Devotional (not applied on this page)',
        })
      )
      .toBeInTheDocument()
    for (const name of ['Vocals: Vocal', 'AI music video'])
      await expect
        .element(
          screen.getByRole('button', {
            name: `Remove filter ${name} (not applied on this page)`,
          })
        )
        .toBeInTheDocument()
    await expect
      .element(screen.getByTestId('active-filter-count'))
      .toHaveTextContent(/No filters/)
    await expect
      .element(screen.getByRole('button', { name: 'Reset filters' }))
      .toBeInTheDocument()
    await expect
      .poll(() => sent(calls, '/api/v1/ai/content').length)
      .toBeGreaterThan(0)
    for (const q of sent(calls, '/api/v1/ai/content')) {
      expect(q.has('music_style') || q.has('vocal')).toBe(false)
      expect(q.getAll('category')).toEqual([
        'AI_VIDEO_WITH_MUSIC',
        'AI_NORMAL_VIDEO',
      ])
    }
    expect(router.state.location.search).toMatchObject({
      style: ['DEVOTIONAL'],
      vocal: ['VOCAL'],
    })
  })
})

describe('AI music profile on a card', () => {
  it('shows vocal and style badges and the evidence behind them', async () => {
    const { screen } = await renderApp('/ai/music', api())
    const card = screen.getByRole('article', {
      name: 'Amma Magana Haadu | AI music video',
    })
    const profile = card.getByRole('group', { name: 'AI music profile' })
    await expect.element(profile.getByText('Vocal')).toBeInTheDocument()
    await expect
      .element(profile.getByText('Romantic / emotional'))
      .toBeInTheDocument()
    await userEvent.click(card.getByText('Why these music labels'))
    await expect
      .element(card.getByText('vocal wording: "lyrical" in the title'))
      .toBeVisible()
    await expect
      .element(card.getByText('ROMANTIC_EMOTIONAL: "emotional" in the title'))
      .toBeVisible()
  })

  it('says "Style not stated" when no style term was found, and shows nothing for non-music items', async () => {
    const instrumental = aiVideo('aiPiano0001', 'Piano instrumental | AI', {
      music: {
        vocal: 'INSTRUMENTAL',
        vocal_reason: 'instrumental wording: "piano" in the title',
        styles: [],
        style_evidence: [],
        rules_version: 'ai-music-rules/1.0.0',
      },
    })
    const story = aiVideo('aiStory0001', 'An AI explainer', { music: null })
    story.classification = {
      ...story.classification,
      category: 'AI_NORMAL_VIDEO',
    }
    const { screen } = await renderApp(
      '/ai/discover',
      api({ '/api/v1/ai/content': contentWith(instrumental, story) })
    )
    const card = screen.getByRole('article', {
      name: 'Piano instrumental | AI',
    })
    const profile = card.getByRole('group', { name: 'AI music profile' })
    await expect.element(profile.getByText('Instrumental')).toBeInTheDocument()
    await expect
      .element(profile.getByText('Style not stated'))
      .toBeInTheDocument()
    await userEvent.click(card.getByText('Why these music labels'))
    await expect
      .element(card.getByText(/no style term in the title/))
      .toBeVisible()
    const plain = screen.getByRole('article', { name: 'An AI explainer' })
    await expect.element(plain.getByText('AI story / explainer')).toBeVisible()
    await expect
      .element(plain.getByRole('group', { name: 'AI music profile' }))
      .not.toBeInTheDocument()
    await expect
      .element(plain.getByText('Why these music labels'))
      .not.toBeInTheDocument()
  })
})

describe('AI music accessibility and layout', () => {
  it.each(['light', 'dark'])(
    'has no serious accessibility violation in the %s theme with a style chosen',
    async (theme) => {
      if (theme === 'dark') document.cookie = 'vite-ui-theme=dark; path=/'
      try {
        const { screen } = await renderApp(`/ai/music${STYLE_URL}`, api())
        await expect
          .element(screen.getByText('TEST data').first())
          .toBeInTheDocument()
        await expect
          .element(screen.getByRole('button', { name: /Devotional \(/ }))
          .toHaveAttribute('aria-pressed', 'true')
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

  it('fits a 375 px wide screen without horizontal page scrolling', async () => {
    await browserPage.viewport(375, 800)
    const { screen } = await renderApp(`/ai/music${STYLE_URL}`, api())
    await expect
      .element(screen.getByText('TEST data').first())
      .toBeInTheDocument()
    await expect
      .element(screen.getByTestId('music-sample'))
      .toHaveTextContent(/AI music items/)
    expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(375)
  })
})
