"""Command-line entry point: ``orbis scan``, ``orbis sources ...``, ``orbis serve``."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from orbis import __version__
from orbis.branding import APP_NAME, APP_SLUG
from orbis.config import ConfigError, Settings, load_settings
from orbis.db import connect
from orbis.logging_setup import setup_logging
from orbis.scanner import Scanner, ScanProgress
from orbis.store import (
    StoreError,
    add_source,
    duplicate_groups,
    get_source_by_name,
    list_sources,
    remove_source,
    sync_config_sources,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=APP_SLUG, description=f"{APP_NAME} command line")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--data-dir", type=Path, help="app data directory (index, cache, config)")
    parser.add_argument("--config", type=Path, help="path to config.toml")
    parser.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="incrementally index all (or one) sources")
    scan.add_argument("--source", help="name of the source to scan (default: all enabled)")

    sources = sub.add_parser("sources", help="manage sources")
    ssub = sources.add_subparsers(dest="sources_command")
    ssub.add_parser("list", help="list configured sources")
    add = ssub.add_parser("add", help="add a source folder (local path or UNC)")
    add.add_argument("name")
    add.add_argument("path")
    add.add_argument("--watch", action="store_true", help="enable the folder watcher")
    rm = ssub.add_parser("remove", help="remove a source from the index (files are untouched)")
    rm.add_argument("name")

    scenes = sub.add_parser("scenes", help="list indexed scenes")
    scenes.add_argument("--limit", type=int, default=0, help="0 = all")
    sub.add_parser("duplicates", help="list scenes stored in more than one location")
    errors = sub.add_parser("errors", help="show the per-file error log")
    errors.add_argument("--limit", type=int, default=50)

    serve = sub.add_parser("serve", help="run the web app")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument(
        "--open",
        action="store_true",
        help="open the browser once the server is ready (or right away if it already runs)",
    )
    return parser


def _open(settings: Settings) -> sqlite3.Connection:
    conn = connect(settings.db_path)
    sync_config_sources(conn, settings)
    return conn


def _print_progress(p: ScanProgress) -> None:
    line = (
        f"\r[{p.source_name}] {p.status}: seen {p.files_seen}, candidates {p.candidates}, "
        f"indexed {p.indexed}, unchanged {p.skipped}, errors {p.errors}"
    )
    print(line.ljust(100), end="", file=sys.stderr, flush=True)


def cmd_scan(settings: Settings, args: argparse.Namespace) -> int:
    conn = _open(settings)
    scanner = Scanner(
        conn,
        cache_dir=settings.cache_dir,
        on_progress=_print_progress,
        quicklook_dir=settings.quicklook_dir,
    )
    if args.source:
        results = [scanner.scan_source(get_source_by_name(conn, args.source))]
    else:
        results = scanner.scan_all()
        if not results:
            print("No sources configured. Add one with: orbis sources add NAME PATH")
            return 1
    print(file=sys.stderr)
    for r in results:
        print(
            f"{r.source_name}: {r.status} | seen {r.files_seen} | indexed {r.indexed} | "
            f"unchanged {r.skipped} | missing {r.missing} | errors {r.errors}"
            + (f" | {r.message}" if r.message else "")
        )
    return 0 if all(r.status == "done" for r in results) else 2


def cmd_sources(settings: Settings, args: argparse.Namespace) -> int:
    conn = _open(settings)
    if args.sources_command == "add":
        src = add_source(conn, args.name, args.path, watch=args.watch)
        print(f"Added source {src.name!r} -> {src.root_path}")
    elif args.sources_command == "remove":
        remove_source(conn, get_source_by_name(conn, args.name).id)
        print(f"Removed source {args.name!r} from the index (no files were touched)")
    else:
        rows = list_sources(conn)
        if not rows:
            print("No sources configured.")
        for s in rows:
            reach = {None: "unknown", True: "reachable", False: "NOT reachable"}[s.reachable]
            print(f"{s.name:<20} {reach:<14} watch={'on' if s.watch else 'off'}  {s.root_path}")
    return 0


def cmd_scenes(settings: Settings, args: argparse.Namespace) -> int:
    conn = _open(settings)
    sql = (
        "SELECT s.product_id, s.product_level, s.datetime_start, s.cloud_cover, s.geometry_source,"
        " COUNT(l.id) AS n_loc, SUM(l.missing) AS n_missing FROM scenes s"
        " LEFT JOIN locations l ON l.scene_id = s.id GROUP BY s.id ORDER BY s.datetime_start"
    )
    rows = conn.execute(sql + (f" LIMIT {int(args.limit)}" if args.limit else "")).fetchall()
    for r in rows:
        cc = "  n/a" if r["cloud_cover"] is None else f"{r['cloud_cover']:5.1f}"
        print(
            f"{r['product_id']:<52} {r['product_level'] or '?':<4} {(r['datetime_start'] or '')[:19]:<19}"
            f" cc={cc} geom={r['geometry_source']:<9} locations={r['n_loc']}"
            + (f" (missing {r['n_missing']})" if r["n_missing"] else "")
        )
    print(f"{len(rows)} scene(s)")
    return 0


def cmd_duplicates(settings: Settings, _args: argparse.Namespace) -> int:
    groups = duplicate_groups(_open(settings))
    for g in groups:
        flag = "  [same stem, different extension]" if g["mixed_containers"] else ""
        print(f"{g['product_id']}{flag}")
        for loc in g["locations"]:
            state = "" if loc["reachable"] else "  (not reachable)"
            print(f"    {loc['source']:<12} {loc['container']:<4} {loc['path']}{state}")
    print(f"{len(groups)} duplicate group(s)")
    return 0


def cmd_errors(settings: Settings, args: argparse.Namespace) -> int:
    rows = (
        _open(settings)
        .execute(
            "SELECT e.created_at, e.kind, e.path, e.message, s.name AS source FROM scan_errors e"
            " LEFT JOIN sources s ON s.id = e.source_id ORDER BY e.id DESC LIMIT ?",
            (args.limit,),
        )
        .fetchall()
    )
    for r in rows:
        print(f"{r['created_at']} [{r['source']}] {r['kind']}: {r['path']}\n    {r['message']}")
    print(f"{len(rows)} error(s) shown")
    return 0


def cmd_serve(settings: Settings, args: argparse.Namespace) -> int:
    import uvicorn

    from orbis.api.app import create_app
    from orbis.api.deps import is_loopback

    settings = replace(settings, host=args.host or settings.host, port=args.port or settings.port)
    if not is_loopback(settings.host):
        print(
            f"WARNING: listening on {settings.host}. Anyone on the network can open {APP_NAME} "
            "without authentication (read-only, but they can see paths, add sources and scan).",
            file=sys.stderr,
        )
    url = f"http://{_display_host(settings.host)}:{settings.port}"
    if args.open:
        if _is_running(url):
            print(f"{APP_NAME} is already running at {url}; opening it.")
            webbrowser.open(url)
            return 0
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    print(f"{APP_NAME} on {url}  (Ctrl+C to stop)")
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)
    return 0


def _display_host(host: str) -> str:
    return "127.0.0.1" if host in ("0.0.0.0", "::") else host


def _is_running(url: str) -> bool:
    """True when an Orbis server already answers at url."""
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=1) as resp:
            return json.load(resp).get("app") == APP_NAME
    except (OSError, ValueError):
        return False


def _open_when_ready(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _is_running(url):
            webbrowser.open(url)
            return
        time.sleep(0.3)


COMMANDS = {
    "scan": cmd_scan,
    "sources": cmd_sources,
    "scenes": cmd_scenes,
    "duplicates": cmd_duplicates,
    "errors": cmd_errors,
    "serve": cmd_serve,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    setup_logging(args.log_level)
    try:
        settings = load_settings(args.data_dir, args.config)
        if args.command == "serve":  # long-running: keep a log file for troubleshooting
            setup_logging(args.log_level, settings.log_dir / f"{APP_SLUG}.log")
        return COMMANDS[args.command](settings, args)
    except (ConfigError, StoreError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
