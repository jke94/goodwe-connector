from __future__ import annotations

from datetime import datetime, timedelta
from math import isfinite
from pathlib import Path
from typing import Dict, Iterable, Optional

import pandas as pd

MAX_GRID_POWER_SAMPLE_GAP = timedelta(minutes=5)


def parse_daily_generation(data: Iterable[dict], target_date: datetime) -> dict:
    for day in data:
        if day.get("d") == target_date.strftime("%m/%d/%Y"):
            return {target_date.strftime("%Y-%m-%d"): day.get("p")}
    return {}


def parse_generation_series(data: Iterable[dict], start_date: datetime, end_date: Optional[datetime] = None) -> dict:
    generation: Dict[str, float] = {}

    if end_date is None:
        end_date = start_date

    current_date = start_date
    while current_date <= end_date:
        target_date = current_date.strftime("%m/%d/%Y")

        for day in data:
            if day.get("d") == target_date:
                generation[current_date.strftime("%Y-%m-%d")] = day.get("p")
                break

        current_date += timedelta(days=1)

    return generation


def format_generation_summary(generation: dict) -> str:
    if not generation:
        return "Generated 0.00 kWh (avg. 0.00 kWh per day) in 0 days."

    average = sum(generation.values()) / len(generation.keys())
    average_str = "{:.2f}".format(average)
    total_power_generated = "{:.2f}".format(sum(generation.values()))
    return f"Generated {total_power_generated} kWh (avg. {average_str} kWh per day) in {len(generation.keys())} days."


def write_generation_to_csv(generation: dict, file_name: str) -> None:
    output_path = Path(file_name)
    dataframe = pd.DataFrame(generation.items(), columns=["Date", "ProductionkWh"])
    dataframe.to_csv(output_path, index=False, sep=";", decimal=",")


def _positive_power_energy_kwh(
    start_power_kw: float,
    end_power_kw: float,
    duration_hours: float,
) -> float:
    if start_power_kw >= 0 and end_power_kw >= 0:
        return (start_power_kw + end_power_kw) * duration_hours / 2
    if start_power_kw <= 0 and end_power_kw <= 0:
        return 0.0

    if start_power_kw > 0:
        positive_fraction = start_power_kw / (start_power_kw - end_power_kw)
        positive_power_kw = start_power_kw
    else:
        positive_fraction = end_power_kw / (end_power_kw - start_power_kw)
        positive_power_kw = end_power_kw

    return positive_power_kw * duration_hours * positive_fraction / 2


def parse_hourly_grid_export(
    data: dict,
    target_date: datetime,
    export_sign: str = "positive",
) -> list[dict]:
    """Integrate positive SEMS+ grid-power samples into complete hourly kWh buckets.

    SEMS+ reports ``pGrid`` in kW. Samples are linearly interpolated between
    timestamps; hours with missing boundary coverage or gaps longer than five
    minutes are marked unavailable rather than filled with estimated zeros.
    ``export_sign`` selects whether export is represented by positive or
    negative ``pGrid`` values.
    """
    if export_sign not in {"positive", "negative"}:
        raise ValueError("export_sign must be 'positive' or 'negative'.")

    hourly_energy = _parse_hourly_positive_power_energy(
        data,
        target_date,
        target_date,
        item="pGrid",
        power_sign=1 if export_sign == "positive" else -1,
    )
    return [
        {
            "Date": target_date.strftime("%Y-%m-%d"),
            "FromHour": f"{hour:02d}:00",
            "ToHour": f"{hour + 1:02d}:00",
            "ExportedkWh": energy,
        }
        for hour, energy in enumerate(hourly_energy)
    ]


