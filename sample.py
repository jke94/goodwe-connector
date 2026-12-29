from goodwe_connector.cli import main

if __name__ == "__main__":

    """
    This is the entry point for the command-line interface (CLI) of the GoodWe Connector

    How to run it (command examples, one example per line):

    python sample.py power_generation_per_day --date 2026-02-22
    python sample.py power_generation_between_days --start_date 2026-01-01 --end_date 2026-02-21
    python sample.py power_generation_between_days_to_csv --start_date 2026-11-01 --end_date 2026-11-30 --file_name 2026-november.csv --show_info
    python sample.py power_station_grid_export_per_hour_to_csv --date 2026-06-27 --file_name 2026-06-27-grid-export.csv --time_zone LOCAL_STATION
    python sample.py power_station_grid_export_per_hour_by_range_of_days_to_csv --start_date 2026-12-01 --end_date 2026-12-28 --file_name grid-export-from-2026-12-01-to-2026-12-28.csv   --time_zone LOCAL_STATION
    python sample.py power_station_monitor_detail --year 2026 --month 1
    python sample.py power_station_generated_every_five_minutes_per_day --date 2026-01-10
    """

    main()