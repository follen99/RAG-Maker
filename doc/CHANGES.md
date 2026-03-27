# Changelog — GUI RAG Pipeline (2026-03-26)

## Patch: eliminazione reale file (batch con conferma) - GUI_PATCH_PLAN

### Modifiche backend
- `gui/services/file_manager.py`
  - Aggiunta funzione `delete_files(rag_pipeline_path, domain, rel_paths)`.
  - Validazione path traversal tramite `get_raw_file_path`.
  - Cancellazione singola file con conteggi `deleted_count`, `missing_count`, `failed_count`.
  - Miglioramenti report:
    - `deleted_rel_paths`, `missing_rel_paths`, `failed_items`.
  - Cleanup best-effort di cartelle vuote:
    - `ignored/downloads`, `ignored`, `downloads`.
- `gui/routers/files.py`
  - Import `delete_files`.
  - Nuovo `DeleteRequest` Pydantic con `domain` + `rel_paths`.
  - Endpoint `POST /files/delete` con restituzione report parziale.

### Modifiche frontend
- `gui/templates/index.html`
  - Nuovo stato `deleteSet` (non confondere con `selectedSet`).
  - Funzioni di helper:
    - `getDeleteSelectionCount`
    - `clearDeleteSelection`
    - `updateDeleteToolbarVisibility`
    - `toggleDeleteFile`
  - Bottone nella toolbar file:
    - `id="btnDeleteSelected"` (danger, disabilitato se non ci sono file marcati).
  - Checkbox di cancellazione per ogni riga file (marca con stile `delete-marked`).
  - Aggiornata funzione `fileItemHtml` per includere checkbox delete.
  - Funzione `deleteSelectedFiles` con confirm e chiamata API `/files/delete`, gestione log e refresh listing.
  - `_fetchFiles`: mantiene `deleteSet` solo su file ancora presenti.

### Verifica & stato
- Controllo statico con `get_errors`: nessun problema in service/router/template.
- Test manuale script python3 per `delete_files` in un tmp dir: funziona come previsto.
- Aggiornamento CHANGES esplicitato qui.

