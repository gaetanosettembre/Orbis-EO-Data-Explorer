import { useState } from 'react'

import { Breakable } from '../components/Breakable'
import { CopyButton } from '../components/CopyButton'
import { LevelChip } from '../components/LevelChip'
import { api } from '../lib/api'
import { containerLabel, formatBytes, formatCloud, formatDateTime, formatWhen } from '../lib/format'
import type { Location, SceneDetail as Detail } from '../lib/types'

const GEOMETRY_LABEL: Record<Detail['geometry_source'], string> = {
  footprint: 'Outline of the geolocation grid',
  bbox: 'Corner coordinates (approximate)',
  none: 'Not available',
}

function LocationCard({ loc, canReveal }: { loc: Location; canReveal: boolean }) {
  const [revealError, setRevealError] = useState<string | null>(null)
  const status = loc.missing
    ? { cls: 'warn', text: 'File no longer found at this path' }
    : !loc.source_reachable
      ? { cls: 'warn', text: `${loc.source} is not reachable right now` }
      : { cls: 'ok', text: 'Available' }
  return (
    <li className="location">
      <div className="loc-head">
        <span className="loc-source">{loc.source}</span>
        <span className="tag">{containerLabel(loc.container)}</span>
        <span className="loc-size">{formatBytes(loc.size)}</span>
      </div>
      <p className="path">
        <Breakable text={loc.path} />
      </p>
      <p className={`status ${status.cls}`}>
        <span className="dot" aria-hidden="true" />
        {status.text}
      </p>
      {loc.index_status === 'error' && (
        <p className="status warn">
          <span className="dot" aria-hidden="true" />
          Metadata could not be read: {loc.index_message}
        </p>
      )}
      <div className="loc-actions">
        <CopyButton text={loc.path} />
        <button
          type="button"
          className="btn"
          disabled={!canReveal || !loc.reachable}
          title={
            canReveal
              ? loc.reachable
                ? 'Show the file in Explorer or Finder'
                : 'The file is not reachable right now'
              : 'Only available when the browser runs on the same computer as Orbis'
          }
          onClick={() => {
            setRevealError(null)
            api.reveal(loc.id).catch((e: unknown) => {
              setRevealError(e instanceof Error ? e.message : String(e))
            })
          }}
        >
          Open folder
        </button>
      </div>
      {!canReveal && (
        <p className="hint">
          Open folder works only in a browser on the computer running Orbis. Copy the path instead.
        </p>
      )}
      {revealError && <p className="status warn">{revealError}</p>}
    </li>
  )
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined) return '–'
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toPrecision(6)
  if (typeof v === 'string') return v
  return JSON.stringify(v)
}

function Preview({
  scene,
  showOnMap,
  onToggle,
}: {
  scene: Detail
  showOnMap: boolean
  onToggle: (on: boolean) => void
}) {
  const [failed, setFailed] = useState(false)
  if (!scene.quicklook_url || failed) return null
  const placeable = scene.quicklook_corners?.length === 4
  return (
    <figure className="preview">
      <img
        src={scene.quicklook_url}
        alt={`True-colour preview of ${scene.product_id}`}
        onError={() => {
          setFailed(true)
        }}
      />
      <figcaption>
        <span>True-colour preview</span>
        {placeable && (
          <label className="check">
            <input
              type="checkbox"
              checked={showOnMap}
              onChange={(e) => {
                onToggle(e.target.checked)
              }}
            />
            Show on map
          </label>
        )}
      </figcaption>
    </figure>
  )
}

export function SceneDetail({
  scene,
  canReveal,
  onBack,
  backLabel,
  showQuicklook,
  onToggleQuicklook,
}: {
  scene: Detail
  canReveal: boolean
  onBack: () => void
  backLabel: string
  showQuicklook: boolean
  onToggleQuicklook: (on: boolean) => void
}) {
  const props = Object.entries(scene.properties).sort(([a], [b]) => a.localeCompare(b))
  return (
    <article className="detail" aria-labelledby="detail-title">
      <button type="button" className="btn ghost back" onClick={onBack}>
        {backLabel}
      </button>
      <header className="detail-head">
        <div className="detail-kicker">
          <LevelChip level={scene.product_level} />
          <span>{scene.mission}</span>
        </div>
        <h2 id="detail-title">{formatDateTime(scene.datetime_start)}</h2>
        <div className="id-line">
          <code>
            <Breakable text={scene.product_id} />
          </code>
          <CopyButton text={scene.product_id} label="Copy ID" className="btn small" />
        </div>
      </header>

      <Preview
        key={scene.id}
        scene={scene}
        showOnMap={showQuicklook}
        onToggle={onToggleQuicklook}
      />

      <dl className="facts">
        <dt>Acquisition end</dt>
        <dd>{formatDateTime(scene.datetime_end)}</dd>
        <dt>Cloud cover</dt>
        <dd>{formatCloud(scene.cloud_cover)}</dd>
        <dt>Processing</dt>
        <dd>{scene.processing ?? '–'}</dd>
        <dt>Footprint</dt>
        <dd>{GEOMETRY_LABEL[scene.geometry_source]}</dd>
        <dt>Indexed</dt>
        <dd>{formatWhen(scene.updated_at)}</dd>
      </dl>

      <section>
        <h3>
          {scene.locations.length === 1
            ? 'Stored in 1 place'
            : `Stored in ${String(scene.locations.length)} places`}
        </h3>
        {scene.mixed_containers && (
          <p className="hint">
            The same product is stored both zipped and unzipped. You may only need one of them.
          </p>
        )}
        <ul className="locations">
          {scene.locations.map((loc) => (
            <LocationCard key={loc.id} loc={loc} canReveal={canReveal} />
          ))}
        </ul>
      </section>

      <details className="props">
        <summary>All metadata ({props.length})</summary>
        <dl>
          {props.map(([k, v]) => (
            <div key={k} className="prop">
              <dt>{k}</dt>
              <dd>{formatValue(v)}</dd>
            </div>
          ))}
        </dl>
      </details>
    </article>
  )
}
