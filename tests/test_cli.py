import argparse
import json
import logging

import pytest

from goodwe_connector.cli import (
    STRATEGY_REGISTRY,
    log_cli_parameters,
    parse_args,
    read_env_config,
)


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


def test_cli_registers_hourly_grid_export_strategy(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "sample.py",
            "power_station_grid_export_per_hour_to_csv",
            "--date",
            "2024-01-01",
            "--file_name",
            "grid-export.csv",
            "--time_zone",
            "PC",
            "--export_sign",
            "negative",
        ],
    )

    args = parse_args()

    assert args.strategy == "power_station_grid_export_per_hour_to_csv"
    assert args.date == "2024-01-01"
    assert args.file_name == "grid-export.csv"
    assert args.time_zone == "PC"
    assert args.export_sign == "negative"
    assert args.strategy in STRATEGY_REGISTRY


def test_cli_registers_hourly_grid_export_range_strategy(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "sample.py",
            "power_station_grid_export_per_hour_by_range_of_days_to_csv",
            "--start_date",
            "2026-11-01",
            "--end_date",
            "2026-11-30",
            "--file_name",
            "2026-11-30-grid-export.csv",
            "--time_zone",
            "LOCAL_STATION",
        ],
    )

    args = parse_args()

    assert args.strategy == "power_station_grid_export_per_hour_by_range_of_days_to_csv"
    assert args.start_date == "2026-11-01"
    assert args.end_date == "2026-11-30"
    assert args.file_name == "2026-11-30-grid-export.csv"
    assert args.time_zone == "LOCAL_STATION"
    assert args.strategy in STRATEGY_REGISTRY


def test_cli_requires_dates_and_file_name_for_hourly_grid_export_range(monkeypatch, capsys):
    monkeypatch.setattr(
        "sys.argv",
        [
            "sample.py",
            "power_station_grid_export_per_hour_by_range_of_days_to_csv",
            "--time_zone",
            "PC",
        ],
    )

    with pytest.raises(SystemExit) as error:
        parse_args()

    assert error.value.code == 2
    assert "--start_date, --end_date, --file_name required" in capsys.readouterr().err


def test_cli_requires_time_zone_mode_for_hourly_grid_export(monkeypatch, capsys):
    monkeypatch.setattr(
        "sys.argv",
        [
            "sample.py",
            "power_station_grid_export_per_hour_to_csv",
            "--date",
            "2024-01-01",
            "--file_name",
            "grid-export.csv",
        ],
    )

    with pytest.raises(SystemExit) as error:
        parse_args()

    assert error.value.code == 2
    assert "--time_zone is required" in capsys.readouterr().err


def test_cli_rejects_numeric_time_zone(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "sample.py",
            "power_station_grid_export_per_hour_to_csv",
            "--date",
            "2024-01-01",
            "--file_name",
            "grid-export.csv",
            "--time_zone",
            "1",
        ],
    )

    with pytest.raises(SystemExit):
        parse_args()


def test_log_cli_parameters_logs_input_and_output(caplog):
    args = argparse.Namespace(
        strategy="power_generation_per_day",
        date="2024-01-01",
        file_name=None,
    )
    data = {"2024-01-01": 12.5}

    with caplog.at_level(logging.INFO):
        log_cli_parameters(args, data)

    assert "CLI input parameters:" in caplog.text
    assert '"strategy": "power_generation_per_day"' in caplog.text
    assert '"date": "2024-01-01"' in caplog.text
    assert "CLI output data:" in caplog.text
    assert json.dumps(data, sort_keys=True) in caplog.text
