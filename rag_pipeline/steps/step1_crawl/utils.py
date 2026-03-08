# utils.py
# Utility functions for step1_crawl

def normalize_url(url):
    return url.strip().lower()

import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Converte localhost:8000 in localhost_8000

def url_to_filename(url: str) -> str:
    # Sanitizzazione semplice dell'URL per renderlo un nome file valido
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150] # Limite lunghezza nome file

def canonicalize_url(url: str) -> str:
    """Rimuove frammenti, normalizza host e rimuove parametri di tracciamento."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))