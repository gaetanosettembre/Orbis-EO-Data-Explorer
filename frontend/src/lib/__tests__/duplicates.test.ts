import { describe, expect, it } from 'vitest'

import { defaultSelection, whyNotDelete, whyNotKeep } from '../duplicates'
import type { DuplicateCopy } from '../types'

const copy = (over: Partial<DuplicateCopy>): DuplicateCopy => ({
  id: 1,
  path: '/a',
  container: 'he5',
  size: 10,
  source_id: 1,
  source: 'PC',
  missing: false,
  reachable: true,
  readable: true,
  allow_delete: true,
  ...over,
})

describe('duplicates rules', () => {
  it('keeps only copies that are there and readable', () => {
    expect(whyNotKeep(copy({}))).toBeNull()
    expect(whyNotKeep(copy({ missing: true }))).toMatch(/not found/i)
    expect(whyNotKeep(copy({ reachable: false }))).toMatch(/reached/)
    expect(whyNotKeep(copy({ readable: false }))).toMatch(/read/)
  })
  it('deletes only files in sources that allow it, never the kept copy or folders', () => {
    expect(whyNotDelete(copy({ id: 2 }), 1)).toBeNull()
    expect(whyNotDelete(copy({ id: 1 }), 1)).toMatch(/you keep/)
    expect(whyNotDelete(copy({ id: 2, container: 'folder' }), 1)).toMatch(/folders/)
    expect(whyNotDelete(copy({ id: 2, allow_delete: false, source: 'NAS' }), 1)).toBe(
      'Deleting is off for “NAS” (see Sources)',
    )
    expect(whyNotDelete(copy({ id: 2, reachable: false }), 1)).toMatch(/reached/)
  })
  it('selects every deletable copy by default', () => {
    const copies = [
      copy({ id: 1 }),
      copy({ id: 2, container: 'zip' }),
      copy({ id: 3, allow_delete: false }),
    ]
    expect(defaultSelection(copies, 1)).toEqual([2])
  })
})
