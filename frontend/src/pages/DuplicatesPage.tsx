import { useEffect, useState } from 'react'

import { Breakable } from '../components/Breakable'
import { CopyButton } from '../components/CopyButton'
import { api } from '../lib/api'
import { containerLabel, formatBytes, plural } from '../lib/format'
import { href } from '../lib/router'
import type { DuplicateGroup, Storage } from '../lib/types'

export function DuplicatesPage({ dataVersion }: { dataVersion: number }) {
  const [groups, setGroups] = useState<DuplicateGroup[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [storage, setStorage] = useState<Storage | null>(null)

  useEffect(() => {
    api
      .storage()
      .then(setStorage)
      .catch(() => {
        // the list below reports connection problems
      })
    api
      .duplicates()
      .then(setGroups)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e))
      })
  }, [dataVersion])

  const mixed = groups?.filter((g) => g.mixed_containers).length ?? 0

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Duplicates</h1>
          <p className="lede">
            Products stored in more than one place. A product saved both zipped and unzipped is
            marked, since one of the two copies is usually enough.
          </p>
        </div>
      </header>
      {error && <p className="status warn page-error">{error}</p>}
      {groups && (
        <p className="summary">
          {groups.length === 0
            ? 'No product is stored more than once.'
            : `${plural(groups.length, 'product')} with several copies, ${String(mixed)} of them both zipped and unzipped.`}
          {storage && storage.duplicates.reclaimable_bytes > 0 && (
            <>
              {' '}
              Keeping one copy of each would free at least{' '}
              <strong>{formatBytes(storage.duplicates.reclaimable_bytes)}</strong>.
            </>
          )}
        </p>
      )}
      <ul className="dup-list">
        {groups?.map((g) => (
          <li key={g.scene_id} className="card dup">
            <div className="dup-head">
              <code>{g.product_id}</code>
              {g.mixed_containers && <span className="tag dup">zipped + unzipped</span>}
              <a className="btn small" href={href('explore', { scene: String(g.scene_id) })}>
                Show on map
              </a>
            </div>
            <ul className="dup-locs">
              {g.locations.map((l) => (
                <li key={l.path}>
                  <span className="loc-source">{l.source}</span>
                  <span className="tag">{containerLabel(l.container)}</span>
                  <span className="path">
                    <Breakable text={l.path} />
                  </span>
                  {!l.reachable && <span className="tag warn">Not reachable</span>}
                  <CopyButton text={l.path} label="Copy path" className="btn small" />
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  )
}
