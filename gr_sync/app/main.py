from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
from pathlib import Path

from aiohttp import web

from .camera import Camera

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
    def __init__(self, camera: Camera) -> None:
        self.camera = camera
        self.busy: str | None = None
        self.result = ""
        self.ok = True
        self.task: asyncio.Task | None = None

    async def page(self, _):
        return web.FileResponse(PAGE)

    async def state(self, _):
        return web.json_response({
            "paired": bool(self.camera.state.get("address")),
            "name": self.camera.state.get("name"),
            "busy": self.busy, "result": self.result, "ok": self.ok,
            "prompt": self.camera.prompt.kind, "code": self.camera.prompt.code,
            "log": list(lines),
        })

    async def run(self, request):
        action = request.match_info["action"]
        work = {"pair": self.camera.pair, "status": self.camera.status,
                "wake": self.camera.wake, "forget": self.camera.forget}.get(action)
        if work is None:
            raise web.HTTPNotFound()
        if self.busy:
            raise web.HTTPConflict(text="busy")
        self.busy, self.result = action, ""
        self.task = asyncio.create_task(self._run(work))
        return web.json_response({"started": action})

    async def _run(self, work) -> None:
        try:
            self.result, self.ok = await work(), True
            log.info(self.result)
        except Exception as err:
            self.result, self.ok = str(err) or repr(err), False
            log.error("Mislukt: %s: %s", getattr(err, "type", type(err).__name__), self.result)
        finally:
            self.busy = None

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


def build_app(camera: Camera) -> web.Application:
    api = Api(camera)
    app = web.Application(middlewares=[only_ingress])
    app.add_routes([
        web.get("/", api.page), web.get("/api/state", api.state),
        web.post("/api/answer", api.answer), web.post("/api/run/{action}", api.run),
    ])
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
    log.info("GR Sync gestart")
    camera = Camera(DATA / "camera.json", options.get("name_prefix") or "GR_")
    web.run_app(build_app(camera), port=PORT, access_log=None, print=None)


if __name__ == "__main__":
    main()
