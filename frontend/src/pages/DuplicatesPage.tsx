import { useEffect, useState } from 'react'

import { Breakable } from '../components/Breakable'
import { DuplicateCard } from '../components/DuplicateCard'
import { api } from '../lib/api'
import { formatBytes, formatWhen, plural } from '../lib/format'
import { href } from '../lib/router'
import type { Deletion, DuplicateGroup, Storage } from '../lib/types'

export function DuplicatesPage({
  dataVersion,
  canDelete,
}: {
  dataVersion: number
  canDelete: boolean
}) {
  const [groups, setGroups] = useState<DuplicateGroup[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [storage, setStorage] = useState<Storage | null>(null)
  const [deletions, setDeletions] = useState<Deletion[]>([])
  const [refresh, setRefresh] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    api
      .storage()
      .then(setStorage)
      .catch(() => {
        // the list below reports connection problems
      })
    api
      .deletions()
      .then(setDeletions)
      .catch(() => {
        // idem
      })
    api
      .duplicates()
      .then(setGroups)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e))
      })
  }, [dataVersion, refresh])

  const mixed = groups?.filter((g) => g.mixed_containers).length ?? 0
  const anyAllowed = groups?.some((g) => g.locations.some((l) => l.allow_delete)) ?? false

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
      {notice && (
        <p className="status ok page-error" role="status">
          {notice}
        </p>
      )}
      {groups && groups.length > 0 && (
        <p className="dup-note">
          {!canDelete
            ? 'Copies can be deleted only from a browser on the computer Orbis runs on.'
            : anyAllowed
              ? 'Choose the copy to keep, then delete the others. Local files go to the Trash; on network shares deleting is permanent and Orbis asks you to confirm it.'
              : null}
          {canDelete && !anyAllowed && (
            <>
              Orbis can delete extra copies for you: switch on <em>Allow deleting duplicates</em>{' '}
              for a folder in <a href={href('sources')}>Sources</a>. It is off by default.
            </>
          )}
        </p>
      )}
      <ul className="dup-list">
        {groups?.map((g) => (
          <DuplicateCard
            key={g.scene_id}
            group={g}
            canDelete={canDelete}
            onDeleted={(summary) => {
              setNotice(summary)
              setRefresh((n) => n + 1)
            }}
          />
        ))}
      </ul>
      {deletions.length > 0 && (
        <section className="card" aria-labelledby="deleted-title">
          <h2 id="deleted-title">Deleted by Orbis</h2>
          <div className="table-wrap">
            <table className="errors">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">File</th>
                  <th scope="col">How</th>
                </tr>
              </thead>
              <tbody>
                {deletions.map((d) => (
                  <tr key={d.id}>
                    <td className="nowrap">{formatWhen(d.deleted_at)}</td>
                    <td>
                      <span className="path">
                        <Breakable text={d.path} />
                      </span>
                      <span className="muted size">
                        {d.source_name}, {formatBytes(d.size)}. Kept: <Breakable text={d.kept_path} />
                      </span>
                    </td>
                    <td className="nowrap">{d.method === 'trash' ? 'Moved to the Trash' : 'Deleted permanently'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
