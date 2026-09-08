import ast
import json

import requests
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    from common.project_paths import bootstrap_project_path, load_project_env
except ModuleNotFoundError:
    import sys
    from pathlib import Path

    scripts_dir = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(scripts_dir))
    from common.project_paths import bootstrap_project_path, load_project_env

bootstrap_project_path()
load_project_env()

from common.object_names import html_object_name_from_url
from common.storage import ensure_bucket, get_minio_client, read_html_from_minio, upload_bytes
from sites import get_site_config


def fetch_page_via_scraperapi(url, api_key=None, country_code='us', device_type='desktop'):
    params = {
        'api_key': api_key or os.environ.get('SCRAPERAPI_KEY'),
        'url': url,
        'country_code': country_code,
        'device_type': device_type,
    }
    resp = requests.get('https://api.scraperapi.com/', params=params, timeout=30)
    resp.raise_for_status()
    return resp


def scrape_and_store(url, bucket='raw', prefix='tripadvisor/primary_pages', minio_client=None, scraperapi_key=None):
    client = minio_client or get_minio_client()

    resp = fetch_page_via_scraperapi(url, api_key=scraperapi_key)
    html = resp.content

    object_name = html_object_name_from_url(url, prefix=prefix)
    upload_bytes(client, bucket, object_name, html, content_type='text/html')

    return {'url': url, 'html_object': object_name}


def scrape_and_store_urls(urls, bucket='raw', prefix='tripadvisor/primary_pages', minio_client=None, scraperapi_key=None, max_workers=10):
    client = minio_client or get_minio_client()
    ensure_bucket(client, bucket)

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(scrape_and_store, url, bucket, prefix, client, scraperapi_key): url for url in urls}
        for future in as_completed(futures):
            url = futures[future]
            try:
                results.append(future.result())
            except Exception as exc:
                results.append({'url': url, 'error': str(exc)})
    return results


def parse_url_file_entry(line, line_number):
    stripped = line.strip()
    if not stripped or stripped.startswith('#') or stripped.startswith('//'):
        return None

    try:
        entry = json.loads(stripped)
    except json.JSONDecodeError:
        try:
            entry = ast.literal_eval(stripped)
        except (ValueError, SyntaxError) as exc:
            raise ValueError(f"line {line_number}: invalid JSON object") from exc

    if not isinstance(entry, dict):
        raise ValueError(f"line {line_number}: expected an object")
    if not entry.get('url'):
        raise ValueError(f"line {line_number}: missing 'url'")

    try:
        entry['comments'] = int(entry.get('comments', 0))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"line {line_number}: 'comments' must be an integer") from exc

    return entry


def tripadvisor_html_scraper():
    import argparse

    parser = argparse.ArgumentParser(description='Scrape primary page and save to MinIO')
    parser.add_argument('--site', default='tripadvisor', help='Site config to use')
    parser.add_argument('--bucket', default=os.environ.get('MINIO_BUCKET', 'raw'), help='MinIO bucket name')
    parser.add_argument('--prefix', help='Object prefix in bucket. Defaults to the site raw_prefix')
    parser.add_argument('--minio-host', help='MinIO host (host:port)')
    parser.add_argument('--minio-access', help='MinIO access key')
    parser.add_argument('--minio-secret', help='MinIO secret key')
    parser.add_argument('--scraperapi-key', help='ScraperAPI key')
    parser.add_argument('--max-workers', type=int, default=1, help='Number of concurrent scraper workers')
    parser.add_argument('--url-file', type=str, help='File containing URLs to scrape')
    parser.add_argument('--all', action='store_true', help='Compatibility flag; URL expansion is controlled by the site config')

    args = parser.parse_args()
    site_config = get_site_config(args.site)
    prefix = args.prefix or site_config.raw_prefix
    client = get_minio_client(host=args.minio_host, access_key=args.minio_access, secret_key=args.minio_secret)

    urls = []
    with open(args.url_file, 'r', encoding='utf-8') as f:
        for line_number, line in enumerate(f, start=1):
            u = parse_url_file_entry(line, line_number)
            if u is None:
                continue
            urls.extend(site_config.expand_url_entry(u))

    if args.max_workers and args.max_workers > 1:
        results = scrape_and_store_urls(urls, bucket=args.bucket, prefix=prefix, minio_client=client, scraperapi_key=args.scraperapi_key, max_workers=args.max_workers)
        for result in results:
            if 'error' in result:
                print('Error scraping', result['url'], result['error'])
            else:
                print('Stored:', result)
        print(f"Total pages scraped: {len(results)}")
    else:
        page_count = 0
        for url in urls:
            try:
                result = scrape_and_store(url, bucket=args.bucket, prefix=prefix, minio_client=client, scraperapi_key=args.scraperapi_key)
                print('Stored:', result)
                page_count += 1
            except Exception as e:
                print('Error scraping', url, e)
        print(f"Total pages scraped: {page_count}")

if __name__ == '__main__':
    tripadvisor_html_scraper()

## python scraperAPI/primary_page_scraper.py "https://example.com"
