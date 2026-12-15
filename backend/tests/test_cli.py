def test_version_matches_pyproject():
    import tomllib
    from pathlib import Path

    import orbis

    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    assert orbis.__version__ == tomllib.loads(pyproject.read_text())["project"]["version"]


def test_update_check_setting(tmp_path):
    import pytest

    from orbis.config import ConfigError, load_settings

    assert load_settings(tmp_path).update_check is True
    (tmp_path / "config.toml").write_text("[updates]\ncheck = false\n", encoding="utf-8")
    assert load_settings(tmp_path).update_check is False
    (tmp_path / "config.toml").write_text('[updates]\ncheck = "no"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match=r"updates\.check"):
        load_settings(tmp_path)
