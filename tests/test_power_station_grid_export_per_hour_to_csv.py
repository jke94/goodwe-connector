import csv
from datetime import datetime, timedelta

import pytest

from goodwe_connector.data_transformers import parse_hourly_grid_export
from goodwe_connector.goodwe_api import GoodweApi
from goodwe_connector.goodwe_api_methods import (
    PowerStationV1GetBasicInfo,
    PowerStationV1PowerStatisticsAndPreV2,
)
from goodwe_connector.goodwe_context import GoodweContext
from goodwe_connector.strategies.power_station_grid_export_per_hour_to_csv import (
    PowerStationGridExportPerHourToCsv,
)
from goodwe_connector.strategies.power_station_grid_export_per_hour_by_range_of_days_to_csv import (
    PowerStationGridExportPerHourByRangeOfDaysToCsv,
)


def _power_history(start: datetime) -> dict:
    return {
        "dataList": [
            {
                "item": "pGrid",
                "powerData": [
                    {
                        "tp": (start + timedelta(minutes=minute)).isoformat(
                            sep=" "
                        ),
                        "power": (
                            None
                            if minute == 1440
                            else 2 if minute <= 60 else -1
                        ),
                    }
                    for minute in range(1441)
                ],
            }
        ]
    }


def _power_history_with_solar(
    start: datetime,
    duration_minutes: int = 1440,
) -> dict:
    return {
        "dataList": [
            {
                "item": item,
                "powerData": [
                    {
                        "tp": (start + timedelta(minutes=minute)).isoformat(sep=" "),
                        "power": power,
                    }
                    for minute in range(duration_minutes + 1)
                ],
            }
            for item, power in (("pGrid", 2), ("pSystem", 4))
        ]
    }


def test_parse_hourly_grid_export_integrates_export_power_and_clips_import():
    target_date = datetime(2024, 1, 1)

    result = parse_hourly_grid_export(_power_history(target_date), target_date)

    assert len(result) == 24
    assert result[0] == {
        "Date": "2024-01-01",
        "FromHour": "00:00",
        "ToHour": "01:00",
        "ExportedkWh": 2.0,
    }
    assert result[1]["ExportedkWh"] == 0.011111
    assert result[1]["FromHour"] == "01:00"
    assert result[1]["ToHour"] == "02:00"
    assert result[2]["ExportedkWh"] == 0.0
    assert result[23]["ExportedkWh"] is None
    assert result[23]["FromHour"] == "23:00"
    assert result[23]["ToHour"] == "24:00"


def test_parse_hourly_grid_export_marks_incomplete_hours_unavailable():
    target_date = datetime(2024, 1, 1)
    history = {
        "dataList": [
            {
                "item": "pGrid",
                "powerData": [
                    {"tp": "2024-01-01 00:00:00", "power": 1},
                    {"tp": "2024-01-01 00:10:00", "power": 1},
                ],
            }
        ]
    }

    result = parse_hourly_grid_export(history, target_date)

    assert result[0]["ExportedkWh"] is None


def test_parse_hourly_grid_export_can_use_negative_power_as_export():
    target_date = datetime(2024, 1, 1)
    history = {
        "dataList": [
            {
                "item": "pGrid",
                "powerData": [
                    {
                        "tp": (target_date + timedelta(minutes=minute)).isoformat(
                            sep=" "
                        ),
                        "power": -2,
                    }
                    for minute in range(61)
                ],
            }
        ]
    }

    result = parse_hourly_grid_export(history, target_date, export_sign="negative")

    assert result[0]["ExportedkWh"] == 2.0


@pytest.mark.parametrize(
    ("station_time_zone", "expected_offset"),
    [
        ("UTC+01:00", 1.0),
        ("UTC-03:30", -3.5),
        ("UTC", 0.0),
    ],
)
def test_parse_station_time_zone_offset(station_time_zone, expected_offset):
    assert GoodweApi._parse_station_time_zone_offset(station_time_zone) == expected_offset


