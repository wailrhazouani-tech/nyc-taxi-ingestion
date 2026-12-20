-- 1. How many trips started each day?
SELECT
    DATE(lpep_pickup_datetime) AS pickup_date,
    COUNT(*) AS trip_count
FROM trips
GROUP BY pickup_date
ORDER BY pickup_date;

-- 2. What is the average fare for each hour of the day?
SELECT
    EXTRACT(HOUR FROM lpep_pickup_datetime)::int AS pickup_hour,
    ROUND(AVG(fare_amount)::numeric, 2) AS average_fare,
    COUNT(*) AS trip_count
FROM trips
GROUP BY pickup_hour
ORDER BY pickup_hour;

-- 3. Which are the 10 busiest pickup zones?
SELECT
    z.location_id,
    z.zone,
    COUNT(*) AS trip_count
FROM trips AS t
INNER JOIN zones AS z
    ON t.pu_location_id = z.location_id
GROUP BY z.location_id, z.zone
ORDER BY trip_count DESC
LIMIT 10;

-- 4. What is the longest trip distance each day?
SELECT
    DATE(lpep_pickup_datetime) AS pickup_date,
    MAX(trip_distance) AS longest_trip_distance
FROM trips
GROUP BY pickup_date
ORDER BY pickup_date;

-- Check: daily counts add up to the total number of trips (expect 43802)
SELECT SUM(trip_count) AS total_trips
FROM (
    SELECT COUNT(*) AS trip_count
    FROM trips
    GROUP BY DATE(lpep_pickup_datetime)
) AS daily;