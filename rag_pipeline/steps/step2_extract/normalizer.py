"""
normalizer.py — Sub-step 2.1: Normalizzazione del testo grezzo.

Responsabilità:
- Conversione / verifica encoding UTF-8
- Normalizzazione Unicode (NFC) per caratteri composti
- Pulizia whitespace (spazi multipli, tab, ritorni a capo eccessivi)
- Rimozione caratteri di controllo non stampabili
- Normalizzazione punteggiatura tipografica (smart quotes → ASCII, ecc.)
- Estrazione dell'URL sorgente dall'header YAML del file di step1
- Espansione tabelle Markdown chiave-valore in frasi naturali
  (con heading contestuale dinamico, se disponibile nel documento)
"""

import re
import unicodedata
import logging
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


class Normalizer:
    """
    Applica una sequenza deterministica di normalizzazioni al testo grezzo.
    Non usa LLM: tutte le operazioni sono basate su regex e standard Unicode.
    """

    # ── Pattern interni ───────────────────────────────────────────────────────

    _CONTROL_CHARS  = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
    _MULTI_SPACE    = re.compile(r"[ \t]+")
    _EXCESS_NEWLINES = re.compile(r"\n{3,}")

    # Header YAML inserito da step1
    _YAML_HEADER = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
    _URL_FIELD   = re.compile(r"^url:\s*(.+)$", re.MULTILINE)

    # Caratteri tipografici → ASCII
    _TYPOGRAPHIC = [
        (re.compile(r"[\u2018\u2019\u201a\u201b\u2032\u2035]"), "'"),
        (re.compile(r"[\u201c\u201d\u201e\u201f\u2033\u2036]"), '"'),
        (re.compile(r"[\u2013\u2014\u2015]"),                   "-"),
        (re.compile(r"\u2026"),                                 "..."),
        (re.compile(r"[\u00a0\u202f\u2009\u200a]"),             " "),
        (re.compile(r"[\u200b\u200c\u200d\ufeff]"),             ""),
    ]

    # Separatore di cella Markdown (pipe con spazi opzionali)
    _PIPE = re.compile(r"\s*\|\s*")

    # Riga di separazione tabella Markdown (es. | --- | :---: |)
    _TABLE_SEP = re.compile(r"^[\s|:\-]+$")

    # Heading Markdown di qualsiasi livello (H1–H6)
    _HEADING = re.compile(r"^#{1,6}\s+(.+)$")

    # ── API pubblica ──────────────────────────────────────────────────────────

    def normalize(self, raw_text: str) -> Tuple[str, str]:
        """
        Normalizza il testo grezzo proveniente da step1.

        Returns:
            (url_sorgente, testo_normalizzato)
        """
        source_url, text = self._strip_yaml_header(raw_text)

        text = unicodedata.normalize("NFC", text)

        for pattern, replacement in self._TYPOGRAPHIC:
            text = pattern.sub(replacement, text)

        text = self._CONTROL_CHARS.sub("", text)

        lines = text.split("\n")
        lines = [self._MULTI_SPACE.sub(" ", line).rstrip() for line in lines]
        text = "\n".join(lines)

        text = self._EXCESS_NEWLINES.sub("\n\n", text)

        # Espansione tabelle chiave-valore → frasi naturali
        text = self._expand_kv_tables(text)

        text = text.strip()
        return source_url, text

    # ── Espansione tabelle KV ─────────────────────────────────────────────────

    def _expand_kv_tables(self, text: str) -> str:
        """
        Individua tabelle Markdown a due colonne (chiave | valore) e le sostituisce
        con frasi naturali del tipo "Chiave → Valore", precedute dal contesto
        heading più vicino trovato nel documento.

        Le tabelle con più di 2 colonne vengono lasciate invariate: non sono KV
        e la loro struttura ha valore semantico che il chunker preserva meglio
        come testo tabellare.

        La trasformazione è idempotente: se applicata due volte il risultato
        non cambia.
        """
        lines  = text.split("\n")
        output: List[str] = []
        i = 0

        while i < len(lines):
            table_lines, header_row, is_kv = self._detect_kv_table(lines, i)

            if not is_kv:
                output.append(lines[i])
                i += 1
                continue

            # Trova l'heading contestuale più vicino risalendo l'output già scritto
            context_heading = self._nearest_heading(output)

            # Genera le frasi
            expanded = self._render_kv_block(
                table_lines, header_row, context_heading
            )
            output.extend(expanded)
            i += len(table_lines)

        return "\n".join(output)

    def _detect_kv_table(
        self, lines: List[str], start: int
    ) -> Tuple[List[str], Optional[List[str]], bool]:
        """
        A partire da `start`, verifica se le righe formano una tabella MD KV.

        Returns:
            (righe_tabella, riga_header_celle, True) se è una tabella KV a 2 col
            ([], None, False) altrimenti
        """
        # Serve almeno: header | sep | ≥1 riga dati
        if start + 2 >= len(lines):
            return [], None, False

        header_line = lines[start].strip()
        sep_line    = lines[start + 1].strip() if start + 1 < len(lines) else ""

        if not header_line.startswith("|") or not sep_line.startswith("|"):
            return [], None, False

        if not self._TABLE_SEP.match(sep_line.replace("|", "").strip() or "-"):
            return [], None, False

        header_cells = self._parse_row(header_line)
        if len(header_cells) != 2:
            return [], None, False

        # Raccogli tutte le righe dati consecutive
        table_lines = [lines[start], lines[start + 1]]
        j = start + 2
        while j < len(lines):
            row = lines[j].strip()
            if not row.startswith("|"):
                break
            cells = self._parse_row(row)
            if len(cells) != 2:
                # Riga malformata o con numero diverso di colonne: stop
                break
            table_lines.append(lines[j])
            j += 1

        # Almeno 2 righe dati per considerarla una vera tabella KV
        data_rows = len(table_lines) - 2
        if data_rows < 2:
            return [], None, False

        return table_lines, header_cells, True

    def _render_kv_block(
        self,
        table_lines: List[str],
        header_cells: List[str],
        context_heading: Optional[str],
    ) -> List[str]:
        """
        Converte le righe della tabella in frasi naturali.

        Formato output:
            <!-- se c'è un heading contestuale -->
            <heading>:
            Chiave1 → Valore1
            Chiave2 → Valore2
            ...

        I nomi di colonna vengono usati come etichette solo se sono
        significativi (non generici tipo "col1", "key", "value").
        """
        col_key, col_val = header_cells[0], header_cells[1]

        # Intestazione contestuale: heading del documento (se trovato) + nomi colonne
        # se i nomi sono informativi
        prefix_parts: List[str] = []
        if context_heading:
            prefix_parts.append(context_heading)

        col_label = self._column_label(col_key, col_val)
        if col_label:
            prefix_parts.append(col_label)

        result: List[str] = []
        if prefix_parts:
            result.append(": ".join(prefix_parts))

        # Righe dati (salta header e separatore)
        for raw_line in table_lines[2:]:
            cells = self._parse_row(raw_line.strip())
            if len(cells) != 2:
                continue
            key, val = cells[0].strip(), cells[1].strip()
            if not key and not val:
                continue
            if key and val:
                result.append(f"{key} \u2192 {val}")
            elif key:
                result.append(key)
            else:
                result.append(val)

        result.append("")   # riga vuota dopo il blocco
        return result

    # ── helpers ───────────────────────────────────────────────────────────────

    def _parse_row(self, line: str) -> List[str]:
        """Divide una riga di tabella Markdown nelle celle."""
        line = line.strip().strip("|")
        return [c.strip() for c in self._PIPE.split(line)]

    def _nearest_heading(self, output_lines: List[str]) -> Optional[str]:
        """
        Risale le righe già emesse e restituisce il testo dell'heading
        Markdown più recente (qualsiasi livello H1-H6).
        Restituisce None se non ne trova nessuno.
        """
        for line in reversed(output_lines):
            m = self._HEADING.match(line.strip())
            if m:
                return m.group(1).strip()
        return None

    @staticmethod
    def _column_label(col_key: str, col_val: str) -> str:
        """
        Restituisce una stringa descrittiva basata sui nomi di colonna
        solo se entrambi appaiono informativi (non generici).
        """
        generic = {"key", "value", "val", "col1", "col2", "nome", "name",
                   "rifiuto", "contenitore", "item", "description", "desc"}
        k_lower = col_key.lower().strip()
        v_lower = col_val.lower().strip()
        if k_lower in generic and v_lower in generic:
            return ""
        # Se almeno uno è informativo, usa entrambi come etichetta
        return f"{col_key} / {col_val}"

    def _strip_yaml_header(self, text: str) -> Tuple[str, str]:
        """
        Rimuove l'header YAML inserito da step1 ed estrae l'URL sorgente.
        Se lo YAML non è presente restituisce ("", text) invariato.
        """
        m = self._YAML_HEADER.match(text)
        if not m:
            return "", text

        yaml_block = m.group(1)
        url_match  = self._URL_FIELD.search(yaml_block)
        source_url = url_match.group(1).strip() if url_match else ""

        body = text[m.end():]
        return source_url, body