def test_api_uses_pc_time_zone_with_sems_plus_sign_convention(monkeypatch, tmp_path):
    target_date = datetime(2024, 1, 1)
    monkeypatch.setattr(
        GoodweApi,
        "_get_pc_time_zone_offset",
        staticmethod(lambda date: 5.5),
    )

    class StubGoodweApi(GoodweApi):
        def __init__(self):
            super().__init__("station-1", "account", "password")
            self.calls = []

        def _GoodweApi__call(self, url, payload):
            self.calls.append((url, payload))
            return _power_history(target_date)

    api = StubGoodweApi()
    api.get_power_station_grid_export_per_hour_to_csv(
        target_date,
        str(tmp_path / "grid-export.csv"),
        time_zone="PC",
    )

    assert api.calls[0][1]["timeZone"] == -5.5


@pytest.mark.parametrize(
    ("history", "message"),
    [
        ({}, "dataList"),
        ({"dataList": []}, "pGrid series"),
        ({"dataList": [{"item": "pGrid", "powerData": []}]}, "no pGrid samples"),
    ],
)
def test_parse_hourly_grid_export_rejects_missing_history(history, message):
    with pytest.raises(ValueError, match=message):
        parse_hourly_grid_export(history, datetime(2024, 1, 1))


def test_api_fetches_station_history_and_writes_hourly_csv(tmp_path):
    target_date = datetime(2024, 1, 1)
    output_path = tmp_path / "grid-export.csv"

    class StubGoodweApi(GoodweApi):
        def __init__(self):
            super().__init__("station-1", "account", "password")
            self.calls = []

        def _GoodweApi__call(self, url, payload):
            self.calls.append((url, payload))
            if url.startswith(PowerStationV1GetBasicInfo):
                return {"timeZone": "UTC+01:00"}
            return _power_history(target_date)

    api = StubGoodweApi()
    api.get_power_station_grid_export_per_hour_to_csv(
        target_date,
        str(output_path),
        time_zone="LOCAL_STATION",
    )

    assert api.calls == [
        (
            f"{PowerStationV1GetBasicInfo}?stationId=station-1",
            {},
        ),
        (
            PowerStationV1PowerStatisticsAndPreV2,
            {
                "stationId": "station-1",
                "items": ["pGrid"],
                "timeScale": 1,
                "timeZone": -1.0,
                "startTime": "2024-01-01 00:00:00",
                "endTime": "2024-01-02 00:00:00",
            },
        )
    ]
    with output_path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file, delimiter=";")
        rows = list(reader)
    assert len(rows) == 24
    assert reader.fieldnames == ["Date", "FromHour", "ToHour", "ExportedkWh"]
    assert rows[0]["ExportedkWh"] == "2,0"
    assert rows[0]["FromHour"] == "00:00"
    assert rows[0]["ToHour"] == "01:00"
    assert rows[-1]["FromHour"] == "23:00"
    assert rows[-1]["ToHour"] == "24:00"
    assert rows[-1]["ExportedkWh"] == ""


def test_api_fetches_each_day_with_a_delay_when_pc_offset_is_constant(
    monkeypatch,
    tmp_path,
):
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 2)
    output_path = tmp_path / "grid-export-range.csv"
    delays = []
    monkeypatch.setattr("goodwe_connector.goodwe_api.sleep", delays.append)

    monkeypatch.setattr(
        GoodweApi,
        "_get_pc_time_zone_offset",
        staticmethod(lambda date: 1.0),
    )

    class StubGoodweApi(GoodweApi):
        def __init__(self):
            super().__init__("station-1", "account", "password")
            self.calls = []

        def _GoodweApi__call(self, url, payload):
            self.calls.append((url, payload))
            request_date = datetime.strptime(payload["startTime"], "%Y-%m-%d %H:%M:%S")
            request_end = datetime.strptime(payload["endTime"], "%Y-%m-%d %H:%M:%S")
            duration_minutes = int((request_end - request_date).total_seconds() // 60)
            return _power_history_with_solar(request_date, duration_minutes)

    api = StubGoodweApi()
    api.get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
        start_date,
        end_date,
        str(output_path),
        time_zone="PC",
    )

    assert len(api.calls) == 2
    assert [payload["timeZone"] for _, payload in api.calls] == [-1.0, -1.0]
    assert [payload["items"] for _, payload in api.calls] == [
        ["pGrid", "pSystem"],
        ["pGrid", "pSystem"],
    ]
    assert [payload["startTime"] for _, payload in api.calls] == [
        "2024-01-01 00:00:00",
        "2024-01-02 00:00:00",
    ]
    assert [payload["endTime"] for _, payload in api.calls] == [
        "2024-01-02 00:00:00",
        "2024-01-03 00:00:00",
    ]
    assert delays == [5]
    with output_path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file, delimiter=";")
        rows = list(reader)
    assert len(rows) == 48
    assert reader.fieldnames == [
        "Date",
        "FromHour",
        "ToHour",
        "ExportedkWh",
        "SolarProductionkWh",
    ]
    assert rows[0]["Date"] == "2024-01-01"
    assert rows[0]["ExportedkWh"] == "2,0"
    assert rows[0]["SolarProductionkWh"] == "4,0"
    assert rows[24]["Date"] == "2024-01-02"
    assert rows[24]["SolarProductionkWh"] == "4,0"
    assert rows[-1]["FromHour"] == "23:00"
    assert rows[-1]["SolarProductionkWh"] == "4,0"


