import re
from urllib.parse import urlparse

def url_to_filename(url: str) -> str:
    """Converte un URL in un nome file sicuro."""
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        path = "index"
    # Sostituisce i separatori path con underscore
    name = path.replace("/", "_")
    # Rimuove caratteri non sicuri
    name = re.sub(r'[^\w\-.]', '_', name)
    return name

def get_site_name(url: str) -> str:
    """Estrae il nome del sito (hostname) per creare sottocartelle."""
    hostname = urlparse(url).hostname or "unknown"
    return re.sub(r'^www\.', '', hostname)