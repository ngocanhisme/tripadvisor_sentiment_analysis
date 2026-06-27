from datetime import date, datetime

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
    scrape_raw_html = BashOperator(
        task_id="scrape_raw_html",
        bash_command=(
            f"python {PROJECT_DIR}/scraperAPI/primary_page_scraper.py "
            "--site tripadvisor "
            f"--url-file {PROJECT_DIR}/scraperAPI/spot_links.jsonl "
            "--all "
            "--bucket raw "
            "--prefix tripadvisor/primary_pages "
            "--max-workers 5"
        ),
    )

    today = date.today().strftime("%b-%d-%Y")
    parse_html = BashOperator(
        task_id="parse_html",
        bash_command=(
            f"python {PROJECT_DIR}/transform/clean.py "
            "--site tripadvisor "
            "--minio "
            "--all "
            "--save-cleaned "
            "--bucket raw "
            "--prefix tripadvisor/primary_pages "
            "--cleaned-bucket cleaned "
            f"--partition-date {today} "
            "--breadcrumb-prefix tripadvisor/breadcrumbs "
            "--review-prefix tripadvisor/reviews"
        ),
    )

    duckdb_cleaning = BashOperator(
        task_id="duckdb_cleaning",
        bash_command=(
            f"python {PROJECT_DIR}/clean2.py "
            f"--partition-date {today} "
        ),
    )

    scrape_raw_html >> parse_html >> duckdb_cleaning