def test_api_starts_a_new_history_request_when_pc_offset_changes(
    monkeypatch,
    tmp_path,
):
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 2)
    delays = []
    monkeypatch.setattr("goodwe_connector.goodwe_api.sleep", delays.append)
    monkeypatch.setattr(
        GoodweApi,
        "_get_pc_time_zone_offset",
        staticmethod(lambda date: float(date.day)),
    )

    class StubGoodweApi(GoodweApi):
        def __init__(self):
            super().__init__("station-1", "account", "password")
            self.calls = []

        def _GoodweApi__call(self, url, payload):
            self.calls.append((url, payload))
            request_start = datetime.strptime(
                payload["startTime"],
                "%Y-%m-%d %H:%M:%S",
            )
            request_end = datetime.strptime(
                payload["endTime"],
                "%Y-%m-%d %H:%M:%S",
            )
            duration_minutes = int(
                (request_end - request_start).total_seconds() // 60
            )
            return _power_history_with_solar(request_start, duration_minutes)

    api = StubGoodweApi()
    api.get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
        start_date,
        end_date,
        str(tmp_path / "pc-offset-range.csv"),
        time_zone="PC",
    )

    assert [payload["timeZone"] for _, payload in api.calls] == [-1.0, -2.0]
    assert [payload["startTime"] for _, payload in api.calls] == [
        "2024-01-01 00:00:00",
        "2024-01-02 00:00:00",
    ]
    assert delays == [5]


def test_api_spaces_long_local_station_ranges_between_daily_requests(
    monkeypatch,
    tmp_path,
):
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 16)
    output_path = tmp_path / "long-grid-export-range.csv"
    delays = []
    monkeypatch.setattr("goodwe_connector.goodwe_api.sleep", delays.append)

    class StubGoodweApi(GoodweApi):
        def __init__(self):
            super().__init__("station-1", "account", "password")
            self.calls = []

        def _GoodweApi__call(self, url, payload):
            self.calls.append((url, payload))
            if url.startswith(PowerStationV1GetBasicInfo):
                return {"timeZone": "UTC+01:00"}

            request_start = datetime.strptime(payload["startTime"], "%Y-%m-%d %H:%M:%S")
            request_end = datetime.strptime(payload["endTime"], "%Y-%m-%d %H:%M:%S")
            duration_minutes = int(
                (request_end - request_start).total_seconds() // 60
            )
            return _power_history_with_solar(request_start, duration_minutes)

    api = StubGoodweApi()
    api.get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
        start_date,
        end_date,
        str(output_path),
        time_zone="LOCAL_STATION",
    )

    history_calls = [
        (url, payload)
        for url, payload in api.calls
        if url == PowerStationV1PowerStatisticsAndPreV2
    ]
    assert len(history_calls) == 16
    assert [
        (payload["startTime"], payload["endTime"])
        for _, payload in history_calls
    ] == [
        (
            f"{start_date + timedelta(days=day):%Y-%m-%d} 00:00:00",
            f"{start_date + timedelta(days=day + 1):%Y-%m-%d} 00:00:00",
        )
        for day in range(16)
    ]
    assert delays == [5] * 15
    with output_path.open(encoding="utf-8-sig", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file, delimiter=";"))
    assert len(rows) == 16 * 24
    assert rows[0]["SolarProductionkWh"] == "4,0"
    assert rows[-1]["SolarProductionkWh"] == "4,0"


