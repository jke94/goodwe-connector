from datetime import datetime
from datetime import date as calendar_date
from datetime import time as clock_time
from datetime import timedelta
from math import isfinite
from json import JSONDecodeError
from json import loads
from re import fullmatch
from time import sleep
from typing import Literal
from urllib.parse import quote
from goodwe_connector.goodwe_auth.goodwe_api_authorization import GoodweApiAuth
from goodwe_connector.goodwe_api_controller.v2.power_station import GetPowerStationPowerAndIncomeByDay
from goodwe_connector.goodwe_api_controller.v0.power_station_monitor import GetPowerStationPacByDayForApp
from goodwe_connector.goodwe_api_methods import (
    PowerStationV1GetBasicInfo,
    PowerStationV1PowerStatisticsAndPreV2,
    ReportDataV1GetPowerStationPowerReportDetialByMonth,
)
from goodwe_connector.data_transformers import (
    format_generation_summary,
    parse_daily_generation,
    parse_generation_series,
    parse_hourly_grid_export,
    parse_hourly_grid_export_and_solar_production,
    write_generation_to_csv,
    write_hourly_grid_export_to_csv,
    write_hourly_grid_export_and_solar_production_to_csv,
)
from requests.exceptions import RequestException

STATION_HISTORY_REQUEST_DELAY_SECONDS = 5


