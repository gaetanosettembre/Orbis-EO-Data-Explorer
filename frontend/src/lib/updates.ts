// "Is there a newer Orbis?" Asks GitHub's public API at most once a day, from the browser.
// Any failure (offline, rate limit, blocked) simply means "unknown": nothing is shown.

export const RELEASES_API =
  'https://api.github.com/repos/gaetanosettembre/Orbis-EO-Data-Explorer/releases/latest'
const CACHE_KEY = 'orbis.updateCheck'
const DAY_MS = 24 * 60 * 60 * 1000

export interface LatestRelease {
  version: string // without the leading "v"
  url: string
}

interface Cached extends LatestRelease {
  checkedAt: number
}

/** Compare dotted versions numerically ("0.10.0" > "0.9.3"); a leading "v" is ignored. */
export function compareVersions(a: string, b: string): number {
  const parse = (v: string) =>
    v
      .replace(/^v/i, '')
      .split(/[.+-]/)
      .slice(0, 3)
      .map((n) => Number.parseInt(n, 10) || 0)
  const pa = parse(a)
  const pb = parse(b)
  for (let i = 0; i < 3; i++) {
    const d = (pa[i] ?? 0) - (pb[i] ?? 0)
    if (d !== 0) return Math.sign(d)
  }
  return 0
}

export interface KeyValueStore {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

export async function latestRelease(
  store: KeyValueStore,
  fetcher: typeof fetch = fetch,
  now = Date.now(),
): Promise<LatestRelease | null> {
  try {
    const cached = JSON.parse(store.getItem(CACHE_KEY) ?? 'null') as Cached | null
    if (cached && now - cached.checkedAt < DAY_MS && cached.version) {
      return { version: cached.version, url: cached.url }
    }
  } catch {
    // ignore a damaged cache entry
  }
  try {
    const res = await fetcher(RELEASES_API, { headers: { Accept: 'application/vnd.github+json' } })
    if (!res.ok) return null
    const body = (await res.json()) as { tag_name?: unknown; html_url?: unknown }
    if (typeof body.tag_name !== 'string' || typeof body.html_url !== 'string') return null
    if (!body.html_url.startsWith('https://github.com/')) return null
    const latest = { version: body.tag_name.replace(/^v/i, ''), url: body.html_url }
    store.setItem(CACHE_KEY, JSON.stringify({ ...latest, checkedAt: now }))
    return latest
  } catch {
    return null
  }
}

export type UpdateState =
  | { kind: 'off' }
  | { kind: 'checking' }
  | { kind: 'unknown' }
  | { kind: 'latest' }
  | { kind: 'available'; release: LatestRelease }

/** What the Info page and the navigation say about updates. */
export function updateState(
  enabled: boolean | undefined,
  current: string | undefined,
  latest: LatestRelease | null | undefined,
): UpdateState {
  if (enabled === false) return { kind: 'off' }
  if (latest === undefined || current === undefined) return { kind: 'checking' }
  if (latest === null) return { kind: 'unknown' }
  return compareVersions(latest.version, current) > 0
    ? { kind: 'available', release: latest }
    : { kind: 'latest' }
}
