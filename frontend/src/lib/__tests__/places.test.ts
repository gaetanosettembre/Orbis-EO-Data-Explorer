import { describe, expect, it } from 'vitest'

import { fold, parseCoordinates, placesFromRows, searchPlaces, zoomFor } from '../places'

const places = placesFromRows([
  ['Rome', 'Italy', 'Lazio', 12.481, 41.898, 3339000, 'Roma|Rom'],
  ['Naples', 'Italy', 'Campania', 14.243, 40.842, 2250000, 'Napoli|Neapel'],
  ['Turin', 'Italy', 'Piemonte', 7.668, 45.072, 1652000, 'Torino|Turín'],
  ['Naples', 'United States of America', 'Florida', -81.795, 26.142, 262306, ''],
  ['Bari', 'Italy', 'Apulia', 16.873, 41.114, 500577, ''],
  ['Saint-Étienne', 'France', 'Rhône-Alpes', 4.39, 45.43, 260000, 'Saint-Etienne'],
  ['Romans-sur-Isère', 'France', 'Rhône-Alpes', 5.05, 45.04, 33000, ''],
  ['Barisal', 'Bangladesh', 'Barisal', 90.37, 22.7, 202242, ''],
])

describe('parseCoordinates', () => {
  it('reads decimal degrees in several spellings', () => {
    expect(parseCoordinates('45.07, 7.68')).toEqual({ lat: 45.07, lon: 7.68 })
    expect(parseCoordinates('45.07 7.68')).toEqual({ lat: 45.07, lon: 7.68 })
    expect(parseCoordinates(' -34.5 ; -58.4 ')).toEqual({ lat: -34.5, lon: -58.4 })
    expect(parseCoordinates('34.5 S, 58.4 W')).toEqual({ lat: -34.5, lon: -58.4 })
    expect(parseCoordinates('45,07; 7,68')).toEqual({ lat: 45.07, lon: 7.68 })
    expect(parseCoordinates('41.1°N 16.9°E')).toEqual({ lat: 41.1, lon: 16.9 })
  })
  it('refuses text and out-of-range values', () => {
    expect(parseCoordinates('Rome')).toBeNull()
    expect(parseCoordinates('91, 10')).toBeNull()
    expect(parseCoordinates('10, 181')).toBeNull()
    expect(parseCoordinates('45.07')).toBeNull()
  })
})

describe('searchPlaces', () => {
  it('folds accents and punctuation', () => {
    expect(fold('Saint-Étienne')).toBe('saint etienne')
  })
  it('puts exact names first, then bigger places', () => {
    const r = searchPlaces(places, 'naples')
    expect(r.map((m) => m.place.country)).toEqual(['Italy', 'United States of America'])
    expect(searchPlaces(places, 'rom')[0].place.name).toBe('Rome')
    expect(searchPlaces(places, 'bari').map((m) => m.place.name)).toEqual(['Bari', 'Barisal'])
  })
  it('finds places by their names in other languages', () => {
    const r = searchPlaces(places, 'torino')
    expect(r[0].place.name).toBe('Turin')
    expect(r[0].matched).toBe('Torino')
    expect(searchPlaces(places, 'saint etienne')[0].place.name).toBe('Saint-Étienne')
    expect(searchPlaces(places, 'isere')[0].place.name).toBe('Romans-sur-Isère')
  })
  it('needs two letters', () => {
    expect(searchPlaces(places, 'r')).toEqual([])
  })
  it('zooms closer on small places', () => {
    expect(zoomFor(3_000_000)).toBeLessThan(zoomFor(30_000))
  })
})
