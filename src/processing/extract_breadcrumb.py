import json
import re
from selectolax.parser import HTMLParser

def extract_tripadvisor_data(html_content):
    soup = HTMLParser(html_content) if isinstance(html_content, str) else html_content
    
    data = {
        'breadcrumb': None,
        'rating_value': None,
        'latitude': None,
        'longitude': None,
        'geo_id': None,
        'detail_id': None,
        'page_url': None,
        'description': None
    }

    # 1. Extract from the Breadcrumbs Element
    breadcrumb_container = soup.css_first('div[data-automation="breadcrumbs"]')
    if breadcrumb_container:
        # Try to parse the embedded JSON-LD inside the breadcrumbs div first (as seen in your image)
        script_tag = breadcrumb_container.css_first('script[type="application/ld+json"]')
        if script_tag:
            try:
                bc_json = json.loads(script_tag.text().strip())
                if 'itemListElement' in bc_json:
                    # Schema.org breadcrumbs usually store the name in 'name' or nested inside 'item'
                    names = [
                        item.get('name') or item.get('item', {}).get('name') 
                        for item in bc_json['itemListElement']
                    ]
                    data['breadcrumb'] = " > ".join(filter(None, names))
            except json.JSONDecodeError:
                pass
        
        # Fallback: Extract readable text directly from the HTML anchor tags if JSON fails
        if not data['breadcrumb']:
            links = breadcrumb_container.css('a')
            names = [link.text(strip=True) for link in links if link.text(strip=True)]
            if names:
                data['breadcrumb'] = " > ".join(names)

    # 2. Extract from the POI JSON-LD Element
    poi_script = soup.css_first('div[data-automation="poi-jsonld"] script[type="application/ld+json"]')
    if poi_script:
        try:
            poi_json = json.loads(poi_script.text().strip())
            
            # Rating
            if 'aggregateRating' in poi_json:
                data['rating_value'] = poi_json['aggregateRating'].get('ratingValue')
            
            # Geo Coordinates
            if 'geo' in poi_json:
                data['latitude'] = poi_json['geo'].get('latitude')
                data['longitude'] = poi_json['geo'].get('longitude')
            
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
    
    # 3. Extract Description (if available)
    desc_container = soup.css_first('div[data-automation="attractionsAboutContent"]')
    if desc_container:
        data['description'] = desc_container.text(strip=True)
        
    return data
