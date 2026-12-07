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

- [GoodWe API Help](http://www.goodwe-power.com:82/Help)
- [GoodWe API Swagger UI](http://www.goodwe-power.com:82/swagger/ui/index)
