from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
import time
from pathlib import Path, PurePosixPath

from aiohttp import web

from . import i18n
from .camera import Camera
from .i18n import tr
from .mqtt import Bridge
from .photos import FolderError, PhotoStore
from .presence import Watcher

VERSION = "0.7.1"

MEDIA = Path(os.environ.get("GR_MEDIA", "/media"))
DATA = Path(os.environ.get("GR_DATA", "/data"))
# Ingress always reaches the app from this address; nothing else may.
INGRESS_PROXY = os.environ.get("GR_ALLOWED_CLIENT", "172.30.32.2")
PORT = int(os.environ.get("GR_PORT", "8099"))
PAGE = Path(__file__).with_name("index.html")

log = logging.getLogger("gr_sync")
lines: collections.deque[str] = collections.deque(maxlen=60)


class PageLog(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        lines.append(self.format(record))


@web.middleware
async def only_ingress(request, handler):
    if request.remote != INGRESS_PROXY:
        raise web.HTTPForbidden()
    return await handler(request)


class Api:
    def __init__(self, camera: Camera, away_minutes: int | None = None, ask_days: int = 0) -> None:
        self.camera = camera
        self.busy: str | None = None
        self.result = ""
        self.ok = True
        self.task: asyncio.Task | None = None
        self.folder: dict | None = None
        self.bridge = Bridge(VERSION, self.start)
        self.bridge.state = {"status": tr("Ready"), "last_sync": None, "photos": None,
                             "battery": None, **camera.state.get("ha", {})}
        # Up to 0.3.0 the battery was stored in Dutch.
        old = {"Vol": "Full", "Bijna leeg": "Almost empty"}
        self.bridge.state["battery"] = old.get(self.bridge.state["battery"], self.bridge.state["battery"])
        camera.on_update = self.update
        self.watcher = Watcher(
            camera, away_minutes, self.automatic,
            lambda away: self.bridge.update(home="OFF" if away else "ON"),
            ask_days,
        ) if away_minutes else None
        self.bridge.state["home"] = None
        self.bridge.state["waiting"] = camera.store.waiting() if camera.store else 0

    def update(self, **values) -> None:
        self.bridge.update(**values)
        keep = {k: v for k, v in self.bridge.state.items() if k not in ("status", "home", "waiting")}
        if keep != self.camera.state.get("ha", {}):
            self.camera._save(ha=keep)

    async def page(self, _):
        return web.FileResponse(PAGE)

    async def state(self, _):
        return web.json_response({
            "paired": bool(self.camera.state.get("address")),
            "name": self.camera.state.get("name"),
            "busy": self.busy, "progress": self.bridge.state["status"], "result": self.result, "ok": self.ok,
            "prompt": self.camera.prompt.kind, "code": self.camera.prompt.code,
            "log": list(lines), "waiting": self.bridge.state["waiting"], "folder": self.folder,
        })

    def automatic(self, ask: bool) -> None:
        """An unanswered question stays a question, also after a shorter trip."""
        if self.camera.store and self.camera.store.camera_list:
            ask = False  # the camera itself knows what a phone already took
        self.start("count" if ask or self.bridge.state["waiting"] else "sync")

    def start(self, action: str) -> bool:
        if self.busy:
            log.info("Already busy; command skipped")
            return False
        self.busy, self.result = action, ""
        self.bridge.update(status=tr("Busy"))
        self.task = asyncio.create_task(self._run(action))
        return True

    async def run(self, request):
        action = request.match_info["action"]
        if action == "stop":
            if self.busy in ("sync", "count", "skip", "inspect"):
                self.task.cancel()
            return web.json_response({"stopping": self.busy})
        if action not in ("pair", "status", "wake", "forget", "sync", "skip", "inspect"):
            raise web.HTTPNotFound()
        if not self.start(action):
            raise web.HTTPConflict(text="busy")
        return web.json_response({"started": action})

    async def _run(self, action: str) -> None:
        camera_used = True
        try:
            if self.watcher:
                await self.watcher.pause()
            self.result, self.ok = await getattr(self.camera, action)(), True
            log.info("%s", self.result)
            if action == "sync" and self.folder and self.folder["error"]:
                await self.look_at_folder()
        except asyncio.CancelledError:
            self.result, self.ok = tr("Stopped"), False
            log.info("Stopped")
        except Exception as err:
            self.result, self.ok = str(err) or repr(err), False
            camera_used = not isinstance(err, FolderError)
            log.error("Failed: %s: %s", getattr(err, "type", type(err).__name__), self.result)
        finally:
            if self.watcher:
                if action in ("sync", "count"):
                    self.watcher.presence.synced(self.ok, time.monotonic(), camera_used)
                self.watcher.resume()
            self.busy = None
            waiting = self.bridge.state["waiting"]
            ready = tr("Copy or skip %d photos?", waiting) if waiting else tr("Ready")
            self.bridge.update(status=ready if self.ok else tr("Failed: %s", self.result)[:250])

    async def look_at_folder(self) -> None:
        """Show on the page and in the log where photos go."""
        store = self.camera.store
        parts = store.target.parts
        name = "/".join(parts[parts.index("media") + 1:]) if "media" in parts else str(store.target)
        try:
            network = await store.check()
            self.folder = {"name": name, "network": network, "error": None}
            log.info("Photos go to the network drive: %s" if network else
                     "Photos go to the media folder: %s", name)
        except FolderError as err:
            self.folder = {"name": name, "network": None, "error": str(err)}
            log.warning("%s", err)

    async def background(self, _):
        if self.camera.store:
            await self.look_at_folder()
        mqtt = asyncio.create_task(self.bridge.run())
        watch = asyncio.create_task(self.watcher.run()) if self.watcher else None
        yield
        if watch:
            watch.cancel()
            await asyncio.wait([watch], timeout=3)
        if self.task and not self.task.done():  # gives the Wi-Fi back first
            self.task.cancel()
            await asyncio.wait([self.task], timeout=8)
        mqtt.cancel()
        await asyncio.wait([mqtt], timeout=3)

    async def answer(self, request):
        value = (await request.json()).get("value")
        kind = self.camera.prompt.kind
        if kind == "passkey":
            value = str(value).strip()
            if not (len(value) == 6 and value.isascii() and value.isdigit()):
                raise web.HTTPBadRequest(text="six digits expected")
        elif kind == "confirm":
            value = value is True
        else:
            raise web.HTTPConflict(text="nothing to answer")
        self.camera.prompt.answer(value)
        return web.json_response({"ok": True})


def build_app(camera: Camera, away_minutes: int | None = None,
              ask_days: int = 0) -> web.Application:
    api = Api(camera, away_minutes, ask_days)
    app = web.Application(middlewares=[only_ingress])
    app.add_routes([
        web.get("/", api.page), web.get("/api/state", api.state),
        web.post("/api/answer", api.answer), web.post("/api/run/{action}", api.run),
    ])
    app.cleanup_ctx.append(api.background)
    app["api"] = api
    return app


def main() -> None:
    fmt = logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S")
    for handler in (logging.StreamHandler(), PageLog()):
        handler.setFormatter(fmt)
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        options = json.loads((DATA / "options.json").read_text())
    except (OSError, ValueError):
        options = {}
    i18n.language = options.get("language", "en")
    log.addFilter(i18n.translate_log)
    log.info("GR Sync %s started", VERSION)
    folder = PurePosixPath(options.get("folder") or "ricoh-gr")
    if folder.is_absolute() or ".." in folder.parts or not folder.parts:
        folder = PurePosixPath("ricoh-gr")
    store = PhotoStore(MEDIA / folder, DATA / "known.json", options.get("formats", "jpg"),
                       options.get("first_sync", "new_only"), options.get("max_photos", 200),
                       options.get("new_photos") == "camera")
    camera = Camera(DATA / "camera.json", options.get("name_prefix") or "GR_", store)
    away = options.get("away_minutes", 60) if options.get("auto_sync", True) else None
    web.run_app(build_app(camera, away, options.get("ask_after_days", 2)), port=PORT, access_log=None, print=None)


if __name__ == "__main__":
    main()
