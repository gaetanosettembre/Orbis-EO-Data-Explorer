// "Go to place": coordinates typed by hand, or a name looked up in the Natural Earth list
// shipped with the app (scripts/build_places.py). Pure functions; the list loads lazily.

export interface Place {
  name: string
  country: string
  region: string
  lon: number
  lat: number
  population: number
  alternatives: string[]
}

type Row = [string, string, string, number, number, number, string]

export function placesFromRows(rows: Row[]): Place[] {
  return rows.map(([name, country, region, lon, lat, population, alts]) => ({
    name,
    country,
    region,
    lon,
    lat,
    population,
    alternatives: alts ? alts.split('|') : [],
  }))
}

const NUM = String.raw`[-+]?\d+(?:[.,]\d+)?`
const COORDS = new RegExp(
  String.raw`^\s*(${NUM})\s*°?\s*([NSns])?\s*[,;\s]\s*(${NUM})\s*°?\s*([EWew])?\s*$`,
)

/** "45.07, 7.68", "45.07 7.68", "45.07N 7.68E", "34.5 S, 58.4 W" → {lat, lon}; else null. */
export function parseCoordinates(text: string): { lat: number; lon: number } | null {
  const m = COORDS.exec(text)
  if (!m) return null
  const num = (s: string) => Number(s.replace(',', '.'))
  let lat = num(m[1])
  let lon = num(m[3])
  const [, , ns = '', , ew = ''] = m
  const hemiNS = ns.toUpperCase()
  const hemiEW = ew.toUpperCase()
  if (hemiNS === 'S') lat = -Math.abs(lat)
  if (hemiEW === 'W') lon = -Math.abs(lon)
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return null
  return { lat, lon }
}

/** Lower case, accents removed, apostrophes and dashes as spaces: "Saint-Étienne" → "saint etienne". */
export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[’'`\-.]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function score(name: string, q: string): number {
  const n = fold(name)
  if (n === q) return 0
  if (n.startsWith(q)) return 1
  if (n.includes(` ${q}`)) return 2
  if (q.length >= 3 && n.includes(q)) return 3
  return 9
}

export interface PlaceMatch {
  place: Place
  /** The name that matched, when it is not the place's own name ("Torino" for Turin). */
  matched: string | null
}

/** Best matches first: exact, then prefix, then word start, then anywhere; larger places first. */
export function searchPlaces(places: Place[], query: string, limit = 8): PlaceMatch[] {
  const q = fold(query)
  if (q.length < 2) return []
  const hits: { m: PlaceMatch; s: number; i: number }[] = []
  places.forEach((place, i) => {
    let best = score(place.name, q)
    let matched: string | null = null
    for (const alt of place.alternatives) {
      const s = score(alt, q)
      if (s < best) {
        best = s
        matched = alt
      }
    }
    if (best < 9) hits.push({ m: { place, matched }, s: best, i })
  })
  hits.sort((a, b) => a.s - b.s || b.m.place.population - a.m.place.population || a.i - b.i)
  return hits.slice(0, limit).map((h) => h.m)
}

/** Closer for small towns, wider for big cities. */
export function zoomFor(population: number): number {
  if (population >= 5_000_000) return 8.5
  if (population >= 1_000_000) return 9.5
  if (population >= 100_000) return 10.5
  return 11.5
}

let cache: Promise<Place[]> | null = null

/** Fetches the place list once, the first time someone searches. */
export function loadPlaces(fetcher: typeof fetch = fetch): Promise<Place[]> {
  cache ??= fetcher(new URL('places/natural-earth-places.json', document.baseURI).href)
    .then((r) => {
      if (!r.ok) throw new Error(`Place list not available (HTTP ${String(r.status)})`)
      return r.json() as Promise<{ places: Row[] }>
    })
    .then((d) => placesFromRows(d.places))
    .catch((e: unknown) => {
      cache = null
      throw e
    })
  return cache
}
