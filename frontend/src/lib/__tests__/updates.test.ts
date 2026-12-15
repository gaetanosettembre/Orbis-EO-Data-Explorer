import { describe, expect, it, vi } from 'vitest'

import { compareVersions, latestRelease } from '../updates'

describe('compareVersions', () => {
  it.each([
    ['0.2.1', '0.2.0', 1],
    ['v0.10.0', '0.9.3', 1],
    ['0.3.0', 'v0.3.0', 0],
    ['0.2', '0.2.1', -1],
  ])('%s vs %s → %i', (a, b, expected) => {
    expect(compareVersions(a, b)).toBe(expected)
  })
})

function memoryStore() {
  const data = new Map<string, string>()
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => data.set(k, v) }
}

const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))

describe('latestRelease', () => {
  it('asks GitHub once a day and caches the answer', async () => {
    const store = memoryStore()
    const fetcher = vi.fn(() =>
      ok({ tag_name: 'v0.3.0', html_url: 'https://github.com/o/r/releases/tag/v0.3.0' }),
    )
    const t0 = 1_000_000
    expect(await latestRelease(store, fetcher, t0)).toEqual({
      version: '0.3.0',
      url: 'https://github.com/o/r/releases/tag/v0.3.0',
    })
    await latestRelease(store, fetcher, t0 + 60_000)
    expect(fetcher).toHaveBeenCalledTimes(1)
    await latestRelease(store, fetcher, t0 + 25 * 3600_000)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
  it('treats failures and odd answers as unknown', async () => {
    expect(await latestRelease(memoryStore(), () => Promise.reject(new Error('offline')))).toBeNull()
    expect(await latestRelease(memoryStore(), () => Promise.resolve(new Response('', { status: 403 })))).toBeNull()
    expect(
      await latestRelease(memoryStore(), () => ok({ tag_name: 'v9', html_url: 'https://evil.example/' })),
    ).toBeNull()
  })
})

describe('updateState', () => {
  const rel = { version: '0.3.0', url: 'https://github.com/o/r/releases/tag/v0.3.0' }
  it('reports each state', async () => {
    const { updateState } = await import('../updates')
    expect(updateState(false, '0.2.1', rel)).toEqual({ kind: 'off' })
    expect(updateState(true, '0.2.1', undefined)).toEqual({ kind: 'checking' })
    expect(updateState(true, '0.2.1', null)).toEqual({ kind: 'unknown' })
    expect(updateState(true, '0.3.0', rel)).toEqual({ kind: 'latest' })
    expect(updateState(true, '0.2.1', rel)).toEqual({ kind: 'available', release: rel })
  })
})
