"""Ricoh GR III / IIIx over BLE.

UUIDs and the wake sequence come from gr-sync by Kyle Into (MIT),
https://github.com/kinto0/gr-sync
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path

import aiohttp
from bleak import BleakClient, BleakScanner

from . import agent
from .photos import PhotoStore
from .wifi import CameraWifi

log = logging.getLogger("gr_sync")

BATTERY = "875fc41d-4980-434c-a653-fd4a4d4410c4"
PASSWORD = "0f38279c-fe9e-461b-8596-81287e8c9a81"
NETWORK = "9111cdd0-9f01-45c4-a2d4-e09e8fb0424d"
SSID = "90638e5a-e77d-409d-b550-78f7e1ca5ab4"
OPMODE = "1452335a-ec7f-4877-b8ab-0f72e18bb295"
OPMODES = {0: "opname", 1: "weergave", 2: "slaapstand (Bluetooth)"}


def battery_label(raw: bytes) -> str | None:
    """The camera reports coarse steps (seen: 100 and 66), not a percentage."""
    if not raw:
        return None
    return "Vol" if raw[0] > 80 else "Half" if raw[0] > 40 else "Bijna leeg"


class CameraError(Exception):
    """A failure with a message meant for the person."""


class CameraInUse(CameraError):
    pass


class Camera:
    def __init__(self, state_file: Path, name_prefix: str = "GR_",
                 store: PhotoStore | None = None, url: str = "http://192.168.0.1") -> None:
        self.store, self.url = store, url
        self.on_update = lambda **values: None
        self._shown = None
        self.state_file = state_file
        self.name_prefix = name_prefix
        self.prompt = agent.Prompt()
        self.retry_delay = 2.0
        try:
            self.state = json.loads(state_file.read_text())
        except (OSError, ValueError):
            self.state = {}

    def _save(self, **values) -> None:
        self.state.update(values)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.state_file)

    async def _find(self, timeout: float = 20):
        address = self.state.get("address")
        seen: set[str] = set()

        def match(device, adv) -> bool:
            seen.add(device.address)
            if address:
                return device.address.upper() == address.upper()
            name = adv.local_name or device.name or ""
            return name.startswith(self.name_prefix)

        log.info("Zoeken naar de camera (max. %d s)...", timeout)
        found = await BleakScanner.find_device_by_filter(match, timeout=timeout)
        if not found:
            raise CameraError(
                f"Camera niet gevonden; wel {len(seen)} andere Bluetooth-apparaten gezien. "
                "Leg hem dichterbij, haal de USB-kabel eruit en controleer 'On anytime'."
            )
        log.info("Gevonden: %s (%s)", found.name, found.address)
        return found

    async def pair(self) -> str:
        device = await self._find()
        path = device.details["path"]
        log.info("Koppelen...")
        await agent.pair(path, self.prompt)
        self._save(address=device.address, name=device.name, path=path)
        return "Gekoppeld"

    async def forget(self) -> str:
        path = self.state.get("path")
        if path:
            try:
                await agent.forget(path)
            except Exception as err:  # already gone from BlueZ
                log.info("Verwijderen uit Bluetooth: %s", err)
        self.state = {}
        self._save()
        return "Koppeling vergeten. Verwijder hem zo nodig ook op de camera."

    async def _session(self, work, attempts: int = 4, done=lambda: False):
        if not self.state.get("address"):
            raise CameraError("Nog niet gekoppeld")
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                device = await self._find(15)
                async with asyncio.timeout(60), BleakClient(device, timeout=30) as client:
                    return await work(client)
            except CameraInUse:
                raise
            except Exception as err:
                last = err
                if done():
                    break
                log.warning("Poging %d/%d mislukt: %s", attempt, attempts, err or repr(err))
                if attempt < attempts:
                    await asyncio.sleep(self.retry_delay)
        raise last

    async def status(self) -> str:
        async def work(client):
            battery = list(await client.read_gatt_char(BATTERY))
            mode = list(await client.read_gatt_char(OPMODE))
            ssid = bytes(await client.read_gatt_char(SSID)).decode(errors="replace").strip("\x00")
            log.info("Ruwe waarden: accu=%s stand=%s", battery, mode)
            return battery, mode, ssid

        battery, mode, ssid = await self._session(work)
        level = (battery_label(bytes(battery)) or "onbekend").lower()
        label = OPMODES.get(mode[0], str(mode)) if mode else "onbekend"
        self.on_update(battery=battery_label(bytes(battery)))
        return f"Accu {level}, stand: {label}, wifi-naam: {ssid}"

    async def wake(self) -> str:
        """Switch from Bluetooth standby to playback; the lens stays in."""
        async def work(client):
            mode = list(await client.read_gatt_char(OPMODE))
            log.info("Stand voor wekken: %s", mode)
            if mode != [2]:
                return "Camera stond al aan"
            await client.write_gatt_char(OPMODE, bytes([1]), response=True)
            for _ in range(20):
                await asyncio.sleep(0.5)
                mode = list(await client.read_gatt_char(OPMODE))
                if mode != [2]:
                    log.info("Stand na wekken: %s", mode)
                    return "Camera is wakker"
            raise CameraError("Wekopdracht geaccepteerd, maar de camera bleef in slaapstand")

        return await self._session(work)

    async def _start_wifi(self) -> tuple[str, str]:
        """Wake the camera with its access point on; return the credentials."""
        ready: list[str] = []

        async def work(client):
            battery = battery_label(bytes(await client.read_gatt_char(BATTERY)))
            self.on_update(battery=battery)
            mode = list(await client.read_gatt_char(OPMODE))
            if mode == [0]:
                raise CameraInUse("De camera staat aan in de opnamestand. Zet hem uit en probeer opnieuw.")
            names = [bytes(await client.read_gatt_char(c)).decode().strip("\x00")
                     for c in (SSID, PASSWORD)]
            # Access point first, then wake: the order the official app uses.
            await client.write_gatt_char(NETWORK, bytes([1]), response=True)
            if mode == [2]:
                await client.write_gatt_char(OPMODE, bytes([1]), response=True)
            ready.extend(names)
            for _ in range(20):
                if list(await client.read_gatt_char(NETWORK)) == [1]:
                    break
                await asyncio.sleep(0.5)

        try:
            await self._session(work, done=lambda: bool(ready))
        except CameraInUse:
            raise
        except Exception as err:
            if not ready:
                raise
            log.info("Bluetooth viel weg na het wekken (%s); door met wifi", err)
        return ready[0], ready[1]

    async def sync(self) -> str:
        if self.store is None:
            raise CameraError("Geen fotomap ingesteld")
        self.on_update(status="Camera wekken")
        ssid, password = await self._start_wifi()
        self.on_update(status="Verbinden met camera")
        async with CameraWifi(ssid, password):
            async with aiohttp.ClientSession(
                self.url, connector=aiohttp.TCPConnector(force_close=True)
            ) as http:
                try:
                    async with asyncio.timeout(3600):
                        copied, left, first = await self.store.sync(http, self._progress)
                finally:
                    await asyncio.shield(self._finish(http))
        self.on_update(photos=copied, last_sync=datetime.now().astimezone().isoformat())
        if first and self.store.first_sync == "new_only":
            return "Klaar: bestaande foto's overgeslagen. Vanaf nu haal ik nieuwe foto's op."
        text = {0: "Geen nieuwe foto's", 1: "1 nieuwe foto opgehaald"}.get(
            copied, f"{copied} nieuwe foto's opgehaald")
        return text + (f", nog {left} voor de volgende keer" if left else "")

    def _progress(self, done: int, total: int, part: float) -> None:
        text = f"Foto {done + 1} van {total} ({int(part * 10) * 10}%)"
        if text != self._shown:  # steps of ten, to keep Home Assistant's history small
            self._shown = text
            self.on_update(status=text)

    @staticmethod
    async def _finish(http) -> None:
        """Let the camera switch itself off; it may drop the line while doing so."""
        try:
            async with http.post("/v1/device/finish", timeout=aiohttp.ClientTimeout(total=10)):
                log.info("Camera gaat uit")
        except (aiohttp.ClientError, TimeoutError):
            pass
