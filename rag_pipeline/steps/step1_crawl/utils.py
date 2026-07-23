# utils.py
# Utility functions for step1_crawl.
#
# get_site_name / canonicalize_url / url_to_filename sono ri-esportati dal
# modulo root `utils` per avere un'unica sorgente di verità (evita drift tra
# gli step). Solo normalize_url resta locale a questo step.

from utils import get_site_name, canonicalize_url, url_to_filename  # noqa: F401 (re-export)


def normalize_url(url):
    return url.strip().lower()