def parse_hourly_grid_export_and_solar_production(
    data: dict,
    start_date: datetime,
    end_date: datetime,
    export_sign: str = "positive",
) -> list[dict]:
    """Integrate grid export and solar production for every hour in a date range."""
    if export_sign not in {"positive", "negative"}:
        raise ValueError("export_sign must be 'positive' or 'negative'.")

    hourly_export = _parse_hourly_positive_power_energy(
        data,
        start_date,
        end_date,
        item="pGrid",
        power_sign=1 if export_sign == "positive" else -1,
    )
    hourly_production = _parse_hourly_positive_power_energy(
        data,
        start_date,
        end_date,
        item="pSystem",
        power_sign=1,
    )
    first_day = datetime.combine(start_date.date(), datetime.min.time())
    return [
        {
            "Date": (first_day + timedelta(days=hour_index // 24)).strftime("%Y-%m-%d"),
            "FromHour": f"{hour_index % 24:02d}:00",
            "ToHour": f"{hour_index % 24 + 1:02d}:00",
            "ExportedkWh": exported,
            "SolarProductionkWh": production,
        }
        for hour_index, (exported, production) in enumerate(
            zip(hourly_export, hourly_production)
        )
    ]


def _parse_hourly_positive_power_energy(
    data: dict,
    start_date: datetime,
    end_date: datetime,
    item: str,
    power_sign: int,
) -> list[Optional[float]]:
    """Integrate the positive portion of a SEMS+ power series into hourly kWh."""
    data_list = data.get("dataList")
    if not isinstance(data_list, list):
        raise ValueError("SEMS+ station history did not contain a dataList.")

    power_series = next(
        (
            series
            for series in data_list
            if isinstance(series, dict) and series.get("item") == item
        ),
        None,
    )
    if power_series is None:
        available_items = [
            series["item"]
            for series in data_list
            if isinstance(series, dict) and isinstance(series.get("item"), str)
        ]
        raise ValueError(
            f"SEMS+ station history did not contain the {item} series. "
            f"Returned series: {available_items}."
        )

    raw_points = power_series.get("powerData")
    if not isinstance(raw_points, list) or not raw_points:
        raise ValueError(f"SEMS+ station history contained no {item} samples.")

    points_by_time: dict[datetime, float] = {}
    for index, point in enumerate(raw_points):
        if not isinstance(point, dict):
            raise ValueError(f"Malformed {item} sample at index {index}.")
        try:
            timestamp = datetime.fromisoformat(point["tp"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Malformed {item} sample at index {index}.") from error

        if timestamp.tzinfo is not None:
            raise ValueError(
                f"SEMS+ {item} sample timestamps must be station-local and timezone-naive."
            )
        if "power" not in point:
            raise ValueError(f"Malformed {item} sample at index {index}.")
        if point["power"] is None:
            continue
        try:
            power_kw = float(point["power"])
        except (TypeError, ValueError) as error:
            raise ValueError(f"Malformed {item} sample at index {index}.") from error
        if not isfinite(power_kw):
            raise ValueError(f"Non-finite {item} value at index {index}.")
        power_kw *= power_sign
        points_by_time[timestamp] = power_kw

    points = sorted(points_by_time.items())
    if len(points) < 2:
        raise ValueError(
            f"SEMS+ station history contained too few {item} samples."
        )
    range_start = datetime.combine(start_date.date(), datetime.min.time())
    range_end = datetime.combine(end_date.date(), datetime.min.time()) + timedelta(days=1)
    if range_start >= range_end:
        raise ValueError("The hourly power range must contain at least one day.")
    hour_count = int((range_end - range_start).total_seconds() // 3600)
    hourly_energy = [0.0] * hour_count
    hourly_coverage_seconds = [0.0] * hour_count

    for (sample_start, power_start), (sample_end, power_end) in zip(points, points[1:]):
        sample_gap = sample_end - sample_start
        if sample_gap <= timedelta(0) or sample_gap > MAX_GRID_POWER_SAMPLE_GAP:
            continue

        segment_start = max(sample_start, range_start)
        segment_end = min(sample_end, range_end)
        sample_gap_seconds = sample_gap.total_seconds()

        while segment_start < segment_end:
            hour_index = int((segment_start - range_start).total_seconds() // 3600)
            hour_end = min(
                segment_end,
                range_start + timedelta(hours=hour_index + 1),
            )
            start_fraction = (
                (segment_start - sample_start).total_seconds() / sample_gap_seconds
            )
            end_fraction = (hour_end - sample_start).total_seconds() / sample_gap_seconds
            start_power_kw = power_start + (power_end - power_start) * start_fraction
            end_power_kw = power_start + (power_end - power_start) * end_fraction
            duration_seconds = (hour_end - segment_start).total_seconds()

            hourly_energy[hour_index] += _positive_power_energy_kwh(
                start_power_kw,
                end_power_kw,
                duration_seconds / 3600,
            )
            hourly_coverage_seconds[hour_index] += duration_seconds
            segment_start = hour_end

    result = []
    for hour in range(hour_count):
        coverage_seconds = min(hourly_coverage_seconds[hour], 3600.0)
        is_complete = coverage_seconds >= 3599.0
        result.append(round(hourly_energy[hour], 6) if is_complete else None)
    return result


def write_hourly_grid_export_to_csv(
    hourly_export: Iterable[dict],
    file_name: str,
) -> None:
    """Write hourly grid-export estimates using the connector's CSV format."""
    output_path = Path(file_name)
    dataframe = pd.DataFrame(
        hourly_export,
        columns=["Date", "FromHour", "ToHour", "ExportedkWh"],
    )
    dataframe.to_csv(output_path, index=False, sep=";", decimal=",")


def write_hourly_grid_export_and_solar_production_to_csv(
    hourly_power: Iterable[dict],
    file_name: str,
) -> None:
    """Write hourly grid export and solar production using the connector CSV format."""
    output_path = Path(file_name)
    dataframe = pd.DataFrame(
        hourly_power,
        columns=[
            "Date",
            "FromHour",
            "ToHour",
            "ExportedkWh",
            "SolarProductionkWh",
        ],
    )
    dataframe.to_csv(output_path, index=False, sep=";", decimal=",")
