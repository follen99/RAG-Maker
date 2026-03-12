"""
run_chunk_dedup_only.py — Utility: deduplicazione chunk su DB esistente.

Due operazioni distinte:

  1. DEDUP INTER-CHUNK (cross-file):
     Confronta chunk di documenti diversi. Se due chunk sono near-duplicate
     (Jaccard >= threshold), il secondo viene rimosso dal DB e il suo
     file .md spostato in duplicates/.

  2. PULIZIA INTRA-CHUNK (ripetizioni interne):
     Per ogni chunk, divide il testo in blocchi (paragrafi/liste) e rimuove
     i blocchi ripetuti. Il file .md originale viene copiato in duplicates/
     con suffisso .original.md; il file corrente viene sovrascritto.
     Tipicamente causato da allucinazioni LLM su PDF.

Uso (dalla root del progetto, es. rag_pipeline/):
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --threshold 0.72
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --dry-run
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --include-embedded

Argomenti:
    --site              Nome del sito. Obbligatorio.
    --threshold         Soglia Jaccard inter-chunk [0.0–1.0].
                        Default: CHUNK_DEDUP_THRESHOLD da config (0.72).
    --dry-run           Mostra cosa verrebbe fatto senza modificare nulla.
    --include-embedded  Processa anche chunk già embeddati (default: esclusi).
    --skip-inter        Salta la dedup inter-chunk.
    --skip-intra        Salta la pulizia intra-chunk.
    --verbose           Log DEBUG.

Output directory:
    data/processed/<site>/duplicates/
        <chunk_id>.md           — file rimossi (inter-chunk duplicati)
        <chunk_id>.original.md  — versioni originali dei chunk modificati (intra)
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import sqlite3
import sys
from collections import defaultdict
from typing import List, Tuple

# ── Path setup ────────────────────────────────────────────────────────────────
_SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from config import CHUNK_DEDUP_THRESHOLD, PROCESSED_DIR
from pipeline_registry import PipelineRegistry
from steps.step2_extract.chunk_deduplicator import ChunkDeduplicator

# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("chunk_dedup_tool")


# ── Costanti ──────────────────────────────────────────────────────────────────

# Soglia Jaccard per blocchi intra-chunk.
# 0.85 = solo ripetizioni quasi-esatte (safe default per allucinazioni LLM).
_INTRA_BLOCK_SIMILARITY = 0.85


# ── Helpers path ──────────────────────────────────────────────────────────────

def _chunks_dir(site_name: str) -> str:
    return os.path.join(PROCESSED_DIR, site_name, "chunks")


def _duplicates_dir(site_name: str) -> str:
    return os.path.join(PROCESSED_DIR, site_name, "duplicates")


def _chunk_filepath(site_name: str, chunk_id: str) -> str:
    safe_id = chunk_id.replace("/", "_").replace("\\", "_")
    return os.path.join(_chunks_dir(site_name), safe_id + ".md")


def _ensure_duplicates_dir(site_name: str, dry_run: bool) -> str:
    path = _duplicates_dir(site_name)
    if not dry_run:
        os.makedirs(path, exist_ok=True)
    return path


# ── Parsing file .md ──────────────────────────────────────────────────────────

def _parse_chunk_file(path: str) -> Tuple[str, str, str]:
    """
    Legge un file chunk .md e lo divide in tre parti:
        frontmatter  — blocco YAML tra i primi due "---"
        prefix       — righe [Documento: ...] fino al separatore "---"
        body         — testo informativo puro

    Struttura attesa:
        ---
        chunk_id: ...
        ...
        ---
        [Documento: ...]
        [Lingua: ...]
        [Sezione: ...]
        ---
        testo del chunk  ← body

    Returns:
        (frontmatter, prefix, body)
        In caso di errore o formato inatteso: ("", "", "")
    """
    if not os.path.exists(path):
        return "", "", ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
    except OSError:
        return "", "", ""

    if not content.startswith("---"):
        return "", "", content.strip()

    # Fine frontmatter YAML: primo "\n---\n" dopo la riga iniziale "---"
    fm_end = content.find("\n---\n", 3)
    if fm_end == -1:
        return content, "", ""

    frontmatter = content[: fm_end + 5]   # include "\n---\n"
    rest        = content[fm_end + 5:]    # tutto dopo il frontmatter

    # Separatore prefisso/corpo: secondo "\n---\n"
    sep = rest.find("\n---\n")
    if sep == -1:
        # Nessun prefisso metadati: tutto il resto è body
        return frontmatter, "", rest.strip()

    prefix = rest[: sep + 1]              # righe [Documento: ...]
    body   = rest[sep + 5:].strip()       # testo puro

    return frontmatter, prefix, body


def _rebuild_chunk_file(frontmatter: str, prefix: str, body: str) -> str:
    """Ricostruisce il contenuto completo del file chunk."""
    if prefix:
        return f"{frontmatter}{prefix}\n---\n{body}\n"
    return f"{frontmatter}{body}\n"


# ── Pulizia intra-chunk ───────────────────────────────────────────────────────

def _split_into_blocks(text: str) -> List[str]:
    """
    Divide il testo in blocchi logici (paragrafi separati da riga vuota).
    Blocchi sotto 30 caratteri vengono ignorati.
    """
    raw = re.split(r"\n{2,}", text)
    return [b.strip() for b in raw if len(b.strip()) >= 30]


def _normalize_block(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _block_similarity(a: str, b: str) -> float:
    """Jaccard su shingle di 4 parole tra due blocchi normalizzati."""
    def shingles(t: str) -> set:
        words = t.split()
        if len(words) < 4:
            return {t}
        return {" ".join(words[i:i+4]) for i in range(len(words) - 3)}

    sa = shingles(_normalize_block(a))
    sb = shingles(_normalize_block(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _deduplicate_blocks(body: str) -> Tuple[str, int]:
    """
    Rimuove blocchi ripetuti dal corpo del chunk.

    Ogni blocco viene confrontato con tutti i blocchi già accettati.
    Se la similarità supera _INTRA_BLOCK_SIMILARITY, viene scartato.

    Returns:
        (body_pulito, n_blocchi_rimossi)
    """
    blocks = _split_into_blocks(body)
    if len(blocks) < 2:
        return body, 0

    kept: List[str] = []
    removed = 0

    for block in blocks:
        is_dup = any(
            _block_similarity(block, seen) >= _INTRA_BLOCK_SIMILARITY
            for seen in kept
        )
        if is_dup:
            removed += 1
            logger.debug(f"      blocco rimosso: {block[:80]!r}")
        else:
            kept.append(block)

    if removed == 0:
        return body, 0

    return "\n\n".join(kept), removed


# ── Operazioni su file ────────────────────────────────────────────────────────

def _copy_to_duplicates(site_name: str, chunk_id: str, suffix: str, dry_run: bool) -> None:
    src = _chunk_filepath(site_name, chunk_id)
    if not os.path.exists(src):
        return
    if dry_run:
        return
    safe_id = chunk_id.replace("/", "_").replace("\\", "_")
    dst = os.path.join(_duplicates_dir(site_name), safe_id + suffix)
    shutil.copy2(src, dst)
    logger.debug(f"    → duplicates/{safe_id}{suffix}")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1: dedup inter-chunk
# ══════════════════════════════════════════════════════════════════════════════

def run_inter_chunk_dedup(
    site_name: str,
    all_chunks: List[dict],
    deduplicator: ChunkDeduplicator,
    dry_run: bool,
) -> List[str]:
    """
    Confronta chunk di documenti diversi e rimuove i near-duplicate.
    Ritorna la lista di chunk_id da rimuovere dal DB.
    """
    logger.info("── INTER-CHUNK DEDUP ────────────────────────────────────────")

    by_file: dict[str, list[dict]] = defaultdict(list)
    for chunk in all_chunks:
        by_file[chunk["source_file"]].append(chunk)
    for lst in by_file.values():
        lst.sort(key=lambda c: c["chunk_index"])

    logger.info(f"File sorgente: {len(by_file)}")

    total_removed = 0
    total_files_affected = 0
    ids_to_remove: List[str] = []

    for source_file, chunks_list in sorted(by_file.items()):
        if len(chunks_list) < 2:
            continue

        raw_chunks: List[Tuple[str, str]] = []
        for c in chunks_list:
            _, _, body = _parse_chunk_file(_chunk_filepath(site_name, c["chunk_id"]))
            raw_chunks.append(("", body if body else c["chunk_id"]))

        _, _, removed_indices = deduplicator.deduplicate_with_indices(raw_chunks)

        if not removed_indices:
            continue

        removed_chunks = [chunks_list[i] for i in removed_indices]
        total_files_affected += 1
        total_removed += len(removed_chunks)

        logger.info(
            f"  {source_file}: {len(chunks_list)} → "
            f"{len(chunks_list) - len(removed_chunks)} (-{len(removed_chunks)} duplicati)"
        )

        for rc in removed_chunks:
            logger.debug(f"    - {rc['chunk_id']}")
            _copy_to_duplicates(site_name, rc["chunk_id"], ".md", dry_run)
            if not dry_run:
                src = _chunk_filepath(site_name, rc["chunk_id"])
                if os.path.exists(src):
                    os.remove(src)
            ids_to_remove.append(rc["chunk_id"])

    logger.info(f"Inter-chunk: {total_removed} rimossi in {total_files_affected} file")
    return ids_to_remove


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2: pulizia intra-chunk
# ══════════════════════════════════════════════════════════════════════════════

def run_intra_chunk_dedup(
    site_name: str,
    all_chunks: List[dict],
    dry_run: bool,
) -> int:
    """
    Rimuove blocchi ripetuti all'interno di ogni singolo chunk.
    Copia l'originale in duplicates/<id>.original.md, riscrive il file pulito.
    Ritorna il numero di chunk modificati.
    """
    logger.info("── INTRA-CHUNK DEDUP ────────────────────────────────────────")

    modified = 0

    for chunk in all_chunks:
        chunk_id = chunk["chunk_id"]
        path = _chunk_filepath(site_name, chunk_id)

        if not os.path.exists(path):
            continue

        frontmatter, prefix, body = _parse_chunk_file(path)
        if not body:
            continue

        clean_body, n_removed = _deduplicate_blocks(body)
        if n_removed == 0:
            continue

        modified += 1
        logger.info(f"  {chunk_id}: {n_removed} blocchi rimossi")

        if not dry_run:
            # 1. Salva originale in duplicates/
            _copy_to_duplicates(site_name, chunk_id, ".original.md", dry_run=False)
            # 2. Riscrivi con il corpo pulito
            new_content = _rebuild_chunk_file(frontmatter, prefix, clean_body)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new_content)

    logger.info(f"Intra-chunk: {modified} chunk modificati")
    return modified


# ══════════════════════════════════════════════════════════════════════════════
# DB
# ══════════════════════════════════════════════════════════════════════════════

def _apply_db_removals(
    site_name: str,
    registry: PipelineRegistry,
    ids_to_remove: List[str],
    all_chunks: List[dict],
) -> None:
    if not ids_to_remove:
        return

    ids_set = set(ids_to_remove)
    conn = sqlite3.connect(registry.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executemany(
            "DELETE FROM chunks WHERE chunk_id = ? AND site = ?",
            [(cid, site_name) for cid in ids_to_remove],
        )
        affected_files = {c["source_file"] for c in all_chunks if c["chunk_id"] in ids_set}
        for source_file in affected_files:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE source_file = ? AND site = ?",
                (source_file, site_name),
            ).fetchone()
            conn.execute(
                "UPDATE files SET chunks_count = ? WHERE filename = ? AND site = ?",
                (row["cnt"] if row else 0, source_file, site_name),
            )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"Errore DB: {exc}")
        raise
    finally:
        conn.close()


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def run(
    site_name: str,
    threshold: float,
    dry_run: bool,
    include_embedded: bool,
    skip_inter: bool,
    skip_intra: bool,
) -> None:
    output_dir = os.path.join(PROCESSED_DIR, site_name)
    db_path    = os.path.join(output_dir, "pipeline.db")

    if not os.path.exists(db_path):
        logger.error(f"DB non trovato: {db_path}")
        logger.error("Esegui prima lo step 2 per questo sito.")
        sys.exit(1)

    registry     = PipelineRegistry(site_name, output_dir)
    deduplicator = ChunkDeduplicator(threshold=threshold)

    all_chunks = registry.get_all_chunks()
    if not all_chunks:
        logger.info("Nessun chunk nel DB.")
        return

    logger.info(f"Sito:                       {site_name}")
    logger.info(f"Chunk nel DB:               {len(all_chunks)}")
    logger.info(f"Soglia Jaccard inter-chunk: {threshold}")
    logger.info(f"Soglia Jaccard intra-block: {_INTRA_BLOCK_SIMILARITY}")
    if dry_run:
        logger.info("Modalità: DRY-RUN (nessuna modifica)")

    if not include_embedded:
        before = len(all_chunks)
        all_chunks = [c for c in all_chunks if c["embedded"] == 0]
        excluded = before - len(all_chunks)
        if excluded:
            logger.info(
                f"Chunk embeddati esclusi:    {excluded} "
                f"(usa --include-embedded per includerli)"
            )

    if not all_chunks:
        logger.info("Nessun chunk da processare.")
        return

    _ensure_duplicates_dir(site_name, dry_run)
    logger.info("=" * 60)

    ids_to_remove: List[str] = []

    if not skip_inter:
        ids_to_remove = run_inter_chunk_dedup(
            site_name, all_chunks, deduplicator, dry_run
        )

    if not skip_intra:
        ids_remove_set = set(ids_to_remove)
        chunks_for_intra = [c for c in all_chunks if c["chunk_id"] not in ids_remove_set]
        run_intra_chunk_dedup(site_name, chunks_for_intra, dry_run)

    logger.info("=" * 60)

    if dry_run:
        logger.info("[DRY-RUN] Nessuna modifica applicata.")
        return

    _apply_db_removals(site_name, registry, ids_to_remove, all_chunks)
    logger.info(f"Chunk rimasti nel DB:  {registry.chunk_count()}")
    logger.info(f"Originali salvati in:  {_duplicates_dir(site_name)}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deduplicazione chunk inter e intra su DB pipeline esistente.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--site",      required=True, metavar="NOME_SITO")
    parser.add_argument("--threshold", type=float, default=CHUNK_DEDUP_THRESHOLD,
                        metavar="FLOAT",
                        help=f"Soglia Jaccard inter-chunk (default: {CHUNK_DEDUP_THRESHOLD})")
    parser.add_argument("--dry-run",           action="store_true")
    parser.add_argument("--include-embedded",  action="store_true")
    parser.add_argument("--skip-inter",        action="store_true",
                        help="Salta dedup inter-chunk.")
    parser.add_argument("--skip-intra",        action="store_true",
                        help="Salta pulizia intra-chunk.")
    parser.add_argument("--verbose",           action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    if not (0.0 < args.threshold < 1.0):
        logger.error(f"--threshold deve essere tra 0.0 e 1.0 (ricevuto: {args.threshold})")
        sys.exit(1)
    run(
        site_name        = args.site,
        threshold        = args.threshold,
        dry_run          = args.dry_run,
        include_embedded = args.include_embedded,
        skip_inter       = args.skip_inter,
        skip_intra       = args.skip_intra,
    )


if __name__ == "__main__":
    main()