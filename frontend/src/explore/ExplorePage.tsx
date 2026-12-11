import { useCallback, useEffect, useMemo, useState } from 'react'

import { LevelChip } from '../components/LevelChip'
import { api } from '../lib/api'
import { plural } from '../lib/format'
import { compareLevels } from '../lib/levels'
import { navigate } from '../lib/router'
import {
  DEFAULT_FILTERS,
  type Facets,
  type Filters,
  type SceneDetail as Detail,
  type Timeline as TimelineData,
  type SceneFeature,
  type Source,
} from '../lib/types'
import { FilterPanel } from './FilterPanel'
import { GlobeMap } from './GlobeMap'
import { SceneDetail } from './SceneDetail'
import { SceneList } from './SceneList'
import { Timeline } from './Timeline'

interface Props {
  sceneParam: number | null
  dataVersion: number
  canReveal: boolean
}

type PointQuery = {
  lon: number
  lat: number
  items: SceneFeature[] | null
  error: string | null
}

const FILTERS_KEY = 'orbis.filters'
const QUICKLOOK_KEY = 'orbis.showQuicklook'

function loadFilters(): Filters {
  try {
    const raw = localStorage.getItem(FILTERS_KEY)
    return raw ? { ...DEFAULT_FILTERS, ...(JSON.parse(raw) as Partial<Filters>) } : DEFAULT_FILTERS
  } catch {
    return DEFAULT_FILTERS
  }
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = window.setTimeout(() => {
      setV(value)
    }, ms)
    return () => {
      window.clearTimeout(t)
    }
  }, [value, ms])
  return v
}

function formatCoord(lon: number, lat: number): string {
  const ns = lat >= 0 ? 'N' : 'S'
  const ew = lon >= 0 ? 'E' : 'W'
  return `${Math.abs(lat).toFixed(3)}° ${ns}, ${Math.abs(lon).toFixed(3)}° ${ew}`
}

