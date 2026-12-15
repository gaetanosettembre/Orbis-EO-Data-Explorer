// What the Duplicates page lets you choose. The server checks everything again before it
// deletes anything; these rules only decide what the page offers and how it explains it.

import type { DuplicateCopy } from './types'

const DELETABLE = ['he5', 'zip']

/** Why this copy cannot be the one kept, or null when it can. */
export function whyNotKeep(c: DuplicateCopy): string | null {
  if (c.missing) return 'Not found at the last scan'
  if (!c.reachable) return 'Its source cannot be reached right now'
  if (!c.readable) return 'Could not be read when indexed'
  return null
}

/** Why this copy cannot be deleted, or null when it can (given the copy kept). */
export function whyNotDelete(c: DuplicateCopy, keepId: number | null): string | null {
  if (c.id === keepId) return 'This is the copy you keep'
  if (!DELETABLE.includes(c.container)) return 'Unpacked folders are never deleted by Orbis'
  if (c.missing) return 'Not found at the last scan'
  if (!c.reachable) return 'Its source cannot be reached right now'
  if (!c.allow_delete) return `Deleting is off for “${c.source}” (see Sources)`
  return null
}

/** Copies deleted by default once a copy to keep is chosen: every deletable one. */
export function defaultSelection(copies: DuplicateCopy[], keepId: number): number[] {
  return copies.filter((c) => whyNotDelete(c, keepId) === null).map((c) => c.id)
}
