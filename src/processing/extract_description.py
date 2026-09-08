import json
import re
from selectolax.parser import HTMLParser

def extract_tripadvisor_data(html_content):
    soup = HTMLParser(html_content) if isinstance(html_content, str) else html_content
    
    data = {
        'description': None,
        'geo_id': None,
        'detail_id': None
    }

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

    # 3. Extract from the Attractions About Content Element
    desc_container = soup.css_first('div[data-automation="attractionsAboutContent"]')
    if desc_container:
        data['description'] = desc_container.text(strip=True)
        
    return data
