import { useEffect, useId, useMemo, useRef, useState } from 'react'

import { LevelChip } from '../components/LevelChip'
import { compareLevels, levelStyle } from '../lib/levels'
import type { Timeline as TimelineData } from '../lib/types'

// Acquisitions per month (per year when the span is long), stacked by product level in the
// map's level colours. Levels the map draws dashed are hatched here, so colour is never the
// only cue. Drag across the bars (or click one) to set the date filter.

const HEIGHT = 84 // plot area, px
const AXIS = 18
const MAX_MONTH_BINS = 72
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

interface Bin {
  key: string
  label: string
  from: string // yyyy-mm-dd
  to: string
  counts: [string, number][] // level, count; in processing order
  total: number
}

function lastDay(year: number, month: number): string {
  const d = new Date(Date.UTC(year, month, 0)).getUTCDate() // month is 1-based here
  return `${String(year)}-${String(month).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

function buildBins(data: TimelineData): Bin[] {
  if (data.months.length === 0) return []
  const byMonth = new Map(data.months.map((m) => [m.month, m.counts]))
  const [y0, m0] = data.months[0].month.split('-').map(Number)
  const [y1, m1] = data.months[data.months.length - 1].month.split('-').map(Number)
  const span = (y1 - y0) * 12 + (m1 - m0) + 1
  const bins: Bin[] = []
  const add = (key: string, label: string, from: string, to: string, maps: Record<string, number>[]) => {
    const merged = new Map<string, number>()
    for (const m of maps) for (const [lv, n] of Object.entries(m)) merged.set(lv, (merged.get(lv) ?? 0) + n)
    const counts = [...merged.entries()].sort(([a], [b]) => compareLevels(a, b))
    bins.push({ key, label, from, to, counts, total: counts.reduce((s, [, n]) => s + n, 0) })
  }
  if (span <= MAX_MONTH_BINS) {
    for (let i = 0; i < span; i++) {
      const y = y0 + Math.floor((m0 - 1 + i) / 12)
      const m = ((m0 - 1 + i) % 12) + 1
      const key = `${String(y)}-${String(m).padStart(2, '0')}`
      const counts = byMonth.get(key)
      add(key, `${MONTHS[m - 1]} ${String(y)}`, `${key}-01`, lastDay(y, m), counts ? [counts] : [])
    }
  } else {
    for (let y = y0; y <= y1; y++) {
      const maps = data.months.filter((mo) => mo.month.startsWith(`${String(y)}-`)).map((mo) => mo.counts)
      add(String(y), String(y), `${String(y)}-01-01`, `${String(y)}-12-31`, maps)
    }
  }
  return bins
}

function overlaps(bin: Bin, from: string, to: string): boolean {
  return (!from || bin.to >= from) && (!to || bin.from <= to)
}

/** Column path with 3px rounded top corners (data end), square at the baseline. */
function topRounded(x: number, y: number, w: number, h: number, r: number): string {
  const rr = Math.max(0, Math.min(r, w / 2, h))
  return `M${String(x)},${String(y + h)}V${String(y + rr)}Q${String(x)},${String(y)} ${String(x + rr)},${String(y)}H${String(x + w - rr)}Q${String(x + w)},${String(y)} ${String(x + w)},${String(y + rr)}V${String(y + h)}Z`
}

export function Timeline({
  data,
  dateFrom,
  dateTo,
  onRange,
}: {
  data: TimelineData
  dateFrom: string
  dateTo: string
  onRange: (from: string, to: string) => void
}) {
  const uid = useId().replace(/:/g, '')
  const wrap = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(320)
  const [hover, setHover] = useState<number | null>(null)
  const [drag, setDrag] = useState<{ a: number; b: number } | null>(null)

  useEffect(() => {
    const el = wrap.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => {
      setWidth(Math.max(160, Math.round(entry.contentRect.width)))
    })
    ro.observe(el)
    return () => {
      ro.disconnect()
    }
  }, [])

  const bins = useMemo(() => buildBins(data), [data])
  const max = Math.max(1, ...bins.map((b) => b.total))
  const levels = useMemo(
    () => [...new Set(bins.flatMap((b) => b.counts.map(([lv]) => lv)))].sort(compareLevels),
    [bins],
  )
  if (bins.length === 0) return null

  const band = width / bins.length
  const gap = band >= 6 ? 2 : band >= 3 ? 1 : 0
  const barW = Math.max(1, band - gap)
  const unit = HEIGHT / max
  const filtered = Boolean(dateFrom || dateTo)
  const binAt = (clientX: number, svg: SVGSVGElement) => {
    const x = clientX - svg.getBoundingClientRect().left
    return Math.min(bins.length - 1, Math.max(0, Math.floor(x / band)))
  }
  const finish = (a: number, b: number) => {
    const lo = Math.min(a, b)
    const hi = Math.max(a, b)
    onRange(bins[lo].from, bins[hi].to)
  }
  const isActive = (i: number) =>
    drag ? i >= Math.min(drag.a, drag.b) && i <= Math.max(drag.a, drag.b) : overlaps(bins[i], dateFrom, dateTo)

  // Year ticks at January (or every few years when crowded).
  const ticks: { i: number; label: string }[] = []
  const monthly = bins[0].key.length === 7
  const yearStarts = bins
    .map((b, i) => ({ i, y: b.key.slice(0, 4), first: !monthly || b.key.endsWith('-01') || i === 0 }))
    .filter((t) => t.first)
  const every = Math.max(1, Math.ceil((yearStarts.length * 34) / width))
  yearStarts.forEach((t, k) => {
    if (k % every === 0) ticks.push({ i: t.i, label: t.y })
  })

  const total = bins.reduce((s, b) => s + b.total, 0)
  const hovered = hover !== null ? bins[hover] : null

  return (
    <section className="timeline" aria-label="Acquisitions over time">
      <div className="timeline-head">
        <h3>Acquisitions {monthly ? 'per month' : 'per year'}</h3>
        {filtered ? (
          <button
            type="button"
            className="btn ghost small"
            onClick={() => {
              onRange('', '')
            }}
          >
            Clear dates
          </button>
        ) : (
          <span className="timeline-hint">Drag to pick dates</span>
        )}
      </div>
      <div className="timeline-plot" ref={wrap}>
        <svg
          width={width}
          height={HEIGHT + AXIS}
          role="img"
          aria-label={`${String(total)} scenes from ${bins[0].label} to ${bins[bins.length - 1].label}; highest ${String(max)} in one ${monthly ? 'month' : 'year'}`}
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId)
            const i = binAt(e.clientX, e.currentTarget)
            setDrag({ a: i, b: i })
          }}
          onPointerMove={(e) => {
            const i = binAt(e.clientX, e.currentTarget)
            setHover(i)
            if (drag) setDrag({ a: drag.a, b: i })
          }}
          onPointerUp={() => {
            if (drag) finish(drag.a, drag.b)
            setDrag(null)
          }}
          onPointerCancel={() => {
            setDrag(null)
          }}
          onPointerLeave={() => {
            if (!drag) setHover(null)
          }}
        >
          <defs>
            {levels
              .filter((lv) => levelStyle(lv).dashed)
              .map((lv) => (
                <pattern
                  key={lv}
                  id={`hatch-${uid}-${lv}`}
                  width="4"
                  height="4"
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(45)"
                >
                  <rect width="4" height="4" fill={levelStyle(lv).color} opacity="0.35" />
                  <line x1="0" y1="0" x2="0" y2="4" stroke={levelStyle(lv).color} strokeWidth="2.5" />
                </pattern>
              ))}
          </defs>
          <line className="tl-grid" x1="0" x2={width} y1={0.5} y2={0.5} />
          <text className="tl-max" x="2" y="11">
            {max}
          </text>
          {bins.map((b, i) => {
            let y = HEIGHT
            const x = i * band + gap / 2
            const segs = b.counts.map(([lv, n], k) => {
              const h = n * unit
              const top = k === b.counts.length - 1
              const segGap = !top && h > 4 ? 2 : 0
              y -= h
              const style = levelStyle(lv)
              const fill = style.dashed ? `url(#hatch-${uid}-${lv})` : style.color
              return top ? (
                <path key={lv} d={topRounded(x, y, barW, h, 3)} fill={fill} />
              ) : (
                <rect key={lv} x={x} y={y + segGap} width={barW} height={Math.max(0, h - segGap)} fill={fill} />
              )
            })
            return (
              <g key={b.key} className={isActive(i) ? 'tl-bin' : 'tl-bin off'}>
                {hover === i && <rect className="tl-hover" x={i * band} y={0} width={band} height={HEIGHT} />}
                {segs}
              </g>
            )
          })}
          <line className="tl-base" x1="0" x2={width} y1={HEIGHT + 0.5} y2={HEIGHT + 0.5} />
          {ticks.map((t) => (
            <text key={t.i} className="tl-tick" x={t.i * band + 1} y={HEIGHT + 13}>
              {t.label}
            </text>
          ))}
        </svg>
        {hovered && (
          <div
            className="tl-tip"
            role="status"
            style={{ left: Math.min(Math.max((hover ?? 0) * band + band / 2, 70), width - 70) }}
          >
            <strong>{hovered.label}</strong>
            {hovered.counts.length === 0 ? (
              <span>No scenes</span>
            ) : (
              <ul>
                {hovered.counts.map(([lv, n]) => (
                  <li key={lv}>
                    <LevelChip level={lv === 'unknown' ? null : lv} />
                    <span className="n">{n}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      {levels.length > 1 && (
        <ul className="timeline-legend" aria-label="Levels">
          {levels.map((lv) => (
            <li key={lv}>
              <LevelChip level={lv === 'unknown' ? null : lv} />
            </li>
          ))}
        </ul>
      )}
      {data.undated > 0 && (
        <p className="hint">{data.undated} without an acquisition date are not shown here.</p>
      )}
      <table className="sr-only">
        <caption>Scenes per {monthly ? 'month' : 'year'}</caption>
        <tbody>
          {bins
            .filter((b) => b.total > 0)
            .map((b) => (
              <tr key={b.key}>
                <th scope="row">{b.label}</th>
                <td>{b.counts.map(([lv, n]) => `${lv} ${String(n)}`).join(', ')}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </section>
  )
}
