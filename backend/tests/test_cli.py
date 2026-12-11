def test_version_matches_pyproject():
    import tomllib
    from pathlib import Path

    import orbis

    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    assert orbis.__version__ == tomllib.loads(pyproject.read_text())["project"]["version"]
