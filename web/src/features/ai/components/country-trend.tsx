import type { Count } from '@/lib/api/client'
import { fullNumber } from '@/lib/format'

const DAY_MS = 24 * 3600 * 1000
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/
const shortDay = new Intl.DateTimeFormat('en', {
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
})

type Strip = {
  cols: Count[]
  earlier: number
  unknown: number
  dated: number
}

/**
 * The last `maxDays` calendar days up to the newest publication day with an item. A day inside that span
 * with no item is a real zero of the collected corpus (not a gap in a series), so it is shown as 0.
 */
function dayStrip(days: Count[], maxDays = 30): Strip {
  const unknown = days
    .filter((d) => !ISO_DAY.test(d.key))
    .reduce((a, d) => a + d.count, 0)
  const datedRows = days.filter((d) => ISO_DAY.test(d.key))
  const dated = datedRows.reduce((a, d) => a + d.count, 0)
  if (datedRows.length === 0) return { cols: [], earlier: 0, unknown, dated }
  const counts = new Map<string, number>()
  for (const d of datedRows)
    counts.set(d.key, (counts.get(d.key) ?? 0) + d.count)
  const keys = [...counts.keys()].sort()
  const at = (k: string) => Date.parse(`${k}T00:00:00Z`)
  const last = at(keys[keys.length - 1])
  const start = Math.max(at(keys[0]), last - (maxDays - 1) * DAY_MS)
  const cols: Count[] = []
  for (let t = start; t <= last; t += DAY_MS) {
    const key = new Date(t).toISOString().slice(0, 10)
    cols.push({ key, count: counts.get(key) ?? 0 })
  }
  const earlier = keys
    .filter((k) => k < cols[0].key)
    .reduce((a, k) => a + (counts.get(k) ?? 0), 0)
  return { cols, earlier, unknown, dated }
}

/**
 * Recent discoveries per publication day as a column strip. The columns are decorative; the same numbers are
 * in a visually hidden table for assistive technology. Items without a publication day are counted
 * separately, never spread over days.
 */
export function CountryTrend({
  days,
  windowLabel,
}: {
  days: Count[]
  windowLabel: string
}) {
  const { cols, earlier, unknown, dated } = dayStrip(days)
  const top = Math.max(1, ...cols.map((c) => c.count))
  const first = cols[0]
  const last = cols[cols.length - 1]
  return (
    <section className='flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs'>
      <div>
        <h3 className='text-sm font-semibold'>
          Recent discoveries by publication day
        </h3>
        <p className='text-xs text-muted-foreground'>
          {windowLabel}: {fullNumber(dated)} collected items with a publication
          day
          {cols.length > 0 &&
            `, ${cols.length === 1 ? '1 day' : `${cols.length} days`} shown up to the newest`}
          {earlier > 0 && ` (${fullNumber(earlier)} earlier items not shown)`}.
        </p>
      </div>
      {cols.length === 0 ? (
        <p className='text-sm text-muted-foreground'>
          No collected item in this window has a publication day.
        </p>
      ) : (
        <div aria-hidden className='flex flex-col gap-1'>
          <div className='flex h-20 items-end gap-px'>
            {cols.map((c) => (
              <span
                key={c.key}
                className='flex h-full min-w-0 flex-1 items-end'
                title={`${c.key}: ${c.count} items`}
              >
                <span
                  className={
                    c.count > 0
                      ? 'block w-full rounded-t-sm bg-primary'
                      : 'block h-px w-full bg-border'
                  }
                  style={
                    c.count > 0
                      ? { height: `${Math.max(4, (c.count / top) * 100)}%` }
                      : undefined
                  }
                />
              </span>
            ))}
          </div>
          <div className='flex justify-between text-[11px] text-muted-foreground tabular-nums'>
            <span>{shortDay.format(new Date(`${first.key}T00:00:00Z`))}</span>
            {cols.length > 1 && (
              <span>{shortDay.format(new Date(`${last.key}T00:00:00Z`))}</span>
            )}
          </div>
        </div>
      )}
      {unknown > 0 && (
        <p className='text-xs text-muted-foreground'>
          Publication day not reported: {fullNumber(unknown)} items (counted
          separately).
        </p>
      )}
      <table className='sr-only'>
        <caption>Collected items per publication day</caption>
        <thead>
          <tr>
            <th scope='col'>Publication day</th>
            <th scope='col'>Items</th>
          </tr>
        </thead>
        <tbody>
          {cols
            .filter((c) => c.count > 0)
            .map((c) => (
              <tr key={c.key}>
                <td>{c.key}</td>
                <td>{c.count}</td>
              </tr>
            ))}
          {unknown > 0 && (
            <tr>
              <td>Not reported</td>
              <td>{unknown}</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  )
}
