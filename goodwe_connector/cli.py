from __future__ import annotations

import argparse
import datetime
import json
import os
import time
from pathlib import Path
from typing import Mapping
from dotenv import load_dotenv
from goodwe_connector.goodwe_api import GoodweApi
from goodwe_connector.goodwe_context import GoodweContext
from goodwe_connector.goodwe_logger.goodwe_api_logger import GoodweApiLogger
from goodwe_connector.strategies.power_generation_between_dates import PowerGenerationBetweenDays
from goodwe_connector.strategies.power_generation_between_dates_to_csv import PowerGenerationBetweenDaysToCsv
from goodwe_connector.strategies.power_generation_per_day import PowerGenerationPerDay
from goodwe_connector.strategies.power_station_generated_every_five_minutes_per_day import PowerStationGeneratedEveryFiveMinutesPerDay
from goodwe_connector.strategies.power_station_grid_export_per_hour_to_csv import (
    PowerStationGridExportPerHourToCsv,
)
from goodwe_connector.strategies.power_station_grid_export_per_hour_by_range_of_days_to_csv import (
    PowerStationGridExportPerHourByRangeOfDaysToCsv,
)
from goodwe_connector.strategies.power_station_monitor_detail import PowerStationMonitorDetail

STRATEGY_REGISTRY = {
    "power_generation_per_day": PowerGenerationPerDay,
    "power_generation_between_days": PowerGenerationBetweenDays,
    "power_generation_between_days_to_csv": PowerGenerationBetweenDaysToCsv,
    "power_station_monitor_detail": PowerStationMonitorDetail,
    "power_station_generated_every_five_minutes_per_day": PowerStationGeneratedEveryFiveMinutesPerDay,
    "power_station_grid_export_per_hour_to_csv": PowerStationGridExportPerHourToCsv,
    "power_station_grid_export_per_hour_by_range_of_days_to_csv": PowerStationGridExportPerHourByRangeOfDaysToCsv,
}
GRID_EXPORT_STRATEGY = "power_station_grid_export_per_hour_to_csv"
GRID_EXPORT_RANGE_STRATEGY = "power_station_grid_export_per_hour_by_range_of_days_to_csv"


def read_env_config(env_file: Path | None = None) -> dict[str, str]:
    if env_file is None:
        env_file = Path(__file__).resolve().parent.parent / ".env"

    load_dotenv(dotenv_path=env_file)

    system_id = os.getenv("GOODWE_SYSTEM_ID")
    account = os.getenv("GOODWE_ACCOUNT")
    password = os.getenv("GOODWE_PASSWORD")
    missing = [
        name
        for name, value in (
            ("GOODWE_SYSTEM_ID", system_id),
            ("GOODWE_ACCOUNT", account),
            ("GOODWE_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "Missing required configuration: "
            f"{', '.join(missing)}. Set them in the root .env file or environment."
        )

    return {
        "system_id": system_id,
        "account": account,
        "password": password,
    }


def parse_args():
    parser = argparse.ArgumentParser(description="Goodwe Connector Strategy Runner")
    parser.add_argument("strategy", choices=STRATEGY_REGISTRY.keys(), help="Strategy to execute")
    parser.add_argument("--date", type=str, help="Date (YYYY-MM-DD)")
    parser.add_argument("--start_date", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end_date", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--year", type=int, help="Year")
    parser.add_argument("--month", type=int, help="Month")
    parser.add_argument("--file_name", type=str, help="CSV file name")
    parser.add_argument("--show_info", action="store_true", help="Show info (for CSV strategy)")
    parser.add_argument(
        "--time_zone",
        choices=("LOCAL_STATION", "PC"),
        help="Timezone source for the hourly grid-export CSV (required for this strategy)",
    )
    parser.add_argument(
        "--export_sign",
        choices=("positive", "negative"),
        default="positive",
        help="pGrid sign representing export (defaults to positive)",
    )
    args = parser.parse_args()
    grid_export_strategies = {GRID_EXPORT_STRATEGY, GRID_EXPORT_RANGE_STRATEGY}
    if args.strategy in grid_export_strategies and args.time_zone is None:
        parser.error("--time_zone is required for hourly grid-export CSV strategies.")
    if args.strategy not in grid_export_strategies and args.time_zone is not None:
        parser.error("--time_zone can only be used with hourly grid-export CSV strategies.")
    if args.strategy == GRID_EXPORT_RANGE_STRATEGY:
        missing = [
            option
            for option, value in (
                ("--start_date", args.start_date),
                ("--end_date", args.end_date),
                ("--file_name", args.file_name),
            )
            if value is None
        ]
        if missing:
            parser.error(
                f"{', '.join(missing)} required for "
                f"{GRID_EXPORT_RANGE_STRATEGY}."
            )
    return args


def build_context(args, config: Mapping[str, str]):
    system_id = config["system_id"]
    user = config["account"]
    password = config["password"]

    goodweapi = GoodweApi(
        system_id=system_id,
        account=user,
        password=password,
        logging=True,
    )

    strategy_cls = STRATEGY_REGISTRY[args.strategy]
    strategy_kwargs = {}

    if args.date:
        strategy_kwargs["date"] = datetime.datetime.strptime(args.date, "%Y-%m-%d")
    if args.start_date:
        strategy_kwargs["start_date"] = datetime.datetime.strptime(args.start_date, "%Y-%m-%d")
    if args.end_date:
        strategy_kwargs["end_date"] = datetime.datetime.strptime(args.end_date, "%Y-%m-%d")
    if args.year:
        strategy_kwargs["year"] = args.year
    if args.month:
        strategy_kwargs["month"] = args.month
    if args.file_name:
        strategy_kwargs["file_name"] = args.file_name
    if args.show_info:
        strategy_kwargs["show_info"] = args.show_info
    if args.time_zone is not None:
        strategy_kwargs["time_zone"] = args.time_zone
    if args.export_sign != "positive":
        strategy_kwargs["export_sign"] = args.export_sign

    return GoodweContext(goodwe_api=goodweapi, strategy=strategy_cls(**strategy_kwargs))


def log_cli_parameters(args, data: object) -> None:
    """Log the CLI input parameters and strategy output."""
    logger = GoodweApiLogger(isLogging=True)
    input_parameters = vars(args)
    logger.info(
        "CLI input parameters: %s",
        json.dumps(input_parameters, sort_keys=True, ensure_ascii=False, default=str),
    )
    logger.info(
        "CLI output data: %s",
        json.dumps(data, sort_keys=True, ensure_ascii=False, default=str),
    )


def main():
    start_time = time.time()
    args = parse_args()

    config = read_env_config()
    context = build_context(args, config)
    data = context.process()
    log_cli_parameters(args, data)
    if data is not None:
        print(json.dumps(data, indent=4))

    print("--- %s seconds ---" % (time.time() - start_time))
