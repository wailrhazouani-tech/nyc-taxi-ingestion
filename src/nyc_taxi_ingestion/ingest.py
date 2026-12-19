import argparse
from pathlib import Path
import re
import os

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.engine import URL

START_DATE = "2026-09-01"
END_DATE = "2026-10-01"
DISTANCE_LIMIT = 500  # miles

def to_snake_case(name: str) -> str:
    """
    Convert a column name to snake_case.

    Args:
        name (str): The input string.

    Returns:
        str: The converted string in snake_case.
    """
    name = name.strip()
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    name = re.sub(r"[\s\-]+", "_", name)
    return name.lower()

def apply_rule(df: pd.DataFrame,
               keep_mask: pd.Series,
               rule_name: str,
               log: list[tuple[str, int]],
               ) -> pd.DataFrame:
    """
    Keep only the rows where keep_mask is True, and record how many were removed.
    """
    before = len(df)
    df = df[keep_mask].copy()
    after = len(df)
    dropped = before - after
    log.append((rule_name, dropped))
    return df

def extract_zones(path: str | Path) -> pd.DataFrame:
    """
    Extract zones data from a CSV file.

    Args:
        path (str | Path): The path to the CSV file.

    Returns:
        pd.DataFrame: The extracted zones data.
    """
    return pd.read_csv(path)

def extract_trips(path: str | Path) -> pd.DataFrame:
    """
    Extract trips data from a parquet file.

    Args:
        path (str | Path): The path to the parquet file.

    Returns:
        pd.DataFrame: The extracted trips data.
    """
    return pd.read_parquet(path)

def transform_zones(df: pd.DataFrame) -> pd.DataFrame:
    """
    Renames columns and fills N/A with "Unknown"
    Args:
        df (pd.DataFrame): The input zones DataFrame.

    Returns:
        pd.DataFrame: The transformed zones DataFrame.
    """
    df = df.copy()
    df.columns = [to_snake_case(col) for col in df.columns]
    cols_to_fill = ["borough", "zone", "service_zone"]
    df[cols_to_fill] = df[cols_to_fill].fillna("Unknown")
    return df

def transform_trips(df: pd.DataFrame,
                    start_date: str = START_DATE,
                    end_date: str = END_DATE,
                    ) -> tuple[pd.DataFrame, list[tuple[str, int]]]:
    """
    Applies the cleaning rules, dtype changes, and renaming.

    Args:
        df (pd.DataFrame): The input trips DataFrame.
        start_date (str): First pickup date to keep (inclusive), e.g. "2026-09-01".
        end_date (str): Pickup date to stop at (exclusive), e.g. "2026-10-01".

    Returns:
        tuple: A tuple containing the transformed trips DataFrame and a log of (rule name, rows removed).
    """
    df = df.copy()
    log : list[tuple[str, int]] = []

    # Apply the cleaning rules
    df = apply_rule(
        df,
        df["lpep_pickup_datetime"].between(start_date, end_date, inclusive="left"),
        f"Pickup outside {start_date} to {end_date}",
        log
    )
    
    df = apply_rule(
        df,
        df["lpep_pickup_datetime"] < df["lpep_dropoff_datetime"],
        "Dropoff not after pickup",
        log
    )

    df = apply_rule(
        df,
        df["trip_distance"] > 0,
        "Zero or negative trip distance",
        log
    )

    df = apply_rule(
        df,
        df["fare_amount"] > 0,
        "Zero or negative fare",
        log
    )

    df = apply_rule(
        df,
        df["trip_distance"] < DISTANCE_LIMIT,
        f"Trip distance of {DISTANCE_LIMIT} miles or more",
        log
    )

    # Drop the ehail_fee column
    df = df.drop(columns=["ehail_fee"], errors="ignore")

    # Convert data types
    df = df.astype({
        "RatecodeID": "Int64",
        "passenger_count": "Int64",
        "payment_type": "Int64",
        "trip_type": "Int64",
    })

    # Rename columns to snake_case
    df.columns = [to_snake_case(col) for col in df.columns]

    return df, log



