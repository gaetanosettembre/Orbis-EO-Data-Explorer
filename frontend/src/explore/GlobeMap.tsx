import type { Feature } from 'geojson'
import {
  type ExpressionSpecification,
  type GeoJSONSource,
  type LngLatBoundsLike,
  MapLibreMap,
  type MapMouseEvent,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
  type StyleSpecification,
} from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// MapLibre 6 runs its tile worker from a separate module; let Vite bundle it with its imports.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef, useState } from 'react'

import { formatDate } from '../lib/format'
import { imageCorners } from '../lib/geo'
import { DASHED_LEVELS, KNOWN_LEVELS, LEVEL_HUES, levelStyle } from '../lib/levels'
import type { SceneFeature } from '../lib/types'
import { GoToPlace, type GoTarget } from './GoToPlace'

type Basemap = 'satellite' | 'map'
type Projection = 'globe' | 'mercator'

interface Props {
  features: SceneFeature[]
  selected: { id: number; bbox: [number, number, number, number] | null } | null
  quicklook: { id: number; url: string; corners: [number, number][] } | null
  hoveredId: number | null
  clickPoint: { lon: number; lat: number } | null
  onPointClick: (lon: number, lat: number) => void
}

setWorkerUrl(workerUrl)

const SATELLITE_ATTRIBUTION =
  '<a href="https://s2maps.eu" target="_blank" rel="noreferrer">Sentinel-2 cloudless 2016</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016)'
const OSM_ATTRIBUTION =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors'

const NE_ATTRIBUTION =
  '<a href="https://www.naturalearthdata.com" target="_blank" rel="noreferrer">Natural Earth</a>'
// Shipped with the app (scripts/build_offline_basemap.py): land and borders stay visible
// under the imagery when the tile servers cannot be reached.
const OFFLINE_BASEMAP_URL = new URL('basemap/natural-earth-50m.geojson', document.baseURI).href
const TILE_SOURCES = new Set(['satellite', 'osm'])

const POINTS_MAXZOOM = 6.5

const levelColor: ExpressionSpecification = [
  'match',
  ['upcase', ['coalesce', ['get', 'product_level'], '']],
  ...KNOWN_LEVELS.flatMap((l) => [l, levelStyle(l).color]),
  LEVEL_HUES.grey,
] as unknown as ExpressionSpecification

const isDashed: ExpressionSpecification = [
  'in',
  ['upcase', ['coalesce', ['get', 'product_level'], '']],
  ['literal', DASHED_LEVELS],
]
const isKnownLevel: ExpressionSpecification = [
  'in',
  ['upcase', ['coalesce', ['get', 'product_level'], '']],
  ['literal', KNOWN_LEVELS],
]
const state = (key: string): ExpressionSpecification => [
  'boolean',
  ['feature-state', key],
  false,
]

