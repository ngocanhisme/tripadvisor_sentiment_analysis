import duckdb
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from scripts.project_paths import bootstrap_project_path, load_project_env
import os

def load_data(query):
    bootstrap_project_path()
    load_project_env()

    minio_host = os.environ.get("MINIO_HOST", "localhost:9000")
    minio_access_key = os.environ.get("MINIO_ACCESS_KEY", "alanadmin")
    minio_secret_key = os.environ.get("MINIO_SECRET_KEY", "alanadmin")
    minio_secure = os.environ.get("MINIO_SECURE", "false").lower()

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
    if query == 'full':
        try:
            prompt_data = con.execute("""
        SELECT 
            r.geo_id, r.detail_id, r.author_id, r.review_title, r.traveler, 
            r.review_comment, r.rating, b.description, b.breadcrumb
        FROM read_parquet('s3://gold/tripadvisor/reviews/*.parquet') AS r
        LEFT JOIN read_parquet('s3://gold/tripadvisor/breadcrumbs/*.parquet') AS b 
            USING (geo_id, detail_id)
        WHERE NOT (r.geo_id = 'g293924' AND r.detail_id = 'd311070');
            """).df()
            print(f"Loaded {len(prompt_data)} rows of full data")
            return prompt_data
        except duckdb.Error:
            print("No existing gold full data found.")
    
    if query == 'reviews':
        try:
            dataset = con.execute("""
                SELECT review_comment, aspect, sentiment, confidence
                FROM read_parquet('s3://gold/tripadvisor/labeled/*.parquet')
                WHERE aspect <> 'ERROR';
            """).df()
            print(f"Loaded {len(dataset)} rows of review data")
            return dataset
        except duckdb.Error:
            print("No existing gold review data found.")

    if query == 'multiple_author':
        try:
            dataset = con.execute("""
                SELECT author_id
                FROM read_parquet('s3://gold/tripadvisor/reviews/*.parquet')
                GROUP BY author_id
                HAVING COUNT(*) >=2;
            """).df()
            print(f"Loaded {len(dataset)} rows of author review data")
            return dataset
        except duckdb.Error as e: 
            print("No existing author data found.", e)
if __name__ == "__main__":
    load_data('full')