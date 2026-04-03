"""
gui/services/site_map_service.py

Servizio per leggere il file site_map.xml generato dalla pipeline
e convertirlo in una struttura JSON consumabile dalla GUI.
"""

import os
import xml.etree.ElementTree as ET
from typing import Optional, Dict, Any
from pathlib import Path


def _xml_to_dict(elem: ET.Element, is_root: bool = False) -> Dict[str, Any]:
    """Converte un elemento XML ricorsivamente in un dizionario."""
    if is_root:
        # Elemento root (site-map tag)
        return {
            "url": elem.get("base-url", ""),
            "depth": 0,
            "selected": True,
            "children": [
                _xml_to_dict(child, is_root=False)
                for child in elem.findall("page")
            ],
        }
    else:
        # Elemento page
        return {
            "url": elem.get("url", ""),
            "depth": int(elem.get("depth", "0")),
            "selected": elem.get("selected", "true").lower() == "true",
            "children": [
                _xml_to_dict(child, is_root=False)
                for child in elem.findall("page")
            ],
        }


def _count_nodes(node: Dict[str, Any]) -> int:
    """Conta ricorsivamente il numero di nodi (escluso il root se depth=0)."""
    count = 0 if node["depth"] == 0 else 1
    for child in node.get("children", []):
        count += _count_nodes(child)
    return count


def load_site_map_json(rag_pipeline_path: str, domain: str) -> Optional[Dict[str, Any]]:
    """
    Legge site_map.xml da data/raw/<domain>/site_map.xml
    e ritorna un dict con struttura:
    {
      "base_url": "https://...",
      "generated": "2024-01-01T12:00:00",
      "root": {  # ricorsivo
        "url": "...",
        "depth": 0,
        "selected": true,
        "children": [...]
      },
      "total": 42
    }
    
    Ritorna None se il file non esiste.
    """
    site_map_path = get_site_map_path(rag_pipeline_path, domain)
    if not site_map_path or not os.path.exists(site_map_path):
        return None

    try:
        tree = ET.parse(site_map_path)
        root_elem = tree.getroot()

        root_data = _xml_to_dict(root_elem, is_root=True)
        total_urls = _count_nodes(root_data)

        return {
            "base_url": root_elem.get("base-url", ""),
            "generated": root_elem.get("generated", ""),
            "root": root_data,
            "total": total_urls,
        }
    except Exception as e:
        print(f"[ERROR] Errore nel parsing di {site_map_path}: {e}")
        return None


def get_site_map_path(rag_pipeline_path: str, domain: str) -> Optional[str]:
    """
    Ritorna il path del file site_map.xml se esiste.
    Path atteso: <rag_pipeline_path>/data/raw/<domain>/site_map.xml
    """
    path = os.path.join(rag_pipeline_path, "data", "raw", domain, "site_map.xml")
    if os.path.exists(path):
        return path
    return None
