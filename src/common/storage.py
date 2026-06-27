import io
import os
from datetime import timezone

from minio import Minio


def get_minio_client(host=None, access_key=None, secret_key=None, secure=False):
    host = host or os.environ.get("MINIO_HOST", "localhost:9000")
    access_key = access_key or os.environ.get("MINIO_ACCESS_KEY", "alanadmin")
    secret_key = secret_key or os.environ.get("MINIO_SECRET_KEY", "alanadmin")
    secure = secure or (os.environ.get("MINIO_SECURE", "false").lower() == "true")
    return Minio(host, access_key=access_key, secret_key=secret_key, secure=secure)


def ensure_bucket(client, bucket_name):
    if not client.bucket_exists(bucket_name):
        client.make_bucket(bucket_name)


def upload_bytes(client, bucket, object_name, data_bytes, content_type="application/octet-stream"):
    data = io.BytesIO(data_bytes)
    client.put_object(bucket, object_name, data, len(data_bytes), content_type=content_type)


def read_object_bytes(client, bucket, object_name):
    response = client.get_object(bucket, object_name)
    try:
        return response.read()
    finally:
        try:
            response.close()
        except Exception:
            pass
        try:
            response.release_conn()
        except Exception:
            pass


def read_html_from_minio(client, bucket, object_name, encoding="utf-8"):
    return read_object_bytes(client, bucket, object_name).decode(encoding)


def normalize_datetime(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def list_objects_modified_after(client, bucket, prefix, suffix=None, modified_after=None):
    cutoff = normalize_datetime(modified_after)
    objects = []
    for obj in client.list_objects(bucket, prefix=prefix, recursive=True):
        object_name = obj.object_name
        if suffix and not object_name.endswith(suffix):
            continue

        last_modified = normalize_datetime(obj.last_modified)
        if cutoff and last_modified and last_modified < cutoff:
            continue

        objects.append((object_name, last_modified))

    objects.sort(key=lambda item: item[0])
    return objects
