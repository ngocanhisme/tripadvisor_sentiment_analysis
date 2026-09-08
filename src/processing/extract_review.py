from datetime import datetime
import re
from selectolax.parser import HTMLParser
import json

def extract_review(soup):
    if isinstance(soup, str):
        soup = HTMLParser(soup)

    data = {}
    poi_script = soup.css_first('div[data-automation="poi-jsonld"] script[type="application/ld+json"]')
    if poi_script:
        try:
            poi_json = json.loads(poi_script.text().strip())            
            # URL & IDs
            page_url = poi_json.get('url') or poi_json.get('@id')
            data['page_url'] = page_url
            
            if page_url:
                geo_match = re.search(r'-g(\d+)-', page_url)
                detail_match = re.search(r'-d(\d+)-', page_url)
                
                if geo_match:
                    data['geo_id'] = f"g{geo_match.group(1)}"
                if detail_match:
                    data['detail_id'] = f"d{detail_match.group(1)}"

        except json.JSONDecodeError as e:
            print(f"Failed to parse POI JSON-LD: {e}")

    review_cards = soup.css('[data-automation="reviewCard"]')

    if review_cards:
        reviews = []
        for review_card in review_cards:
            ## Extract Author ID
            profile_link = None
            for a in review_card.css('a[href]'):
                href = a.attributes.get('href', '')
                if href.startswith('/Profile/'):
                    profile_link = a
                    break

            if profile_link:
                raw_href = profile_link.attributes.get('href', '')
                author_id = raw_href.split('/')[-1]
            else:
                author_id = "No Author Found"

            ## Extract rating
            rating_svg = review_card.css_first('svg[data-automation="bubbleRatingImage"]')
            if rating_svg:
                title_node = rating_svg.css_first('title')
                if title_node:
                    rating_text = title_node.text().strip().split()[0]
                    try:
                        rating = float(rating_text)
                    except ValueError:
                        rating = "No Rating Found"
                else:
                    rating = "No Rating Found"
            else:
                rating = "No Rating Found"

            ## Extract Review Title
            review_title = "No Title Found"
            for title_anchor in review_card.css('a[target="_blank"]'):
                title_span = title_anchor.css_first('span[lang="en"]')
                if title_span:
                    title_text = title_span.text().strip()
                    if title_text:
                        review_title = re.sub(r"\s+", " ", title_text)
                        break

            ## Extract timestamp from the footer metadata block
            timestamp = "No Timestamp Found"
            traveler = "Solo"

            for candidate in review_card.css('div'):
                text = candidate.text().strip()
                if re.match(r'^Written\b', text, flags=re.IGNORECASE):
                    timestamp = re.sub(r'^Written\s*', '', text, flags=re.IGNORECASE).strip()
                    if re.search(r'This\s+review', timestamp, flags=re.IGNORECASE):
                        timestamp = re.split(r'This\s+review', timestamp, flags=re.IGNORECASE, maxsplit=1)[0].strip()
                    elif re.search(r'This', timestamp, flags=re.IGNORECASE):
                        timestamp = re.split(r'This', timestamp, flags=re.IGNORECASE, maxsplit=1)[0].strip()
                    break

            if timestamp == "No Timestamp Found":
                meta_div = review_card.css_first('div[class]')
                if meta_div:
                    meta_text = meta_div.text().strip()
                    if '•' in meta_text:
                        parts = [p.strip() for p in meta_text.split('•')]
                        timestamp = parts[0] if parts else "No Timestamp Found"
                        traveler = parts[1] if len(parts) > 1 and parts[1] else "Solo"
                    else:
                        timestamp = meta_text

            def parse_timestamp_string(ts_str):
                """Convert 'August 17, 2025' format to proper datetime"""
                if ts_str and ts_str != "No Timestamp Found":
                    try:
                        return datetime.strptime(ts_str, "%B %d, %Y").isoformat()
                    except:
                        return None
                return None

            # Convert timestamp to ISO format if possible
            parsed_timestamp = parse_timestamp_string(timestamp)

            # If traveler is still "Solo", check for other traveler types in the metadata div
            if traveler == "Solo":
                for meta_div in review_card.css('div[class]'):
                    meta_text = meta_div.text().strip()
                    if re.search(r'\b(Couples|Friends|Family|Business|Solo)\b', meta_text, flags=re.IGNORECASE):
                        traveler = re.search(r'\b(Couples|Friends|Family|Business|Solo)\b', meta_text, flags=re.IGNORECASE).group(0).capitalize()
                        break

            ## Extract Comment
            def has_ancestor_tag(node, tag_name):
                current = node.parent
                while current is not None:
                    if getattr(current, 'tag', None) == tag_name:
                        return True
                    current = current.parent
                return False

            comment = "No Comment Found"
            # Prefer the first span[lang] that is NOT inside an h3 (to avoid picking the title)
            for span in review_card.css('span[lang]'):
                # skip spans that are part of the title (inside an h3)
                if has_ancestor_tag(span, 'h3'):
                    continue
                comment_text = span.text().strip()
                # Basic sanity: require non-empty and reasonably long text
                if comment_text and len(comment_text) > 5:
                    comment = comment_text
                    break

            reviews.append({
                'author_id': author_id,
                'rating': rating,
                'review_title': review_title,
                'timestamp': parsed_timestamp,
                'traveler': traveler,
                'review_comment': comment,
                'geo_id': data.get('geo_id'),
                'detail_id': data.get('detail_id')
            })

        return reviews
    else:
        print("Review card not found.")
        return None