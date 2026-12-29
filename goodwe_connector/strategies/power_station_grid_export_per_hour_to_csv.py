from datetime import datetime
from typing import Literal

from goodwe_connector.goodwe_api import GoodweApi
from goodwe_connector.strategy import Strategy


class PowerStationGridExportPerHourToCsv(Strategy):
    """Export hourly grid-export estimates using a required timezone source."""

    def __init__(
        self,
        date: datetime,
        file_name: str,
        time_zone: Literal["LOCAL_STATION", "PC"],
        export_sign: str = "positive",
    ) -> None:
        self.__date = date
        self.__file_name = file_name
        self.__time_zone = time_zone
        self.__export_sign = export_sign

    def do_algorithm(self, goodwe: GoodweApi) -> None:
        """Fetch station history and write the hourly export CSV."""
        goodwe.get_power_station_grid_export_per_hour_to_csv(
            date=self.__date,
            file_name=self.__file_name,
            time_zone=self.__time_zone,
            export_sign=self.__export_sign,
        )
