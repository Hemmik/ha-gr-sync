"""Ricoh GR III / IIIx over BLE.

UUIDs and the wake sequence come from gr-sync by Kyle Into (MIT),
https://github.com/kinto0/gr-sync
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from bleak import BleakClient, BleakScanner

from . import agent

log = logging.getLogger("gr_sync")

BATTERY = "875fc41d-4980-434c-a653-fd4a4d4410c4"
SSID = "90638e5a-e77d-409d-b550-78f7e1ca5ab4"
OPMODE = "1452335a-ec7f-4877-b8ab-0f72e18bb295"
OPMODES = {0: "opname", 1: "weergave", 2: "slaapstand (Bluetooth)"}


class CameraError(Exception):
    """A failure with a message meant for the person."""


class Camera:
    def __init__(self, state_file: Path, name_prefix: str = "GR_") -> None:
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

    async def _session(self, work, attempts: int = 4):
        if not self.state.get("address"):
            raise CameraError("Nog niet gekoppeld")
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                device = await self._find(15)
                async with asyncio.timeout(60), BleakClient(device, timeout=30) as client:
                    return await work(client)
            except Exception as err:
                last = err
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
        level = f"{battery[0]}%" if battery and battery[0] <= 100 else str(battery)
        label = OPMODES.get(mode[0], str(mode)) if mode else "onbekend"
        self._save(battery=battery[0] if battery else None)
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
