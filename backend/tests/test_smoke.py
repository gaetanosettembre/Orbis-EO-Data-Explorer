from orbis import APP_NAME, __version__
from orbis.cli import main


def test_package_imports():
    assert APP_NAME
    assert __version__


def test_cli_runs_without_args(capsys):
    assert main([]) == 0
    assert APP_NAME in capsys.readouterr().out


def test_logging_to_file_without_console(tmp_path, monkeypatch):
    import logging

    from orbis.logging_setup import setup_logging

    monkeypatch.setattr("sys.stderr", None)  # e.g. started at login without a window
    log_file = tmp_path / "logs" / "orbis.log"
    setup_logging("INFO", log_file)
    try:
        logging.getLogger("orbis.test").info("hello", extra={"source_id": 3})
        for h in logging.getLogger().handlers:
            h.flush()
        text = log_file.read_text(encoding="utf-8")
        assert "orbis.test: hello source_id=3" in text
    finally:
        monkeypatch.undo()
        setup_logging("INFO")
