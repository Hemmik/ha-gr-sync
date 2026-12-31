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
import time
from pathlib import Path

import aiohttp

from .i18n import tr

log = logging.getLogger("gr_sync")
FORMATS = {"jpg": {".jpg", ".jpeg"}, "dng": {".dng"}, "both": {".jpg", ".jpeg", ".dng"}}
SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
KEEP_FREE = 2 * 1024**3


class PhotoError(Exception):
    """A failure with a message meant for the person."""


class FolderError(PhotoError):
    """The photo folder cannot be used right now, for instance a network drive that is off."""


class PhotoStore:
    def __init__(self, target: Path, known_file: Path, formats: str = "jpg",
                 first_sync: str = "new_only", max_photos: int = 200,
                 camera_list: bool = False) -> None:
        self.camera_list = camera_list
        self.target, self.known_file = target, known_file
        self.extensions = FORMATS[formats]
        self.first_sync, self.max_photos = first_sync, max_photos
        self.retry_delay = 2.0
        self.work = known_file.with_name("download.part")
        self.network_file = known_file.with_name("network.json")
        self.waiting_file = known_file.with_name("waiting.json")
        self.unmarked_file = known_file.with_name("unmarked.json")

    async def _transfers(self, http: aiohttp.ClientSession, status: str) -> list[str]:
        """The camera's own transfer list, which it shares with the phone apps.

        status is "untransferred" or "transferred". The camera answers in pages
        and reports a failure as errCode in an answer with HTTP status 200.
        """
        found, after = [], 0
        while True:
            async with http.get("/v1/transfers", timeout=aiohttp.ClientTimeout(total=30), params={
                    "status": status, "after": str(after), "limit": "100"}) as r:
                r.raise_for_status()
                data = await r.json(content_type=None)
            if data.get("errCode", 200) != 200:
                raise PhotoError(tr("The camera refused its transfer list (%s)", data.get("errCode")))
            rows = data.get("transfers") or []
            found += [row["filepath"] for row in rows
                      if all(SAFE.fullmatch(part) for part in row["filepath"].split("/"))
                      and row["filepath"].count("/") == 1]
            last = max((int(row["index"]) for row in rows), default=after)
            if last <= after:
                return found
            after = last

    def _unmarked(self) -> set[str]:
        """Copied photos that the camera did not accept as transferred."""
        try:
            return set(json.loads(self.unmarked_file.read_text()))
        except (OSError, ValueError):
            return set()

    async def _open(self, http: aiohttp.ClientSession, listing: list[str]) -> list[str]:
        """What waits on the camera's list, also older photos that the person chose there."""
        waiting = set(await self._transfers(http, "untransferred")) & set(listing)
        return sorted(p for p in waiting - self._unmarked()
                      if Path(p).suffix.lower() in self.extensions)

    async def _mark(self, http: aiohttp.ClientSession, name: str) -> None:
        """Tell the camera that a photo was transferred. The photo itself stays."""
        try:
            async with http.put(f"/v1/photos/{name}/transfer", data="status=transferred",
                                headers={"Content-Type": "application/x-www-form-urlencoded"},
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
                r.raise_for_status()
                code = (await r.json(content_type=None)).get("errCode", 200)
                if code != 200:
                    raise ValueError(f"errCode {code}")
            unmarked = self._unmarked() - {name}
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            log.warning("Could not mark %s as transferred: %s", name, str(err) or type(err).__name__)
            unmarked = self._unmarked() | {name}
        self.unmarked_file.write_text(json.dumps(sorted(unmarked)))

    async def inspect(self, http: aiohttp.ClientSession) -> tuple[int, int, int]:
        """Look at the camera's transfer list without changing anything."""
        listing = await self._list(http)
        counts = []
        for status in ("untransferred", "transferred"):
            names = await self._transfers(http, status)
            log.info("Camera list, %s: %d %s", status, len(names), " ".join(names[-8:]))
            counts.append(len(names))
        return len(listing), counts[0], counts[1]

    def waiting(self) -> int:
        """Photos that wait for the person to choose between copying and skipping."""
        try:
            return int(json.loads(self.waiting_file.read_text())["new"])
        except (OSError, ValueError, KeyError):
            return 0

    def _new(self, listing: list[str], known: set[str]) -> list[str]:
        return sorted(p for p in listing
                      if p not in known and Path(p).suffix.lower() in self.extensions)

    async def count(self, http: aiohttp.ClientSession) -> int:
        """Count new photos and remember the list, so that skipping needs no camera."""
        listing = await self._list(http)
        known = self._known()
        if known is None:
            known = set(listing) if self.first_sync == "new_only" else set()
            self._save(known)
        new = self._new(listing, known)
        if self.camera_list:
            new = await self._open(http, listing)
        new = len(new)
        if new:
            self.waiting_file.write_text(json.dumps({"new": new, "listing": listing}))
        else:
            self.waiting_file.unlink(missing_ok=True)
        return new

    async def skip(self, http: aiohttp.ClientSession | None = None) -> int:
        """Mark everything as already copied: the counted list, or what is there now."""
        if http:
            listing = await self._list(http)
        else:
            listing = json.loads(self.waiting_file.read_text())["listing"]
        known = self._known() or set()
        if self.camera_list and http:
            waiting = await self._open(http, listing)
            for name in waiting:
                await self._mark(http, name)
            skipped = len(waiting)
        else:
            skipped = len(self._new(listing, known))
        self._save(known | set(listing))
        self.waiting_file.unlink(missing_ok=True)
        return skipped

    def _mount(self) -> Path | None:
        """The network drive that holds the photo folder, as mounted by Home Assistant."""
        for path in (self.target, *self.target.parents):
            if path.parent == path or path == Path("/media"):
                return None
            if path.is_mount():
                return path
        return None

    def _check(self) -> bool:
        """Raise FolderError unless a file can be written; return whether it is a network drive."""
        mount = self._mount()
        try:
            expected = json.loads(self.network_file.read_text())
        except (OSError, ValueError):
            expected = None
        # Once seen as a network drive, never fall back to a local folder of that name.
        if mount is None and expected == str(self.target):
            raise FolderError(tr("The network drive for the photos is not connected"))
        try:
            self.target.mkdir(parents=True, exist_ok=True)
            probe = self.target / ".gr-sync-test"
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as err:
            raise FolderError(tr("Cannot write to the photo folder: %s", err.strerror or err)) from None
        if mount:
            self.network_file.write_text(json.dumps(str(self.target)))
        return mount is not None

    async def check(self) -> bool:
        try:  # a network drive that vanished can block for a long time
            return await asyncio.wait_for(asyncio.to_thread(self._check), 20)
        except TimeoutError:
            raise FolderError(tr("The photo folder does not respond")) from None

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
        # A stuck camera must not stay on for minutes: give up after about a minute.
        for attempt in range(6):
            try:
                timeout = aiohttp.ClientTimeout(total=30, sock_connect=8, sock_read=10)
                async with http.get("/v1/photos", timeout=timeout) as r:
                    r.raise_for_status()
                    data = await r.json(content_type=None)
                    break
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                log.info("No photo list yet (%s)", str(err) or type(err).__name__)
                if attempt == 5:
                    raise PhotoError(tr("The camera does not answer. Switch it off and on, "
                                        "or take the battery out for a moment, and try again.")) from None
                await asyncio.sleep(2)
        return [f"{d['name']}/{f}" for d in data.get("dirs", []) for f in d.get("files", [])
                if SAFE.fullmatch(d["name"]) and SAFE.fullmatch(f)]

    async def sync(self, http: aiohttp.ClientSession, progress=lambda done, total, part: None):
        """Return (copied, left over, True on the very first run)."""
        listing = await self._list(http)
        known = self._known()
        first = known is None
        log.info("%d files on the camera", len(listing))
        if first:
            known = set(listing) if self.first_sync == "new_only" else set()
            self._save(known)
        new = self._new(listing, known)
        if self.camera_list:
            for name in sorted(self._unmarked()):
                await self._mark(http, name)  # try again
            waiting = await self._open(http, listing)
            other = set(new) - set(waiting) - self._unmarked()
            new = waiting
            if other:
                log.info("Skipped %d not on the camera's transfer list: already transferred, "
                         "or taken with Auto Image Transfer off", len(other))
        todo = new[: self.max_photos]
        for done, name in enumerate(todo):
            progress(done, len(todo), 0)
            await self._copy(http, name, lambda part, done=done: progress(done, len(todo), part))
            known.add(name)
            self._save(known)
            if self.camera_list:
                await self._mark(http, name)
        left = set(new[self.max_photos:])
        # Names gone from the camera are forgotten, so a formatted card that
        # reuses them counts as new. An empty list changes nothing: that may
        # just be a card the camera could not read.
        if listing:
            self._save(set(listing) - left)
        self.waiting_file.unlink(missing_ok=True)
        return len(todo), len(left), first

    async def _download(self, http, name: str, part: Path, progress) -> None:
        """Fetch into part, resuming when the camera drops the line.

        Gives up after four attempts in a row that got no further than before.
        """
        part.unlink(missing_ok=True)
        best = stalled = 0
        started = time.monotonic()
        while True:
            have = part.stat().st_size if part.exists() else 0
            total, error = None, None
            try:
                async with http.get(
                    f"/v1/photos/{name}",
                    headers={"Range": f"bytes={have}-"} if have else {},
                    timeout=aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=20),
                ) as r:
                    r.raise_for_status()
                    match = re.match(r"bytes (\d+)-\d+/(\d+)", r.headers.get("Content-Range", ""))
                    resumed = r.status == 206 and match and int(match[1]) == have
                    if r.status == 206 and not resumed:
                        part.unlink(missing_ok=True)
                        raise aiohttp.ClientPayloadError("unexpected range")
                    total = int(match[2]) if resumed else r.content_length
                    if shutil.disk_usage(part.parent).free < KEEP_FREE + (total or 0):
                        raise PhotoError(tr("Too little disk space (less than 2 GB free)"))
                    size = have if resumed else 0
                    with part.open("ab" if resumed else "wb") as out:
                        async for chunk in r.content.iter_any():
                            out.write(chunk)
                            size += len(chunk)
                            if total:
                                progress(size / total)
            except (aiohttp.ClientError, TimeoutError) as err:
                error = err
            size = part.stat().st_size if part.exists() else 0
            if error is None and size and (total is None or size == total):
                seconds = max(time.monotonic() - started, 0.01)
                log.info("%s: %.1f MB in %.0f s (%.0f kB/s)", name, size / 1e6, seconds,
                         size / 1e3 / seconds)
                return
            stalled = 0 if size > best else stalled + 1
            best = max(best, size)
            log.warning("%s interrupted at %.1f of %s MB (%s)", name, size / 1e6,
                        f"{total / 1e6:.1f}" if total else "?", type(error).__name__)
            if stalled >= 4:
                raise PhotoError(tr("The camera's Wi-Fi kept dropping. "
                                    "Move the camera closer to the computer and try again."))
            await asyncio.sleep(self.retry_delay)

    async def _copy(self, http, name: str, progress) -> None:
        """Download to this computer first, so a slow drive never keeps the camera waiting."""
        try:
            await self._download(http, name, self.work, progress)
            try:
                await asyncio.wait_for(asyncio.to_thread(self._store, name), 120)
            except TimeoutError:
                raise PhotoError(tr("The photo folder does not respond")) from None
            except OSError as err:
                raise PhotoError(tr("Cannot write to the photo folder: %s", err.strerror or err)) from None
        finally:
            self.work.unlink(missing_ok=True)

    def _store(self, name: str) -> None:
        dest = self.target / name
        size = self.work.stat().st_size
        dest.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(dest.parent).free < KEEP_FREE + size:
            raise PhotoError(tr("Too little disk space (less than 2 GB free)"))
        number, final = 1, dest
        while final.exists():  # never overwrite an earlier photo
            if filecmp.cmp(self.work, final, shallow=False):
                return
            number += 1
            final = dest.with_stem(f"{dest.stem}_{number}")
        # A dot in front hides the unfinished file from whoever watches the folder.
        part = final.with_name(f".{final.name}.part")
        try:
            shutil.copyfile(self.work, part)
            if part.stat().st_size != size:
                raise OSError("incomplete copy")
            part.replace(final)
        finally:
            part.unlink(missing_ok=True)