class GoodweApi(GoodweApiAuth):
    """_summary_
    """

    def __init__(self,
                 system_id:str, 
                 account:str, 
                 password:str, 
                 logging=False,
                 http_client=None) -> None:
        
        self.__n_max_request_retry = 5
        
        super().__init__(system_id, account, password, logging, http_client=http_client)

    def __call(self, url, payload) -> dict:
        request = None
        try:
            if not self._authorization():
                return None

            headers = self._request_headers(loads(self._credentials))
            request = self._http_client.post(
                self.base_url + url,
                payload=payload,
                headers=headers,
                timeout=10,
                json_body=url.partition("?")[0] in {
                    GetPowerStationPowerAndIncomeByDay,
                    PowerStationV1GetBasicInfo,
                    PowerStationV1PowerStatisticsAndPreV2,
                },
            )
            request.raise_for_status()
            self._logger.info(f'Method request elapsed seconds: {request.elapsed}')
            response = request.json()
            if not isinstance(response, dict):
                self._logger.warning("SEMS+ API returned an unexpected response.")
                return None
            response_code = str(response.get("code"))
            if response_code == "GY0429":
                self._logger.warning("SEMS+ API rate limit reached (GY0429).")
                raise RuntimeError(
                    "SEMS+ rate limit reached (GY0429); wait before retrying."
                )
            if response_code not in {"0", "00000"}:
                self._logger.warning(
                    "SEMS+ API request failed (code=%s): %s",
                    response.get("code"),
                    response.get("msg"),
                )
                return None
            return response.get("data")

        except JSONDecodeError as json_decoder_error:
            self._logger.warning(f'{json_decoder_error}')
            return None

        except RequestException as e:
            if getattr(getattr(e, "response", None), "status_code", None) == 429:
                self._logger.warning("SEMS+ API rate limit reached (HTTP 429).")
                raise RuntimeError(
                    "SEMS+ rate limit reached (HTTP 429); wait before retrying."
                ) from e
            self._logger.warning(f'{e}')
            return None
        finally:
            if request is not None:
                request.close()

    def _request_daily_generation(self, payload: dict) -> dict:
        count_request = 0
        data = {}

        while(not data and count_request < self.__n_max_request_retry):
            count_request += 1
            method = GetPowerStationPowerAndIncomeByDay
            data = self.__call(method, payload)

            if not data:
                self._logger.warning(f'Request count={count_request}, Method: {method}, missing data.')

        if data is None:
            raise RuntimeError(
                "SEMS+ daily generation request returned no data after "
                f"{self.__n_max_request_retry} attempts; see the connector log."
            )

        if not isinstance(data, dict):
            return data

        generation = []
        series_list = data.get("dataList", [])
        if not isinstance(series_list, list):
            self._logger.warning("SEMS+ daily statistics contained an invalid series list.")
            return generation

        for series in series_list:
            if not isinstance(series, dict):
                self._logger.warning("Skipping malformed SEMS+ daily statistic series.")
                continue
            if series.get("item") != "proSystemTotalStats":
                continue
            points = series.get("statisticsList", [])
            if not isinstance(points, list):
                self._logger.warning("Skipping malformed SEMS+ daily statistic series.")
                continue
            for point in points:
                if not isinstance(point, dict):
                    self._logger.warning("Skipping malformed SEMS+ daily statistic.")
                    continue
                try:
                    point_date = calendar_date.fromisoformat(point["date"][:10])
                    power = float(point["val"])
                except (KeyError, TypeError, ValueError):
                    self._logger.warning("Skipping malformed SEMS+ daily statistic.")
                    continue
                generation.append({
                    "d": point_date.strftime("%m/%d/%Y"),
                    "p": power,
                })
        return generation

    def _daily_generation_payload(self, start_date: datetime, end_date: datetime) -> dict:
        return {
            "stationId": self.system_id,
            "isReport": False,
            "items": ["proSystemTotalStats"],
            "dimension": "day",
            "startTime": f"{start_date:%Y-%m-%d} 00:00:00",
            "endTime": f"{end_date:%Y-%m-%d} 23:59:59",
        }

    @staticmethod
    def _parse_station_time_zone_offset(value: object) -> float:
        if isinstance(value, bool):
            raise ValueError("Station metadata contains an invalid timeZone.")
        if isinstance(value, (int, float)):
            offset = float(value)
        elif isinstance(value, str):
            zone = value.strip().upper()
            if zone in {"UTC", "GMT", "Z"}:
                offset = 0.0
            else:
                if zone.startswith(("UTC", "GMT")):
                    zone = zone[3:]
                match = fullmatch(r"([+-])(\d{1,2})(?::?(\d{2}))?", zone)
                if match is None:
                    raise ValueError("Station metadata contains an invalid timeZone.")
                hours = int(match.group(2))
                minutes = int(match.group(3) or 0)
                if minutes >= 60:
                    raise ValueError("Station metadata contains an invalid timeZone.")
                offset = hours + minutes / 60
                if match.group(1) == "-":
                    offset = -offset
        else:
            raise ValueError("Station metadata contains an invalid timeZone.")

        if not isfinite(offset) or not -12 <= offset <= 14:
            raise ValueError("Station metadata contains an unsupported timeZone offset.")
        return offset

    def _get_station_time_zone_offset(self) -> float:
        station_id = quote(self.system_id, safe="")
        station_info = self.__call(
            f"{PowerStationV1GetBasicInfo}?stationId={station_id}",
            {},
        )
        if not isinstance(station_info, dict) or "timeZone" not in station_info:
            raise ValueError("SEMS+ station metadata did not contain a timeZone.")
        return self._parse_station_time_zone_offset(station_info["timeZone"])

    @staticmethod
    def _get_pc_time_zone_offset(date: datetime) -> float:
        local_midday = datetime.combine(date.date(), clock_time(12)).astimezone()
        offset = local_midday.utcoffset()
        if offset is None or offset.total_seconds() % 60:
            raise ValueError("The PC timezone offset cannot be represented by SEMS+.")
        offset_hours = offset.total_seconds() / 3600
        if not -12 <= offset_hours <= 14:
            raise ValueError("The PC timezone offset is outside the SEMS+ range.")
        return offset_hours

    def _resolve_time_zone_offset(
        self,
        date: datetime,
        time_zone: Literal["LOCAL_STATION", "PC"],
    ) -> float:
        if time_zone == "LOCAL_STATION":
            local_offset = self._get_station_time_zone_offset()
        elif time_zone == "PC":
            local_offset = self._get_pc_time_zone_offset(date)
        else:
            raise ValueError("time_zone must be 'LOCAL_STATION' or 'PC'.")

        # SEMS+ expects the JavaScript getTimezoneOffset sign convention.
        return -local_offset

    def _request_station_power_history(self, payload: dict) -> dict:
        count_request = 0
        data = None

        while data is None and count_request < self.__n_max_request_retry:
            count_request += 1
            data = self.__call(PowerStationV1PowerStatisticsAndPreV2, payload)
            if data is None:
                self._logger.warning(
                    "Request count=%s, Method: %s, missing data.",
                    count_request,
                    PowerStationV1PowerStatisticsAndPreV2,
                )

        if data is None:
            raise RuntimeError(
                "SEMS+ station power-history request returned no data after "
                f"{self.__n_max_request_retry} attempts; see the connector log."
            )
        if not isinstance(data, dict):
            raise RuntimeError("SEMS+ station power history returned an unexpected response.")
        return data
    
    # TODO: Pending to move this logic to power_generation_per_day.py
    def get_power_generation_per_day(self, date:datetime) -> dict:
        """_summary_

        Args:
            date (datetime): _description_

        Returns:
            float: _description_
        """
        
        payload = self._daily_generation_payload(date, date)
        
        data = self._request_daily_generation(payload)

        return parse_daily_generation(data, date)
    
    # TODO: Pending to move this logic to power_generation_between_dates_to_csv.py
    def get_power_generation_between_dates_to_csv(self, 
                                           start_date:datetime, 
                                           end_date:datetime,
                                           file_name:str,
                                           show_info:bool = True) -> None:
        generation = {}
        total_days = (end_date - start_date).days + 1
        
        if total_days <= 0:
            write_generation_to_csv(generation, file_name)
            if show_info:
                print(format_generation_summary(generation))
            return

        payload = self._daily_generation_payload(start_date, end_date)

        data = self._request_daily_generation(payload)
        generation = parse_generation_series(data, start_date, end_date)
        
        write_generation_to_csv(generation, file_name)
        
        if show_info:
            print(format_generation_summary(generation))

    def get_power_station_grid_export_per_hour_to_csv(
        self,
        date: datetime,
        file_name: str,
        time_zone: Literal["LOCAL_STATION", "PC"],
        export_sign: str = "positive",
    ) -> None:
        """Export hourly grid-export estimates using a required timezone mode.

        ``LOCAL_STATION`` reads the configured station offset from SEMS+
        metadata; ``PC`` uses the computer's offset for the selected date.
        ``export_sign`` selects the pGrid sign that represents export. This
        uses undocumented SEMS+ endpoints.
        """
        offset = self._resolve_time_zone_offset(date, time_zone)
        hourly_export = self._get_hourly_grid_export_for_date(
            date,
            offset,
            export_sign,
        )
        write_hourly_grid_export_to_csv(hourly_export, file_name)

    def get_power_station_grid_export_per_hour_by_range_of_days_to_csv(
        self,
        start_date: datetime,
        end_date: datetime,
        file_name: str,
        time_zone: Literal["LOCAL_STATION", "PC"],
        export_sign: str = "positive",
    ) -> None:
        """Export hourly grid export and solar production for an inclusive date range."""
        if time_zone not in {"LOCAL_STATION", "PC"}:
            raise ValueError("time_zone must be 'LOCAL_STATION' or 'PC'.")
        if export_sign not in {"positive", "negative"}:
            raise ValueError("export_sign must be 'positive' or 'negative'.")

        first_day = datetime.combine(start_date.date(), clock_time.min)
        last_day = datetime.combine(end_date.date(), clock_time.min)
        hourly_power = []
        if first_day <= last_day:
            station_offset = (
                self._get_station_time_zone_offset()
                if time_zone == "LOCAL_STATION"
                else None
            )
            current_day = first_day
            while current_day <= last_day:
                if current_day > first_day:
                    sleep(STATION_HISTORY_REQUEST_DELAY_SECONDS)
                offset = (
                    -station_offset
                    if station_offset is not None
                    else self._resolve_time_zone_offset(current_day, time_zone)
                )
                history = self._request_station_power_history_for_date(
                    current_day,
                    offset,
                    ["pGrid", "pSystem"],
                )
                hourly_power.extend(
                    parse_hourly_grid_export_and_solar_production(
                        history,
                        current_day,
                        current_day,
                        export_sign,
                    )
                )
                current_day += timedelta(days=1)

        write_hourly_grid_export_and_solar_production_to_csv(hourly_power, file_name)

    def _get_hourly_grid_export_for_date(
        self,
        date: datetime,
        offset: float,
        export_sign: str,
    ) -> list[dict]:
        history = self._request_station_power_history_for_date(
            date,
            offset,
            ["pGrid"],
        )
        return parse_hourly_grid_export(history, date, export_sign)

    def _request_station_power_history_for_date(
        self,
        date: datetime,
        offset: float,
        items: list[str],
    ) -> dict:
        return self._request_station_power_history_for_range(
            date,
            date,
            offset,
            items,
        )

    def _request_station_power_history_for_range(
        self,
        start_date: datetime,
        end_date: datetime,
        offset: float,
        items: list[str],
    ) -> dict:
        day_start = datetime.combine(start_date.date(), clock_time.min)
        day_end = datetime.combine(end_date.date(), clock_time.min) + timedelta(days=1)
        payload = {
            "stationId": self.system_id,
            "items": items,
            "timeScale": 1,
            "timeZone": offset,
            "startTime": day_start.strftime("%Y-%m-%d %H:%M:%S"),
            "endTime": day_end.strftime("%Y-%m-%d %H:%M:%S"),
        }

        return self._request_station_power_history(payload)
    
    # TODO: Pending to move this logic to power_generation_between_dates.py
    def get_power_generation_between_dates(self, 
                                           start_date:datetime, 
                                           end_date:datetime) -> dict:
        total_days = (end_date - start_date).days + 1
        generation = {}

        if total_days <= 0:
            print(format_generation_summary(generation))
            return generation

        payload = self._daily_generation_payload(start_date, end_date)

        data = self._request_daily_generation(payload)
        generation = parse_generation_series(data, start_date, end_date)
        
        print(format_generation_summary(generation))
        
        return generation
    
    def get_power_station_generated_every_five_minutes_per_day(self, date:datetime) -> dict:
        
        day_powers = {} 
        
        day = date.strftime('%Y-%m-%d')
        
        payload = {
            'id' : self.system_id,
            'date' : day
        }
        
        count_request = 0
        data = {}
        
        while(not data and count_request < self.__n_max_request_retry):
        
            count_request += 1
            method = GetPowerStationPacByDayForApp
            data = self.__call(method, payload)
        
            if not data:
                self._logger.warning(f'Request count={count_request}, Method: {method}, missing data.')
                
        if (not data or "pacs" not in data or not data['pacs']):
            
            day_powers['NO_DATA'] = 0
            
            return day_powers
        
        for item in data['pacs']:
                      
            aux_date = date.strptime(item['date'], '%m/%d/%Y %H:%M:%S')
            key_day = aux_date.strftime('%Y-%m-%d %H:%M:%S')
            
            day_powers[key_day] = int(item['pac'])
        
        return day_powers
    
    def get_power_station_monitor_detail(self, year:int, month:int) -> dict:
        
        data_returned = {} 
        
        if year < 0 or month < 1 or month > 12:
            print(f'Error! Month: {month}. Year: {year}')
            return data_returned
                
        print(f'Month : {month} | Year: {year}')
        
        date = datetime(year=year, month=month, day=1)
        date_str = date.strftime("%Y-%m-%d")
        
        payload = {
            # "date": "2023-04-1",
            'date' : date_str,
            "is_report": 2,
            "page_index": 1,
            "page_size": 5
        }
        
        count_request = 0
        data = {}
        
        while(not data and count_request < self.__n_max_request_retry):
        
            count_request += 1
            method = ReportDataV1GetPowerStationPowerReportDetialByMonth
            data = self.__call(method, payload)
        
            if not data:
                self._logger.warning(f'Request count={count_request}, Method: {method}, missing data.')
        
        if (not data):
            
            data_returned['NO_DATA'] = 0
            
            return data_returned
        
        power_stations_info = []
        
        # print(json.dumps(data, indent=2))
        
        for item in data['list']:
            power_stations_info.append({
                'PowerStationId': item['pw_id'],
                'PowerStationOwnerId': item['owner_id'],
                'PowerStationInformation' :  item['pw_name'],
                'PowerStationAddress' :  item['address'],
                'PowerStationKwCapacity' :  item['capacity'],
                'PowerStationMonthPower' :  item['month_power'],
                'PowerStationTotalPower' :  item['total_power'],
                'ContactEmail' :  item['email'],
            })
        
        return power_stations_info