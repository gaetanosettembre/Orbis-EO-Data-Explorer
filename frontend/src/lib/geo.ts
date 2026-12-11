// Small geometry helpers shared by the map.

export type Quad = [[number, number], [number, number], [number, number], [number, number]]

/** Corners as MapLibre wants them, unwrapped so an image across 180° does not flip. */
export function imageCorners(
  corners: [number, number][],
): Quad {
  const [lon0] = corners[0]
  const out = corners.map(([lon, lat]): [number, number] => {
    let l = lon
    while (l - lon0 > 180) l -= 360
    while (l - lon0 < -180) l += 360
    return [l, lat]
  })
  return [out[0], out[1], out[2], out[3]]
}
