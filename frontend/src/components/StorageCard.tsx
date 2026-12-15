import { useEffect, useState } from 'react'

import { api } from '../lib/api'
import { formatBytes, plural } from '../lib/format'
import { levelStyle } from '../lib/levels'
import { href } from '../lib/router'
import type { Storage } from '../lib/types'
import { LevelChip } from './LevelChip'

// Space per mission and level: horizontal bars sorted by size, in the map's level colours,
// each labelled with its level and value, so colour is never the only cue.

function percent(part: number, whole: number): string {
  if (whole === 0) return '0 %'
  const p = (100 * part) / whole
  return p > 0 && p < 1 ? '< 1 %' : `${p.toFixed(0)} %`
}

export function StorageCard({ dataVersion }: { dataVersion: number }) {
  const [data, setData] = useState<Storage | null>(null)

  useEffect(() => {
    api
      .storage()
      .then(setData)
      .catch(() => {
        // the sources list above reports connection problems
      })
  }, [dataVersion])

  if (!data || data.files === 0) return null
  const max = Math.max(1, ...data.by_level.map((r) => r.bytes))
  const dup = data.duplicates

  return (
    <section className="card storage" aria-labelledby="storage-title">
      <h2 id="storage-title">Space used</h2>
      <p className="storage-total">
        <strong>{formatBytes(data.bytes)}</strong> in {plural(data.files, 'file')}, counting every
        copy.
      </p>
      <ul className="bars" aria-label="Space by mission and level">
        {data.by_level.map((r) => {
          const style = levelStyle(r.level)
          return (
            <li key={`${r.mission}/${r.level ?? ''}`} title={plural(r.files, 'file')}>
              <span className="bar-label">
                <LevelChip level={r.level} />
                <span className="bar-mission">{r.mission}</span>
              </span>
              <span className="bar-track" aria-hidden="true">
                <span
                  className={style.dashed ? 'bar-fill dashed' : 'bar-fill'}
                  style={{ width: `${String((100 * r.bytes) / max)}%`, '--bar': style.color } as React.CSSProperties}
                />
              </span>
              <span className="bar-value">
                {formatBytes(r.bytes)}
                <span className="bar-share">{percent(r.bytes, data.bytes)}</span>
              </span>
            </li>
          )
        })}
      </ul>
      {dup.products > 0 && (
        <p className="storage-dup">
          {plural(dup.products, 'product')} {dup.products === 1 ? 'is' : 'are'} stored more than
          once. Keeping one copy of each would free at least{' '}
          <strong>{formatBytes(dup.reclaimable_bytes)}</strong>.{' '}
          <a href={href('duplicates')}>Review duplicates</a>
        </p>
      )}
    </section>
  )
}
