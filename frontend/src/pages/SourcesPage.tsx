import { useEffect, useId, useState } from 'react'

import { Breakable } from '../components/Breakable'
import { StorageCard } from '../components/StorageCard'
import { api } from '../lib/api'
import { formatBytes, formatWhen, plural } from '../lib/format'
import type { ScanProgress, ScanStatus, Source } from '../lib/types'

interface Props {
  scan: ScanStatus | null
  dataVersion: number
  onScanRequested: () => void
  watchInterval: number | null
}

function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function Reachability({ source }: { source: Source }) {
  if (source.reachable === null) return <span className="status">Not checked yet</span>
  return source.reachable ? (
    <span className="status ok">
      <span className="dot" aria-hidden="true" />
      Reachable
    </span>
  ) : (
    <span className="status warn">
      <span className="dot" aria-hidden="true" />
      Not reachable
    </span>
  )
}

function ScanLine({ p }: { p: ScanProgress }) {
  const verb = p.status === 'running' ? 'Scanning' : 'Last scan'
  return (
    <p className="scan-line" aria-live="polite">
      {verb}: {plural(p.files_seen, 'file')} looked at, {p.indexed} indexed, {p.skipped} unchanged
      {p.missing > 0 && `, ${String(p.missing)} missing`}
      {p.errors > 0 && `, ${plural(p.errors, 'error')}`}
      {p.status === 'unreachable' && '. The folder could not be reached.'}
      {p.status === 'failed' && `. Scan failed: ${p.message ?? 'unknown error'}`}
      {p.status === 'cancelled' && '. Stopped.'}
    </p>
  )
}

function SourceForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial?: Source
  submitLabel: string
  onSubmit: (v: { name: string; root_path: string; watch: boolean }) => Promise<void>
  onCancel?: () => void
}) {
  const uid = useId()
  const [name, setName] = useState(initial?.name ?? '')
  const [path, setPath] = useState(initial?.root_path ?? '')
  const [watch, setWatch] = useState(initial?.watch ?? false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  return (
    <form
      className="source-form"
      onSubmit={(e) => {
        e.preventDefault()
        setBusy(true)
        setError(null)
        onSubmit({ name: name.trim(), root_path: path.trim(), watch })
          .then(() => {
            if (!initial) {
              setName('')
              setPath('')
              setWatch(false)
            }
          })
          .catch((err: unknown) => {
            setError(errorText(err))
          })
          .finally(() => {
            setBusy(false)
          })
      }}
    >
      <div className="field">
        <label htmlFor={`${uid}-name`}>Name</label>
        <input
          id={`${uid}-name`}
          required
          placeholder="NAS"
          value={name}
          onChange={(e) => {
            setName(e.target.value)
          }}
        />
      </div>
      <div className="field grow">
        <label htmlFor={`${uid}-path`}>Folder</label>
        <input
          id={`${uid}-path`}
          required
          className="mono"
          placeholder="\\NASCTO\share\PRISMA  or  /Volumes/data/PRISMA"
          value={path}
          onChange={(e) => {
            setPath(e.target.value)
          }}
        />
      </div>
      <label className="check">
        <input
          type="checkbox"
          checked={watch}
          onChange={(e) => {
            setWatch(e.target.checked)
          }}
        />
        Rescan automatically
      </label>
      <div className="form-actions">
        <button type="submit" className="btn primary" disabled={busy}>
          {submitLabel}
        </button>
        {onCancel && (
          <button type="button" className="btn ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
      {error && <p className="status warn form-error">{error}</p>}
    </form>
  )
}

function watchNote(minutes: number | null): string {
  if (minutes === null) return ''
  if (minutes <= 0) return ' Automatic rescans are turned off in config.toml.'
  const every = minutes === 1 ? 'every minute' : `every ${String(minutes)} minutes`
  return ` Folders with "Rescan automatically" are checked ${every}; only new or changed files are read.`
}

export function SourcesPage({ scan, dataVersion, onScanRequested, watchInterval }: Props) {
  const [sources, setSources] = useState<Source[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    api
      .sources()
      .then((s) => {
        setSources(s)
        setError(null)
      })
      .catch((e: unknown) => {
        setError(errorText(e))
      })
  }, [dataVersion, refresh])

  const reload = () => {
    setRefresh((n) => n + 1)
  }
  const act = (fn: () => Promise<unknown>) => {
    setError(null)
    fn()
      .then(reload)
      .catch((e: unknown) => {
        setError(errorText(e))
      })
  }
  const startScan = (ids?: number[]) => {
    act(async () => {
      await api.startScan(ids)
      onScanRequested()
    })
  }

  const running = scan?.current ?? null
  const lastBySource = new Map<number, ScanProgress>()
  for (const p of scan?.recent ?? []) {
    if (!lastBySource.has(p.source_id)) lastBySource.set(p.source_id, p)
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Sources</h1>
          <p className="lede">
            Folders Orbis looks in for satellite products. Scanning only reads files. Orbis
            deletes nothing unless you allow it for a folder and confirm, on the Duplicates page,
            which extra copies to remove.
          </p>
        </div>
        <div className="page-actions">
          {scan?.running ? (
            <button
              type="button"
              className="btn"
              onClick={() => {
                act(() => api.cancelScan())
              }}
            >
              Stop scan
            </button>
          ) : (
            <button
              type="button"
              className="btn primary"
              disabled={!sources?.some((s) => s.enabled)}
              onClick={() => {
                startScan()
              }}
            >
              Scan all
            </button>
          )}
        </div>
      </header>

      <section className="card">
        <h2>Add a folder</h2>
        <SourceForm
          submitLabel="Add folder"
          onSubmit={async (v) => {
            await api.addSource(v)
            reload()
          }}
        />
        <p className="hint">
          On Windows, network shares work directly as \\server\share\folder; no drive letter is
          needed.{watchNote(watchInterval)}
        </p>
      </section>

      {error && <p className="status warn page-error">{error}</p>}

      {sources && sources.length === 0 && (
        <p className="empty">No folders yet. Add one above, then scan it.</p>
      )}

      <ul className="source-list">
        {sources?.map((s) => {
          const live = running?.source_id === s.id ? running : null
          const queued = scan?.queued_source_ids.includes(s.id) ?? false
          const last = live ?? lastBySource.get(s.id) ?? null
          return (
            <li key={s.id} className="source">
              {editing === s.id ? (
                <SourceForm
                  initial={s}
                  submitLabel="Save"
                  onCancel={() => {
                    setEditing(null)
                  }}
                  onSubmit={async (v) => {
                    await api.updateSource(s.id, v)
                    setEditing(null)
                    reload()
                  }}
                />
              ) : (
                <>
                  <div className="source-main">
                    <h3>
                      {s.name}
                      {!s.enabled && <span className="tag">Disabled</span>}
                      {s.origin === 'config' && (
                        <span
                          className="tag"
                          title="Defined in config.toml: edits here are replaced when Orbis restarts"
                        >
                          From config file
                        </span>
                      )}
                    </h3>
                    <p className="path">
                      <Breakable text={s.root_path} />
                    </p>
                    <div className="source-stats">
                      <Reachability source={s} />
                      <span>
                        {plural(s.n_locations, 'file')} indexed, {formatBytes(s.n_bytes)}
                      </span>
                      {s.n_missing > 0 && (
                        <span className="status warn">{s.n_missing} no longer found</span>
                      )}
                      {s.n_errors > 0 && (
                        <a href="#/errors" className="status warn">
                          {plural(s.n_errors, 'error')}
                        </a>
                      )}
                      <span>Last scan: {formatWhen(s.last_scan_at)}</span>
                      {s.watch && <span>Rescans automatically</span>}
                    </div>
                    <label className="check allow-delete">
                      <input
                        type="checkbox"
                        checked={s.allow_delete}
                        onChange={(e) => {
                          const on = e.target.checked
                          if (
                            on &&
                            !window.confirm(
                              `Allow Orbis to delete duplicate copies in "${s.name}"?\n\n` +
                                'Nothing is deleted now. From the Duplicates page you choose which copy to keep and confirm each deletion. Local files go to the Trash; on a network share, deleting is permanent.',
                            )
                          ) {
                            return
                          }
                          act(() => api.updateSource(s.id, { allow_delete: on }))
                        }}
                      />
                      Allow deleting duplicates here
                    </label>
                    {queued && <p className="scan-line">Waiting to scan…</p>}
                    {last && <ScanLine p={last} />}
                    {live && (
                      <div className="progress" role="progressbar" aria-label={`Scanning ${s.name}`}>
                        <span />
                      </div>
                    )}
                  </div>
                  <div className="source-actions">
                    <button
                      type="button"
                      className="btn"
                      disabled={!!live || queued || !s.enabled}
                      onClick={() => {
                        startScan([s.id])
                      }}
                    >
                      Scan
                    </button>
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={() => {
                        act(() => api.checkSource(s.id))
                      }}
                    >
                      Check connection
                    </button>
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={() => {
                        setEditing(s.id)
                      }}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={() => {
                        act(() => api.updateSource(s.id, { enabled: !s.enabled }))
                      }}
                    >
                      {s.enabled ? 'Disable' : 'Enable'}
                    </button>
                    <button
                      type="button"
                      className="btn ghost danger"
                      disabled={!!live}
                      onClick={() => {
                        if (
                          window.confirm(
                            `Remove "${s.name}" from Orbis? Its scenes leave the index; the files themselves are not touched.`,
                          )
                        ) {
                          act(() => api.removeSource(s.id))
                        }
                      }}
                    >
                      Remove
                    </button>
                  </div>
                </>
              )}
            </li>
          )
        })}
      </ul>

      <StorageCard dataVersion={dataVersion} />
    </div>
  )
}
