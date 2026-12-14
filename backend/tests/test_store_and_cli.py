import os
import sqlite3
import sys
import zipfile

import pytest

from orbis.cli import main
from orbis.config import ConfigError, load_settings
from orbis.db import connect, schema_version
from orbis.store import (
    StoreError,
    add_source,
    get_source_by_name,
    list_sources,
    remove_source,
    sync_config_sources,
    update_source,
)
from prisma_fixtures import prisma_name, write_prisma_he5, zip_file


def test_migrations_are_idempotent(tmp_path):
    db = tmp_path / "x.sqlite3"
    c1 = connect(db)
    v = schema_version(c1)
    assert v >= 1
    c1.close()
    c2 = connect(db)
    assert schema_version(c2) == v
    c2.close()


def test_source_crud(conn, tmp_path):
    s = add_source(conn, "PC", str(tmp_path))
    assert s.origin == "user" and s.reachable is None
    with pytest.raises(StoreError, match="already exists"):
        add_source(conn, "PC", str(tmp_path.parent / "elsewhere"))
    with pytest.raises(StoreError, match="absolute"):
        add_source(conn, "Rel", "relative/path")
    with pytest.raises(StoreError, match="empty"):
        add_source(conn, " ", str(tmp_path))
    s2 = update_source(conn, s.id, name="Laptop", watch=True)
    assert s2.name == "Laptop" and s2.watch
    remove_source(conn, s.id)
    assert list_sources(conn) == []


