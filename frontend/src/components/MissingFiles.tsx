import { useEffect, useState } from 'react'

import { api } from '../lib/api'
import { formatBytes, formatWhen, plural } from '../lib/format'
import { href } from '../lib/router'
import type { MissingFile } from '../lib/types'
import { Breakable } from './Breakable'

/** Indexed files that a scan no longer found, with "Forget from index". */
export function MissingFiles({ dataVersion }: { dataVersion: number }) {
  const [rows, setRows] = useState<MissingFile[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    api
      .missing()
      .then(setRows)
      .catch((e: unknown) => {
        setMessage(e instanceof Error ? e.message : String(e))
      })
  }, [dataVersion, refresh])

  const forget = (ids: number[] | null) => {
    setBusy(true)
    api
      .forgetMissing(ids)
      .then((r) => {
        setMessage(
          `Removed ${plural(r.files, 'file')} from the index` +
            (r.scenes ? `, and ${plural(r.scenes, 'scene')} with no file left.` : '.'),
        )
        setRefresh((n) => n + 1)
      })
      .catch((e: unknown) => {
        setMessage(e instanceof Error ? e.message : String(e))
      })
      .finally(() => {
        setBusy(false)
      })
  }

  return (
    <section className="card" aria-labelledby="missing-title">
      <div className="card-head">
        <div>
          <h2 id="missing-title">Files no longer found</h2>
          <p className="hint">
            The last scan of their folder did not find these files: they were moved, renamed or
            deleted outside Orbis. Forgetting them changes only the index, never your folders.
            A scene with no other copy leaves the index too. Files on a source that cannot be
            reached right now are not listed.
          </p>
        </div>
        {rows && rows.length > 1 && (
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => {
              if (window.confirm(`Forget all ${String(rows.length)} files from the index?`)) {
                forget(null)
              }
            }}
          >
            Forget all
          </button>
        )}
      </div>
      {message && (
        <p className="status page-error" role="status">
          {message}
        </p>
      )}
      {rows?.length === 0 && <p className="empty">None: every indexed file was found.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table className="errors">
            <thead>
              <tr>
                <th scope="col">Product and path</th>
                <th scope="col">Source</th>
                <th scope="col">Last found</th>
                <th scope="col">Other copies</th>
                <th scope="col">
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    <a href={href('explore', { scene: String(r.scene_id) })}>{r.product_id}</a>
                    <span className="path">
                      <Breakable text={r.path} />
                    </span>
                    <span className="muted size">{formatBytes(r.size)}</span>
                  </td>
                  <td>{r.source}</td>
                  <td className="nowrap">{formatWhen(r.last_seen_at)}</td>
                  <td>{r.other_copies === 0 ? 'None' : String(r.other_copies)}</td>
                  <td>
                    <button
                      type="button"
                      className="btn small"
                      disabled={busy}
                      onClick={() => {
                        forget([r.id])
                      }}
                    >
                      Forget
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
