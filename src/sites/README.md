# Site and Extractor Extension Guide

## Add another extracted dataset from saved HTML

1. Create an extractor function that accepts `(tree, context)`.
2. Return a dict for one row, or a list of dicts for many rows.
3. Add an `ExtractorSpec` to the site's `extractors` list.

Example:

```python
def extract_hours(tree, context):
    return {"hours_text": "..."}

ExtractorSpec(
    name="hours",
    extract=extract_hours,
    output_prefix="tripadvisor/hours",
    columns=["hours_text", "source_object"],
    many=False,
)
```

The parser writes the result to:

```text
cleaned/<output_prefix>/<partition_date>/<source_html_name>.parsed.parquet
```

You can override a destination at runtime:

```bash
python transform/clean.py --site tripadvisor --minio --all --save-cleaned \
  --output-prefix hours=tripadvisor/custom_hours
```

## Add another website

1. Create `scripts/sites/<site_name>.py`.
2. Define a `CONFIG = SiteConfig(...)` with:
   - `name`: CLI value for `--site`
   - `raw_prefix`: where raw HTML is saved in MinIO
   - `expand_url_entry`: converts one URL-file row into one or more URLs
   - `extractors`: extractor specs for saved HTML
3. Register it in `scripts/sites/registry.py`.

Then use:

```bash
python scraperAPI/primary_page_scraper.py --site <site_name> --url-file <urls.jsonl>
python transform/clean.py --site <site_name> --minio --all --save-cleaned
```