def load_table(df: pd.DataFrame, table_name: str, engine: Engine, if_exists: str = "replace", chunksize: int = 10_000) -> None:
    """
    Load a DataFrame into a PostgreSQL table.

    Args:
        df (pd.DataFrame): The DataFrame to load.
        table_name (str): The name of the target table.
        engine (Engine): SQLAlchemy engine for the database connection.
        if_exists (str): "replace" (default), "append", or "fail".
        chunksize (int): The number of rows to insert at a time.
    """
    df.to_sql(table_name, con=engine, if_exists=if_exists, index=False, chunksize=chunksize)

def parse_args() -> argparse.Namespace:
    """
    Read the command-line arguments.

    Required: --trips-path, --zones-path
    Optional: 
    --user (default from environment), --password (default from environment),
              --db (default from environment), --host (default from environment and localhost), 
              --port (default from environment and 5432),
              --trips-table (default trips), --zones-table (default zones),
              --start-date (default 2026-09-01), --end-date (default 2026-10-01),
              --if-exists (default replace),
              --chunksize (default 10_000)
    """

    parser = argparse.ArgumentParser(description="Ingest NYC Taxi Data")
    parser.add_argument("--trips-path", required=True, help="Path to the trips parquet file")
    parser.add_argument("--zones-path", required=True, help="Path to the zones CSV file")

    parser.add_argument("--user", default=os.environ.get("POSTGRES_USER"), help="Database username")
    parser.add_argument("--password", default=os.environ.get("POSTGRES_PASSWORD"), help="Database password")
    parser.add_argument("--db", default=os.environ.get("POSTGRES_DB"), help="Database name")
    parser.add_argument("--host", default=os.environ.get("POSTGRES_HOST", "localhost"), help="Database host")
    parser.add_argument("--port", type=int, default=int(os.environ.get("POSTGRES_PORT", 5432)), help="Database port")
    
    parser.add_argument("--trips-table", default="trips", help="Name of the trips table")
    parser.add_argument("--zones-table", default="zones", help="Name of the zones table")
    parser.add_argument("--start-date", default=START_DATE, help="Start date for the data range")
    parser.add_argument("--end-date", default=END_DATE, help="End date for the data range")
    parser.add_argument("--if-exists", choices=["replace", "append", "fail"], default="replace", help="Behavior when the table already exists")
    parser.add_argument("--chunksize", type=int, default=10_000, help="Number of rows to insert at a time")

    args = parser.parse_args()

    missing = [
        flag for flag, value in (
            ("--user", args.user),
            ("--password", args.password),
            ("--db", args.db),
        )
        if value is None
    ]
    if missing:
        parser.error(
            f"missing database settings: {', '.join(missing)} "
            "(pass them as arguments or set POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB)"
        )

    return args


def main() -> None:
    """
    Reads the parameters, calls everything in order, and prints a summary.
    """
    args = parse_args()

    # Create the database engine
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=args.user,
        password=args.password,
        host=args.host,
        port=args.port,
        database=args.db,
    )
    engine = create_engine(url)
    print("Created database engine.")

    with engine.connect():
        pass  # Just to test the connection; will raise an error if it fails
    print("Successfully connected to the database.")

    # Extract the data
    raw_zones = extract_zones(args.zones_path)
    print(f"Extracted {len(raw_zones)} rows from zones data.")

    raw_trips = extract_trips(args.trips_path)
    print(f"Extracted {len(raw_trips)} rows from trips data.")

    # Process the data
    zones_df = transform_zones(raw_zones)
    print("Transformed zones data.")

    trips_df, trips_log = transform_trips(raw_trips, start_date=args.start_date, end_date=args.end_date)
    print(f"Transformed trips data:")
    for rule, removed in trips_log:
        print(f"    {rule}: {removed} rows removed")
    print(f"Trips: {len(raw_trips)} read, {len(trips_df)} kept.")

    # Load the data into the database
    load_table(zones_df, args.zones_table, engine, if_exists=args.if_exists, chunksize=args.chunksize)
    print(f"Loaded {len(zones_df)} rows into table '{args.zones_table}'.")

    load_table(trips_df, args.trips_table, engine, if_exists=args.if_exists, chunksize=args.chunksize)
    print(f"Loaded {len(trips_df)} rows into table '{args.trips_table}'.")
    


if __name__ == "__main__":
    main()