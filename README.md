# TripAdvisor Sentiment Data Engineering Pipeline

A production-ready data engineering project that captures, transforms, and stores tourist review data for sentiment analysis and aspect extraction. This repository demonstrates a containerized ELT workflow built for reliability, observability, and repeatable dataset generation.

## Value Proposition

This project automates the collection and preprocessing of TripAdvisor review data through a structured pipeline, turning raw HTML into clean review artifacts and training-ready sentiment datasets. It is designed for teams that need a reproducible, local-first analytics workflow with clear separation between ingestion, transformation, and storage.

## Key Features

- End-to-end orchestration using Apache Airflow with monthly scheduled DAGs and retry semantics.
- TripAdvisor scraping pipeline that ingests raw HTML pages into MinIO as an S3-compatible local data lake.
- HTML parsing and review extraction with Python transformation scripts to produce cleaned review and breadcrumb datasets.
- DuckDB-based downstream processing for local OLAP-style cleaning and feature engineering.
- Proven dataset generation for sentiment modeling, including multi-label aspect vectors and sentence-pair classification examples.
- Container-first architecture using Docker Compose for consistent developer and CI/CD environments.

## Architecture & Data Flow

The pipeline is intentionally modular:

1. `src/scraping/scrape_primary_pages.py` crawls TripAdvisor pages and writes raw page content to MinIO under `raw/`.
2. `src/processing/clean_html.py` reads raw HTML from MinIO, extracts structured review and breadcrumb content, and writes cleaned artifacts back to MinIO under `cleaned/`.
3. `src/pipelines/merge_cleaned_reviews.py` runs downstream DuckDB transformations and materializes analytical datasets, including multi-label sentiment output and sentence-pair records.
4. Apache Airflow manages the orchestration, ensuring task dependencies, retries, and environment isolation via CeleryExecutor, Redis, and PostgreSQL.

This design separates storage from compute, allowing the same underlying data lake to be reused across different processing stages and future model-serving layers.

## Tech Stack & Why

- **Python**: selected for its rich data engineering and NLP ecosystem. It enables rapid development of scraping, parsing, and dataset generation while preserving readability and maintainability.
- **Apache Airflow**: chosen for production-grade orchestration, clear DAG dependency management, retry behavior, and support for Celery-based distributed execution.
- **Docker Compose**: used to enforce a Docker-first workflow, isolate dependencies, and guarantee environment consistency across local development and deployment.
- **MinIO**: adopted as a local S3-compatible object store to model a production data lake without external cloud services. It simplifies data partitioning and supports portable storage operations.
- **DuckDB**: selected for local OLAP-style analytics and feature engineering due to its high performance on parquet-like datasets and low setup overhead.
- **PostgreSQL + Redis**: used as Airflow metadata and Celery broker backends, respectively, to ensure robustness under asynchronous task execution.

## Quick Start / Local Setup

```bash
# 1. Clone the repo
git clone <repo-url> sentiment-analysis
cd sentiment-analysis

# 2. Create the environment file if needed
# Edit .env as needed for MinIO access keys and Airflow configuration

# 3. Build and start the containers
docker compose up -d --build
```

After startup:

- Airflow UI: `http://localhost:8080`
- MinIO console: `http://localhost:9001`
- MinIO API: `http://localhost:9000`

### Run the pipeline

The primary pipeline is defined in `airflow-docker/dags/sentiment_pipeline.py`.
The DAG sequence is:

- `scrape_raw_html`
- `parse_html`
- `duckdb_cleaning`

Use the Airflow UI to trigger runs and inspect task logs.

The Compose file sets `PYTHONPATH=/opt/project/src` so Airflow tasks can import
the project packages mounted under `src/`.

## Project Structure

- `airflow-docker/`: Airflow DAGs, config, and runtime directories.
- `docker-compose.yaml`: Container orchestration for Airflow, Redis, PostgreSQL, and MinIO.
- `src/analysis/`: Exploratory analysis notebooks and supporting data.
- `src/common/`: Shared storage, object naming, and project-path utilities.
- `src/modeling/`: Labeling, data loading, modeling notebooks, and generated outputs.
- `src/pipelines/`: Pipeline entrypoints for downstream data processing.
- `src/processing/`: HTML cleaning and review extraction logic.
- `src/scraping/`: Scraper entrypoints, URL files, and downloaded test pages.
- `src/sites/`: Site-specific configurations and extractors.
- `MinIO/`: Persistent storage mount for the local object store.

## Notes
- Check out `src/modeling/model_training.ipynb` for sentiment modelling approaches.
- The scraper expands a URL entry into review-page pagination based on its `comments` value; comment out entries in `src/scraping/spot_links.jsonl` to exclude them.
- Use `docker compose up -d` to start the existing image without rebuilding it.
- Model training is performed externally on rental platforms and is not included in this repository.
- This project emphasizes data pipeline engineering and dataset preparation rather than model deployment.
