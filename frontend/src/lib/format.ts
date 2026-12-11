const dateFmt = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})
const timeFmt = new Intl.DateTimeFormat('en-GB', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
  timeZone: 'UTC',
})

/** "07 Jan 2021" (UTC). */
export function formatDate(iso: string | null): string {
  if (!iso) return 'Unknown date'
  return dateFmt.format(new Date(iso))
}

/** "07 Jan 2021, 16:03:09 UTC". */
export function formatDateTime(iso: string | null): string {
  if (!iso) return 'Unknown'
  const d = new Date(iso)
  return `${dateFmt.format(d)}, ${timeFmt.format(d)} UTC`
}

/** Local-time timestamp for app events (scans, errors). */
export function formatWhen(iso: string | null): string {
  if (!iso) return 'Never'
  return new Date(iso).toLocaleString('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

export function formatCloud(cc: number | null): string {
  if (cc === null) return 'Unknown'
  if (cc > 0 && cc < 0.1) return '< 0.1 %'
  return `${cc.toFixed(1)} %`
}

export function formatBytes(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let i = 0
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i++
  }
  return `${value.toFixed(i === 0 ? 0 : 1)} ${units[i] ?? 'B'}`
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`
}

/** How a stored copy is packaged, for tags next to paths. */
export function containerLabel(container: string): string {
  if (container === 'folder') return 'unpacked'
  return `.${container}`
}
