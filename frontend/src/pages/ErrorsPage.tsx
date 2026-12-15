import { useEffect, useState } from 'react'

import { Breakable } from '../components/Breakable'
import { MissingFiles } from '../components/MissingFiles'
import { api } from '../lib/api'
import { formatWhen, plural } from '../lib/format'
import type { ScanError } from '../lib/types'

const KIND_LABEL: Record<string, string> = {
  read: 'File could not be read',
  walk: 'Folder could not be listed',
  internal: 'Reader failure',
}

export function ErrorsPage({ dataVersion }: { dataVersion: number }) {
  const [errors, setErrors] = useState<ScanError[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    api
      .errors()
      .then(setErrors)
      .catch((e: unknown) => {
        setMessage(e instanceof Error ? e.message : String(e))
      })
  }, [dataVersion, refresh])

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Errors</h1>
          <p className="lede">
            Indexed files that have disappeared, and files or folders that could not be read
            during scans. Unreadable products stay in the index under their file name, without a
            footprint.
          </p>
        </div>
        {errors && errors.length > 0 && (
          <div className="page-actions">
            <button
              type="button"
              className="btn ghost"
              onClick={() => {
                if (window.confirm('Clear the error log? The index itself is not changed.')) {
                  api
                    .clearErrors()
                    .then(() => {
                      setRefresh((n) => n + 1)
                    })
                    .catch((e: unknown) => {
                      setMessage(e instanceof Error ? e.message : String(e))
                    })
                }
              }}
            >
              Clear log
            </button>
          </div>
        )}
      </header>
      <MissingFiles dataVersion={dataVersion} />
      <h2 className="section-title">Scan errors</h2>
      {message && <p className="status warn page-error">{message}</p>}
      {errors && <p className="summary">{errors.length === 0 ? 'No errors.' : plural(errors.length, 'error')}</p>}
      {errors && errors.length > 0 && (
        <div className="table-wrap">
          <table className="errors">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Source</th>
                <th scope="col">Problem</th>
                <th scope="col">Path and details</th>
              </tr>
            </thead>
            <tbody>
              {errors.map((e) => (
                <tr key={e.id}>
                  <td className="nowrap">{formatWhen(e.created_at)}</td>
                  <td>{e.source ?? '–'}</td>
                  <td>{KIND_LABEL[e.kind] ?? e.kind}</td>
                  <td>
                    <span className="path">
                      <Breakable text={e.path} />
                    </span>
                    <span className="err-msg">{e.message}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
