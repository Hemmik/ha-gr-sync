"""Button and sensors in Home Assistant through MQTT discovery."""
from __future__ import annotations

import asyncio
import json
import logging
import os

import aiohttp
import aiomqtt

log = logging.getLogger("gr_sync")
BASE = "gr_sync"
DISCOVERY = "homeassistant/device/gr_sync/config"


def discovery(version: str) -> dict:
    def sensor(key, name, icon, **extra):
        return {"p": "sensor", "unique_id": f"gr_sync_{key}", "name": name, "icon": icon,
                "value_template": "{{ value_json.%s }}" % key, **extra}

    return {
        "dev": {"ids": ["gr_sync"], "name": "Ricoh GR", "mf": "Ricoh", "mdl": "GR III / IIIx"},
        "o": {"name": "GR Sync", "sw": version, "url": "https://github.com/Hemmik/ha-gr-sync"},
        "availability_topic": f"{BASE}/online",
        "state_topic": f"{BASE}/state",
        "cmps": {
            "sync": {"p": "button", "unique_id": "gr_sync_sync", "name": "Foto's ophalen",
                     "icon": "mdi:camera-wireless", "command_topic": f"{BASE}/command",
                     "payload_press": "sync"},
            "status": sensor("status", "Status", "mdi:camera"),
            "last_sync": sensor("last_sync", "Laatste sync", "mdi:clock-check",
                                device_class="timestamp"),
            "photos": sensor("photos", "Nieuwe foto's laatste sync", "mdi:image-plus"),
            "home": {"p": "binary_sensor", "unique_id": "gr_sync_home", "name": "Thuis",
                     "device_class": "presence", "value_template": "{{ value_json.home }}"},
            "battery": sensor("battery", "Accu", "mdi:battery", device_class="enum",
                              options=["Vol", "Half", "Bijna leeg"]),
        },
    }


async def broker() -> dict | None:
    if os.environ.get("GR_MQTT"):
        return json.loads(os.environ["GR_MQTT"])
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    async with aiohttp.ClientSession(headers={"Authorization": f"Bearer {token}"}) as http:
        async with http.get("http://supervisor/services/mqtt") as r:
            if r.status != 200:
                return None
            return (await r.json())["data"]


class Bridge:
    def __init__(self, version: str, on_sync) -> None:
        self.version, self.on_sync = version, on_sync
        self.state: dict = {}
        self.changed = asyncio.Event()

    def update(self, **values) -> None:
        self.state.update(values)
        self.changed.set()

    async def run(self) -> None:
        told = False
        while True:
            try:
                conf = await broker()
                if conf:
                    await self._session(conf)
                elif not told:
                    log.warning("Geen MQTT gevonden: de knop en sensoren in HA ontbreken")
                    told = True
            except (aiomqtt.MqttError, aiohttp.ClientError, TimeoutError, KeyError) as err:
                log.warning("MQTT: %s; over 30 s opnieuw", err)
            await asyncio.sleep(30)

    async def _session(self, conf: dict) -> None:
        will = aiomqtt.Will(f"{BASE}/online", "offline", qos=1, retain=True)
        async with aiomqtt.Client(
            conf["host"], int(conf["port"]), username=conf.get("username"),
            password=conf.get("password"), will=will, identifier="gr_sync",
            tls_params=aiomqtt.TLSParameters() if conf.get("ssl") else None,
        ) as client:
            await client.subscribe(f"{BASE}/command", qos=1)
            await client.publish(DISCOVERY, json.dumps(discovery(self.version)), qos=1, retain=True)
            await client.publish(f"{BASE}/online", "online", qos=1, retain=True)
            log.info("Verbonden met MQTT")
            self.changed.set()
            sender = asyncio.create_task(self._send(client))
            try:
                async for message in client.messages:
                    if message.payload == b"sync" and not message.retain:
                        self.on_sync()
            finally:
                sender.cancel()
                try:
                    await client.publish(f"{BASE}/online", "offline", qos=1, retain=True)
                except aiomqtt.MqttError:
                    pass

    async def _send(self, client) -> None:
        while True:
            await self.changed.wait()
            self.changed.clear()
            await client.publish(f"{BASE}/state", json.dumps(self.state), qos=1, retain=True)
