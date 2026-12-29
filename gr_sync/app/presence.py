"""Notice that the camera comes back after having been away, and sync then.

The camera broadcasts over Bluetooth while switched off. A gap of several
minutes between two received broadcasts is normal, so the app listens all the
time and only calls the camera away after a long silence.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time

from bleak import BleakScanner

log = logging.getLogger("gr_sync")
SETTLE = 120  # give the person time to put the camera down
RETRY = 600
RETRIES = 6
DEAF_AFTER = 300  # nothing heard at all: Bluetooth trouble, not an absence
RESTART_SCAN = 900


class Presence:
    """The decisions, without any Bluetooth."""

    def __init__(self, away_after: float, state: dict, now: float) -> None:
        self.away_after = away_after
        self.away = bool(state.get("away"))
        self.last_seen = self.last_any = now
        self.due = now + SETTLE if state.get("pending") else None
        self.tries = 0

    @property
    def state(self) -> dict:
        return {"away": self.away, "pending": self.due is not None}

    def heard(self, is_camera: bool, now: float) -> None:
        # After a deaf spell the silence before it proves nothing.
        if now - self.last_any > DEAF_AFTER and not self.away:
            self.last_seen = now
        self.last_any = now
        if not is_camera:
            return
        self.last_seen = now
        if self.away:
            self.away, self.due, self.tries = False, now + SETTLE, 0
            log.info("The camera is back; copying new photos in %d minutes", SETTLE // 60)

    def tick(self, now: float) -> bool:
        """Return True when a sync should start now."""
        if (not self.away and now - self.last_seen > self.away_after
                and now - self.last_any < DEAF_AFTER):
            self.away, self.due = True, None
            log.info("Camera not seen for %d minutes", self.away_after // 60)
        return self.due is not None and now >= self.due

    def synced(self, ok: bool, now: float, camera_used: bool = True) -> None:
        """Any sync counts, also one started by hand."""
        if ok:
            self.away, self.due, self.last_seen = False, None, now
        elif self.due is not None and not camera_used:
            self.due = now + RETRY  # the folder was unavailable: costs nothing, keep trying
        elif self.due is not None:
            self.tries += 1
            self.due = now + RETRY if self.tries < RETRIES else None
            if self.due:
                log.info("Trying again in 10 minutes")
            else:
                log.info("Giving up on the automatic sync")


class Watcher:
    """Feeds Presence from a scanner that makes way for camera commands."""

    def __init__(self, camera, away_minutes: int, start_sync, on_change) -> None:
        self.camera, self.start_sync, self.on_change = camera, start_sync, on_change
        self.presence = Presence(away_minutes * 60, camera.state.get("presence", {}),
                                 time.monotonic())
        self.scanner: BleakScanner | None = None
        self.scan_started = 0.0
        self.paused = False
        self.lock = asyncio.Lock()
        self.interval = 5.0

    def _heard(self, device, _) -> None:
        address = self.camera.state.get("address")
        self.presence.heard(bool(address) and device.address.upper() == address.upper(),
                            time.monotonic())

    async def _stop(self) -> None:
        scanner, self.scanner = self.scanner, None
        if scanner:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(scanner.stop(), 10)

    async def pause(self) -> None:
        self.paused = True
        async with self.lock:
            await self._stop()

    def resume(self) -> None:
        self.paused = False

    async def _listen(self) -> None:
        async with self.lock:
            if self.scanner and time.monotonic() - self.scan_started > RESTART_SCAN:
                await self._stop()
            if not self.scanner and not self.paused and self.camera.state.get("address"):
                scanner = BleakScanner(self._heard)
                await asyncio.wait_for(scanner.start(), 20)
                self.scanner, self.scan_started = scanner, time.monotonic()

    async def run(self) -> None:
        shown = None
        warned = False
        try:
            while True:
                try:
                    await self._listen()
                    warned = False
                except Exception as err:
                    if not warned:
                        log.warning("Cannot listen for the camera: %s", str(err) or repr(err))
                        warned = True
                    await asyncio.sleep(30)
                if not self.paused and self.presence.tick(time.monotonic()):
                    self.start_sync()
                if self.presence.state != shown:
                    shown = self.presence.state
                    self.camera._save(presence=shown)
                    self.on_change(self.presence.away)
                await asyncio.sleep(self.interval)
        finally:
            await self._stop()
