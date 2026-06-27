import hashlib
import os
from urllib.parse import urlparse


def normalize_minio_prefix(prefix):
    return (prefix or "").strip("/")


def html_object_name_from_url(url, prefix):
    parsed = urlparse(url)
    url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    host = parsed.netloc.replace(":", "_")
    path = parsed.path.strip("/").replace("/", "_") or "root"
    return f"{normalize_minio_prefix(prefix)}/{host}/{path}_{url_hash}.html"


def build_file_name(source_object_name, suffix):
    source_file_name = os.path.basename(source_object_name)
    if source_file_name.endswith(".html"):
        return source_file_name[:-5] + suffix
    return source_file_name + suffix


def build_partitioned_object_name(prefix, source_object_name, partition_date=None, suffix=".parsed.parquet"):
    parts = [normalize_minio_prefix(prefix)]
    if partition_date:
        parts.append(partition_date.strip("/"))
    parts.append(build_file_name(source_object_name, suffix))
    return "/".join(part for part in parts if part)
