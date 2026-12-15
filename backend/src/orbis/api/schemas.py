"""Pydantic models documenting the API (OpenAPI at /api/docs)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceIn(BaseModel):
    name: str = Field(min_length=1, examples=["NAS"])
    root_path: str = Field(min_length=1, examples=[r"\\NASCTO\share\PRISMA"])
    watch: bool = False
    enabled: bool = True


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    root_path: str | None = Field(default=None, min_length=1)
    watch: bool | None = None
    enabled: bool | None = None
    allow_delete: bool | None = Field(
        default=None, description="Allow deleting duplicate copies found in this source"
    )


class SourceOut(BaseModel):
    id: int
    name: str
    root_path: str
    enabled: bool
    watch: bool
    origin: Literal["user", "config"]
    reachable: bool | None
    last_scan_at: str | None
    n_locations: int = 0
    n_missing: int = 0
    n_errors: int = 0
    n_bytes: int = Field(default=0, description="Size of the files found at the last scan")
    allow_delete: bool = Field(
        default=False, description="Whether duplicate copies in this source may be deleted"
    )


class ScanRequest(BaseModel):
    source_ids: list[int] | None = Field(
        default=None, description="Sources to scan; omit to scan all enabled sources"
    )


class ScanProgressOut(BaseModel):
    source_id: int
    source_name: str
    scan_run_id: int | None
    status: Literal["running", "done", "unreachable", "failed", "cancelled"]
    files_seen: int
    candidates: int
    indexed: int
    skipped: int
    missing: int
    errors: int
    current_path: str | None
    message: str | None
    started_at: str
    finished_at: str | None


class ScanStatusOut(BaseModel):
    running: bool
    current: ScanProgressOut | None
    queued_source_ids: list[int]
    recent: list[ScanProgressOut]


class ScanRunOut(BaseModel):
    id: int
    source_id: int | None
    source: str | None
    started_at: str
    finished_at: str | None
    status: str
    files_seen: int
    candidates: int
    indexed: int
    skipped: int
    missing: int
    errors: int
    message: str | None


class SceneProperties(BaseModel):
    id: int
    product_id: str
    mission: str
    platform: str | None
    product_level: str | None
    processing: str | None
    datetime_start: str | None
    datetime_end: str | None
    cloud_cover: float | None
    geometry_source: Literal["footprint", "bbox", "none"]
    n_locations: int
    n_reachable: int
    reachable: bool
    duplicate: bool
    mixed_containers: bool = Field(description="Same stem stored with different extensions")
    sources: list[str]


class SceneFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: int
    geometry: dict[str, Any] | None
    bbox: list[float] | None
    properties: SceneProperties


class SceneCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    numberMatched: int = Field(description="Number of scenes matching the filters")
    features: list[SceneFeature]


class LocationOut(BaseModel):
    id: int
    source_id: int
    source: str
    path: str
    rel_path: str
    container: Literal["he5", "zip"]
    size: int
    mtime: float
    index_status: Literal["ok", "error"]
    index_message: str | None
    missing: bool
    source_reachable: bool
    reachable: bool
    first_seen_at: str
    last_seen_at: str


class TimelineMonth(BaseModel):
    month: str = Field(description="YYYY-MM (UTC, acquisition start)")
    counts: dict[str, int] = Field(description="Scenes per product level ('unknown' if none)")


class TimelineOut(BaseModel):
    months: list[TimelineMonth] = Field(description="Months with at least one scene, in order")
    undated: int = Field(description="Matching scenes without an acquisition date")


class SceneDetail(BaseModel):
    id: int
    product_id: str
    mission: str
    reader: str
    platform: str | None
    instrument: str | None
    product_level: str | None
    processing: str | None
    datetime_start: str | None
    datetime_end: str | None
    cloud_cover: float | None
    geometry_source: Literal["footprint", "bbox", "none"]
    geometry: dict[str, Any] | None
    bbox: list[float] | None
    properties: dict[str, Any]
    updated_at: str
    quicklook_url: str | None = Field(description="RGB preview (PNG), when one exists")
    quicklook_corners: list[list[float]] | None = Field(
        description="[lon, lat] of the preview's top-left, top-right, bottom-right and "
        "bottom-left corners, to place it on a map"
    )
    locations: list[LocationOut]
    duplicate: bool
    mixed_containers: bool
    reachable: bool


class DuplicateLocation(BaseModel):
    id: int = Field(description="Location id")
    path: str
    container: str
    size: int
    source_id: int
    source: str
    missing: bool
    reachable: bool
    readable: bool = Field(description="The file was read successfully when indexed")
    allow_delete: bool = Field(description="Its source allows deleting duplicate copies")


class DuplicateGroup(BaseModel):
    scene_id: int
    product_id: str
    mixed_containers: bool
    locations: list[DuplicateLocation]


class DeleteRequest(BaseModel):
    keep: int = Field(description="Location id of the copy to keep")
    delete: list[int] = Field(min_length=1, description="Location ids of the copies to delete")
    confirm_permanent: bool = Field(
        default=False, description="Required when a copy is on a network share (no Trash)"
    )


class PlanItemOut(BaseModel):
    location_id: int
    path: str
    source_id: int
    source: str
    size: int
    method: Literal["trash", "permanent"]
    recycle_folder: str | None = Field(description="A network recycle bin found on the share")


class PlanOut(BaseModel):
    scene_id: int
    product_id: str
    kept_path: str
    items: list[PlanItemOut]
    bytes: int
    needs_permanent_confirmation: bool


class DeleteItemResult(BaseModel):
    location_id: int
    path: str
    method: Literal["trash", "permanent"] | None = None
    error: str | None = None


class DeleteOut(BaseModel):
    product_id: str
    kept_path: str
    deleted: int
    bytes: int
    results: list[DeleteItemResult]


class DeletionOut(BaseModel):
    id: int
    deleted_at: str
    source_id: int | None
    source_name: str
    product_id: str
    path: str
    size: int
    method: Literal["trash", "permanent"]
    kept_path: str


class ScanErrorOut(BaseModel):
    id: int
    scan_run_id: int | None
    source_id: int | None
    source: str | None
    path: str
    kind: str
    message: str
    created_at: str


class LevelFacet(BaseModel):
    mission: str
    level: str
    count: int


class FacetsOut(BaseModel):
    missions: list[str]
    levels: list[LevelFacet]
    date_min: str | None
    date_max: str | None
    total: int
    unknown_cloud: int
    no_geometry: int


class SystemInfo(BaseModel):
    data_dir: str
    index_file: str
    index_bytes: int
    quicklook_bytes: int
    log_file: str
    config_file: str | None
    schema_version: int
    sources: int
    scenes: int
    files: int
    python: str
    platform: str


class InfoOut(BaseModel):
    app: str
    tagline: str
    version: str
    author: str
    license: str
    repository: str
    update_check: bool = Field(description="Whether the UI may ask GitHub for newer releases")
    changelog: str | None = Field(description="CHANGELOG.md (Markdown), if shipped")
    contributors: str | None = Field(description="CONTRIBUTORS.md (Markdown), if shipped")
    notice: str | None = Field(description="The NOTICE file, if shipped")
    system: SystemInfo


class MissingFileOut(BaseModel):
    id: int = Field(description="Location id")
    path: str
    size: int
    last_seen_at: str = Field(description="When a scan last found the file")
    scene_id: int
    product_id: str
    source_id: int
    source: str
    other_copies: int = Field(description="Copies of the same product still present")


class ForgetRequest(BaseModel):
    location_ids: list[int] | None = Field(
        default=None, description="Missing files to forget; omit to forget all of them"
    )


class ForgetResult(BaseModel):
    files: int = Field(description="Files removed from the index")
    scenes: int = Field(description="Scenes removed because no file of theirs is left")


class StorageLevel(BaseModel):
    mission: str
    level: str | None
    files: int
    bytes: int


class StorageDuplicates(BaseModel):
    products: int = Field(description="Products with more than one copy present")
    extra_copies: int
    reclaimable_bytes: int = Field(
        description="Space freed by keeping only the largest copy of each product"
    )


class StorageOut(BaseModel):
    files: int
    bytes: int
    by_level: list[StorageLevel]
    duplicates: StorageDuplicates


class HealthOut(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    schema_version: int
    scenes: int
    client_is_local: bool = Field(
        description="True when the browser runs on the server machine ('Open folder' works)"
    )
    lan_exposed: bool = Field(description="True when the server listens beyond localhost")
    watch_interval_minutes: float = Field(
        description="How often sources marked 'watch' are rescanned; 0 means never"
    )
    update_check: bool = Field(description="Whether the UI may ask GitHub for newer releases")


class Message(BaseModel):
    detail: str
