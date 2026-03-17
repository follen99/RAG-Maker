import os
import json
import hashlib
from typing import Dict, Any, List, Set, Tuple, Optional
from .config import RAW_DIR
from .utils import url_to_filename


class StorageManager:
    def __init__(self, site_name: str, download_files: bool):
        self.site_name = site_name
        self.output_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.output_dir, "downloads")
        self.state_file = os.path.join(self.output_dir, "bfs_state.json")

        os.makedirs(self.output_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)

    def _filepath(self, url: str) -> str:
        return os.path.join(self.output_dir, url_to_filename(url) + ".md")

    def get_markdown_path(self, url: str) -> Optional[str]:
        """Ritorna il path del file markdown per un URL (esiste o no)."""
        return self._filepath(url)

    def is_page_saved(self, url: str) -> bool:
        return os.path.exists(self._filepath(url))

    def save_markdown(self, url: str, content: str):
        content_hash = hashlib.md5(content.encode()).hexdigest()
        filepath = self._filepath(url)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"---\nurl: {url}\nhash: {content_hash}\n---\n\n")
            f.write(content)

    # ── Resumability BFS ──────────────────────────────────────────────────────

    def save_bfs_state(self, queue: List[Tuple[str, int]], visited: Set[str]):
        state = {"queue": queue, "visited": list(visited)}
        with open(self.state_file, "w") as f:
            json.dump(state, f)

    def load_bfs_state(self) -> Optional[Dict[str, Any]]:
        if os.path.exists(self.state_file):
            with open(self.state_file, "r") as f:
                return json.load(f)
        return None

    def clear_bfs_state(self):
        if os.path.exists(self.state_file):
            os.remove(self.state_file)