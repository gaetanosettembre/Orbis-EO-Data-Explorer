import { useEffect, useMemo, useState } from 'react'

import { Breakable } from '../components/Breakable'
import { CopyButton } from '../components/CopyButton'
import { Markdown } from '../components/Markdown'
import { api } from '../lib/api'
import { formatBytes, plural } from '../lib/format'
import { changelogSections, parseMarkdown } from '../lib/markdown'
import type { Info } from '../lib/types'
import type { UpdateState } from '../lib/updates'

const CREDITS: { what: string; who: string; href: string; terms: string }[] = [
  {
    what: 'Satellite background',
    who: 'Sentinel-2 cloudless 2016 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016)',
    href: 'https://s2maps.eu',
    terms: 'CC BY 4.0',
  },
  {
    what: 'Street map',
    who: '© OpenStreetMap contributors',
    href: 'https://www.openstreetmap.org/copyright',
    terms: 'ODbL',
  },
  {
    what: 'Offline outlines and place names',
    who: 'Natural Earth',
    href: 'https://www.naturalearthdata.com',
    terms: 'Public domain',
  },
  {
    what: 'Map engine',
    who: 'MapLibre GL JS',
    href: 'https://maplibre.org',
    terms: 'BSD-3-Clause',
  },
]

function UpdateLine({ state, version }: { state: UpdateState; version: string }) {
  switch (state.kind) {
    case 'available':
      return (
        <p className="update available" role="status">
          <strong>Orbis {state.release.version} is available.</strong> You have {version}.{' '}
          <a href={state.release.url} target="_blank" rel="noopener noreferrer">
            Download it from GitHub
          </a>
          , unzip it in place of this folder and start it again. Your index and settings are kept.
        </p>
      )
    case 'latest':
      return <p className="update">This is the latest version.</p>
    case 'checking':
      return <p className="update">Checking for a newer version…</p>
    case 'unknown':
      return (
        <p className="update">
          Could not check for a newer version (no connection to GitHub). See the{' '}
          <a href={`${REPO}/releases`} target="_blank" rel="noopener noreferrer">
            releases page
          </a>
          .
        </p>
      )
    case 'off':
      return (
        <p className="update">
          Update check is off (<code>[updates] check = false</code> in <code>config.toml</code>).
        </p>
      )
  }
}

const REPO = 'https://github.com/gaetanosettembre/Orbis-EO-Data-Explorer'

export function InfoPage({
  dataVersion,
  update,
}: {
  dataVersion: number
  update: UpdateState
}) {
  const [info, setInfo] = useState<Info | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .info()
      .then(setInfo)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e))
      })
  }, [dataVersion])

  const changes = useMemo(
    () => (info?.changelog ? changelogSections(parseMarkdown(info.changelog)) : []),
    [info],
  )
  const contributors = useMemo(
    () => parseMarkdown(info?.contributors ?? '').filter((b) => b.type !== 'heading'),
    [info],
  )

  if (error) {
    return (
      <div className="page">
        <p className="panel-msg warn">Could not load this page: {error}</p>
      </div>
    )
  }
  if (!info) {
    return (
      <div className="page">
        <p className="panel-msg">Loading…</p>
      </div>
    )
  }

  const sys = info.system
  const files: [string, string | null][] = [
    ['Data folder', sys.data_dir],
    ['Index', sys.index_file],
    ['Log file', sys.log_file],
    ['Settings', sys.config_file],
  ]

  return (
    <div className="page info-page">
      <header className="page-head">
        <div>
          <h1>
            {info.app} <span className="version">{info.version}</span>
          </h1>
          <p className="lede">
            {info.tagline}: which satellite products you have, where they are on Earth and where
            they are stored.
          </p>
          <UpdateLine state={update} version={info.version} />
        </div>
      </header>

      <div className="info-grid">
        <section className="card" aria-labelledby="whats-new">
          <h2 id="whats-new">What’s new</h2>
          {changes.length === 0 ? (
            <p className="empty">The changelog is not included in this copy of Orbis.</p>
          ) : (
            changes.map((s, i) =>
              i === 0 ? (
                <div key={s.title} className="release">
                  <h3>Version {s.title}</h3>
                  <Markdown blocks={s.body} baseLevel={4} />
                </div>
              ) : (
                <details key={s.title} className="release">
                  <summary>Version {s.title}</summary>
                  <Markdown blocks={s.body} baseLevel={4} />
                </details>
              ),
            )
          )}
        </section>

        <div className="info-side">
          <section className="card" aria-labelledby="licence">
            <h2 id="licence">Licence</h2>
            <p>
              Created by <strong>{info.author}</strong>. Free to use, modify and share under the{' '}
              <a href={`${REPO}/blob/main/LICENSE`} target="_blank" rel="noopener noreferrer">
                Apache License 2.0
              </a>
              , as long as copies keep the{' '}
              <a href={`${REPO}/blob/main/NOTICE`} target="_blank" rel="noopener noreferrer">
                NOTICE
              </a>{' '}
              that credits the author.
            </p>
            <p className="links">
              <a href={info.repository} target="_blank" rel="noopener noreferrer">
                Source code
              </a>
              <a href={`${info.repository}/issues`} target="_blank" rel="noopener noreferrer">
                Report a problem
              </a>
            </p>
          </section>

          <section className="card" aria-labelledby="contributors">
            <h2 id="contributors">Contributors</h2>
            {contributors.length ? <Markdown blocks={contributors} /> : <p>{info.author}</p>}
          </section>

          <section className="card" aria-labelledby="credits">
            <h2 id="credits">Credits</h2>
            <ul className="credits">
              {CREDITS.map((c) => (
                <li key={c.what}>
                  <span className="credit-what">{c.what}</span>
                  <a href={c.href} target="_blank" rel="noopener noreferrer">
                    {c.who}
                  </a>
                  <span className="credit-terms">{c.terms}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>

      <section className="card" aria-labelledby="files">
        <h2 id="files">Where Orbis keeps its files</h2>
        <p className="hint">
          The index, previews and logs live here, never in your data folders. Include the log file
          when you report a problem.
        </p>
        <dl className="info-files">
          {files.map(([label, path]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>
                {path ? (
                  <>
                    <code>
                      <Breakable text={path} />
                    </code>
                    <CopyButton text={path} className="btn small" />
                  </>
                ) : (
                  <span className="muted">No config.toml: defaults are in use</span>
                )}
              </dd>
            </div>
          ))}
        </dl>
        <p className="info-stats">
          {plural(sys.scenes, 'scene')} in {plural(sys.files, 'file')} from{' '}
          {plural(sys.sources, 'source')}. Index {formatBytes(sys.index_bytes)}, previews{' '}
          {formatBytes(sys.quicklook_bytes)}. Index schema {sys.schema_version}, Python {sys.python},{' '}
          {sys.platform}.
        </p>
      </section>
    </div>
  )
}
