"""
services/file_manager.py

Gestisce la lettura e lo spostamento dei file scraped nella cartella raw.
Struttura attesa:
  rag_pipeline/data/raw/<domain>/           ← file .md attivi
  rag_pipeline/data/raw/<domain>/downloads/ ← pdf/doc attivi
  rag_pipeline/data/raw/<domain>/ignored/   ← file md esclusi
  rag_pipeline/data/raw/<domain>/ignored/downloads/ ← pdf/doc esclusi
"""

import os
import shutil
from pathlib import Path
from urllib.parse import urlparse
from dataclasses import dataclass, field
from typing import List, Optional


def get_site_name(url: str) -> str:
    """Replica esattamente la logica di rag_pipeline/utils/__init__.py:get_site_name."""
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_")  # Gestisce le porte come localhost:8000 → localhost_8000


@dataclass
class ScrapedFile:
    filename: str       # nome file con estensione
    rel_path: str       # path relativo alla raw dir
    abs_path: str       # path assoluto
    file_type: str      # "markdown" | "document"
    selected: bool      # True = nella cartella attiva, False = in ignored/
    size_bytes: int
    # RIMOSSO: preview non viene più caricata durante il listing
    # (era inefficiente: apriva tutti i file anche se non mostrati)


from config import DATA_DIR


def get_raw_dir(rag_pipeline_path: str, domain: str) -> str:
    # Priorità: DATA_DIR/raw/<domain> se esiste, altrimenti rag_pipeline/data/raw/<domain>.
    raw_path_from_data_dir = os.path.join(str(DATA_DIR), "raw", domain)
    if os.path.isdir(raw_path_from_data_dir):
        return raw_path_from_data_dir

    return os.path.join(rag_pipeline_path, "data", "raw", domain)


