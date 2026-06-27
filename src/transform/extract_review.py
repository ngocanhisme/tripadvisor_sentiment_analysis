import re
from selectolax.parser import HTMLParser
import json

def extract_review(soup):
    if isinstance(soup, str):
        soup = HTMLParser(soup)

    poi_script = soup.css_first('div[data-automation="poi-jsonld"] script[type="application/ld+json"]')
    if poi_script:
        try:
            poi_json = json.loads(poi_script.text().strip())
            data = {}            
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
            title_h3 = review_card.css_first('h3')
            if title_h3:
                review_title = title_h3.text().strip()
                if not review_title:
                    review_title = "No Title Found"
            else:
                review_title = "No Title Found"

            ## Extract timestamp
            info_div = review_card.css_first('h3 + div')
            if info_div:
                parts = info_div.text().strip().split('•')
                timestamp = parts[0].strip() if len(parts) > 0 else "No Timestamp Found"
                traveler = parts[1].strip() if len(parts) > 1 else "Solo"
            else:
                timestamp, traveler = "No Timestamp Found", "Solo"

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
                'timestamp': timestamp,
                'traveler': traveler,
                'review_comment': comment,
                'geo_id': data.get('geo_id'),
                'detail_id': data.get('detail_id')
            })

        return reviews
    else:
        print("Review card not found.")
        return None