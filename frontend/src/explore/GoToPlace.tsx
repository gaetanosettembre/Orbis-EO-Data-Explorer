import { useId, useState } from 'react'

import { loadPlaces, parseCoordinates, type Place, type PlaceMatch, searchPlaces, zoomFor } from '../lib/places'

export interface GoTarget {
  lon: number
  lat: number
  zoom: number
  label: string
}

function describe(p: Place): string {
  return [p.region, p.country].filter((x) => x && x !== p.name).join(', ')
}

/** Search box over the map: a place name (Natural Earth list, loaded on first use) or "lat, lon". */
export function GoToPlace({ onGo, onClear }: { onGo: (t: GoTarget) => void; onClear: () => void }) {
  const listId = useId()
  const [text, setText] = useState('')
  const [places, setPlaces] = useState<Place[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  const coords = parseCoordinates(text)
  const matches: PlaceMatch[] = coords || !places ? [] : searchPlaces(places, text)
  const options: { key: string; label: string; detail: string; target: GoTarget }[] = coords
    ? [
        {
          key: 'coords',
          label: `${coords.lat.toFixed(4)}, ${coords.lon.toFixed(4)}`,
          detail: 'Latitude, longitude',
          target: { ...coords, zoom: 10, label: `${String(coords.lat)}, ${String(coords.lon)}` },
        },
      ]
    : matches.map(({ place, matched }, i) => ({
        key: `${place.name}-${String(i)}`,
        label: matched ? `${place.name} (${matched})` : place.name,
        detail: describe(place),
        target: { lon: place.lon, lat: place.lat, zoom: zoomFor(place.population), label: place.name },
      }))

  const ensureLoaded = () => {
    if (places || loadError) return
    loadPlaces()
      .then(setPlaces)
      .catch((e: unknown) => {
        setLoadError(e instanceof Error ? e.message : String(e))
      })
  }

  const go = (i: number) => {
    if (i < 0 || i >= options.length) return
    const o = options[i]
    setText(o.target.label)
    setOpen(false)
    onGo(o.target)
  }

  const showList = open && text.trim().length >= 2
  const hint =
    loadError ??
    (!coords && !places ? 'Loading places…' : options.length === 0 ? 'No place found. Try "lat, lon".' : null)

  return (
    <div className="goto">
      <input
        type="search"
        role="combobox"
        aria-label="Go to place"
        aria-expanded={showList && options.length > 0}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList && active < options.length ? `${listId}-${String(active)}` : undefined}
        placeholder="Go to place or lat, lon"
        value={text}
        onFocus={() => {
          ensureLoaded()
          setOpen(true)
        }}
        onBlur={() => {
          setOpen(false)
        }}
        onChange={(e) => {
          ensureLoaded()
          setText(e.target.value)
          setActive(0)
          setOpen(true)
          if (!e.target.value) onClear()
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setOpen(true)
            setActive((a) => Math.min(a + 1, options.length - 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => Math.max(a - 1, 0))
          } else if (e.key === 'Enter') {
            e.preventDefault()
            go(active)
          } else if (e.key === 'Escape' && text) {
            e.preventDefault()
            setText('')
            onClear()
          }
        }}
      />
      {showList && (
        <ul id={listId} role="listbox" className="goto-list" aria-label="Places">
          {options.map((o, i) => (
            <li
              key={o.key}
              id={`${listId}-${String(i)}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault()
                go(i)
              }}
              onMouseEnter={() => {
                setActive(i)
              }}
            >
              <span className="goto-name">{o.label}</span>
              {o.detail && <span className="goto-detail">{o.detail}</span>}
            </li>
          ))}
          {hint && <li className="goto-hint">{hint}</li>}
        </ul>
      )}
    </div>
  )
}
