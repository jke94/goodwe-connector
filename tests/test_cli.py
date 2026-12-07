import pytest

from goodwe_connector.cli import read_env_config


def test_read_env_config_loads_credentials_from_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "GOODWE_SYSTEM_ID=station-1\n"
        "GOODWE_ACCOUNT=test-account\n"
        "GOODWE_PASSWORD=test-password\n",
        encoding="utf-8",
    )
    for name in ("GOODWE_SYSTEM_ID", "GOODWE_ACCOUNT", "GOODWE_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    assert read_env_config(env_file) == {
        "system_id": "station-1",
        "account": "test-account",
        "password": "test-password",
    }


def test_read_env_config_reports_missing_required_variables(tmp_path, monkeypatch):
    for name in ("GOODWE_SYSTEM_ID", "GOODWE_ACCOUNT", "GOODWE_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValueError, match="GOODWE_SYSTEM_ID, GOODWE_ACCOUNT, GOODWE_PASSWORD"):
        read_env_config(tmp_path / ".env")
