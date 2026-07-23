import re
import hashlib
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc
    # Rimuove solo il prefisso "www." iniziale (non una sottostringa qualsiasi).
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc.replace(":", "_")  # Gestisce le porte come localhost:8000

def url_to_filename(url: str) -> str:
    # Sanitizzazione dell'URL + suffisso hash per evitare collisioni tra URL
    # distinti che si normalizzano allo stesso prefisso (o vengono troncati).
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    digest = hashlib.md5(url.encode("utf-8")).hexdigest()[:8]
    return f"{clean[:140]}_{digest}"

def canonicalize_url(url: str) -> str:
    url, _ = urldefrag(url)
    p = urlparse(url)
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))