const STYLE: StyleSpecification = {
  version: 8,
  projection: { type: 'globe' },
  sky: { 'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 5, 1, 7, 0] },
  sources: {
    offline: {
      type: 'geojson',
      data: OFFLINE_BASEMAP_URL,
      attribution: NE_ATTRIBUTION,
    },
    satellite: {
      type: 'raster',
      tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg'],
      tileSize: 256,
      maxzoom: 14,
      attribution: SATELLITE_ATTRIBUTION,
    },
    osm: {
      type: 'raster',
      tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
      tileSize: 256,
      maxzoom: 19,
      attribution: OSM_ATTRIBUTION,
    },
    scenes: {
      type: 'geojson',
      data: { type: 'FeatureCollection', features: [] },
      promoteId: 'id',
    },
    // One point per scene: a 30 km footprint is invisible at globe scale.
    'scene-points': {
      type: 'geojson',
      data: { type: 'FeatureCollection', features: [] },
      promoteId: 'id',
    },
  },
  layers: [
    { id: 'background', type: 'background', paint: { 'background-color': '#0b1522' } },
    {
      id: 'offline-land',
      type: 'fill',
      source: 'offline',
      filter: ['==', ['get', 'kind'], 'land'],
      paint: { 'fill-color': '#1d3044' },
    },
    {
      id: 'offline-borders',
      type: 'line',
      source: 'offline',
      filter: ['==', ['get', 'kind'], 'border'],
      paint: { 'line-color': '#3d5873', 'line-width': 0.75 },
    },
    { id: 'satellite', type: 'raster', source: 'satellite' },
    {
      id: 'osm',
      type: 'raster',
      source: 'osm',
      layout: { visibility: 'none' },
      paint: { 'raster-saturation': -0.5, 'raster-brightness-max': 0.9 },
    },
    {
      id: 'scenes-fill',
      type: 'fill',
      source: 'scenes',
      paint: {
        'fill-color': levelColor,
        'fill-opacity': [
          'case',
          state('quicklook'),
          0,
          state('hover'),
          0.3,
          state('selected'),
          0.2,
          0.14,
        ],
      },
    },
    {
      id: 'scenes-line',
      type: 'line',
      source: 'scenes',
      filter: ['!', isDashed],
      paint: {
        'line-color': levelColor,
        'line-width': ['case', state('hover'), 3, 1.75],
      },
    },
    {
      id: 'scenes-line-dashed',
      type: 'line',
      source: 'scenes',
      filter: ['any', isDashed, ['!', isKnownLevel]],
      paint: {
        'line-color': levelColor,
        'line-width': ['case', state('hover'), 3, 1.75],
        'line-dasharray': [3, 2],
      },
    },
    {
      id: 'scenes-selected',
      type: 'line',
      source: 'scenes',
      paint: {
        'line-color': '#ffffff',
        'line-width': ['case', state('selected'), 3, 0],
      },
    },
    {
      id: 'scenes-points',
      type: 'circle',
      source: 'scene-points',
      maxzoom: POINTS_MAXZOOM,
      paint: {
        'circle-color': levelColor,
        'circle-radius': [
          'interpolate',
          ['linear'],
          ['zoom'],
          0,
          ['case', state('hover'), 6.5, 4.5],
          5,
          ['case', state('hover'), 8.5, 6.5],
        ],
        'circle-stroke-color': '#ffffff',
        'circle-stroke-width': ['case', state('selected'), 3, 1.25],
        'circle-opacity': ['interpolate', ['linear'], ['zoom'], 4.5, 1, POINTS_MAXZOOM, 0],
        'circle-stroke-opacity': ['interpolate', ['linear'], ['zoom'], 4.5, 1, POINTS_MAXZOOM, 0],
      },
    },
  ],
}

const SOURCES = ['scenes', 'scene-points'] as const
const HIT_LAYERS = ['scenes-points', 'scenes-fill']

const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

function toBounds(b: [number, number, number, number]): LngLatBoundsLike {
  const [w, s, e, n] = b
  return [
    [w, s],
    [e < w ? e + 360 : e, n], // antimeridian: west > east
  ]
}

function unionBounds(features: SceneFeature[]): [number, number, number, number] | null {
  let out: [number, number, number, number] | null = null
  for (const f of features) {
    if (!f.bbox || f.bbox[0] > f.bbox[2]) continue
    const [w, s, e, n] = f.bbox
    out = out
      ? [Math.min(out[0], w), Math.min(out[1], s), Math.max(out[2], e), Math.max(out[3], n)]
      : [w, s, e, n]
  }
  return out
}

function centre(f: SceneFeature): [number, number] | null {
  if (!f.bbox) return null
  const [w, s, e, n] = f.bbox
  const east = e < w ? e + 360 : e
  const lon = (((w + east) / 2 + 180) % 360) - 180
  return [lon, (s + n) / 2]
}

function pushData(map: MapLibreMap, features: SceneFeature[]) {
  const drawn = features.filter((f) => f.geometry)
  void map.getSource<GeoJSONSource>('scenes')?.setData({
    type: 'FeatureCollection',
    features: drawn as unknown as Feature[],
  })
  const points: Feature[] = []
  for (const f of drawn) {
    const c = centre(f)
    if (c) {
      points.push({
        type: 'Feature',
        id: f.id,
        geometry: { type: 'Point', coordinates: c },
        properties: f.properties,
      })
    }
  }
  void map.getSource<GeoJSONSource>('scene-points')?.setData({
    type: 'FeatureCollection',
    features: points,
  })
}

function setSceneState(map: MapLibreMap, id: number, value: Record<string, boolean>) {
  for (const source of SOURCES) {
    if (map.getSource(source)) map.setFeatureState({ source, id }, value)
  }
}

function tooltipContent(features: SceneFeature['properties'][]): HTMLElement {
  const root = document.createElement('div')
  if (features.length === 0) return root
  const top = features[0]
  const id = document.createElement('div')
  id.className = 'tip-id'
  id.textContent = top.product_id
  const meta = document.createElement('div')
  meta.className = 'tip-meta'
  meta.textContent = `${top.product_level ?? 'Unknown level'}, ${formatDate(top.datetime_start)}`
  root.append(id, meta)
  if (features.length > 1) {
    const more = document.createElement('div')
    more.className = 'tip-more'
    more.textContent = `${String(features.length - 1)} more overlapping here. Click to list them.`
    root.append(more)
  }
  return root
}

export function GlobeMap({
  features,
  selected,
  quicklook,
  hoveredId,
  clickPoint,
  onPointClick,
}: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const loaded = useRef(false)
  const featuresRef = useRef(features)
  const onClickRef = useRef(onPointClick)
  const hoverFromMap = useRef<number | null>(null)
  const didInitialFit = useRef(false)
  const markerRef = useRef<Marker | null>(null)
  const [basemap, setBasemap] = useState<Basemap>('satellite')
  const [projection, setProjection] = useState<Projection>('globe')
  const [tilesFailing, setTilesFailing] = useState(false)

  useEffect(() => {
    onClickRef.current = onPointClick
  }, [onPointClick])

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const map = new MapLibreMap({
      container: container.current,
      style: STYLE,
      center: [12, 30],
      zoom: 1.4,
      attributionControl: { compact: true },
      maxPitch: 0,
    })
    mapRef.current = map
    map.addControl(new NavigationControl({ visualizePitch: false }), 'top-right')
    map.dragRotate.disable()
    map.touchZoomRotate.disableRotation()

    const popup = new Popup({
      closeButton: false,
      closeOnClick: false,
      className: 'scene-tip',
      offset: 12,
      maxWidth: '360px',
    })

    const setHover = (id: number | null) => {
      const prev = hoverFromMap.current
      if (prev === id) return
      if (prev !== null) setSceneState(map, prev, { hover: false })
      if (id !== null) setSceneState(map, id, { hover: true })
      hoverFromMap.current = id
    }

    const hits = (e: MapMouseEvent) => {
      const seen = new Set<number>()
      const out: { props: SceneFeature['properties']; point: boolean; lngLat: [number, number] }[] =
        []
      for (const f of map.queryRenderedFeatures(e.point, { layers: HIT_LAYERS })) {
        const props = f.properties as SceneFeature['properties']
        if (seen.has(props.id)) continue
        seen.add(props.id)
        const coords =
          f.geometry.type === 'Point'
            ? (f.geometry.coordinates as [number, number])
            : ([e.lngLat.lng, e.lngLat.lat] as [number, number])
        out.push({ props, point: f.layer.id === 'scenes-points', lngLat: coords })
      }
      return out
    }

    // Imagery tiles failing (no internet, blocked servers): say so instead of a blank globe.
    map.on('error', (e) => {
      // Tile errors carry the id of the failing source.
      const sourceId = (e as { sourceId?: unknown }).sourceId
      if (typeof sourceId === 'string' && TILE_SOURCES.has(sourceId)) setTilesFailing(true)
    })
    map.on('sourcedata', (e) => {
      if (e.tile && TILE_SOURCES.has(e.sourceId)) setTilesFailing(false)
    })

    map.on('load', () => {
      loaded.current = true
      pushData(map, featuresRef.current)
    })

    map.on('mousemove', (e: MapMouseEvent) => {
      const found = hits(e)
      if (found.length === 0) {
        map.getCanvas().style.cursor = ''
        setHover(null)
        popup.remove()
        return
      }
      map.getCanvas().style.cursor = 'pointer'
      setHover(found[0].props.id)
      popup
        .setLngLat(e.lngLat)
        .setDOMContent(tooltipContent(found.map((h) => h.props)))
        .addTo(map)
    })
    map.on('mouseout', () => {
      setHover(null)
      popup.remove()
    })
    map.on('click', (e: MapMouseEvent) => {
      // A click on a scene's point (zoomed out) lists the scenes at that scene's centre.
      const found = hits(e)
      const pointHit = found.find((h) => h.point)
      const onPolygon = found.some((h) => !h.point)
      const wrapped = e.lngLat.wrap()
      const [lng, lat] = pointHit && !onPolygon ? pointHit.lngLat : [wrapped.lng, wrapped.lat]
      popup.remove()
      onClickRef.current(lng, lat)
    })

    return () => {
      popup.remove()
      map.remove()
      mapRef.current = null
      loaded.current = false
    }
  }, [])

  // Push data; on the first non-empty load, fly to the scenes (the one page-load moment).
  useEffect(() => {
    featuresRef.current = features
    const map = mapRef.current
    if (!map) return
    const apply = () => {
      pushData(map, features)
      if (!didInitialFit.current && !selected) {
        const b = unionBounds(features)
        if (b) {
          didInitialFit.current = true
          map.fitBounds(toBounds(b), {
            padding: 80,
            maxZoom: 7,
            duration: reducedMotion() ? 0 : 2600,
          })
        }
      }
    }
    if (loaded.current) apply()
    else map.once('load', apply)
  }, [features, selected])

  // Selected scene: highlight and fly to it.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !selected) return
    const run = () => {
      setSceneState(map, selected.id, { selected: true })
      if (selected.bbox) {
        didInitialFit.current = true
        map.fitBounds(toBounds(selected.bbox), {
          padding: 120,
          maxZoom: 10,
          duration: reducedMotion() ? 0 : 1200,
        })
      }
    }
    if (loaded.current) run()
    else map.once('load', run)
    return () => {
      setSceneState(map, selected.id, { selected: false })
    }
  }, [selected])

  // Hover coming from the results list.
  useEffect(() => {
    const map = mapRef.current
    if (!map || hoveredId === null || !loaded.current) return
    setSceneState(map, hoveredId, { hover: true })
    return () => {
      if (hoverFromMap.current !== hoveredId) setSceneState(map, hoveredId, { hover: false })
    }
  }, [hoveredId])

  // Marker at the clicked point.
  // The selected scene's quicklook, placed by its corners: over the footprint fills (which
  // would tint it), under the outlines.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !quicklook) return
    const run = () => {
      const url = new URL(quicklook.url, document.baseURI).href
      const coordinates = imageCorners(quicklook.corners)
      map.addSource('quicklook', { type: 'image', url, coordinates })
      map.addLayer(
        { id: 'quicklook', type: 'raster', source: 'quicklook', paint: { 'raster-fade-duration': 0 } },
        'scenes-line', // above every footprint fill, below the outlines
      )
      setSceneState(map, quicklook.id, { quicklook: true })
    }
    if (loaded.current) run()
    else map.once('load', run)
    return () => {
      map.off('load', run)
      if (mapRef.current !== map) return // the map itself is being removed
      setSceneState(map, quicklook.id, { quicklook: false })
      if (map.getLayer('quicklook')) map.removeLayer('quicklook')
      if (map.getSource('quicklook')) map.removeSource('quicklook')
    }
  }, [quicklook])

  useEffect(() => {
    const map = mapRef.current
    markerRef.current?.remove()
    markerRef.current = null
    if (!map || !clickPoint) return
    const el = document.createElement('div')
    el.className = 'click-marker'
    markerRef.current = new Marker({ element: el })
      .setLngLat([clickPoint.lon, clickPoint.lat])
      .addTo(map)
  }, [clickPoint])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const run = () => {
      map.setLayoutProperty('satellite', 'visibility', basemap === 'satellite' ? 'visible' : 'none')
      map.setLayoutProperty('osm', 'visibility', basemap === 'map' ? 'visible' : 'none')
    }
    if (loaded.current) run()
    else map.once('load', run)
  }, [basemap])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const run = () => {
      map.setProjection({ type: projection })
    }
    if (loaded.current) run()
    else map.once('load', run)
  }, [projection])

  const placeMarker = useRef<Marker | null>(null)
  const goTo = (t: GoTarget) => {
    const map = mapRef.current
    if (!map) return
    didInitialFit.current = true
    placeMarker.current?.remove()
    const el = document.createElement('div')
    el.className = 'place-marker'
    el.title = t.label
    placeMarker.current = new Marker({ element: el }).setLngLat([t.lon, t.lat]).addTo(map)
    map.flyTo({ center: [t.lon, t.lat], zoom: t.zoom, duration: reducedMotion() ? 0 : 1600 })
  }
  const clearPlace = () => {
    placeMarker.current?.remove()
    placeMarker.current = null
  }

  return (
    <div className="map-wrap">
      <div ref={container} className="map" aria-label="Map of scene footprints" role="region" />
      <div className="map-switches" role="group" aria-label="Map display">
        <div className="seg" role="radiogroup" aria-label="Projection">
          {(['globe', 'mercator'] as const).map((p) => (
            <button
              key={p}
              type="button"
              role="radio"
              aria-checked={projection === p}
              onClick={() => {
                setProjection(p)
              }}
            >
              {p === 'globe' ? 'Globe' : 'Flat'}
            </button>
          ))}
        </div>
        <div className="seg" role="radiogroup" aria-label="Basemap">
          {(['satellite', 'map'] as const).map((b) => (
            <button
              key={b}
              type="button"
              role="radio"
              aria-checked={basemap === b}
              onClick={() => {
                setBasemap(b)
              }}
            >
              {b === 'satellite' ? 'Satellite' : 'Map'}
            </button>
          ))}
        </div>
        <GoToPlace onGo={goTo} onClear={clearPlace} />
      </div>
      {tilesFailing && (
        <p className="map-offline" role="status">
          Map imagery could not be loaded, so only coastlines and borders are shown. Footprints,
          filters and details work as usual.
        </p>
      )}
    </div>
  )
}