def test_overlapping_sources_are_refused(conn, tmp_path):
    """The same files reached through two sources would each look like a duplicate."""
    nas = tmp_path / "nas"
    add_source(conn, "NAS", str(nas))
    with pytest.raises(StoreError, match="same folder as source 'NAS'"):
        add_source(conn, "Again", str(nas) + os.sep)
    with pytest.raises(StoreError, match="same folder"):
        add_source(conn, "Dots", str(nas / "PRISMA" / ".."))
    with pytest.raises(StoreError, match="inside the folder of source 'NAS'"):
        add_source(conn, "Sub", str(nas / "PRISMA"))
    with pytest.raises(StoreError, match="contains the folder of source 'NAS'"):
        add_source(conn, "Parent", str(tmp_path))
    other = add_source(conn, "NAS2", str(tmp_path / "nas2"))  # a sibling sharing a prefix
    with pytest.raises(StoreError, match="inside"):
        update_source(conn, other.id, root_path=str(nas / "PRISMA"))
    assert update_source(conn, other.id, name="Archive", watch=True).name == "Archive"
    assert [s.name for s in list_sources(conn)] == ["Archive", "NAS"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive letters and UNC paths")
def test_overlap_ignores_case_and_sees_through_mapped_drives(conn, monkeypatch):
    import orbis.store as store

    real = store._mapped_drive_target
    monkeypatch.setattr(
        store,
        "_mapped_drive_target",
        lambda p: "\\\\NASCTO\\dev_unibap" + p[2:] if p[:2].upper() == "S:" else real(p),
    )
    add_source(conn, "NAS", r"\\nascto\DEV_UNIBAP\HYSPEC")
    with pytest.raises(StoreError, match="contains the folder of source 'NAS'"):
        add_source(conn, "Drive", "S:\\")
    with pytest.raises(StoreError, match="same folder"):
        add_source(conn, "Upper", r"\\NASCTO\dev_unibap\hyspec\\")
    add_source(conn, "Other", r"S:\Other")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive letters")
def test_local_drive_letters_are_kept():
    from orbis.store import _mapped_drive_target

    assert _mapped_drive_target("C:\\Data") == "C:\\Data"
    assert _mapped_drive_target(r"\\NAS\share") == r"\\NAS\share"


def test_unc_paths_are_accepted(conn):
    s = add_source(conn, "NAS", r"\\NASCTO\share\PRISMA")
    assert s.root_path.replace("/", "\\").startswith("\\\\NASCTO")


def test_removing_source_deletes_orphan_scenes_but_keeps_shared(conn, cache_dir, tmp_path):
    from orbis.scanner import Scanner

    name = prisma_name("L1")
    he5 = write_prisma_he5(tmp_path / "a" / f"{name}.he5", "L1")
    zip_file(he5, tmp_path / "b" / f"{name}.zip", compression=zipfile.ZIP_STORED)
    only_b = write_prisma_he5(tmp_path / "b" / f"{prisma_name('L2C')}.he5", "L2C")
    scanner = Scanner(conn, cache_dir=cache_dir)
    scanner.scan_source(add_source(conn, "A", str(tmp_path / "a")))
    scanner.scan_source(add_source(conn, "B", str(tmp_path / "b")))
    assert conn.execute("SELECT COUNT(*) FROM scenes").fetchone()[0] == 2

    remove_source(conn, get_source_by_name(conn, "B").id)
    ids = {r[0] for r in conn.execute("SELECT product_id FROM scenes")}
    assert ids == {name}  # shared scene kept, B-only scene removed
    assert only_b.exists()  # files are never touched


def test_config_file_sources_are_synced(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "config.toml").write_text(
        """
[server]
host = "0.0.0.0"
port = 9000

[[sources]]
name = "NAS"
path = '\\\\NASCTO\\share\\PRISMA'

[[sources]]
name = "Local"
path = '{local}'
watch = true
""".replace("{local}", str(tmp_path / "prisma")),
        encoding="utf-8",
    )
    settings = load_settings(data)
    assert settings.host == "0.0.0.0" and settings.port == 9000
    conn = connect(settings.db_path)
    sync_config_sources(conn, settings)
    sync_config_sources(conn, settings)  # idempotent
    sources = {s.name: s for s in list_sources(conn)}
    assert set(sources) == {"NAS", "Local"}
    assert sources["Local"].watch and sources["Local"].origin == "config"
    conn.close()


def test_overlapping_config_source_is_skipped(tmp_path, caplog):
    data = tmp_path / "data"
    data.mkdir()
    top, inner = (tmp_path / "share").as_posix(), (tmp_path / "share" / "PRISMA").as_posix()
    (data / "config.toml").write_text(
        f"[[sources]]\nname = 'Share'\npath = '{top}'\n\n"
        f"[[sources]]\nname = 'Inner'\npath = '{inner}'\n",
        encoding="utf-8",
    )
    settings = load_settings(data)
    conn = connect(settings.db_path)
    sync_config_sources(conn, settings)  # starts anyway
    assert [s.name for s in list_sources(conn)] == ["Share"]
    assert "config source skipped" in caplog.text
    conn.close()


def test_bad_config_raises(tmp_path):
    (tmp_path / "config.toml").write_text("[[sources]]\nname = 'x'\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="missing"):
        load_settings(tmp_path)


def test_data_dir_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBIS_DATA_DIR", str(tmp_path / "env"))
    assert load_settings().data_dir == tmp_path / "env"


def test_cli_end_to_end(tmp_path, capsys):
    data = tmp_path / "data"
    src = tmp_path / "src"
    write_prisma_he5(src / f"{prisma_name('L2C')}.he5", "L2C")
    base = ["--data-dir", str(data), "--log-level", "WARNING"]

    assert main([*base, "sources", "add", "PC", str(src)]) == 0
    assert main([*base, "scan"]) == 0
    out = capsys.readouterr().out
    assert "PC: done" in out and "indexed 1" in out

    assert main([*base, "scan", "--source", "PC"]) == 0
    assert "unchanged 1" in capsys.readouterr().out

    assert main([*base, "scenes"]) == 0
    assert prisma_name("L2C") in capsys.readouterr().out
    assert main([*base, "duplicates"]) == 0
    assert "0 duplicate group(s)" in capsys.readouterr().out
    assert main([*base, "errors"]) == 0
    assert main([*base, "sources", "list"]) == 0
    assert "reachable" in capsys.readouterr().out

    assert main([*base, "scan", "--source", "nope"]) == 1
    assert main([*base, "sources", "remove", "PC"]) == 0
    db = sqlite3.connect(data / "index.sqlite3")
    assert db.execute("SELECT COUNT(*) FROM scenes").fetchone()[0] == 0
    db.close()


def test_cli_scan_without_sources(tmp_path, capsys):
    assert main(["--data-dir", str(tmp_path), "--log-level", "WARNING", "scan"]) == 1
    assert "No sources configured" in capsys.readouterr().out


def test_serve_open_reuses_a_running_server(tmp_path, monkeypatch, capsys):
    import orbis.cli as cli

    opened: list[str] = []
    monkeypatch.setattr(cli, "_is_running", lambda url: True)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    assert main(["--data-dir", str(tmp_path), "serve", "--port", "8123", "--open"]) == 0
    assert opened == ["http://127.0.0.1:8123"]
    assert "already running" in capsys.readouterr().out
