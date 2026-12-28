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

    data_list = data.get("dataList")
    if not isinstance(data_list, list):
        raise ValueError("SEMS+ station history did not contain a dataList.")

    grid_series = next(
        (
            series
            for series in data_list
            if isinstance(series, dict) and series.get("item") == "pGrid"
        ),
        None,
    )
    if grid_series is None:
        raise ValueError("SEMS+ station history did not contain the pGrid series.")

    raw_points = grid_series.get("powerData")
    if not isinstance(raw_points, list) or not raw_points:
        raise ValueError("SEMS+ station history contained no pGrid samples.")

    points_by_time: dict[datetime, float] = {}
    for index, point in enumerate(raw_points):
        if not isinstance(point, dict):
            raise ValueError(f"Malformed pGrid sample at index {index}.")
        try:
            timestamp = datetime.fromisoformat(point["tp"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Malformed pGrid sample at index {index}.") from error

        if timestamp.tzinfo is not None:
            raise ValueError(
                "SEMS+ pGrid sample timestamps must be station-local and timezone-naive."
            )
        if "power" not in point:
            raise ValueError(f"Malformed pGrid sample at index {index}.")
        if point["power"] is None:
            continue
        try:
            power_kw = float(point["power"])
        except (TypeError, ValueError) as error:
            raise ValueError(f"Malformed pGrid sample at index {index}.") from error
        if not isfinite(power_kw):
            raise ValueError(f"Non-finite pGrid value at index {index}.")
        if export_sign == "negative":
            power_kw = -power_kw
        points_by_time[timestamp] = power_kw

    points = sorted(points_by_time.items())
    if len(points) < 2:
        raise ValueError("SEMS+ station history contained too few pGrid samples.")
    day_start = datetime.combine(target_date.date(), datetime.min.time())
    day_end = day_start + timedelta(days=1)
    hourly_energy = [0.0] * 24
    hourly_coverage_seconds = [0.0] * 24

    for (sample_start, power_start), (sample_end, power_end) in zip(points, points[1:]):
        sample_gap = sample_end - sample_start
        if sample_gap <= timedelta(0) or sample_gap > MAX_GRID_POWER_SAMPLE_GAP:
            continue

        segment_start = max(sample_start, day_start)
        segment_end = min(sample_end, day_end)
        sample_gap_seconds = sample_gap.total_seconds()

        while segment_start < segment_end:
            hour_index = int((segment_start - day_start).total_seconds() // 3600)
            hour_end = min(
                segment_end,
                day_start + timedelta(hours=hour_index + 1),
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
    for hour in range(24):
        coverage_seconds = min(hourly_coverage_seconds[hour], 3600.0)
        is_complete = coverage_seconds >= 3599.0
        result.append({
            "Date": target_date.strftime("%Y-%m-%d"),
            "FromHour": f"{hour:02d}:00",
            "ToHour": f"{hour + 1:02d}:00",
            "ExportedkWh": round(hourly_energy[hour], 6) if is_complete else None,
        })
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
