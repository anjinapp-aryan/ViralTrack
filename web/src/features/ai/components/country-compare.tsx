import type { Count, CountryRow } from '@/lib/api/client'
import { absoluteDate, fullNumber } from '@/lib/format'
import {
  CATEGORY_LABEL,
  FORMAT_LABEL,
  MUSIC_STYLE_LABEL,
  STATUS_LABEL,
  VOCAL_LABEL,
  label,
  languageName,
} from '../labels'

type Dimension = {
  title: string
  pick: (r: CountryRow) => Count[]
  name: (key: string) => string
  /** Counts AI music items only, so its shares are taken within them. */
  musicOnly?: boolean
}

const DIMENSIONS: Dimension[] = [
  {
    title: 'AI category',
    pick: (r) => r.by_category,
    name: (k) => label(CATEGORY_LABEL, k),
  },
  {
    title: 'Format',
    pick: (r) => r.by_format,
    name: (k) => label(FORMAT_LABEL, k),
  },
  { title: 'Language', pick: (r) => r.by_language, name: languageName },
  {
    title: 'AI status',
    pick: (r) => r.by_status,
    name: (k) => label(STATUS_LABEL, k),
  },
  {
    title: 'Music style',
    pick: (r) => r.by_music_style,
    name: (k) => label(MUSIC_STYLE_LABEL, k),
    musicOnly: true,
  },
  {
    title: 'Vocals',
    pick: (r) => r.by_vocal,
    name: (k) => label(VOCAL_LABEL, k),
    musicOnly: true,
  },
]

/** AI music items of a row: each has exactly one vocal value. */
function musicItems(r: CountryRow): number {
  return r.by_vocal.reduce((a, c) => a + c.count, 0)
}

function share(count: number, items: number): string {
  return items > 0 ? `${Math.round((count / items) * 100)}%` : '–'
}

/**
 * 2–4 countries side by side. Each share is taken within that country's own collected items, so columns are
 * comparable as proportions but say nothing about the size of any country's market.
 */
export function CountryCompare({
  rows,
  name,
}: {
  rows: CountryRow[]
  name: (code: string) => string
}) {
  return (
    <section
      aria-labelledby='country-compare-title'
      className='flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs'
    >
      <div>
        <h2 id='country-compare-title' className='text-base font-semibold'>
          Country comparison
        </h2>
        <p className='text-xs text-muted-foreground'>
          Counts, and in brackets the share of this country&apos;s collected
          items. A share compares proportions inside each column; it is not the
          size of the country&apos;s market.
        </p>
      </div>
      {/* focusable, so a keyboard can scroll the table on a narrow screen */}
      <div
        role='region'
        aria-label='Comparison table'
        tabIndex={0}
        className='overflow-x-auto rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring'
      >
        <table className='w-full min-w-[28rem] text-sm'>
          <caption className='sr-only'>
            Collected items per country, with the share of this country&apos;s
            collected items
          </caption>
          <thead>
            <tr className='border-b'>
              <th scope='col' className='py-1.5 pe-3 text-start font-medium'>
                <span className='sr-only'>Group</span>
              </th>
              {rows.map((r) => (
                <th
                  key={r.country}
                  scope='col'
                  className='px-2 py-1.5 text-end font-medium'
                >
                  {name(r.country)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className='border-b'>
              <th scope='row' className='py-1.5 pe-3 text-start font-normal'>
                Collected items
              </th>
              {rows.map((r) => (
                <td
                  key={r.country}
                  className='px-2 py-1.5 text-end font-semibold tabular-nums'
                >
                  {fullNumber(r.items)}
                </td>
              ))}
            </tr>
            <tr className='border-b'>
              <th scope='row' className='py-1.5 pe-3 text-start font-normal'>
                Newest publication
              </th>
              {rows.map((r) => (
                <td key={r.country} className='px-2 py-1.5 text-end'>
                  {absoluteDate(r.newest_published_at) ?? 'Not reported'}
                </td>
              ))}
            </tr>
          </tbody>
          {DIMENSIONS.map((d) => {
            const keys = [
              ...new Set(rows.flatMap((r) => d.pick(r).map((c) => c.key))),
            ]
            if (keys.length === 0) return null
            return (
              <tbody key={d.title}>
                <tr>
                  <th
                    scope='colgroup'
                    colSpan={rows.length + 1}
                    className='pt-3 pb-1 text-start text-xs font-semibold text-muted-foreground'
                  >
                    {d.title}
                    {d.musicOnly && ' (share of AI music items)'}
                  </th>
                </tr>
                {keys.map((k) => (
                  <tr key={k} className='border-b border-dashed'>
                    <th
                      scope='row'
                      className='py-1 pe-3 text-start font-normal'
                    >
                      {d.name(k)}
                    </th>
                    {rows.map((r) => {
                      const base = d.musicOnly ? musicItems(r) : r.items
                      if (base === 0)
                        return (
                          <td
                            key={r.country}
                            className='px-2 py-1 text-end text-muted-foreground'
                          >
                            <span aria-hidden>–</span>
                            <span className='sr-only'>No AI music items</span>
                          </td>
                        )
                      const n = d.pick(r).find((c) => c.key === k)?.count ?? 0
                      return (
                        <td
                          key={r.country}
                          className='px-2 py-1 text-end whitespace-nowrap tabular-nums'
                        >
                          {fullNumber(n)}{' '}
                          <span className='text-muted-foreground'>
                            ({share(n, base)})
                          </span>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            )
          })}
        </table>
      </div>
    </section>
  )
}
