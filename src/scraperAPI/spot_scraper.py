import hashlib
import os
from pathlib import Path

import requests

try:
    from project_paths import bootstrap_project_path, load_project_env
except ModuleNotFoundError:
    import sys

    scripts_dir = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(scripts_dir))
    from project_paths import bootstrap_project_path, load_project_env

bootstrap_project_path()
load_project_env()

from scraperAPI import spot_url

output_dir = Path(__file__).resolve().parent / 'downloaded_pages'
output_dir.mkdir(exist_ok=True)

for url in spot_url.spot_urls:
    payload = {
        'api_key': os.environ.get('SCRAPERAPI_KEY'),
        'url': url,
        'country_code': 'us',
        'device_type': 'desktop',
        'max_cost': '1000',
        'session_number': '123'
    }
    r = requests.get('https://api.scraperapi.com/', params=payload)
    r.raise_for_status()

    url_hash = hashlib.sha256(url.encode('utf-8')).hexdigest()
    filename = output_dir / f'{url_hash}.html'

    with filename.open('w', encoding='utf-8') as f:
        f.write(r.text)
    print(f'Saved HTML for {url} to {filename}')
