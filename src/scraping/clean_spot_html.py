import json
import os
import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup

# Define directories globally
DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), 'downloaded_pages')
OUTPUT_FILE = os.path.join(os.path.dirname(__file__), 'spot_links.jsonl')


def parse_review_count(card_wrapper):
    """Extracts the integer review count from a card wrapper."""
    div = card_wrapper.find('div', attrs={'data-automation': 'bubbleReviewCount'})
    if not div:
        return 0

    text = div.get_text(separator=' ', strip=True)
    m = re.search(r"([0-9,]+)", text)
    if not m:
        return 0

    num = m.group(1).replace(',', '')
    try:
        return int(num)
    except ValueError:
        return 0


def extract_links_from_html(html_snippet):
    """Parses a single HTML snippet to grab URLs and review counts."""
    soup = BeautifulSoup(html_snippet, 'html.parser')
    results = []

    for card_wrapper in soup.find_all('div', attrs={'data-automation': 'cardWrapper'}):
        link_tag = card_wrapper.find('a', href=True)
        if not link_tag:
            continue

        href_link = link_tag['href']
        full_url = urljoin('https://www.tripadvisor.com', href_link)
        comments = parse_review_count(card_wrapper)

        print(f"Extracted Link: {full_url} (comments: {comments})")
        results.append({'url': full_url, 'comments': comments})

    return results


def extract_links_from_downloaded_pages():
    """Iterates through the target directory and parses all HTML files."""
    all_results = []

    if not os.path.exists(DOWNLOAD_DIR):
        print(f"Error: The directory '{DOWNLOAD_DIR}' does not exist.")
        return []

    for filename in sorted(os.listdir(DOWNLOAD_DIR)):
        if not filename.endswith('.html'):
            continue

        path = os.path.join(DOWNLOAD_DIR, filename)
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            html_snippet = f.read()

        page_results = extract_links_from_html(html_snippet)
        all_results.extend(page_results)
        print(f'[{filename}] extracted {len(page_results)} cardWrapper links')

    # Preserve order while deduplicating by url
    seen = set()
    unique = []
    for item in all_results:
        if item['url'] in seen:
            continue
        seen.add(item['url'])
        unique.append(item)

    return unique


def write_spot_links_jsonl(results):
    """Writes the final results array out to a JSONL file."""
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as out:
        for item in results:
            json.dump(item, out)
            out.write('\n')

    print(f'Wrote {len(results)} unique links to {OUTPUT_FILE}')


# This block MUST be completely flush against the left margin
if __name__ == '__main__':
    print("Starting link extraction script...")
    results = extract_links_from_downloaded_pages()
    write_spot_links_jsonl(results)
