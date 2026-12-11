from orbis import APP_NAME, __version__
from orbis.cli import main


def test_package_imports():
    assert APP_NAME
    assert __version__


def test_cli_runs_without_args(capsys):
    assert main([]) == 0
    assert APP_NAME in capsys.readouterr().out
