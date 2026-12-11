import { LevelChip } from '../components/LevelChip'
import { formatCloud, formatDate } from '../lib/format'
import type { SceneFeature } from '../lib/types'

interface Props {
  features: SceneFeature[]
  selectedId: number | null
  onSelect: (f: SceneFeature) => void
  onHover: (id: number | null) => void
}

export function SceneBadges({ p }: { p: SceneFeature['properties'] }) {
  return (
    <>
      {p.geometry_source === 'none' && <span className="tag">No footprint</span>}
      {!p.reachable && <span className="tag warn">Not reachable</span>}
      {p.mixed_containers ? (
        <span className="tag dup" title="The same product is stored both zipped and unzipped">
          zipped + unzipped
        </span>
      ) : (
        p.duplicate && <span className="tag dup">{p.n_locations} copies</span>
      )}
    </>
  )
}

export function SceneList({ features, selectedId, onSelect, onHover }: Props) {
  return (
    <ul className="scene-list">
      {features.map((f) => {
        const p = f.properties
        return (
          <li key={f.id}>
            <button
              type="button"
              className="scene-row"
              aria-current={selectedId === f.id ? 'true' : undefined}
              onClick={() => {
                onSelect(f)
              }}
              onMouseEnter={() => {
                onHover(f.id)
              }}
              onMouseLeave={() => {
                onHover(null)
              }}
              onFocus={() => {
                onHover(f.id)
              }}
              onBlur={() => {
                onHover(null)
              }}
            >
              <span className="row-top">
                <LevelChip level={p.product_level} />
                <span className="row-date">{formatDate(p.datetime_start)}</span>
                <span className="row-cloud" title="Cloud cover">
                  {formatCloud(p.cloud_cover)}
                </span>
              </span>
              <span className="row-id">{p.product_id}</span>
              <span className="row-tags">
                <SceneBadges p={p} />
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