def list_files(rag_pipeline_path: str, domain: str) -> List[ScrapedFile]:
    """Ritorna tutti i file (attivi + ignorati) per il dominio dato."""
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    if not os.path.isdir(raw_dir):
        return []

    ignored_dir = os.path.join(raw_dir, "ignored")
    results: List[ScrapedFile] = []

    # File .md nella root (attivi)
    for fname in sorted(os.listdir(raw_dir)):
        fpath = os.path.join(raw_dir, fname)
        if os.path.isfile(fpath) and fname.endswith(".md"):
            results.append(_make_entry(fpath, fname, selected=True, file_type="markdown"))

    # File .md in ignored/
    if os.path.isdir(ignored_dir):
        for fname in sorted(os.listdir(ignored_dir)):
            fpath = os.path.join(ignored_dir, fname)
            if os.path.isfile(fpath) and fname.endswith(".md"):
                results.append(_make_entry(fpath, fname, selected=False, file_type="markdown"))

    # Documenti in downloads/ (attivi)
    downloads_dir = os.path.join(raw_dir, "downloads")
    if os.path.isdir(downloads_dir):
        for fname in sorted(os.listdir(downloads_dir)):
            fpath = os.path.join(downloads_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                results.append(_make_entry(fpath, f"downloads/{fname}", selected=True, file_type="document"))

    # Documenti in ignored/downloads/
    ignored_dl_dir = os.path.join(ignored_dir, "downloads")
    if os.path.isdir(ignored_dl_dir):
        for fname in sorted(os.listdir(ignored_dl_dir)):
            fpath = os.path.join(ignored_dl_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                results.append(_make_entry(fpath, f"ignored/downloads/{fname}", selected=False, file_type="document"))

    return results


def apply_selection(rag_pipeline_path: str, domain: str, selected_rel_paths: List[str]) -> dict:
    """
    Sposta i file in base alla selezione usando rel_path come identificatore univoco:
    - selected_rel_paths: lista di rel_path (es. ["file.md", "downloads/doc.pdf", "ignored/test.md"]) da mantenere attivi
    - tutti gli altri vanno in ignored/
    Ritorna un dict con contatori moved_in / moved_out.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    ignored_dir = os.path.join(raw_dir, "ignored")
    ignored_dl_dir = os.path.join(ignored_dir, "downloads")
    downloads_dir = os.path.join(raw_dir, "downloads")

    os.makedirs(ignored_dir, exist_ok=True)

    selected_set = set(selected_rel_paths)
    moved_out = 0
    moved_in = 0

    all_files = list_files(rag_pipeline_path, domain)

    for f in all_files:
        should_be_selected = f.rel_path in selected_set

        if f.selected and not should_be_selected:
            # File attualmente attivo deve essere ignorato
            if f.file_type == "document":
                os.makedirs(ignored_dl_dir, exist_ok=True)
                dest = os.path.join(ignored_dl_dir, os.path.basename(f.abs_path))
            else:
                dest = os.path.join(ignored_dir, os.path.basename(f.abs_path))
            shutil.move(f.abs_path, dest)
            moved_out += 1

        elif not f.selected and should_be_selected:
            # File attualmente ignorato deve essere attivato
            if f.file_type == "document":
                os.makedirs(downloads_dir, exist_ok=True)
                dest = os.path.join(downloads_dir, os.path.basename(f.abs_path))
            else:
                dest = os.path.join(raw_dir, os.path.basename(f.abs_path))
            shutil.move(f.abs_path, dest)
            moved_in += 1

    return {"moved_in": moved_in, "moved_out": moved_out}


def get_file_content(rag_pipeline_path: str, domain: str, filename: str) -> str:
    """
    Ritorna il contenuto testuale di un file .md.
    Cerca in: root attiva, ignored/, downloads/ (non usato per md ma per robustezza).
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    search_dirs = [
        raw_dir,
        os.path.join(raw_dir, "ignored"),
    ]
    for base in search_dirs:
        fpath = os.path.join(base, filename)
        if os.path.isfile(fpath):
            with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return ""


def save_file_content(rag_pipeline_path: str, domain: str, filename: str, content: str) -> bool:
    """
    Sovrascrive il contenuto di un file .md in modo atomico
    (scrivi su .tmp, poi os.replace per evitare file corrotti in caso di crash).
    Ritorna True se il file è stato trovato e salvato, False altrimenti.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    search_dirs = [
        raw_dir,
        os.path.join(raw_dir, "ignored"),
    ]
    for base in search_dirs:
        fpath = os.path.join(base, filename)
        if os.path.isfile(fpath):
            tmp_path = fpath + ".tmp"
            try:
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    fh.write(content)
                os.replace(tmp_path, fpath)
            except Exception:
                # Pulisci il .tmp se qualcosa è andato storto
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass
                raise
            return True
    return False


def get_raw_file_path(rag_pipeline_path: str, domain: str, subpath: str) -> Optional[str]:
    """
    Ritorna il path assoluto di un file dato il suo subpath relativo alla raw dir
    (es. "downloads/documento.pdf" o "ignored/downloads/altro.pdf").
    Restituisce None se il file non esiste o tenta un path traversal.
    """
    raw_dir = Path(get_raw_dir(rag_pipeline_path, domain)).resolve()
    # Risolvi il path assoluto e verifica che sia dentro raw_dir (no traversal)
    try:
        target = (raw_dir / subpath).resolve()
        target.relative_to(raw_dir)  # lancia ValueError se fuori da raw_dir
    except (ValueError, Exception):
        return None
    if target.is_file():
        return str(target)
    return None


def delete_files(rag_pipeline_path: str, domain: str, rel_paths: List[str]) -> dict:
    """Cancella i file specificati da raw/<domain>/ (anche ignored/downloads)."""
    raw_dir = Path(get_raw_dir(rag_pipeline_path, domain)).resolve()
    report = {
        'requested_count': len(rel_paths),
        'deleted_count': 0,
        'missing_count': 0,
        'failed_count': 0,
        'deleted_rel_paths': [],
        'missing_rel_paths': [],
        'failed_items': [],
    }

    for rel_path in rel_paths:
        # Normalizziamo slash e rimuoviamo leading/trailing
        sanitized_rel = str(rel_path).strip().replace('\\', '/')
        if not sanitized_rel:
            report['missing_count'] += 1
            report['missing_rel_paths'].append(rel_path)
            continue

        try:
            abs_path = get_raw_file_path(rag_pipeline_path, domain, sanitized_rel)
            if abs_path is None:
                # file non esistente o path traversal
                report['missing_count'] += 1
                report['missing_rel_paths'].append(rel_path)
                continue

            p = Path(abs_path)
            if not p.is_file():
                report['missing_count'] += 1
                report['missing_rel_paths'].append(rel_path)
                continue

            p.unlink()
            report['deleted_count'] += 1
            report['deleted_rel_paths'].append(rel_path)

        except Exception as e:
            report['failed_count'] += 1
            report['failed_items'].append({'rel_path': rel_path, 'error': str(e)})

    # Pulizia best-effort cartelle vuote
    try:
        ignored_downloads = raw_dir / 'ignored' / 'downloads'
        ignored = raw_dir / 'ignored'
        downloads = raw_dir / 'downloads'

        if ignored_downloads.exists() and ignored_downloads.is_dir() and not any(ignored_downloads.iterdir()):
            ignored_downloads.rmdir()
        if ignored.exists() and ignored.is_dir() and not any(ignored.iterdir()):
            ignored.rmdir()
        if downloads.exists() and downloads.is_dir() and not any(downloads.iterdir()):
            downloads.rmdir()
    except Exception:
        # Non fatal
        pass

    report['failed_count'] = len(report['failed_items'])
    return report


def list_domains(rag_pipeline_path: str) -> List[str]:
    """Ritorna tutti i domini presenti in data/raw/."""
    # Manteniamo la stessa risoluzione path usata dal resto del file manager:
    # 1) DATA_DIR/raw (configurabile, default corretto per questo progetto)
    # 2) fallback legacy: rag_pipeline/data/raw
    candidates = [
        os.path.join(str(DATA_DIR), "raw"),
        os.path.join(rag_pipeline_path, "data", "raw"),
    ]

    raw_root = next((p for p in candidates if os.path.isdir(p)), None)
    if raw_root is None:
        return []

    return sorted([
        d for d in os.listdir(raw_root)
        if os.path.isdir(os.path.join(raw_root, d))
    ])


# ── helpers ───────────────────────────────────────────────────────────────────

def _is_document(fname: str) -> bool:
    return fname.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv"))


def _make_entry(abs_path: str, rel_path: str, selected: bool, file_type: str) -> ScrapedFile:
    fname = os.path.basename(abs_path)
    size = os.path.getsize(abs_path)
    return ScrapedFile(
        filename=fname,
        rel_path=rel_path,
        abs_path=abs_path,
        file_type=file_type,
        selected=selected,
        size_bytes=size,
    )