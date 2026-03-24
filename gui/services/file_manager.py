"""
services/file_manager.py

Gestisce la lettura e lo spostamento dei file scraped nella cartella raw.
Struttura attesa:
  rag_pipeline/data/raw/<domain>/          ← file .md attivi
  rag_pipeline/data/raw/<domain>/downloads/ ← pdf/doc attivi
  rag_pipeline/data/raw/<domain>/ignored/  ← file md esclusi
  rag_pipeline/data/raw/<domain>/ignored/downloads/ ← pdf/doc esclusi
"""

import os
import shutil
from pathlib import Path
from urllib.parse import urlparse
from dataclasses import dataclass, field
from typing import List


def get_site_name(url: str) -> str:
    """Replica la logica di utils/get_site_name della pipeline."""
    parsed = urlparse(url)
    netloc = parsed.netloc or parsed.path
    # Rimuove la porta se presente
    netloc = netloc.split(":")[0]
    return netloc


@dataclass
class ScrapedFile:
    filename: str       # nome file con estensione
    rel_path: str       # path relativo alla raw dir (es. "faq.md" o "downloads/doc.pdf")
    abs_path: str       # path assoluto
    file_type: str      # "markdown" | "document"
    selected: bool      # True = nella cartella attiva, False = in ignored/
    size_bytes: int
    preview: str = ""   # prime righe del file (solo per md)


def get_raw_dir(rag_pipeline_path: str, domain: str) -> str:
    return os.path.join(rag_pipeline_path, "data", "raw", domain)


def list_files(rag_pipeline_path: str, domain: str) -> List[ScrapedFile]:
    """
    Ritorna tutti i file (attivi + ignorati) per il dominio dato.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    if not os.path.isdir(raw_dir):
        return []

    ignored_dir = os.path.join(raw_dir, "ignored")
    results: List[ScrapedFile] = []

    # --- File .md nella root (attivi) ---
    for fname in sorted(os.listdir(raw_dir)):
        fpath = os.path.join(raw_dir, fname)
        if os.path.isfile(fpath) and fname.endswith(".md"):
            results.append(_make_entry(fpath, fname, selected=True, file_type="markdown"))

    # --- File .md in ignored/ ---
    if os.path.isdir(ignored_dir):
        for fname in sorted(os.listdir(ignored_dir)):
            fpath = os.path.join(ignored_dir, fname)
            if os.path.isfile(fpath) and fname.endswith(".md"):
                results.append(_make_entry(fpath, fname, selected=False, file_type="markdown"))

    # --- Documenti in downloads/ (attivi) ---
    downloads_dir = os.path.join(raw_dir, "downloads")
    if os.path.isdir(downloads_dir):
        for fname in sorted(os.listdir(downloads_dir)):
            fpath = os.path.join(downloads_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                results.append(_make_entry(fpath, f"downloads/{fname}", selected=True, file_type="document"))

    # --- Documenti in ignored/downloads/ ---
    ignored_dl_dir = os.path.join(ignored_dir, "downloads")
    if os.path.isdir(ignored_dl_dir):
        for fname in sorted(os.listdir(ignored_dl_dir)):
            fpath = os.path.join(ignored_dl_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                results.append(_make_entry(fpath, f"ignored/downloads/{fname}", selected=False, file_type="document"))

    return results


def apply_selection(rag_pipeline_path: str, domain: str, selected_filenames: List[str]) -> dict:
    """
    Sposta i file in base alla selezione:
    - selected_filenames: lista di filename (solo nome, senza path) da mantenere attivi
    - tutti gli altri vanno in ignored/
    Ritorna un dict con contatori moved_in / moved_out.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    ignored_dir = os.path.join(raw_dir, "ignored")
    ignored_dl_dir = os.path.join(ignored_dir, "downloads")
    downloads_dir = os.path.join(raw_dir, "downloads")

    os.makedirs(ignored_dir, exist_ok=True)

    selected_set = set(selected_filenames)
    moved_out = 0  # attivo → ignored
    moved_in = 0   # ignored → attivo

    all_files = list_files(rag_pipeline_path, domain)

    for f in all_files:
        base_name = os.path.basename(f.abs_path)
        should_be_selected = base_name in selected_set

        if f.selected and not should_be_selected:
            # Sposta da attivo → ignored
            if f.file_type == "document":
                os.makedirs(ignored_dl_dir, exist_ok=True)
                dest = os.path.join(ignored_dl_dir, base_name)
            else:
                dest = os.path.join(ignored_dir, base_name)
            shutil.move(f.abs_path, dest)
            moved_out += 1

        elif not f.selected and should_be_selected:
            # Sposta da ignored → attivo
            if f.file_type == "document":
                os.makedirs(downloads_dir, exist_ok=True)
                dest = os.path.join(downloads_dir, base_name)
            else:
                dest = os.path.join(raw_dir, base_name)
            shutil.move(f.abs_path, dest)
            moved_in += 1

    return {"moved_in": moved_in, "moved_out": moved_out}


def get_file_content(rag_pipeline_path: str, domain: str, filename: str) -> str:
    """Ritorna il contenuto testuale di un file (solo md)."""
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    # Cerca sia in root che in ignored/
    for base in [raw_dir, os.path.join(raw_dir, "ignored")]:
        fpath = os.path.join(base, filename)
        if os.path.isfile(fpath):
            with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return ""


def list_domains(rag_pipeline_path: str) -> List[str]:
    """Ritorna tutti i domini presenti in data/raw/."""
    raw_root = os.path.join(rag_pipeline_path, "data", "raw")
    if not os.path.isdir(raw_root):
        return []
    return sorted([
        d for d in os.listdir(raw_root)
        if os.path.isdir(os.path.join(raw_root, d))
    ])


# ── helpers ──────────────────────────────────────────────────────────────────

def _is_document(fname: str) -> bool:
    return fname.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv"))


def _make_entry(abs_path: str, rel_path: str, selected: bool, file_type: str) -> ScrapedFile:
    fname = os.path.basename(abs_path)
    size = os.path.getsize(abs_path)
    preview = ""
    if file_type == "markdown":
        try:
            with open(abs_path, "r", encoding="utf-8", errors="replace") as fh:
                preview = fh.read(400)
        except Exception:
            pass
    return ScrapedFile(
        filename=fname,
        rel_path=rel_path,
        abs_path=abs_path,
        file_type=file_type,
        selected=selected,
        size_bytes=size,
        preview=preview,
    )