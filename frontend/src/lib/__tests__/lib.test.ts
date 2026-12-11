import { describe, expect, it } from 'vitest'

import { filterParams } from '../api'
import { containerLabel, formatBytes, formatCloud, formatDate, plural } from '../format'
import { imageCorners } from '../geo'
import { compareLevels, DASHED_LEVELS, KNOWN_LEVELS, LEVEL_HUES, levelStyle } from '../levels'
import { DEFAULT_FILTERS } from '../types'

describe('levels', () => {
  it('styles known levels case-insensitively and unknown ones in grey, dashed', () => {
    expect(levelStyle('l2d')).toEqual({ color: LEVEL_HUES.aqua, dashed: false })
    expect(levelStyle('L1B').dashed).toBe(true)
    expect(levelStyle('X9')).toEqual({ color: LEVEL_HUES.grey, dashed: true })
    expect(levelStyle(null).color).toBe(LEVEL_HUES.grey)
  })

  it('shares a look only between equivalent levels of different missions', () => {
    const groups = new Map<string, string[]>()
    for (const l of KNOWN_LEVELS) {
      const k = `${levelStyle(l).color}/${String(levelStyle(l).dashed)}`
      groups.set(k, [...(groups.get(k) ?? []), l])
    }
    const shared = [...groups.values()].filter((g) => g.length > 1).map((g) => g.sort().join('='))
    // EnMAP L1B ~ PRISMA L0 (unprocessed geometry), L1C ~ L1, L2A ~ L2D (map-projected surface).
    expect(shared.sort()).toEqual(['L0=L1B', 'L1=L1C', 'L2A=L2D'])
    expect(DASHED_LEVELS).toContain('L0')
  })

  it('sorts along the processing chain, unknown levels last', () => {
    expect(['ZZ', 'L2D', 'L1', 'L0', 'AA'].sort(compareLevels)).toEqual(['L0', 'L1', 'L2D', 'AA', 'ZZ'])
  })
})

describe('format', () => {
  it('formats dates in UTC', () => {
    expect(formatDate('2021-01-07T23:59:59Z')).toBe('07 Jan 2021')
    expect(formatDate(null)).toBe('Unknown date')
  })
  it('formats cloud cover', () => {
    expect(formatCloud(null)).toBe('Unknown')
    expect(formatCloud(0.04)).toBe('< 0.1 %')
    expect(formatCloud(0)).toBe('0.0 %')
    expect(formatCloud(14.66)).toBe('14.7 %')
  })
  it('formats sizes', () => {
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(1536)).toBe('1.5 KB')
    expect(formatBytes(369.4 * 1024 ** 2)).toBe('369.4 MB')
  })
  it('pluralises', () => {
    expect(plural(1, 'scene')).toBe('1 scene')
    expect(plural(2, 'copy', 'copies')).toBe('2 copies')
  })
  it('labels containers', () => {
    expect(containerLabel('he5')).toBe('.he5')
    expect(containerLabel('zip')).toBe('.zip')
    expect(containerLabel('folder')).toBe('unpacked')
  })
})

describe('filterParams', () => {
  it('sends nothing for the default filters', () => {
    expect(filterParams(DEFAULT_FILTERS).toString()).toBe('')
  })
  it('sends only what differs from the defaults', () => {
    const p = filterParams({
      ...DEFAULT_FILTERS,
      missions: ['PRISMA', 'EnMAP'],
      levels: ['L2D'],
      sourceIds: [3],
      dateFrom: '2021-01-01',
      cloudMax: 20,
      includeUnknownCloud: false,
      reachability: 'reachable',
      q: '  20210107 ',
    })
    expect(p.getAll('mission')).toEqual(['PRISMA', 'EnMAP'])
    expect(Object.fromEntries([...p.entries()].filter(([k]) => k !== 'mission'))).toEqual({
      level: 'L2D',
      source: '3',
      date_from: '2021-01-01',
      cloud_max: '20',
      include_unknown_cloud: 'false',
      reachability: 'reachable',
      q: '20210107',
    })
  })
})

describe('imageCorners', () => {
  it('keeps ordinary corners as they are', () => {
    const c: [number, number][] = [
      [10, 47],
      [11, 47],
      [11, 46],
      [10, 46],
    ]
    expect(imageCorners(c)).toEqual(c)
  })
  it('unwraps corners across the antimeridian', () => {
    expect(
      imageCorners([
        [179.8, -16.3],
        [-179.9, -16.3],
        [-179.9, -16.7],
        [179.8, -16.7],
      ]),
    ).toEqual([
      [179.8, -16.3],
      [180.1, -16.3],
      [180.1, -16.7],
      [179.8, -16.7],
    ])
  })
})
