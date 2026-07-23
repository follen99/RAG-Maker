import os
import asyncio
import hashlib
import aiohttp
import logging
from urllib.parse import urljoin, urlparse
from .config import CONCURRENT_DOWNLOADS

logger = logging.getLogger(__name__)

class AsyncDownloader:
    def __init__(self, base_url: str, downloads_dir: str):
        self.base_url = base_url
        self.downloads_dir = downloads_dir
        self.queue = asyncio.Queue()
        self.workers = []
        self._session = None

    async def start(self):
        self._session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False))
        # Spawna N worker paralleli per scaricare file
        for _ in range(CONCURRENT_DOWNLOADS):
            task = asyncio.create_task(self._worker())
            self.workers.append(task)

    async def _worker(self):
        while True:
            file_url = await self.queue.get()
            try:
                await self._download_file(file_url)
            except Exception as e:
                logger.error(f"Errore download {file_url}: {e}")
            finally:
                self.queue.task_done()

    async def _download_file(self, file_url: str):
        full_url = urljoin(self.base_url, file_url)
        basename = os.path.basename(urlparse(full_url).path)
        if not basename:
            return

        # Suffisso hash sull'URL completo: due file con lo stesso basename ma URL
        # diversi (es. /a/report.pdf e /b/report.pdf) non collidono più.
        stem, ext = os.path.splitext(basename)
        digest = hashlib.md5(full_url.encode("utf-8")).hexdigest()[:8]
        filename = f"{stem}_{digest}{ext}"

        filepath = os.path.join(self.downloads_dir, filename)
        if os.path.exists(filepath):
            logger.debug(f"File già presente, skip: {filename}")
            return

        logger.info(f"[DOWNLOAD] ↓ {filename}")
        async with self._session.get(full_url, timeout=60) as response:
            if response.status == 200:
                with open(filepath, 'wb') as f:
                    async for chunk in response.content.iter_chunked(8192):
                        f.write(chunk)
                logger.info(f"[DOWNLOAD] ✓ Completato: {filename}")
            else:
                logger.warning(f"[DOWNLOAD] ✗ Errore {response.status} per {filename}")

    def enqueue(self, file_url: str):
        self.queue.put_nowait(file_url)

    async def stop(self):
        # Attende che la coda sia vuota
        await self.queue.join()
        # Cancella i worker
        for w in self.workers:
            w.cancel()
        if self._session:
            await self._session.close()