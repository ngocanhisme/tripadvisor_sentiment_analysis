from processing.extract_description import extract_tripadvisor_data as extract_description_data
from processing.extract_breadcrumb import extract_tripadvisor_data as extract_breadcrumb_data
from processing.extract_review import extract_review
from sites.base import ExtractorSpec, SiteConfig


BREADCRUMB_COLUMNS = [
    "breadcrumb",
    "rating_value",
    "latitude",
    "longitude",
    "geo_id",
    "detail_id",
    "page_url",
    "source_object",
    "description",
]

REVIEW_COLUMNS = [
    "author_id",
    "rating",
    "review_title",
    "timestamp",
    "traveler",
    "review_comment",
    "geo_id",
    "detail_id",
    "source_object",
]

COLUMN_ALIASES = {
    "author": "author_id",
    "authorid": "author_id",
    "author_id": "author_id",
    "detailid": "detail_id",
    "detail_id": "detail_id",
    "geo": "geo_id",
    "geoid": "geo_id",
    "geo_id": "geo_id",
    "latitude": "latitude",
    "lat": "latitude",
    "longitude": "longitude",
    "lon": "longitude",
    "lng": "longitude",
    "page_url": "page_url",
    "rating": "rating",
    "rating_value": "rating_value",
    "review": "review_comment",
    "review_comment": "review_comment",
    "review_text": "review_comment",
    "review_title": "review_title",
    "source": "source_object",
    "source_file": "source_object",
    "source_object": "source_object",
    "timestamp": "timestamp",
    "traveler": "traveler",
    "traveller": "traveler",
}


def expand_review_pages(entry):
    page_limit = max(1, int(entry.get("comments", 0) * 0.1))
    for page_number in range(0, page_limit, 10):
        url = entry["url"]
        if page_number:
            url = url.replace("-Reviews-", f"-Reviews-or{page_number}-")
        yield url


def extract_breadcrumb(tree, context):
    return extract_breadcrumb_data(tree)


def extract_reviews(tree, context):
    return extract_review(tree) or []


def extract_description(tree, context):
    return extract_description_data(tree) or []


CONFIG = SiteConfig(
    name="tripadvisor",
    raw_prefix="tripadvisor/primary_pages",
    expand_url_entry=expand_review_pages,
    column_aliases=COLUMN_ALIASES,
    id_prefixes={"geo_id": "g", "detail_id": "d"},
    extractors=[
        ExtractorSpec(
            name="breadcrumb",
            extract=extract_breadcrumb,
            output_prefix="tripadvisor/breadcrumbs",
            columns=BREADCRUMB_COLUMNS,
            many=False,
        ),
        ExtractorSpec(
            name="reviews",
            extract=extract_reviews,
            output_prefix="tripadvisor/reviews",
            columns=REVIEW_COLUMNS,
            many=True,
        ),
        # ExtractorSpec(
        #     name="description",
        #     extract=extract_description,
        #     output_prefix="tripadvisor/descriptions",
        #     columns=["geo_id", "detail_id", "description"],
        #     many=False,
        # )
    ],
)
