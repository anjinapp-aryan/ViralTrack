import type { Count, ObservationSeriesOut } from '@/lib/api/client'
import { absoluteDateTime, compactNumber, fullNumber } from '@/lib/format'
import { cn } from '@/lib/utils'
import { OBS_POINT_STATUS_LABEL, label } from '../labels'

const CHART_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
] as const

const LEVEL_STEPS: Record<string, { filled: number; tone: string }> = {
  low: { filled: 1, tone: 'bg-chart-4' },
  lower: { filled: 1, tone: 'bg-chart-2' },
  limited_historical_evidence: { filled: 1, tone: 'bg-chart-4' },
  moderate: { filled: 2, tone: 'bg-chart-3' },
  medium: { filled: 2, tone: 'bg-chart-1' },
  recent: { filled: 2, tone: 'bg-chart-2' },
  moderate_historical_evidence: { filled: 2, tone: 'bg-chart-1' },
  high: { filled: 3, tone: 'bg-chart-1' },
  higher: { filled: 3, tone: 'bg-chart-5' },
  fresh: { filled: 3, tone: 'bg-chart-2' },
  established: { filled: 3, tone: 'bg-chart-3' },
  strong_historical_evidence: { filled: 3, tone: 'bg-chart-2' },
}

/**
 * Independent 3-step horizontal meter for one assessment dimension.
 * Empty/dashed when evidence is unavailable or owner assessment is required.
 * Never displays a combined rating or X / 100 figure.
 */
export function DimensionMeter({ level: rawLevel }: { level: string }) {
  if (rawLevel === 'observed_delta') {
    return (
      <span
        aria-hidden
        data-indicator='observed-delta'
        className='flex h-1.5 w-full items-center justify-center rounded-full bg-muted'
      >
        <span className='size-2 rounded-full bg-slate-500 dark:bg-slate-400' />
      </span>
    )
  }
  const isUnrated =
    rawLevel === 'not_enough_data' ||
    rawLevel === 'unknown' ||
    rawLevel === 'owner_assessment_required' ||
    rawLevel === 'insufficient_evidence'
  const spec = LEVEL_STEPS[rawLevel]
  const filled = isUnrated ? 0 : (spec?.filled ?? 0)
  const tone = spec?.tone ?? 'bg-primary'
  return (
    <span aria-hidden className='flex w-full items-center gap-1'>
      {[1, 2, 3].map((step) => (
        <span
          key={step}
          className={cn(
            'h-1.5 flex-1 rounded-full',
            step <= filled
              ? tone
              : isUnrated
                ? 'border border-dashed border-muted-foreground/40 bg-transparent'
                : 'bg-muted'
          )}
        />
      ))}
    </span>
  )
}

/**
 * Compact bar distribution chart with baseline always 0, exact counts & percentages,
 * token colors (--chart-1..5), and a visually hidden semantic table for screen readers.
 */