def test_grid_export_strategy_delegates_to_api():
    class FakeGoodweApi:
        def __init__(self):
            self.calls = []

        def get_power_station_grid_export_per_hour_to_csv(
            self,
            date,
            file_name,
            time_zone,
            export_sign,
        ):
            self.calls.append((date, file_name, time_zone, export_sign))

    api = FakeGoodweApi()
    target_date = datetime(2024, 1, 1)
    strategy = PowerStationGridExportPerHourToCsv(
        target_date,
        "grid-export.csv",
        time_zone="PC",
    )
    context = GoodweContext(goodwe_api=api, strategy=strategy)

    assert context.process() is None
    assert api.calls == [(target_date, "grid-export.csv", "PC", "positive")]


def test_grid_export_range_strategy_delegates_to_api():
    class FakeGoodweApi:
        def __init__(self):
            self.calls = []

        def get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
            self,
            start_date,
            end_date,
            file_name,
            time_zone,
            export_sign,
        ):
            self.calls.append(
                (start_date, end_date, file_name, time_zone, export_sign)
            )

    api = FakeGoodweApi()
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 2)
    strategy = PowerStationGridExportPerHourByRangeOfDaysToCsv(
        start_date,
        end_date,
        "grid-export.csv",
        time_zone="LOCAL_STATION",
    )
    context = GoodweContext(goodwe_api=api, strategy=strategy)

    assert context.process() is None
    assert api.calls == [
        (start_date, end_date, "grid-export.csv", "LOCAL_STATION", "positive")
    ]


def test_api_sends_station_history_as_json_and_uses_existing_sems_plus_auth(tmp_path):
    class FakeResponse:
        elapsed = 0

        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self.body

        def close(self):
            return None

    class FakeHttpClient:
        def __init__(self):
            self.calls = []
            self.responses = [
                FakeResponse({
                    "code": "00000",
                    "api": "https://gateway.example/web/sems",
                    "data": {"uid": "user-1", "token": "token-1"},
                }),
                FakeResponse({
                    "code": "00000",
                    "data": {"timeZone": "UTC+01:00"},
                }),
                FakeResponse({
                    "code": "00000",
                    "api": "https://gateway.example/web/sems",
                    "data": {"uid": "user-1", "token": "token-1"},
                }),
                FakeResponse({
                    "code": "00000",
                    "data": _power_history(datetime(2024, 1, 1)),
                }),
            ]

        def post(self, url, payload=None, headers=None, timeout=10, *, json_body=False):
            self.calls.append({
                "url": url,
                "payload": payload,
                "headers": headers,
                "timeout": timeout,
                "json_body": json_body,
            })
            return self.responses.pop(0)

    client = FakeHttpClient()
    api = GoodweApi("station-1", "account", "password", http_client=client)
    api.get_power_station_grid_export_per_hour_to_csv(
        datetime(2024, 1, 1),
        str(tmp_path / "grid-export.csv"),
        time_zone="LOCAL_STATION",
    )

    assert client.calls[1]["url"] == (
        "https://gateway.example/web/sems"
        f"{PowerStationV1GetBasicInfo}?stationId=station-1"
    )
    assert client.calls[1]["json_body"] is True
    assert client.calls[2]["url"].endswith("/auth/cross-login")
    assert client.calls[3]["url"] == (
        "https://gateway.example/web/sems"
        "/sems-plant/api/v1/hems/power/statisticsAndPreV2"
    )
    assert client.calls[3]["json_body"] is True
    assert client.calls[3]["payload"]["timeZone"] == -1.0
    assert client.calls[3]["timeout"] == 10
    assert client.calls[3]["headers"]["X-Signature"]
