# NYC Green Taxi Ingestion

A small data pipeline that reads NYC TLC green taxi trip records (September 2026) and the taxi zone lookup table, cleans them with pandas, loads them into PostgreSQL running in Docker, and answers a few questions with SQL.

## Data

Download these files from the [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) page and put them in a `data/` folder (the folder is ignored by Git):

- `green_tripdata_2026-09.parquet`: green taxi trips for September 2026
- `taxi_zone_lookup.csv`: the zone lookup table

## Setup

**1. Start PostgreSQL in Docker**

```bash
docker run -d \
  --name nyc-taxi-postgres \
  -e POSTGRES_USER=root \
  -e POSTGRES_PASSWORD=root \
  -e POSTGRES_DB=ny_taxi \
  -v nyc-taxi-pgdata:/var/lib/postgresql/data \
  -p 5432:5432 \
  postgres:17
```

If the container already exists, start it with `docker start nyc-taxi-postgres`.

**2. Install the Python environment** (requires [uv](https://docs.astral.sh/uv/))

```bash
uv sync
```

**3. Configure the database settings**

```bash
cp .env.example .env
```

Then fill in `.env`. For the container above:

```
POSTGRES_USER=root
POSTGRES_PASSWORD=root
POSTGRES_DB=ny_taxi
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
```

## Run the ingestion

```bash
uv run --env-file .env python src/nyc_taxi_ingestion/ingest.py \
  --trips-path data/green_tripdata_2026-09.parquet \
  --zones-path data/taxi_zone_lookup.csv
```

The script prints how many rows each cleaning rule removed and how many rows were loaded. By default it replaces the `trips` and `zones` tables on every run, so it is safe to run repeatedly. Run it with `--help` to see all options (table names, date range, chunk size, `--if-exists`).

## Cleaning rules

46,676 trips are read and 43,802 are kept. Rules are applied in this order:

| Rule | Rows removed |
|---|---|
| Pickup outside 2026-09-01 to 2026-10-01 | 26 |
| Dropoff not after pickup | 26 |
| Zero or negative `trip_distance` | 2,162 |
| Zero or negative `fare_amount` | 655 |
| `trip_distance` of 500 miles or more | 5 |

Other steps: the empty `ehail_fee` column is dropped, code columns are converted to nullable integers, column names are converted to `snake_case`, and the `N/A` placeholders in the zones table become `"Unknown"`. The exploration behind these decisions is in `notebooks/01_data_exploration.ipynb`.

## SQL queries

`sql/queries.sql` has four queries: trips per day, average fare by hour, the ten busiest pickup zones, and the longest trip per day. To run them all:

```bash
docker exec -i nyc-taxi-postgres psql -U root -d ny_taxi < sql/queries.sql
```

`notebooks/02_compare_sql_pandas.ipynb` reproduces the same four answers in pandas and checks that they match the SQL results.

## Known limitations

- About 19% of trips (8,836) come from a source that does not record `RatecodeID`, `passenger_count`, `payment_type`, `trip_type`, `congestion_surcharge` or `store_and_fwd_flag`. These rows are kept, and those columns are null for them.
- Some of the zero-distance trips dropped by the cleaning rules may have been real trips with a missing distance.
- One kept trip covers 126.57 miles in 42 minutes, which is implausible. The cleaning rules only remove distances of 500 miles or more.
- Tables are created by `pandas.to_sql` with default types and no primary or foreign keys.

## Project structure

```
data/         input files (not in Git)
notebooks/    exploration and pandas vs SQL comparison
sql/          SQL queries
src/          ingestion script
```