from datetime import date
import os
import argparse

import duckdb

from project_paths import bootstrap_project_path, load_project_env

bootstrap_project_path()
load_project_env()

minio_host = os.environ.get("MINIO_HOST", "localhost:9000")
minio_access_key = os.environ.get("MINIO_ACCESS_KEY", "alanadmin")
minio_secret_key = os.environ.get("MINIO_SECRET_KEY", "alanadmin")
minio_secure = os.environ.get("MINIO_SECURE", "false").lower()

parser = argparse.ArgumentParser(description="Merge cleaned Tripadvisor reviews into gold")
parser.add_argument(
    "--partition-date",
    default=os.environ.get("PARTITION_DATE", date.today().strftime("%b-%d-%Y")),
    help="Cleaned reviews partition folder to load, e.g. May-29-2026",
)
args = parser.parse_args()
date_partition = args.partition_date.strip("/")

# Initialize an in-memory DuckDB connection
con = duckdb.connect()

# Install and load the extension required for S3/MinIO
con.execute("INSTALL httpfs;")
con.execute("LOAD httpfs;")

# Create the secret to authenticate with MinIO
con.execute(f"""
    CREATE SECRET minio_secret (
        TYPE S3,
        KEY_ID '{minio_access_key}',
        SECRET '{minio_secret_key}',
        ENDPOINT '{minio_host}',
        URL_STYLE 'path',
        USE_SSL '{minio_secure}'
    );
""")

# --- STEP 1: Initialize the Local Table ---
# Create the table with a Primary Key so DuckDB knows how to identify duplicates
con.execute("""
    CREATE TABLE cleaned_reviews (
        author_id VARCHAR, 
        rating INTEGER,
        review_title VARCHAR,
        timestamp TIMESTAMP,
        traveler VARCHAR,
        review_comment VARCHAR,
        geo_id VARCHAR,
        detail_id VARCHAR,
        PRIMARY KEY (geo_id, detail_id, author_id)
    );
""")

con.execute("""
    CREATE TABLE breadcrumb_data (
        breadcrumb VARCHAR,
        rating_value FLOAT,
        latitude FLOAT,
        longitude FLOAT,
        geo_id VARCHAR,
        detail_id VARCHAR,
        page_url VARCHAR,
        description VARCHAR,
        PRIMARY KEY (geo_id, detail_id)
    );
""")

# --- STEP 2: Load Existing 'Gold' Data ---
# We use a try-except block because on the very first run of this script, 
# the 'gold' folder won't exist yet, which would throw an error.
try:
    con.execute("""
        INSERT INTO cleaned_reviews
        SELECT
            author_id,
            rating,
            review_title,
            timestamp,
            traveler,
            review_comment,
            geo_id,
            detail_id
        FROM read_parquet('s3://gold/tripadvisor/reviews/*.parquet', union_by_name = true);
    """)
    print("Loaded existing gold data for deduplication.")
except duckdb.Error:
    print("No existing gold data found. Starting fresh.")

try:
    con.execute("""
        INSERT INTO breadcrumb_data
        SELECT
            breadcrumb,
            rating_value,
            latitude,
            longitude,
            geo_id,
            detail_id,
            page_url,
            description,
        FROM read_parquet('s3://gold/tripadvisor/breadcrumbs/*.parquet', union_by_name = true);
    """)
    print("Loaded existing breadcrumb data for deduplication.")
except duckdb.Error:
    print("No existing breadcrumb data found. Starting fresh.")

# --- STEP 3: Create View for New Raw Data ---
con.execute(f"""
    CREATE VIEW all_raw_reviews AS 
    SELECT
        author_id,
        TRY_CAST(rating AS INTEGER) AS rating,
        review_title,
        timestamp,
        traveler,
        review_comment,
        geo_id,
        detail_id
    FROM read_parquet(
        's3://cleaned/tripadvisor/reviews/{date_partition}/**/*.parquet',
        union_by_name = true
    );
""")

con.execute(f"""
    CREATE VIEW all_breadcrumb_data AS 
    SELECT
        breadcrumb,
        rating_value,
        latitude,
        longitude,
        geo_id,
        detail_id,
        page_url,
        description
            
    FROM (
        SELECT *
        FROM read_parquet(
            's3://cleaned/tripadvisor/breadcrumbs/{date_partition}/**/*.parquet',
            union_by_name = true
        )
    );
""")

# --- STEP 4: Upsert New Data (The Merge) ---
# This inserts new rows and updates existing ones if the author_id already exists in the gold data
con.execute("""
    INSERT INTO cleaned_reviews
    SELECT 
        author_id,
        rating,
        TRIM(review_title) AS review_title,
        TRY_STRPTIME(timestamp, '%b %Y') AS timestamp,
        traveler,
        COALESCE(review_comment, 'No comment provided') AS review_comment,
        geo_id,
        detail_id
    FROM all_raw_reviews
    WHERE rating BETWEEN 1 AND 5
      AND author_id IS NOT NULL
      AND geo_id IS NOT NULL
      AND detail_id IS NOT NULL
      
    ON CONFLICT (geo_id, detail_id, author_id) DO UPDATE 
    SET 
        rating = EXCLUDED.rating,
        review_title = EXCLUDED.review_title,
        timestamp = EXCLUDED.timestamp,
        traveler = EXCLUDED.traveler,
        review_comment = EXCLUDED.review_comment;
""")

con.execute("""
    INSERT INTO breadcrumb_data
    SELECT 
        breadcrumb,
        rating_value,
        latitude,
        longitude,
        geo_id,
        detail_id,
        page_url,
        description
    FROM all_breadcrumb_data
    WHERE geo_id IS NOT NULL
      AND detail_id IS NOT NULL
      AND page_url IS NOT NULL
      
    ON CONFLICT (geo_id, detail_id) DO UPDATE 
    SET 
        breadcrumb = EXCLUDED.breadcrumb,
        rating_value = EXCLUDED.rating_value,
        latitude = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude,
        page_url = EXCLUDED.page_url,
        description = EXCLUDED.description;
""")

# Optional: Verify the clean data by fetching a pandas DataFrame
df1 = con.execute("SELECT * FROM cleaned_reviews LIMIT 5;").df()
df2 = con.execute("SELECT * FROM breadcrumb_data LIMIT 5;").df()
print(df1)
print(df2)


# --- STEP 5: Overwrite Gold Data in MinIO ---
# We use OVERWRITE_OR_IGNORE so DuckDB can safely replace the existing files in the directory
con.execute("""
    COPY cleaned_reviews 
    TO 's3://gold/tripadvisor/reviews/gold_reviews.parquet' 
    (FORMAT PARQUET);
""")
con.execute("""
    COPY breadcrumb_data 
    TO 's3://gold/tripadvisor/breadcrumbs/gold_breadcrumbs(1).parquet' 
    (FORMAT PARQUET);
""")

print("Data successfully cleaned, deduplicated, and loaded back to MinIO.")
