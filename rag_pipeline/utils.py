import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Gestisce le porte come localhost:8000

def url_to_filename(url: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150]

def canonicalize_url(url: str) -> str:
    url, _ = urldefrag(url)
    p = urlparse(url)
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))