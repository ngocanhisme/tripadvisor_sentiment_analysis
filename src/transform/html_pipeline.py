import io
import os
import re
from datetime import datetime, time, timezone

import pandas as pd
import s3fs
from selectolax.parser import HTMLParser

from common.object_names import build_partitioned_object_name
from common.storage import (
    ensure_bucket,
    get_minio_client,
    list_objects_modified_after,
    read_html_from_minio,
)


def parse_modified_after(value, date_type):
    if not value:
        return None

    try:
        parsed_date = date_type.fromisoformat(value)
        return datetime.combine(parsed_date, time.min, tzinfo=timezone.utc)
    except ValueError:
        pass

    normalized = value.replace("Z", "+00:00")
    try:
        parsed_datetime = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("--modified-after must be YYYY-MM-DD or an ISO datetime") from exc

    if parsed_datetime.tzinfo is None:
        parsed_datetime = parsed_datetime.replace(tzinfo=timezone.utc)
    return parsed_datetime


def load_local_html(path="test.html"):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_html_objects(bucket, prefix, minio_client=None, modified_after=None, limit=None):
    client = minio_client or get_minio_client()
    objects = list_objects_modified_after(
        client,
        bucket=bucket,
        prefix=prefix,
        suffix=".html",
        modified_after=modified_after,
    )
    if limit is not None:
        objects = objects[:limit]
    if not objects:
        raise ValueError(f"No HTML objects found in {bucket}/{prefix} after {modified_after}")

    return [
        (object_name, read_html_from_minio(client, bucket, object_name))
        for object_name, _ in objects
    ]


def parse_html(html_content, site_config):
    tree = HTMLParser(html_content)
    parsed = {}
    for extractor in site_config.extractors:
        parsed[extractor.name] = extractor.extract(tree, parsed)
    return parsed


def parse_html_objects(html_files, site_config):
    return [
        (object_name, parse_html(html_content, site_config))
        for object_name, html_content in html_files
    ]


def standardize_column_name(column, aliases=None):
    normalized = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", str(column))
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", normalized)
    normalized = normalized.lower()
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")
    return (aliases or {}).get(normalized, normalized)


def standardize_dataframe_columns(df, aliases=None):
    standardized = pd.DataFrame(index=df.index)
    for original_column in df.columns:
        column = standardize_column_name(original_column, aliases=aliases)
        series = df[original_column]
        if column in standardized.columns:
            standardized[column] = standardized[column].combine_first(series)
        else:
            standardized[column] = series
    return standardized


def normalize_prefixed_id(value, prefix):
    if pd.isna(value):
        return None

    text = str(value).strip()
    if not text:
        return None
    if text.lower().startswith(prefix):
        return prefix + text[1:]
    if text.isdigit():
        return f"{prefix}{text}"
    return text


def enforce_columns(df, columns, aliases=None, id_prefixes=None):
    df = standardize_dataframe_columns(df, aliases=aliases)
    for column in columns:
        if column not in df.columns:
            df[column] = None
    df = df[columns].copy()

    for column, prefix in (id_prefixes or {}).items():
        if column in df.columns:
            df[column] = df[column].map(lambda value: normalize_prefixed_id(value, prefix))
    return df


def extracted_data_to_dataframe(extracted_data, extractor, source_object, site_config):
    if extractor.many:
        df = pd.DataFrame(extracted_data or [])
        if df.empty:
            df = pd.DataFrame(columns=extractor.columns)
    else:
        df = pd.json_normalize([extracted_data])

    df["source_object"] = source_object
    return enforce_columns(
        df,
        extractor.columns,
        aliases=site_config.column_aliases,
        id_prefixes=site_config.id_prefixes,
    )


def build_s3_filesystem():
    access_key = os.environ.get("MINIO_ACCESS_KEY") or os.environ.get("MINIO_ACCESS")
    secret_key = os.environ.get("MINIO_SECRET_KEY") or os.environ.get("MINIO_SECRET")
    endpoint = os.environ.get("MINIO_ENDPOINT") or os.environ.get("MINIO_HOST") or os.environ.get("MINIO_URL")
    secure = os.environ.get("MINIO_SECURE", "false").lower() == "true"
    if endpoint and "://" not in endpoint:
        endpoint = f"{'https' if secure else 'http'}://{endpoint}"

    client_kwargs = {"endpoint_url": endpoint} if endpoint else {}
    if access_key or secret_key:
        return s3fs.S3FileSystem(key=access_key, secret=secret_key, client_kwargs=client_kwargs)
    return s3fs.S3FileSystem(client_kwargs=client_kwargs)


def write_dataframe_to_minio(df, client, bucket, object_name, fs=None):
    if fs:
        s3_path = f"s3://{bucket}/{object_name}"
        df.to_parquet(
            s3_path,
            engine="pyarrow",
            compression="snappy",
            filesystem=fs,
            index=False,
        )
        return

    buffer = io.BytesIO()
    df.to_parquet(buffer, index=False)
    buffer.seek(0)
    client.put_object(
        bucket,
        object_name,
        buffer,
        buffer.getbuffer().nbytes,
        content_type="application/x-parquet",
    )


def save_parsed_results(
    parsed_results,
    bucket,
    site_config,
    minio_client=None,
    partition_date=None,
    output_prefix_overrides=None,
):
    client = minio_client or get_minio_client()
    ensure_bucket(client, bucket)
    output_prefix_overrides = output_prefix_overrides or {}
    saved_objects = []

    try:
        fs = build_s3_filesystem()
    except Exception:
        fs = None

    for source_object, parsed in parsed_results:
        for extractor in site_config.extractors:
            extracted_data = parsed.get(extractor.name)
            if not extracted_data:
                continue

            output_prefix = output_prefix_overrides.get(extractor.name, extractor.output_prefix)
            object_name = build_partitioned_object_name(
                output_prefix,
                source_object,
                partition_date=partition_date,
            )
            df = extracted_data_to_dataframe(extracted_data, extractor, source_object, site_config)

            try:
                write_dataframe_to_minio(df, client, bucket, object_name, fs=fs)
            except Exception:
                fs = None
                write_dataframe_to_minio(df, client, bucket, object_name)

            saved_objects.append((extractor.name, source_object, object_name))

    return saved_objects