export function ExplorePage({ sceneParam, dataVersion, canReveal }: Props) {
  const [filters, setFilters] = useState<Filters>(loadFilters)
  const debounced = useDebounced(filters, 250)
  const [features, setFeatures] = useState<SceneFeature[]>([])
  const [loadedKey, setLoadedKey] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [facets, setFacets] = useState<Facets | null>(null)
  const [sources, setSources] = useState<Source[]>([])
  const [point, setPoint] = useState<PointQuery | null>(null)
  const [detailState, setDetailState] = useState<{
    id: number
    detail: Detail | null
    error: string | null
  } | null>(null)
  const [hoveredId, setHoveredId] = useState<number | null>(null)

  useEffect(() => {
    localStorage.setItem(FILTERS_KEY, JSON.stringify(filters))
  }, [filters])

  // Filter options; refreshed after each scan.
  useEffect(() => {
    void Promise.all([api.facets(), api.sources()])
      .then(([f, s]) => {
        setFacets(f)
        setSources(s)
      })
      .catch(() => {
        // the scene query below reports connection problems
      })
  }, [dataVersion])

  // Scenes for the current filters.
  const requestKey = `${JSON.stringify(debounced)}#${String(dataVersion)}`
  const loading = loadedKey !== requestKey
  useEffect(() => {
    const ctrl = new AbortController()
    api
      .scenes(debounced, ctrl.signal)
      .then((c) => {
        setFeatures(c.features)
        setError(null)
        setLoadedKey(requestKey)
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return
        setError(e instanceof Error ? e.message : String(e))
        setLoadedKey(requestKey)
      })
    return () => {
      ctrl.abort()
    }
  }, [debounced, dataVersion, requestKey])

  // Timeline: every filter except the dates, which it is used to choose.
  const timelineKey = `${JSON.stringify({ ...debounced, dateFrom: '', dateTo: '' })}#${String(dataVersion)}`
  const [timeline, setTimeline] = useState<TimelineData | null>(null)
  useEffect(() => {
    const ctrl = new AbortController()
    api
      .timeline(debounced, ctrl.signal)
      .then(setTimeline)
      .catch(() => {
        // the scene query reports connection problems
      })
    return () => {
      ctrl.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refetch only when timelineKey changes
  }, [timelineKey])
  const setDateRange = useCallback((from: string, to: string) => {
    setFilters((f) => ({ ...f, dateFrom: from, dateTo: to }))
  }, [])

  // Scene detail follows the URL (#/explore?scene=ID), so it survives reloads and can be shared.
  useEffect(() => {
    if (sceneParam === null) return
    let cancelled = false
    api
      .scene(sceneParam)
      .then((d) => {
        if (!cancelled) setDetailState({ id: sceneParam, detail: d, error: null })
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setDetailState({
            id: sceneParam,
            detail: null,
            error: e instanceof Error ? e.message : String(e),
          })
        }
      })
    return () => {
      cancelled = true
    }
  }, [sceneParam, dataVersion])
  const current = detailState && detailState.id === sceneParam ? detailState : null
  const detail = current?.detail ?? null
  const detailError = current?.error ?? null

  // Re-run the point query when filters change, so both lists stay in sync with the globe.
  const pointLon = point?.lon
  const pointLat = point?.lat
  useEffect(() => {
    if (pointLon === undefined || pointLat === undefined) return
    let cancelled = false
    api
      .scenesAt(pointLon, pointLat, debounced)
      .then((items) => {
        if (!cancelled) {
          setPoint({ lon: pointLon, lat: pointLat, items, error: null })
        }
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setPoint({
            lon: pointLon,
            lat: pointLat,
            items: [],
            error: e instanceof Error ? e.message : String(e),
          })
        }
      })
    return () => {
      cancelled = true
    }
  }, [pointLon, pointLat, debounced, dataVersion])

  const onPointClick = useCallback((lon: number, lat: number) => {
    setPoint({ lon, lat, items: null, error: null })
    navigate('explore', undefined, true)
  }, [])

  const select = useCallback((f: SceneFeature) => {
    navigate('explore', { scene: String(f.id) })
  }, [])

  const [showQuicklook, setShowQuicklook] = useState(
    () => localStorage.getItem(QUICKLOOK_KEY) !== 'off',
  )
  const toggleQuicklook = useCallback((on: boolean) => {
    setShowQuicklook(on)
    localStorage.setItem(QUICKLOOK_KEY, on ? 'on' : 'off')
  }, [])

  const selected = useMemo(
    () => (detail ? { id: detail.id, bbox: detail.bbox } : null),
    [detail],
  )
  const quicklook = useMemo(
    () =>
      showQuicklook && detail?.quicklook_url && detail.quicklook_corners?.length === 4
        ? { id: detail.id, url: detail.quicklook_url, corners: detail.quicklook_corners }
        : null,
    [detail, showQuicklook],
  )
  const noGeometry = features.filter((f) => !f.geometry).length

  let panel: React.ReactNode
  if (sceneParam !== null) {
    panel = detail ? (
      <SceneDetail
        scene={detail}
        canReveal={canReveal}
        showQuicklook={showQuicklook}
        onToggleQuicklook={toggleQuicklook}
        backLabel={point ? 'Back to scenes at this point' : 'Back to results'}
        onBack={() => {
          navigate('explore')
        }}
      />
    ) : detailError ? (
      <div className="panel-msg">
        <p>This scene is no longer in the index ({detailError}).</p>
        <button
          type="button"
          className="btn"
          onClick={() => {
            navigate('explore')
          }}
        >
          Back to results
        </button>
      </div>
    ) : (
      <p className="panel-msg">Loading scene…</p>
    )
  } else if (point) {
    panel = (
      <>
        <header className="panel-head">
          <h2>
            {point.items === null
              ? 'Looking up scenes…'
              : point.items.length === 0
                ? 'No scenes cover this point'
                : `${plural(point.items.length, 'scene')} cover this point`}
          </h2>
          <p className="panel-sub">{formatCoord(point.lon, point.lat)}</p>
          <button
            type="button"
            className="btn ghost"
            onClick={() => {
              setPoint(null)
            }}
          >
            Back to all results
          </button>
        </header>
        {point.error && <p className="panel-msg warn">{point.error}</p>}
        {point.items && (
          <SceneList
            features={point.items}
            selectedId={null}
            onSelect={select}
            onHover={setHoveredId}
          />
        )}
      </>
    )
  } else {
    panel = (
      <>
        <header className="panel-head">
          <h2 aria-live="polite">{loading && features.length === 0 ? 'Loading…' : plural(features.length, 'scene')}</h2>
          {noGeometry > 0 && (
            <p className="panel-sub">
              {plural(noGeometry, 'scene')} without a footprint {noGeometry === 1 ? 'is' : 'are'}{' '}
              listed but not drawn on the map.
            </p>
          )}
        </header>
        {timeline && !error && (
          <Timeline
            data={timeline}
            dateFrom={filters.dateFrom}
            dateTo={filters.dateTo}
            onRange={setDateRange}
          />
        )}
        {error ? (
          <div className="panel-msg warn">
            <p>Could not load scenes: {error}</p>
            <p>Check that the Orbis server is running, then reload the page.</p>
          </div>
        ) : features.length === 0 && !loading ? (
          facets?.total === 0 ? (
            <div className="panel-msg">
              <p>The index is empty.</p>
              <p>
                Add a folder in <a href="#/sources">Sources</a> and scan it to see your scenes here.
              </p>
            </div>
          ) : (
            <div className="panel-msg">
              <p>No scenes match these filters.</p>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setFilters(DEFAULT_FILTERS)
                }}
              >
                Reset filters
              </button>
            </div>
          )
        ) : (
          <SceneList
            features={features}
            selectedId={null}
            onSelect={select}
            onHover={setHoveredId}
          />
        )}
      </>
    )
  }

  return (
    <div className="explore">
      <FilterPanel filters={filters} facets={facets} sources={sources} onChange={setFilters} />
      <main className="map-area">
        <GlobeMap
          features={features}
          selected={selected}
          quicklook={quicklook}
          hoveredId={hoveredId}
          clickPoint={point}
          onPointClick={onPointClick}
        />
        <Legend features={features} />
      </main>
      <section className="side" aria-label="Scenes">
        {panel}
      </section>
    </div>
  )
}

function Legend({ features }: { features: SceneFeature[] }) {
  const counts = new Map<string, number>()
  for (const f of features) {
    if (!f.geometry) continue
    const l = f.properties.product_level ?? 'Unknown'
    counts.set(l, (counts.get(l) ?? 0) + 1)
  }
  if (counts.size === 0) return null
  return <LegendBox counts={counts} />
}

function LegendBox({ counts }: { counts: Map<string, number> }) {
  return (
    <div className="legend" aria-label="Legend: footprint colour by product level">
      <p className="legend-title">Product level</p>
      <ul>
        {[...counts.keys()].sort(compareLevels).map((l) => (
          <li key={l}>
            <LevelChip level={l} />
            <span className="count">{counts.get(l)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
