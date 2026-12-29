from datetime import datetime
from typing import Literal

from goodwe_connector.goodwe_api import GoodweApi
from goodwe_connector.strategy import Strategy


class PowerStationGridExportPerHourByRangeOfDaysToCsv(Strategy):
    """Export hourly grid export and solar production for a date range."""

    def __init__(
        self,
        start_date: datetime,
        end_date: datetime,
        file_name: str,
        time_zone: Literal["LOCAL_STATION", "PC"],
        export_sign: str = "positive",
    ) -> None:
        self.__start_date = start_date
        self.__end_date = end_date
        self.__file_name = file_name
        self.__time_zone = time_zone
        self.__export_sign = export_sign

    def do_algorithm(self, goodwe: GoodweApi) -> None:
        """Fetch station history and write both energy values for each hour."""
        goodwe.get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
            start_date=self.__start_date,
            end_date=self.__end_date,
            file_name=self.__file_name,
            time_zone=self.__time_zone,
            export_sign=self.__export_sign,
        )