export function DistributionChart({
  title,
  counts,
  name,
  caption,
  max = 5,
  empty = 'No items reported',
  id,
}: {
  title: string
  counts: Count[]
  name: (key: string) => string
  caption?: string
  max?: number
  empty?: string
  id?: string
}) {
  const total = counts.reduce((sum, item) => sum + item.count, 0)
  const shown = counts.slice(0, max)
  const rest = counts.slice(max).reduce((sum, item) => sum + item.count, 0)
  const maxVal = Math.max(1, ...shown.map((item) => item.count))

  return (
    <div
      aria-labelledby={id}
      className='flex min-w-0 flex-col gap-2.5 rounded-xl border bg-card p-3.5 shadow-xs'
    >
      <div>
        <h3 id={id} className='text-xs font-semibold tracking-tight'>
          {title}
        </h3>
        {caption && (
          <p className='text-[11px] text-muted-foreground'>{caption}</p>
        )}
      </div>
      {shown.length === 0 || total === 0 ? (
        <p className='text-xs text-muted-foreground'>{empty}</p>
      ) : (
        <>
          <ul aria-hidden className='flex flex-col gap-2'>
            {shown.map((item, idx) => {
              const pct = total > 0 ? Math.round((item.count / total) * 100) : 0
              const widthPct = Math.max(2, (item.count / maxVal) * 100)
              const color = CHART_COLORS[idx % CHART_COLORS.length]
              return (
                <li key={item.key} className='flex flex-col gap-0.5'>
                  <div className='flex items-baseline justify-between gap-2 text-xs'>
                    <span className='truncate'>{name(item.key)}</span>
                    <span className='shrink-0 text-[11px] text-muted-foreground tabular-nums'>
                      {fullNumber(item.count)} ({pct}%)
                    </span>
                  </div>
                  <span className='block h-2 w-full rounded-full bg-muted'>
                    <span
                      className='block h-full rounded-full'
                      style={{ width: `${widthPct}%`, backgroundColor: color }}
                    />
                  </span>
                </li>
              )
            })}
            {rest > 0 && (
              <li className='text-[11px] text-muted-foreground'>
                + {fullNumber(rest)} in other groups
              </li>
            )}
          </ul>
          <table className='sr-only'>
            <caption>{title}</caption>
            <thead>
              <tr>
                <th scope='col'>Group</th>
                <th scope='col'>Count</th>
                <th scope='col'>Share of listed groups</th>
              </tr>
            </thead>
            <tbody>
              {counts.map((item) => (
                <tr key={item.key}>
                  <td>{name(item.key)}</td>
                  <td>{item.count}</td>
                  <td>
                    {total > 0 ? Math.round((item.count / total) * 100) : 0}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

type ValidPoint = {
  t: number
  iso: string
  value: number
}

/**
 * Raw timestamped view observations rendered as an honest SVG polyline + scatter points.
 * Zero interpolation across missing/ambiguous/expired rows; excluded statuses are shown
 * separately in a legend and in a visually hidden data table.
 */
export function ObservationTrendChart({
  series,
}: {
  series: ObservationSeriesOut
}) {
  const valid: ValidPoint[] = []
  const excludedCounts = new Map<string, number>()

  for (const pt of series.observations) {
    if (
      pt.status === 'observed' &&
      pt.observed_at !== null &&
      pt.value !== null
    ) {
      const t = Date.parse(pt.observed_at)
      if (!Number.isNaN(t)) {
        valid.push({ t, iso: pt.observed_at, value: pt.value })
        continue
      }
    }
    excludedCounts.set(pt.status, (excludedCounts.get(pt.status) ?? 0) + 1)
  }

  valid.sort((a, b) => a.t - b.t)

  const summaryBits: string[] = []
  if (series.missing_metric_excluded > 0)
    summaryBits.push(`${series.missing_metric_excluded} missing metric`)
  if (series.ambiguous_timestamps_excluded > 0)
    summaryBits.push(
      `${series.ambiguous_timestamps_excluded} ambiguous timestamp`
    )
  if (series.expired_excluded > 0)
    summaryBits.push(`${series.expired_excluded} expired`)
  if (series.conflicting_duplicates_excluded > 0)
    summaryBits.push(
      `${series.conflicting_duplicates_excluded} conflicting duplicate`
    )

  const legendEntries = [...excludedCounts.entries()]

  if (valid.length < 2) {
    return (
      <div className='flex flex-col gap-2 rounded-lg border border-dashed p-4'>
        <p className='text-sm font-medium'>
          Not enough data to draw an observed trend
        </p>
        <p className='text-xs text-muted-foreground'>
          {series.momentum_reason} ({valid.length} valid observed{' '}
          {valid.length === 1 ? 'point' : 'points'}; at least 2 timestamped raw
          observations are required).
        </p>
        {(legendEntries.length > 0 || summaryBits.length > 0) && (
          <div className='flex flex-wrap gap-1.5 text-[11px] text-muted-foreground'>
            {legendEntries.map(([status, count]) => (
              <span key={status} className='rounded-full border px-2 py-0.5'>
                {label(OBS_POINT_STATUS_LABEL, status)}: {count}
              </span>
            ))}
            {summaryBits.map((bit) => (
              <span key={bit} className='rounded-full border px-2 py-0.5'>
                Excluded: {bit}
              </span>
            ))}
          </div>
        )}
      </div>
    )
  }

  const width = 440
  const height = 148
  const padL = 50
  const padR = 16
  const padT = 14
  const padB = 26
  const plotW = width - padL - padR
  const plotH = height - padT - padB

  const minT = valid[0].t
  const maxT = valid[valid.length - 1].t
  const spanT = Math.max(1, maxT - minT)

  const maxV = Math.max(1, ...valid.map((p) => p.value))
  // Always anchor y-axis baseline at 0 so slopes are never visually exaggerated.
  const minV = 0
  const spanV = Math.max(1, maxV - minV)

  const xOf = (t: number) => padL + ((t - minT) / spanT) * plotW
  const yOf = (v: number) => padT + plotH - ((v - minV) / spanV) * plotH

  const polyline = valid.map((p) => `${xOf(p.t)},${yOf(p.value)}`).join(' ')
  const midV = Math.round(maxV / 2)
  const showMidTick = midV > 0 && midV < maxV

  return (
    <div className='flex flex-col gap-2 rounded-lg border bg-card p-3'>
      <div className='flex flex-wrap items-baseline justify-between gap-2 text-xs'>
        <span className='font-medium'>
          Raw observed views ({valid.length} points)
        </span>
        <span className='text-muted-foreground tabular-nums'>
          {series.views_delta !== null
            ? `Observed delta: ${series.views_delta >= 0 ? '+' : ''}${fullNumber(series.views_delta)} views`
            : 'Observed delta unavailable'}
          {series.span_hours !== null
            ? ` over ${series.span_hours.toFixed(1)} h`
            : ''}
          {series.views_per_day !== null
            ? ` (${compactNumber(Math.round(series.views_per_day)) ?? '—'}/day observed)`
            : ''}
        </span>
      </div>

      {series.negative_delta_detected && (
        <p className='rounded-md border border-amber-500/50 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-800 dark:text-amber-200'>
          Negative view delta observed (for example, platform audit or view
          adjustment). Raw counts are shown without correction.
        </p>
      )}

      <div aria-hidden className='w-full overflow-x-auto'>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className='h-auto w-full min-w-[260px]'
        >
          <line
            x1={padL}
            y1={padT}
            x2={width - padR}
            y2={padT}
            stroke='var(--border)'
            strokeDasharray='3 3'
          />
          {showMidTick && (
            <line
              x1={padL}
              y1={yOf(midV)}
              x2={width - padR}
              y2={yOf(midV)}
              stroke='var(--border)'
              strokeDasharray='3 3'
            />
          )}
          <line
            x1={padL}
            y1={padT + plotH}
            x2={width - padR}
            y2={padT + plotH}
            stroke='var(--border)'
          />
          <text
            x={padL - 6}
            y={padT + 4}
            textAnchor='end'
            fontSize='10'
            fill='var(--muted-foreground)'
          >
            {compactNumber(maxV)}
          </text>
          {showMidTick && (
            <text
              x={padL - 6}
              y={yOf(midV) + 3}
              textAnchor='end'
              fontSize='10'
              fill='var(--muted-foreground)'
            >
              {compactNumber(midV)}
            </text>
          )}
          <text
            x={padL - 6}
            y={padT + plotH + 3}
            textAnchor='end'
            fontSize='10'
            fill='var(--muted-foreground)'
          >
            0
          </text>
          <text
            x={padL}
            y={height - 6}
            textAnchor='start'
            fontSize='10'
            fill='var(--muted-foreground)'
          >
            {absoluteDateTime(valid[0].iso)?.split(',')[0] ?? valid[0].iso}
          </text>
          <text
            x={width - padR}
            y={height - 6}
            textAnchor='end'
            fontSize='10'
            fill='var(--muted-foreground)'
          >
            {absoluteDateTime(valid[valid.length - 1].iso)?.split(',')[0] ??
              valid[valid.length - 1].iso}
          </text>
          <polyline
            fill='none'
            stroke='var(--chart-1)'
            strokeWidth='2'
            strokeLinejoin='round'
            strokeLinecap='round'
            points={polyline}
          />
          {valid.map((p, idx) => (
            <circle
              key={`${p.iso}-${idx}`}
              cx={xOf(p.t)}
              cy={yOf(p.value)}
              r='3.5'
              fill='var(--background)'
              stroke='var(--chart-1)'
              strokeWidth='2'
            />
          ))}
        </svg>
      </div>

      <div className='flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground'>
        <span className='inline-flex items-center gap-1 rounded-full border px-2 py-0.5'>
          <span
            aria-hidden
            className='size-2 rounded-full'
            style={{ backgroundColor: 'var(--chart-1)' }}
          />
          Observed ({valid.length})
        </span>
        {legendEntries.map(([status, count]) => (
          <span
            key={status}
            className='rounded-full border border-dashed px-2 py-0.5'
          >
            {label(OBS_POINT_STATUS_LABEL, status)}: {count}
          </span>
        ))}
        {summaryBits.map((bit) => (
          <span
            key={bit}
            className='rounded-full border border-dashed px-2 py-0.5'
          >
            Excluded: {bit}
          </span>
        ))}
        <span>· No extrapolation or smoothing</span>
      </div>

      <table className='sr-only'>
        <caption>Observed view snapshots for {series.content_id}</caption>
        <thead>
          <tr>
            <th scope='col'>Timestamp (UTC)</th>
            <th scope='col'>Status</th>
            <th scope='col'>Views</th>
          </tr>
        </thead>
        <tbody>
          {series.observations.map((pt, idx) => (
            <tr key={`${pt.observed_at ?? 'none'}-${idx}`}>
              <td>{pt.observed_at ?? 'Timestamp missing'}</td>
              <td>{label(OBS_POINT_STATUS_LABEL, pt.status)}</td>
              <td>
                {pt.value !== null ? fullNumber(pt.value) : 'Not reported'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
