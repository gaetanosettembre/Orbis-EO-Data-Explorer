// Types mirroring backend/src/orbis/api/schemas.py.

export type GeometrySource = 'footprint' | 'bbox' | 'none'
export type Reachability = 'any' | 'reachable' | 'unreachable'

export interface Geometry {
  type: 'Polygon' | 'MultiPolygon'
  coordinates: number[][][] | number[][][][]
}

export interface SceneProperties {
  id: number
  product_id: string
  mission: string
  platform: string | null
  product_level: string | null
  processing: string | null
  datetime_start: string | null
  datetime_end: string | null
  cloud_cover: number | null
  geometry_source: GeometrySource
  n_locations: number
  n_reachable: number
  reachable: boolean
  duplicate: boolean
  mixed_containers: boolean
  sources: string[]
}

export interface SceneFeature {
  type: 'Feature'
  id: number
  geometry: Geometry | null
  bbox: [number, number, number, number] | null
  properties: SceneProperties
}

export interface SceneCollection {
  type: 'FeatureCollection'
  numberMatched: number
  features: SceneFeature[]
}

export interface Location {
  id: number
  source_id: number
  source: string
  path: string
  rel_path: string
  container: 'he5' | 'zip' | 'folder'
  size: number
  mtime: number
  index_status: 'ok' | 'error'
  index_message: string | null
  missing: boolean
  source_reachable: boolean
  reachable: boolean
  first_seen_at: string
  last_seen_at: string
}

export interface SceneDetail {
  id: number
  product_id: string
  mission: string
  reader: string
  platform: string | null
  instrument: string | null
  product_level: string | null
  processing: string | null
  datetime_start: string | null
  datetime_end: string | null
  cloud_cover: number | null
  geometry_source: GeometrySource
  geometry: Geometry | null
  bbox: [number, number, number, number] | null
  properties: Record<string, unknown>
  updated_at: string
  quicklook_url: string | null
  /** [lon, lat] of the preview's top-left, top-right, bottom-right, bottom-left corners. */
  quicklook_corners: [number, number][] | null
  locations: Location[]
  duplicate: boolean
  mixed_containers: boolean
  reachable: boolean
}

export interface Source {
  id: number
  name: string
  root_path: string
  enabled: boolean
  watch: boolean
  origin: 'user' | 'config'
  reachable: boolean | null
  last_scan_at: string | null
  n_locations: number
  n_missing: number
  n_errors: number
  n_bytes: number
  allow_delete: boolean
}

export interface Storage {
  files: number
  bytes: number
  by_level: { mission: string; level: string | null; files: number; bytes: number }[]
  duplicates: { products: number; extra_copies: number; reclaimable_bytes: number }
}

export type ScanState = 'running' | 'done' | 'unreachable' | 'failed' | 'cancelled'

export interface ScanProgress {
  source_id: number
  source_name: string
  scan_run_id: number | null
  status: ScanState
  files_seen: number
  candidates: number
  indexed: number
  skipped: number
  missing: number
  errors: number
  current_path: string | null
  message: string | null
  started_at: string
  finished_at: string | null
}

export interface ScanStatus {
  running: boolean
  current: ScanProgress | null
  queued_source_ids: number[]
  recent: ScanProgress[]
}

export interface DuplicateGroup {
  scene_id: number
  product_id: string
  mixed_containers: boolean
  locations: DuplicateCopy[]
}

export interface DuplicateCopy {
  id: number
  path: string
  container: string
  size: number
  source_id: number
  source: string
  missing: boolean
  reachable: boolean
  readable: boolean
  allow_delete: boolean
}

export interface DeletePlan {
  scene_id: number
  product_id: string
  kept_path: string
  items: {
    location_id: number
    path: string
    source_id: number
    source: string
    size: number
    method: 'trash' | 'permanent'
    recycle_folder: string | null
  }[]
  bytes: number
  needs_permanent_confirmation: boolean
}

export interface DeleteResult {
  product_id: string
  kept_path: string
  deleted: number
  bytes: number
  results: { location_id: number; path: string; method: 'trash' | 'permanent' | null; error: string | null }[]
}

export interface Deletion {
  id: number
  deleted_at: string
  source_id: number | null
  source_name: string
  product_id: string
  path: string
  size: number
  method: 'trash' | 'permanent'
  kept_path: string
}

export interface ScanError {
  id: number
  scan_run_id: number | null
  source_id: number | null
  source: string | null
  path: string
  kind: string
  message: string
  created_at: string
}

export interface Facets {
  missions: string[]
  levels: { mission: string; level: string; count: number }[]
  date_min: string | null
  date_max: string | null
  total: number
  unknown_cloud: number
  no_geometry: number
}

export interface Health {
  status: 'ok'
  app: string
  version: string
  schema_version: number
  scenes: number
  client_is_local: boolean
  lan_exposed: boolean
  watch_interval_minutes: number
  update_check: boolean
}

export interface MissingFile {
  id: number
  path: string
  size: number
  last_seen_at: string
  scene_id: number
  product_id: string
  source_id: number
  source: string
  other_copies: number
}

export interface Info {
  app: string
  tagline: string
  version: string
  author: string
  license: string
  repository: string
  update_check: boolean
  changelog: string | null
  contributors: string | null
  notice: string | null
  system: {
    data_dir: string
    index_file: string
    index_bytes: number
    quicklook_bytes: number
    log_file: string
    config_file: string | null
    schema_version: number
    sources: number
    scenes: number
    files: number
    python: string
    platform: string
  }
}

export interface Timeline {
  months: { month: string; counts: Record<string, number> }[]
  undated: number
}

export interface Filters {
  missions: string[]
  levels: string[]
  dateFrom: string // yyyy-mm-dd or ''
  dateTo: string
  cloudMin: number
  cloudMax: number
  includeUnknownCloud: boolean
  sourceIds: number[]
  reachability: Reachability
  q: string
}

export const DEFAULT_FILTERS: Filters = {
  missions: [],
  levels: [],
  dateFrom: '',
  dateTo: '',
  cloudMin: 0,
  cloudMax: 100,
  includeUnknownCloud: true,
  sourceIds: [],
  reachability: 'any',
  q: '',
}
