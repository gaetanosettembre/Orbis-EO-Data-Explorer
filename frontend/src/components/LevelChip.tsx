import { levelStyle } from '../lib/levels'

/** Level label with its map colour; the text always carries the meaning, not the colour. */
export function LevelChip({ level }: { level: string | null }) {
  const style = levelStyle(level)
  return (
    <span className="level-chip">
      <span
        className={style.dashed ? 'swatch dashed' : 'swatch'}
        style={{ '--swatch': style.color } as React.CSSProperties}
        aria-hidden="true"
      />
      {level ?? 'Unknown'}
    </span>
  )
}
