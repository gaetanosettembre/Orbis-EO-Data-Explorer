"""API routes under /api."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from orbis import __version__, about, deletion, queries
from orbis.api.deps import Conn, Filters, Scans, client_is_local, is_loopback
from orbis.api.schemas import (
    DeleteOut,
    DeleteRequest,
    DeletionOut,
    DuplicateGroup,
    FacetsOut,
    ForgetRequest,
    ForgetResult,
    HealthOut,
    InfoOut,
    Message,
    MissingFileOut,
    PlanOut,
    ScanErrorOut,
    ScanRequest,
    ScanRunOut,
    ScanStatusOut,
    SceneCollection,
    SceneDetail,
    SceneFeature,
    SourceIn,
    SourceOut,
    SourcePatch,
    StorageOut,
    TimelineOut,
)
from orbis.branding import APP_NAME
from orbis.db import schema_version
from orbis.reveal import RevealError, reveal_in_file_manager
from orbis.scan_manager import ScanManager
from orbis.store import (
    NotFoundError,
    StoreError,
    add_source,
    duplicate_groups,
    forget_missing,
    get_source,
    missing_files,
    prune_quicklooks,
    remove_source,
    set_source_reachable,
    update_source,
)

router = APIRouter(prefix="/api")
NOT_FOUND = {404: {"model": Message}}


def _source_out(conn, source_id: int) -> dict:
    for s in queries.sources_with_stats(conn):
        if s["id"] == source_id:
            return s
    raise HTTPException(404, f"no source with id {source_id}")


# -- system --------------------------------------------------------------------------------


@router.get("/health", response_model=HealthOut, tags=["system"])
def health(request: Request, conn: Conn) -> dict:
    """Liveness plus a few facts the UI needs (e.g. whether 'Open folder' can work)."""
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": __version__,
        "schema_version": schema_version(conn),
        "scenes": conn.execute("SELECT COUNT(*) FROM scenes").fetchone()[0],
        "client_is_local": client_is_local(request),
        "lan_exposed": not is_loopback(request.app.state.settings.host),
        "watch_interval_minutes": request.app.state.settings.watch_interval_minutes,
        "update_check": request.app.state.settings.update_check,
    }


@router.get("/info", response_model=InfoOut, tags=["system"])
def info(request: Request, conn: Conn) -> dict:
    """Version, licence, changelog, contributors and where Orbis keeps its files."""
    return about.info(conn, request.app.state.settings)


@router.get("/facets", response_model=FacetsOut, tags=["scenes"])
def facets(conn: Conn) -> dict:
    """Missions, levels and date span present in the index (to populate filters)."""
    return queries.facets(conn)


# -- sources -------------------------------------------------------------------------------


@router.get("/sources", response_model=list[SourceOut], tags=["sources"])
def list_sources(conn: Conn) -> list[dict]:
    return queries.sources_with_stats(conn)


@router.post(
    "/sources",
    response_model=SourceOut,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": Message}},
    tags=["sources"],
)
def create_source(body: SourceIn, conn: Conn) -> dict:
    """Add a folder to index (local path or UNC). Nothing is scanned until you ask."""
    try:
        src = add_source(conn, body.name, body.root_path, watch=body.watch, enabled=body.enabled)
    except StoreError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _source_out(conn, src.id)


@router.patch(
    "/sources/{source_id}",
    response_model=SourceOut,
    responses={**NOT_FOUND, 400: {"model": Message}},
    tags=["sources"],
)
def patch_source(source_id: int, body: SourcePatch, conn: Conn) -> dict:
    try:
        update_source(conn, source_id, **body.model_dump(exclude_unset=True))
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except StoreError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _source_out(conn, source_id)


@router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND,
    tags=["sources"],
)
def delete_source(source_id: int, conn: Conn) -> Response:
    """Remove a source from the index. Files on disk are never touched."""
    try:
        remove_source(conn, source_id)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sources/{source_id}/check", response_model=SourceOut, responses=NOT_FOUND, tags=["sources"]
)
def check_source(source_id: int, conn: Conn) -> dict:
    """Check now whether the source root is reachable (e.g. NAS online)."""
    try:
        src = get_source(conn, source_id)
    except NotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    try:
        reachable = Path(src.root_path).is_dir()
    except OSError:
        reachable = False
    with conn:
        set_source_reachable(conn, source_id, reachable)
    return _source_out(conn, source_id)


# -- scans ---------------------------------------------------------------------------------


@router.post(
    "/scans",
    response_model=ScanStatusOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses=NOT_FOUND,
    tags=["scans"],
)
def start_scan(scans: Scans, conn: Conn, body: ScanRequest | None = None) -> dict:
    """Queue an incremental scan of some or all sources. Poll GET /api/scans/status."""
    ids = body.source_ids if body else None
    for sid in ids or []:
        try:
            get_source(conn, sid)
        except NotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
    return scans.enqueue(ids)


@router.get("/scans/status", response_model=ScanStatusOut, tags=["scans"])
def scan_status(scans: Scans) -> dict:
    """Live progress of the running scan, the queue and recently finished scans."""
    return scans.status()


@router.post("/scans/cancel", response_model=ScanStatusOut, tags=["scans"])
def cancel_scan(scans: Scans) -> dict:
    """Stop the running scan after the current file and clear the queue."""
    return scans.cancel()


@router.get("/scans/runs", response_model=list[ScanRunOut], tags=["scans"])
def scan_runs(conn: Conn, limit: Annotated[int, Query(ge=1, le=500)] = 20) -> list[dict]:
    """History of scan runs, newest first."""
    return queries.scan_runs(conn, limit)


# -- scenes --------------------------------------------------------------------------------


@router.get("/scenes", response_model=SceneCollection, tags=["scenes"])
def search_scenes(conn: Conn, filters: Filters) -> dict:
    """Scenes matching all filters, as a GeoJSON FeatureCollection.

    Scenes without geometry are included with ``geometry: null`` so lists stay complete.
    """
    features = queries.search_scenes(conn, filters)
    return {"type": "FeatureCollection", "numberMatched": len(features), "features": features}


@router.get("/scenes/timeline", response_model=TimelineOut, tags=["scenes"])
def scenes_timeline(conn: Conn, filters: Filters) -> dict:
    """Scenes per month and level. Applies every filter except ``date_from``/``date_to``."""
    return queries.timeline(conn, filters)


@router.get("/scenes/at", response_model=list[SceneFeature], tags=["scenes"])
def scenes_at(
    conn: Conn,
    filters: Filters,
    lon: Annotated[float, Query(ge=-540, le=540)],
    lat: Annotated[float, Query(ge=-90, le=90)],
) -> list[dict]:
    """All scenes (matching the filters) whose footprint contains the clicked point."""
    return queries.scenes_at_point(conn, lon, lat, filters)


@router.get("/scenes/{scene_id}", response_model=SceneDetail, responses=NOT_FOUND, tags=["scenes"])
def scene_detail(scene_id: int, conn: Conn) -> dict:
    detail = queries.scene_detail(conn, scene_id)
    if detail is None:
        raise HTTPException(404, f"no scene with id {scene_id}")
    return detail


@router.get(
    "/scenes/{scene_id}/quicklook",
    response_class=FileResponse,
    responses={**NOT_FOUND, 200: {"content": {"image/png": {}}}},
    tags=["scenes"],
)
def scene_quicklook(scene_id: int, request: Request, conn: Conn) -> FileResponse:
    """The scene's RGB preview, from the app's data directory."""
    name = queries.quicklook_file(conn, scene_id)
    folder: Path = request.app.state.settings.quicklook_dir
    path = folder / name if name else None
    if path is None or path.parent != folder or not path.is_file():
        raise HTTPException(404, f"no quicklook for scene {scene_id}")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


@router.get("/storage", response_model=StorageOut, tags=["scenes"])
def storage(conn: Conn) -> dict:
    """Space taken per mission and level, and what extra copies of products cost."""
    return queries.storage(conn)


@router.get("/duplicates", response_model=list[DuplicateGroup], tags=["scenes"])
def duplicates(conn: Conn) -> list[dict]:
    """Scenes stored in more than one location; ``mixed_containers`` flags .he5 + .zip."""
    return duplicate_groups(conn)


@router.post(
    "/locations/{location_id}/reveal",
    response_model=Message,
    responses={**NOT_FOUND, 403: {"model": Message}, 409: {"model": Message}},
    tags=["scenes"],
)
def reveal_location(location_id: int, request: Request, conn: Conn) -> dict:
    """Open the containing folder on the server machine. Only for local browsers."""
    if not client_is_local(request):
        raise HTTPException(
            403,
            "Open folder only works when the browser runs on the same machine as the server.",
        )
    path = queries.location_path(conn, location_id)
    if path is None:
        raise HTTPException(404, f"no location with id {location_id}")
    try:
        reveal_in_file_manager(path)
    except RevealError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"detail": "opened"}


# -- deleting duplicate copies (the one write into data folders; see orbis/deletion.py) -----


def _deletion_guard(request: Request, scans: ScanManager) -> None:
    if not client_is_local(request):
        raise HTTPException(
            403, "Copies can only be deleted from a browser on the computer Orbis runs on."
        )
    if scans.status()["running"]:
        raise HTTPException(409, "A scan is running. Wait for it to finish, then try again.")


@router.post(
    "/duplicates/plan",
    response_model=PlanOut,
    responses={403: {"model": Message}, 409: {"model": Message}},
    tags=["duplicates"],
)
def plan_deletion(body: DeleteRequest, request: Request, conn: Conn, scans: Scans) -> dict:
    """Check a deletion without doing it: what would go to the Trash, what is permanent."""
    _deletion_guard(request, scans)
    try:
        return deletion.plan(conn, body.keep, body.delete).as_dict()
    except deletion.DeletionRefused as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post(
    "/duplicates/delete",
    response_model=DeleteOut,
    responses={403: {"model": Message}, 409: {"model": Message}},
    tags=["duplicates"],
)
def delete_duplicates(body: DeleteRequest, request: Request, conn: Conn, scans: Scans) -> dict:
    """Delete the chosen copies of one product, keeping `keep`. Every condition is checked
    again right before each file; per-file results say what happened."""
    _deletion_guard(request, scans)
    try:
        return deletion.execute(
            conn, body.keep, body.delete, confirm_permanent=body.confirm_permanent
        )
    except deletion.DeletionRefused as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/deletions", response_model=list[DeletionOut], tags=["duplicates"])
def deletions(conn: Conn, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[dict]:
    """Files Orbis deleted, newest first."""
    return deletion.recent_deletions(conn, limit)


# -- errors --------------------------------------------------------------------------------


@router.get("/errors", response_model=list[ScanErrorOut], tags=["errors"])
def list_errors(
    conn: Conn,
    source_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    """Per-file error log (corrupt files, unreadable zips, unlistable folders), newest first."""
    return queries.scan_errors(conn, source_id, limit, offset)


@router.get("/missing", response_model=list[MissingFileOut], tags=["errors"])
def missing(conn: Conn) -> list[dict]:
    """Indexed files the last scan of their source did not find (moved or deleted).

    Files on a source that could not be reached are never listed: an offline NAS is not
    the same as deleted files.
    """
    return missing_files(conn)


@router.post("/missing/forget", response_model=ForgetResult, tags=["errors"])
def forget(request: Request, conn: Conn, body: ForgetRequest) -> dict:
    """Remove missing files from the index (only the index: nothing on disk is touched)."""
    files, scenes = forget_missing(conn, body.location_ids)
    prune_quicklooks(conn, request.app.state.settings.quicklook_dir)
    return {"files": files, "scenes": scenes}


@router.delete("/errors", status_code=status.HTTP_204_NO_CONTENT, tags=["errors"])
def clear_errors(conn: Conn, source_id: int | None = None) -> Response:
    """Clear the error log (optionally for one source). Index entries are unaffected."""
    with conn:
        if source_id is None:
            conn.execute("DELETE FROM scan_errors")
        else:
            conn.execute("DELETE FROM scan_errors WHERE source_id = ?", (source_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
