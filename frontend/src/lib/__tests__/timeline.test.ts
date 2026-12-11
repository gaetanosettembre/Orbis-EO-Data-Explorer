import { describe, expect, it } from 'vitest'

import { buildBins, overlaps } from '../timeline'

describe('buildBins', () => {
  it('is empty without data', () => {
    expect(buildBins({ months: [], undated: 0 })).toEqual([])
  })

  it('fills every month between the first and last, in processing order', () => {
    const bins = buildBins({
      months: [
        { month: '2020-11', counts: { L2D: 1, L1: 2 } },
        { month: '2021-02', counts: { L2C: 3 } },
      ],
      undated: 0,
    })
    expect(bins.map((b) => b.key)).toEqual(['2020-11', '2020-12', '2021-01', '2021-02'])
    expect(bins[0]).toMatchObject({
      label: 'Nov 2020',
      from: '2020-11-01',
      to: '2020-11-30',
      counts: [
        ['L1', 2],
        ['L2D', 1],
      ],
      total: 3,
    })
    expect(bins[1].total).toBe(0)
  })

  it('knows month lengths, leap years included', () => {
    const bins = buildBins({
      months: [
        { month: '2024-02', counts: { L1: 1 } },
        { month: '2025-02', counts: { L1: 1 } },
      ],
      undated: 0,
    })
    expect(bins[0].to).toBe('2024-02-29')
    expect(bins[bins.length - 1].to).toBe('2025-02-28')
  })

  it('switches to years for long archives and merges their months', () => {
    const bins = buildBins({
      months: [
        { month: '2015-03', counts: { L1: 1 } },
        { month: '2015-09', counts: { L1: 2, unknown: 1 } },
        { month: '2024-01', counts: { L2C: 1 } },
      ],
      undated: 0,
    })
    expect(bins).toHaveLength(10)
    expect(bins[0]).toMatchObject({
      key: '2015',
      from: '2015-01-01',
      to: '2015-12-31',
      counts: [
        ['L1', 3],
        ['unknown', 1],
      ],
    })
  })
})

describe('overlaps', () => {
  const bin = { from: '2021-03-01', to: '2021-03-31' }
  it.each([
    ['', '', true],
    ['2021-03-15', '', true],
    ['', '2021-03-01', true],
    ['2021-04-01', '', false],
    ['', '2021-02-28', false],
    ['2021-01-01', '2021-12-31', true],
  ])('from %s to %s → %s', (from, to, expected) => {
    expect(overlaps(bin, from, to)).toBe(expected)
  })
})
