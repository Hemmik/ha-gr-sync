"""Copy new photos from the camera's HTTP API. Nothing is ever deleted there.

Endpoints as used by gr-sync by Kyle Into (MIT), https://github.com/kinto0/gr-sync
"""
from __future__ import annotations

import asyncio
import filecmp
import json
import logging
import re
import shutil
from pathlib import Path

import aiohttp

log = logging.getLogger("gr_sync")
FORMATS = {"jpg": {".jpg", ".jpeg"}, "dng": {".dng"}, "both": {".jpg", ".jpeg", ".dng"}}
SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
KEEP_FREE = 2 * 1024**3


class PhotoError(Exception):
    """A failure with a message meant for the person."""


class PhotoStore:
    def __init__(self, target: Path, known_file: Path, formats: str = "jpg",
                 first_sync: str = "new_only", max_photos: int = 200) -> None:
        self.target, self.known_file = target, known_file
        self.extensions = FORMATS[formats]
        self.first_sync, self.max_photos = first_sync, max_photos

    def _known(self) -> set[str] | None:
        try:
            return set(json.loads(self.known_file.read_text()))
        except FileNotFoundError:
            return None

    def _save(self, known: set[str]) -> None:
        tmp = self.known_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(known)))
        tmp.replace(self.known_file)

    async def _list(self, http: aiohttp.ClientSession) -> list[str]:
        for attempt in range(15):
            try:
                async with http.get("/v1/photos", timeout=aiohttp.ClientTimeout(total=30)) as r:
                    r.raise_for_status()
                    data = await r.json(content_type=None)
                    break
            except (aiohttp.ClientError, TimeoutError, ValueError):
                if attempt == 14:
                    raise PhotoError("De camera gaf geen fotolijst") from None
                await asyncio.sleep(2)
        return [f"{d['name']}/{f}" for d in data.get("dirs", []) for f in d.get("files", [])
                if SAFE.fullmatch(d["name"]) and SAFE.fullmatch(f)]

    async def sync(self, http: aiohttp.ClientSession, progress=lambda done, total: None):
        """Return (copied, left over, True on the very first run)."""
        listing = await self._list(http)
        known = self._known()
        first = known is None
        log.info("%d bestanden op de camera", len(listing))
        if first:
            known = set(listing) if self.first_sync == "new_only" else set()
            self._save(known)
        new = sorted(p for p in listing
                     if p not in known and Path(p).suffix.lower() in self.extensions)
        todo = new[: self.max_photos]
        for done, name in enumerate(todo):
            progress(done, len(todo))
            await self._copy(http, name)
            known.add(name)
            self._save(known)
        left = set(new[self.max_photos:])
        # Names gone from the camera are forgotten, so a formatted card that
        # reuses them counts as new. An empty list changes nothing: that may
        # just be a card the camera could not read.
        if listing:
            self._save(set(listing) - left)
        return len(todo), len(left), first

    async def _copy(self, http, name: str) -> None:
        dest = self.target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        try:
            timeout = aiohttp.ClientTimeout(total=300, sock_read=60)
            async with http.get(f"/v1/photos/{name}", timeout=timeout) as r:
                r.raise_for_status()
                if shutil.disk_usage(self.target).free < KEEP_FREE + (r.content_length or 0):
                    raise PhotoError("Te weinig schijfruimte (minder dan 2 GB vrij)")
                with part.open("wb") as out:
                    async for chunk in r.content.iter_chunked(1 << 18):
                        out.write(chunk)
            if not part.stat().st_size:
                raise PhotoError(f"{name} kwam leeg binnen")
            number, final = 1, dest
            while final.exists():  # never overwrite an earlier photo
                if filecmp.cmp(part, final, shallow=False):
                    return
                number += 1
                final = dest.with_stem(f"{dest.stem}_{number}")
            part.replace(final)
            log.info("Opgehaald: %s (%.1f MB)", name, final.stat().st_size / 1e6)
        finally:
            part.unlink(missing_ok=True)
