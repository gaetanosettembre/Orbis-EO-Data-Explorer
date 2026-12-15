import type { DeletePlan, DeleteResult, Deletion, DuplicateGroup, Facets, Filters, Health, Info, MissingFile, ScanError, ScanStatus, SceneCollection, SceneDetail, SceneFeature, Source, Storage, Timeline } from './types'

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
  })
  if (!res.ok) {
    let message = `${String(res.status)} ${res.statusText}`
    try {
      const body = (await res.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = 'Some values are not valid.'
    } catch {
      // keep the status text
    }
    throw new ApiError(res.status, message)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export function filterParams(f: Filters): URLSearchParams {
  const p = new URLSearchParams()
  f.missions.forEach((m) => {
    p.append('mission', m)
  })
  f.levels.forEach((l) => {
    p.append('level', l)
  })
  f.sourceIds.forEach((s) => {
    p.append('source', String(s))
  })
  if (f.dateFrom) p.set('date_from', f.dateFrom)
  if (f.dateTo) p.set('date_to', f.dateTo)
  if (f.cloudMin > 0) p.set('cloud_min', String(f.cloudMin))
  if (f.cloudMax < 100) p.set('cloud_max', String(f.cloudMax))
  if (!f.includeUnknownCloud) p.set('include_unknown_cloud', 'false')
  if (f.reachability !== 'any') p.set('reachability', f.reachability)
  if (f.q.trim()) p.set('q', f.q.trim())
  return p
}

const json = (body: unknown) => ({ body: JSON.stringify(body) })

export const api = {
  health: () => request<Health>('/health'),
  info: () => request<Info>('/info'),
  facets: () => request<Facets>('/facets'),
  scenes: (f: Filters, signal?: AbortSignal) =>
    request<SceneCollection>(`/scenes?${filterParams(f).toString()}`, { signal }),
  timeline: (f: Filters, signal?: AbortSignal) =>
    request<Timeline>(`/scenes/timeline?${filterParams(f).toString()}`, { signal }),
  scenesAt: (lon: number, lat: number, f: Filters) => {
    const p = filterParams(f)
    p.set('lon', String(lon))
    p.set('lat', String(lat))
    return request<SceneFeature[]>(`/scenes/at?${p.toString()}`)
  },
  scene: (id: number) => request<SceneDetail>(`/scenes/${String(id)}`),
  duplicates: () => request<DuplicateGroup[]>('/duplicates'),
  errors: () => request<ScanError[]>('/errors?limit=500'),
  clearErrors: () => request<undefined>('/errors', { method: 'DELETE' }),
  missing: () => request<MissingFile[]>('/missing'),
  storage: () => request<Storage>('/storage'),
  planDeletion: (keep: number, del: number[]) =>
    request<DeletePlan>('/duplicates/plan', { method: 'POST', ...json({ keep, delete: del }) }),
  deleteCopies: (keep: number, del: number[], confirmPermanent: boolean) =>
    request<DeleteResult>('/duplicates/delete', {
      method: 'POST',
      ...json({ keep, delete: del, confirm_permanent: confirmPermanent }),
    }),
  deletions: () => request<Deletion[]>('/deletions?limit=20'),
  forgetMissing: (locationIds: number[] | null) =>
    request<{ files: number; scenes: number }>('/missing/forget', {
      method: 'POST',
      ...json({ location_ids: locationIds }),
    }),
  sources: () => request<Source[]>('/sources'),
  addSource: (body: { name: string; root_path: string; watch: boolean }) =>
    request<Source>('/sources', { method: 'POST', ...json(body) }),
  updateSource: (
    id: number,
    body: Partial<Pick<Source, 'name' | 'root_path' | 'watch' | 'enabled' | 'allow_delete'>>,
  ) =>
    request<Source>(`/sources/${String(id)}`, { method: 'PATCH', ...json(body) }),
  removeSource: (id: number) => request<undefined>(`/sources/${String(id)}`, { method: 'DELETE' }),
  checkSource: (id: number) => request<Source>(`/sources/${String(id)}/check`, { method: 'POST' }),
  scanStatus: () => request<ScanStatus>('/scans/status'),
  startScan: (sourceIds?: number[]) =>
    request<ScanStatus>('/scans', { method: 'POST', ...json({ source_ids: sourceIds ?? null }) }),
  cancelScan: () => request<ScanStatus>('/scans/cancel', { method: 'POST' }),
  reveal: (locationId: number) =>
    request<{ detail: string }>(`/locations/${String(locationId)}/reveal`, { method: 'POST' }),
}
