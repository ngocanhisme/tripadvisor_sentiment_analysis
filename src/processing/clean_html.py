import argparse
import os
from datetime import date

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

from common.storage import get_minio_client, list_objects_modified_after, read_html_from_minio
from sites import get_site_config
from processing.html_pipeline import (
    load_local_html,
    parse_html,
    parse_modified_after,
    save_parsed_results,
)


def default_modified_after():
    return date.today().isoformat() + "T00:00:00"  # Default to today at midnight


def default_partition_date():
    return date.today().strftime("%b-%d-%Y")


def parse_output_prefix_overrides(values):
    overrides = {}
    for value in values or []:
        if "=" not in value:
            raise argparse.ArgumentTypeError(
                "--output-prefix must be in extractor=prefix format"
            )
        extractor_name, prefix = value.split("=", 1)
        overrides[extractor_name.strip()] = prefix.strip()
    return overrides


def build_parser():
    parser = argparse.ArgumentParser(
        description="Extract configured datasets from saved HTML and optionally write parquet to MinIO"
    )
    parser.add_argument("--site", default="tripadvisor", help="Site config to use")
    parser.add_argument("--minio", action="store_true", help="Read HTML from MinIO instead of local test.html")
    parser.add_argument("--all", action="store_true", help="Read and parse all matching HTML files from MinIO")
    parser.add_argument("--save-cleaned", action="store_true", help="Save parsed output to the cleaned MinIO bucket")
    parser.add_argument("--cleaned-bucket", default=os.environ.get("CLEANED_BUCKET", "cleaned"), help="MinIO bucket name for parsed data")
    parser.add_argument("--bucket", default=os.environ.get("MINIO_BUCKET", "raw"), help="MinIO bucket name for source HTML")
    parser.add_argument("--prefix", default=os.environ.get("CLEAN_MINIO_PREFIX"), help="MinIO prefix to read from. Defaults to the site raw_prefix")
    parser.add_argument("--modified-after", default=default_modified_after(), help="Load only .html objects modified on or after this date/datetime")
    parser.add_argument("--partition-date", default=os.environ.get("PARTITION_DATE", default_partition_date()), help="Folder name for saved cleaned objects")
    parser.add_argument("--output-prefix", action="append", default=[], help="Override cleaned prefix as extractor=prefix. Can be repeated")

    parser.add_argument("--breadcrumb-prefix", default=os.environ.get("BREADCRUMB_PREFIX"), help="Compatibility alias for --output-prefix breadcrumb=...")
    parser.add_argument("--review-prefix", default=os.environ.get("REVIEW_PREFIX"), help="Compatibility alias for --output-prefix reviews=...")
    return parser

def build_output_prefix_overrides(args):
    overrides = parse_output_prefix_overrides(args.output_prefix)
    if args.breadcrumb_prefix:
        overrides["breadcrumb"] = args.breadcrumb_prefix
    if args.review_prefix:
        overrides["reviews"] = args.review_prefix
    return overrides


def run_cleaning(args):
    site_config = get_site_config(args.site)
    source_prefix = args.prefix or site_config.raw_prefix
    minio_client = get_minio_client()

    try:
        modified_after = parse_modified_after(args.modified_after, date)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc

    if args.minio:
        limit = None if args.all else 1
        
        # Get just the object names (no content loaded yet)
        object_names = list_objects_modified_after(
            minio_client,
            bucket=args.bucket,
            prefix=source_prefix,
            suffix=".html",
            modified_after=modified_after,
        )
        if limit is not None:
            object_names = object_names[:limit]
        
        if not object_names:
            raise ValueError(f"No HTML objects found in {args.bucket}/{source_prefix} after {args.modified_after}")
        
        print(f"Processing {len(object_names)} HTML files from MinIO modified on or after {args.modified_after}.")
        
        if not args.save_cleaned:
            # Preview mode: load and print
            for object_name, _ in object_names:
                html_content = read_html_from_minio(minio_client, args.bucket, object_name)
                parsed = parse_html(html_content, site_config)
                print(f"Object: {object_name}")
                print(parsed)
            return []
        
        # File-by-file mode: load, parse, save immediately to avoid OOM
        all_saved = []
        for object_name, _ in object_names:
            html_content = read_html_from_minio(minio_client, args.bucket, object_name)
            parsed = parse_html(html_content, site_config)
            saved = save_parsed_results(
                [(object_name, parsed)],
                bucket=args.cleaned_bucket,
                site_config=site_config,
                minio_client=minio_client,
                partition_date=args.partition_date,
                output_prefix_overrides=build_output_prefix_overrides(args),
            )
            all_saved.extend(saved)
            for data_type, _, saved_object_name in saved:
                print(f"Saved {data_type} from {object_name} as {saved_object_name}")
        
        print(f"Completed: Saved {len(all_saved)} parsed files to MinIO bucket: {args.cleaned_bucket}")
        return all_saved
    else:
        html_content = load_local_html()
        if not args.save_cleaned:
            parsed = parse_html(html_content, site_config)
            print("Object: local/test.html")
            print(parsed)
            return []
        
        parsed = parse_html(html_content, site_config)
        saved = save_parsed_results(
            [("local/test.html", parsed)],
            bucket=args.cleaned_bucket,
            site_config=site_config,
            minio_client=minio_client,
            partition_date=args.partition_date,
            output_prefix_overrides=build_output_prefix_overrides(args),
        )
        print(f"Saved {len(saved)} parsed files to MinIO bucket: {args.cleaned_bucket}")
        for data_type, _, object_name in saved:
            print(f"Saved {data_type} as {object_name}")
        return saved


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        run_cleaning(args)
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

# Example usage:
# python clean.py --site tripadvisor --minio --all --save-cleaned --bucket raw --prefix tripadvisor/primary_pages --cleaned-bucket cleaned --output-prefix breadcrumb=tripadvisor/breadcrumbs --output-prefix reviews=tripadvisor/reviews
# python ./scripts/transform/clean.py --site tripadvisor --minio --all --save-cleaned --bucket raw --prefix tripadvisor/primary_pages --cleaned-bucket cleaned --modified-after 2023-01-01 --output-prefix breadcrumb=tripadvisor/descriptions