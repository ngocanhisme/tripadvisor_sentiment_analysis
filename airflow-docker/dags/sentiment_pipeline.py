from datetime import datetime, date

from airflow import DAG
from airflow.operators.bash import BashOperator


PROJECT_DIR = "/opt/project"

default_args = {
    "owner": "alan",
    "start_date": datetime(2026, 1, 1),
    "retries": 2,
    "retry_delay": 300,  # 5 minutes
}

with DAG(
    dag_id="sentiment_pipeline",
    default_args=default_args,
    schedule="@monthly",
    catchup=False,
    tags=["sentiment", "minio", "duckdb"],
) as dag:
    # overwrite tripadvisor pages
    scrape_raw_html = BashOperator(
        task_id="scrape_raw_html",
        bash_command=(
            f"python {PROJECT_DIR}/src/scraping/scrape_primary_pages.py "
            "--site tripadvisor "
            f"--url-file {PROJECT_DIR}/src/scraping/spot_links.jsonl "
            "--all "
            "--bucket raw "
            "--prefix tripadvisor/primary_pages "
            "--max-workers 5"
        ),
    )
    # parse only files modified-after today() 00:00:00 by default 
    # and save to today() cleaned-bucket directory by default
    parse_html = BashOperator(
        task_id="parse_html",
        bash_command=(
            f"python {PROJECT_DIR}/src/processing/clean_html.py "
            "--site tripadvisor "
            "--minio "
            "--all "
            "--save-cleaned "
            "--bucket raw "
            "--prefix tripadvisor/primary_pages "
            "--cleaned-bucket cleaned "
            "--breadcrumb-prefix tripadvisor/breadcrumbs "
            "--review-prefix tripadvisor/reviews "
        ),
    )
    # clean only files in today() cleaned-bucket directory by default
    duckdb_cleaning = BashOperator(
        task_id="duckdb_cleaning",
        bash_command=(
            f"python {PROJECT_DIR}/src/pipelines/merge_cleaned_reviews.py "
        ),
    )

    scrape_raw_html >> parse_html >> duckdb_cleaning