import { useId } from 'react'

import { LevelChip } from '../components/LevelChip'
import { compareLevels } from '../lib/levels'
import { DEFAULT_FILTERS, type Facets, type Filters, type Source } from '../lib/types'

interface Props {
  filters: Filters
  facets: Facets | null
  sources: Source[]
  onChange: (next: Filters) => void
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value]
}

function isDefault(f: Filters): boolean {
  return JSON.stringify(f) === JSON.stringify(DEFAULT_FILTERS)
}

export function FilterPanel({ filters, facets, sources, onChange }: Props) {
  const uid = useId()
  const set = (patch: Partial<Filters>) => {
    onChange({ ...filters, ...patch })
  }
  const levelCounts = new Map<string, number>()
  for (const l of facets?.levels ?? []) {
    if (filters.missions.length === 0 || filters.missions.includes(l.mission)) {
      levelCounts.set(l.level, (levelCounts.get(l.level) ?? 0) + l.count)
    }
  }
  const levels = [...levelCounts.keys()].sort(compareLevels)

  return (
    <aside className="filters" aria-label="Filters">
      <div className="field">
        <label htmlFor={`${uid}-q`}>Search</label>
        <input
          id={`${uid}-q`}
          type="search"
          placeholder="e.g. 20210107 or a folder name"
          value={filters.q}
          onChange={(e) => {
            set({ q: e.target.value })
          }}
        />
      </div>

      <fieldset className="field">
        <legend>Mission</legend>
        {(facets?.missions ?? []).map((m) => (
          <label key={m} className="check">
            <input
              type="checkbox"
              checked={filters.missions.includes(m)}
              onChange={() => {
                set({ missions: toggle(filters.missions, m) })
              }}
            />
            {m}
          </label>
        ))}
        {facets && facets.missions.length === 0 && <p className="hint">No scenes indexed yet.</p>}
      </fieldset>

      <fieldset className="field">
        <legend>Product level</legend>
        <div className="level-toggles">
          {levels.map((l) => (
            <button
              key={l}
              type="button"
              className="level-toggle"
              aria-pressed={filters.levels.includes(l)}
              onClick={() => {
                set({ levels: toggle(filters.levels, l) })
              }}
            >
              <LevelChip level={l} />
              <span className="count">{levelCounts.get(l)}</span>
            </button>
          ))}
        </div>
        {levels.length > 0 && filters.levels.length === 0 && (
          <p className="hint">All levels shown. Pick one or more to narrow down.</p>
        )}
      </fieldset>

      <fieldset className="field">
        <legend>Acquired (UTC)</legend>
        <div className="pair">
          <label>
            <span className="sub">From</span>
            <input
              type="date"
              value={filters.dateFrom}
              max={filters.dateTo || undefined}
              onChange={(e) => {
                set({ dateFrom: e.target.value })
              }}
            />
          </label>
          <label>
            <span className="sub">To</span>
            <input
              type="date"
              value={filters.dateTo}
              min={filters.dateFrom || undefined}
              onChange={(e) => {
                set({ dateTo: e.target.value })
              }}
            />
          </label>
        </div>
      </fieldset>

      <fieldset className="field">
        <legend>
          Cloud cover{' '}
          <span className="legend-value">
            {filters.cloudMin}–{filters.cloudMax} %
          </span>
        </legend>
        <div className="range2">
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={filters.cloudMin}
            aria-label="Minimum cloud cover"
            onChange={(e) => {
              set({ cloudMin: Math.min(Number(e.target.value), filters.cloudMax) })
            }}
          />
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={filters.cloudMax}
            aria-label="Maximum cloud cover"
            onChange={(e) => {
              set({ cloudMax: Math.max(Number(e.target.value), filters.cloudMin) })
            }}
          />
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={filters.includeUnknownCloud}
            onChange={(e) => {
              set({ includeUnknownCloud: e.target.checked })
            }}
          />
          Include unknown cloud cover
          {facets ? <span className="count">{facets.unknown_cloud}</span> : null}
        </label>
      </fieldset>

      <fieldset className="field">
        <legend>Stored in</legend>
        {sources.map((s) => (
          <label key={s.id} className="check">
            <input
              type="checkbox"
              checked={filters.sourceIds.includes(s.id)}
              onChange={() => {
                set({ sourceIds: toggle(filters.sourceIds, s.id) })
              }}
            />
            {s.name}
            {s.reachable === false && <span className="tag warn">Not reachable</span>}
          </label>
        ))}
        {sources.length === 0 && <p className="hint">No sources yet.</p>}
      </fieldset>

      <fieldset className="field">
        <legend>Availability</legend>
        {(
          [
            ['any', 'All scenes'],
            ['reachable', 'Can be opened now'],
            ['unreachable', 'Not reachable now'],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="check">
            <input
              type="radio"
              name={`${uid}-reach`}
              checked={filters.reachability === value}
              onChange={() => {
                set({ reachability: value })
              }}
            />
            {label}
          </label>
        ))}
      </fieldset>

      {!isDefault(filters) && (
        <button
          type="button"
          className="btn ghost"
          onClick={() => {
            onChange(DEFAULT_FILTERS)
          }}
        >
          Reset filters
        </button>
      )}
    </aside>
  )
}
