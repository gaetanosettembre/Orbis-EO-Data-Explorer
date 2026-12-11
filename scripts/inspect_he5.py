"""Dump the internal structure of an HDF5 / HDF-EOS5 file (groups, datasets, attributes).

Only metadata is read: dataset shapes and dtypes, never dataset values. Attribute values
are printed (large array attributes are truncated). The file is opened read-only.

Usage:
    uv run python scripts/inspect_he5.py FILE [FILE ...] [--json OUT_DIR] [--max-attr-items N]

FILE may be a .he5/.h5 file or a .zip archive; for a zip, every .he5 member is inspected
through a file-like object, without extracting anything to disk.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import h5py
import numpy as np


def _to_jsonable(value: Any, max_items: int) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        flat = value.ravel()
        items = [_to_jsonable(v, max_items) for v in flat[:max_items]]
        if value.size > max_items:
            return {
                "shape": list(value.shape),
                "dtype": str(value.dtype),
                "first_items": items,
                "truncated": True,
            }
        if value.ndim == 0:
            return items[0] if items else None
        if value.size == 1:
            return items[0]
        return items
    if isinstance(value, np.generic):
        return value.item()
    return value


def _attrs(obj: h5py.HLObject, max_items: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in obj.attrs:
        try:
            out[key] = _to_jsonable(obj.attrs[key], max_items)
        except Exception as exc:  # unreadable attribute types happen in some HDF-EOS files
            out[key] = f"<unreadable: {exc}>"
    return out


def inspect_h5(h5: h5py.File, max_items: int) -> dict[str, Any]:
    tree: dict[str, Any] = {"/": {"type": "group", "attrs": _attrs(h5, max_items)}}

    def visit(name: str, obj: h5py.HLObject) -> None:
        entry: dict[str, Any]
        if isinstance(obj, h5py.Dataset):
            entry = {
                "type": "dataset",
                "shape": list(obj.shape),
                "dtype": str(obj.dtype),
                "chunks": list(obj.chunks) if obj.chunks else None,
                "compression": obj.compression,
            }
        else:
            entry = {"type": "group"}
        attrs = _attrs(obj, max_items)
        if attrs:
            entry["attrs"] = attrs
        tree["/" + name] = entry

    h5.visititems(visit)
    return tree


def render_text(tree: dict[str, Any]) -> str:
    lines: list[str] = []
    for path, entry in tree.items():
        depth = 0 if path == "/" else path.count("/")
        indent = "  " * depth
        if entry["type"] == "dataset":
            lines.append(f"{indent}{path}  [dataset] shape={entry['shape']} dtype={entry['dtype']}")
        else:
            lines.append(f"{indent}{path}  [group]")
        for key, value in entry.get("attrs", {}).items():
            lines.append(f"{indent}  @{key} = {json.dumps(value, default=str)[:300]}")
    return "\n".join(lines)


def inspect_path(path: Path, max_items: int) -> dict[str, dict[str, Any]]:
    """Return {label: tree} for a file (one entry) or a zip (one entry per .he5 member)."""
    results: dict[str, dict[str, Any]] = {}
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.filename.lower().endswith((".he5", ".h5")):
                    with zf.open(info) as member, h5py.File(member, "r") as h5:
                        results[f"{path.name}!{info.filename}"] = inspect_h5(h5, max_items)
    else:
        with h5py.File(path, "r") as h5:
            results[path.name] = inspect_h5(h5, max_items)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--json", type=Path, dest="json_dir", help="write one JSON per file here")
    parser.add_argument("--max-attr-items", type=int, default=20)
    args = parser.parse_args(argv)

    status = 0
    for path in args.files:
        try:
            results = inspect_path(path, args.max_attr_items)
        except Exception as exc:
            print(f"!! {path}: {exc}", file=sys.stderr)
            status = 1
            continue
        for label, tree in results.items():
            print(f"===== {label} =====")
            print(render_text(tree))
            print()
            if args.json_dir:
                args.json_dir.mkdir(parents=True, exist_ok=True)
                out = args.json_dir / (label.replace("!", "__").replace("/", "_") + ".json")
                out.write_text(json.dumps(tree, indent=2, default=str), encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
