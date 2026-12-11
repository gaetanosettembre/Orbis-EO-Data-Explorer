// Product-level colours on the map and in lists.
//
// Footprints overlap, so every pair of colours must stay distinguishable. Only three hues
// pass that test together (validated with the dataviz palette checker on the dark panel
// surface, all pairs, including colour-vision deficiency). Levels beyond three share a hue
// with a neighbour in the processing chain and are told apart by a dashed outline and by
// their text label, which is always shown next to the colour.
//
// Hues follow what a level contains, across missions: blue for radiance (L0/L1 family),
// orange for surface products in sensor geometry, aqua for map-projected surface products
// (PRISMA L2D, EnMAP L2A). Within a hue, the dashed outline marks the less processed level.

export const LEVEL_HUES = {
  blue: '#338ced',
  orange: '#e76624',
  aqua: '#00a888',
  grey: '#8a97a6',
} as const

export interface LevelStyle {
  color: string
  dashed: boolean
}

const STYLES: Record<string, LevelStyle> = {
  L0: { color: LEVEL_HUES.blue, dashed: true },
  L1: { color: LEVEL_HUES.blue, dashed: false },
  L1B: { color: LEVEL_HUES.blue, dashed: true }, // EnMAP: radiance, sensor geometry
  L1C: { color: LEVEL_HUES.blue, dashed: false }, // EnMAP: radiance, orthorectified
  L2A: { color: LEVEL_HUES.aqua, dashed: false }, // EnMAP: reflectance, orthorectified
  L2B: { color: LEVEL_HUES.orange, dashed: true },
  L2C: { color: LEVEL_HUES.orange, dashed: false },
  L2D: { color: LEVEL_HUES.aqua, dashed: false },
}

const UNKNOWN: LevelStyle = { color: LEVEL_HUES.grey, dashed: true }

export function levelStyle(level: string | null | undefined): LevelStyle {
  return (level && STYLES[level.toUpperCase()]) || UNKNOWN
}

export const KNOWN_LEVELS = Object.keys(STYLES)

/** Levels drawn with a dashed outline (map layers filter on this list). */
export const DASHED_LEVELS = KNOWN_LEVELS.filter((l) => STYLES[l].dashed)

/** Sort levels along the processing chain, unknown ones last. */
export function compareLevels(a: string, b: string): number {
  const ia = KNOWN_LEVELS.indexOf(a)
  const ib = KNOWN_LEVELS.indexOf(b)
  return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b)
}
