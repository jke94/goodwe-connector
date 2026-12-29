# goodwe-connector

![Unit tests](https://github.com/jke94/goodwe-connector/actions/workflows/unit-tests.yml/badge.svg)

<p align="center">
  <img src="https://user-images.githubusercontent.com/53972851/221367514-63997c8c-b491-467b-996b-0407ff98ffba.png" alt="GoodWe connector logo" />
</p>

A Python library for connecting to the GoodWe REST API and retrieving solar panel production data.

## Requirements

- Python 3.12 or higher
- A GoodWe SEMS+ account
- The station ID available to that account

## Installation

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the project dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configuration

Create a local `.env` file from the tracked template:

```bash
cp .example.env .env
```

Add your credentials to `.env`:

```dotenv
GOODWE_SYSTEM_ID=your_system_id
GOODWE_ACCOUNT=your_account
GOODWE_PASSWORD="your_password"
```

The same values can also be supplied through environment variables. The local
`.env` file is excluded from Git.

> [!NOTE]
> `GOODWE_SYSTEM_ID` must be the station ID available to the configured SEMS+
> account.

## Usage

Run a strategy through [`sample.py`](./sample.py):

```bash
python3 sample.py <strategy> [options]
```

### Available strategies

| Strategy | Options |
| --- | --- |
| `power_generation_per_day` | `--date YYYY-MM-DD` |
| `power_generation_between_days` | `--start_date YYYY-MM-DD --end_date YYYY-MM-DD` |
| `power_generation_between_days_to_csv` | `--start_date YYYY-MM-DD --end_date YYYY-MM-DD --file_name FILE.csv --show_info` |
| `power_station_grid_export_per_hour_to_csv` | `--date YYYY-MM-DD --file_name FILE.csv --time_zone {LOCAL_STATION,PC} [--export_sign SIGN]` |
| `power_station_grid_export_per_hour_by_range_of_days_to_csv` | `--start_date YYYY-MM-DD --end_date YYYY-MM-DD --file_name FILE.csv --time_zone {LOCAL_STATION,PC} [--export_sign SIGN]` |
| `power_station_monitor_detail` | `--year YYYY --month M` |
| `power_station_generated_every_five_minutes_per_day` | `--date YYYY-MM-DD` |

### Examples

Get production for one day:

```bash
python3 sample.py power_generation_per_day --date 2025-02-22
```

Get production for a date range:

```bash
python3 sample.py power_generation_between_days \
  --start_date 2025-01-01 \
  --end_date 2025-02-21
```

Export production data to CSV:

```bash
python3 sample.py power_generation_between_days_to_csv \
  --start_date 2026-11-01 \
  --end_date 2026-11-30 \
  --file_name 2026-november.csv \
  --show_info
```

This command creates `2026-november.csv` with semicolon-separated values:

```csv
Date;ProductionkWh
2026-11-01;9,6
2026-11-02;8,75
2026-11-03;8,77
```

The single-day grid-export CSV uses semicolon-separated values:

```csv
Date;FromHour;ToHour;ExportedkWh
2026-11-30;00:00;01:00;0,42
```

Export estimated grid-feed energy and solar production by hour for a date range:

```bash
python3 sample.py power_station_grid_export_per_hour_by_range_of_days_to_csv \
  --start_date 2026-11-01 \
  --end_date 2026-11-30 \
  --file_name grid-export-from-2026-11-01-to-2026-11-30.csv \
  --time_zone LOCAL_STATION
```

The date range is inclusive. This strategy creates 24 hourly rows per date and
uses this semicolon-separated CSV schema:

```csv
Date;FromHour;ToHour;ExportedkWh;SolarProductionkWh
```

`ExportedkWh` is the estimated energy sent to the grid, integrated from
positive `pGrid` power samples. `SolarProductionkWh` is the estimated energy
produced by the solar system, integrated from `pSystem` power samples. With no
battery, solar production not consumed on site is exported; the two columns
can still differ because production also includes energy consumed on site.
Hours without full sample coverage, including gaps longer than five minutes,
have an empty value rather than an assumed zero.

The range strategy requests one day at a time and waits five seconds between
history requests to reduce SEMS+ rate limiting. A 30-day export takes about
three minutes.

`--time_zone` is required for both hourly grid-export strategies. Choose
`LOCAL_STATION` to read the station's configured offset from SEMS+ metadata
(the command fails if it is unavailable), or `PC` to use the computer's
offset for each requested date. The connector converts either offset to the
sign convention expected by SEMS+. Each request uses one fixed offset and
produces 24 intervals; daylight-saving transition days are not represented
as 23 or 25-hour days.

Export estimated grid-feed energy by hour for one day:

```bash
python3 sample.py power_station_grid_export_per_hour_to_csv \
  --date 2026-11-30 \
  --file_name 2026-11-30-grid-export.csv \
  --time_zone LOCAL_STATION
```

The single-day CSV contains 24 fixed-offset hourly intervals from `00:00`
through `24:00`. Energy is estimated by integrating positive `pGrid` power
samples (kW) from the undocumented SEMS+ station-history endpoint; this
endpoint may change. If the station reports export with negative `pGrid`, pass
`--export_sign negative`.

> [!WARNING]
> The `power_station_monitor_detail` and
> `power_station_generated_every_five_minutes_per_day` strategies have not yet
> been migrated to SEMS+ and may not work with SEMS+ accounts.

## Tests

Run the unit tests with:

```bash
pytest -q tests
```

## GoodWe API documentation

- [GoodWe OpenAPI Developer Platform](https://openapi.goodwe.com/)
- [OpenAPI Specification (English JSON)](https://iot-sgp.oss-ap-southeast-1.aliyuncs.com/developerplatform-en-US.json)
