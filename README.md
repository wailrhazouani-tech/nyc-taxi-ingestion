# NYC Green Taxi Ingestion

A small data pipeline that reads NYC TLC green taxi trip records (September 2026) and the taxi zone lookup table, cleans them with pandas, loads them into PostgreSQL running in Docker, and answers a few questions with SQL.

## Data

Download these files from the [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) page and put them in a `data/` folder (the folder is ignored by Git):

- `green_tripdata_2026-09.parquet`: green taxi trips for September 2026
- `taxi_zone_lookup.csv`: the zone lookup table

## Run with Docker Compose

Requires [Docker](https://docs.docker.com/get-docker/) with the Compose plugin. For this workflow, PostgreSQL, pgAdmin, and the Python ingestion run in containers; you do not need to install Python or `uv` locally.

**1. Download the data**

Put `green_tripdata_2026-09.parquet` and `taxi_zone_lookup.csv` in the `data/` folder described above.

On SELinux-enabled hosts, add `,Z` to the ingestion bind mount in `compose.yaml` (`./data:/data:ro,Z`) so the container can read the files. Leave it off on other hosts for broader Docker compatibility.

**2. Configure the services**

```bash
cp .env.example .env
```

Fill in the PostgreSQL credentials and pgAdmin email and password in `.env`. For a local-only setup, for example:

```dotenv
POSTGRES_USER=root
POSTGRES_PASSWORD=root
POSTGRES_DB=ny_taxi
PGADMIN_DEFAULT_EMAIL=admin@admin.com
PGADMIN_DEFAULT_PASSWORD=admin
```

These example credentials are for a throwaway container bound to localhost. Do not reuse them for anything else. PostgreSQL uses port `5432` and pgAdmin uses port `8080` by default; both bind to localhost.

**3. Start the database and pgAdmin**

```bash
docker compose up -d db pgadmin
docker compose ps
```

Wait until `db` reports as healthy.

**4. Run the ingestion**

```bash
docker compose --profile ingest run --build --rm ingest
```

The `--build` option builds or updates the image before running. Ingestion cleans the data and loads the `trips` and `zones` tables. By default, it uses the two filenames above; set `TRIPS_FILE` and `ZONES_FILE` in `.env` to use different names. The summary reports how many rows each cleaning rule removed.

**5. Check the result**

```bash
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT COUNT(*) FROM trips;"'
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT COUNT(*) FROM zones;"'
```

Expected counts: 43,802 trips and 265 zones. To run the queries in `sql/queries.sql`:

```bash
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/queries.sql
```

**pgAdmin (optional):** Open <http://localhost:8080> and log in with the email and password from `.env`. Register a server with host `db`, port `5432`, and the PostgreSQL credentials from `.env`. Use `db`, not `localhost`: services inside the Compose network connect to each other by service name.

**Stop the services**

```bash
docker compose down
```

PostgreSQL data is stored in the explicitly named `nyc-taxi-pgdata` volume. pgAdmin settings are stored separately in the Compose-managed `pgadmin_data` volume. `docker compose down` keeps both; `docker compose down -v` deletes both volumes and their data.

## Run locally with uv (alternative)

For local development, start the database with `docker compose up -d db`, install [uv](https://docs.astral.sh/uv/) and Python 3.14 or newer, then run:

```bash
uv sync
uv run --env-file .env python src/nyc_taxi_ingestion/ingest.py \
  --trips-path data/green_tripdata_2026-09.parquet \
  --zones-path data/taxi_zone_lookup.csv
```

The local process connects to PostgreSQL at `localhost` using `.env`. By default, ingestion replaces the `trips` and `zones` tables on each run. Run `uv run --env-file .env python src/nyc_taxi_ingestion/ingest.py --help` to see all options, including table names, date range, chunk size, and `--if-exists`.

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
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/queries.sql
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