"""Borrow the host's Wi-Fi for the camera through NetworkManager's D-Bus API.

The camera connection is volatile and bound to this D-Bus client: when the app
stops for any reason, NetworkManager drops it and falls back by itself to the
host's own saved network. It never becomes the default route or DNS source.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging

from dbus_fast import BusType, DBusError, Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from .i18n import tr

log = logging.getLogger("gr_sync")
NM, ROOT = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
PROPS = "org.freedesktop.DBus.Properties"
WIFI_DEVICE, ACTIVATED, DEACTIVATED = 2, 2, 4


class WifiError(Exception):
    """A failure with a message meant for the person."""


class CameraWifi:
    """async with CameraWifi(ssid, password): the camera is reachable."""

    def __init__(self, ssid: str, password: str, scan_time: float = 60) -> None:
        self.ssid, self.password, self.scan_time = ssid, password, scan_time
        self.bus = self.device = self.active = self.previous = None

    async def _call(self, path, interface, member, signature="", body=(), timeout=25):
        reply = await asyncio.wait_for(self.bus.call(Message(
            destination=NM, path=path, interface=interface, member=member,
            signature=signature, body=list(body))), timeout)
        if reply.message_type is MessageType.ERROR:
            raise DBusError(reply.error_name, str(reply.body[0]) if reply.body else "")
        return reply.body

    async def _get(self, path, interface, name):
        return (await self._call(path, PROPS, "Get", "ss", [f"{NM}{interface}", name]))[0].value

    async def __aenter__(self):
        self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        try:
            await self._find_device()
            await self._remember_current()
            for attempt in range(3):
                point = await self._find_camera()
                try:
                    await self._connect(point)
                    return self
                except WifiError as err:
                    log.warning("Wi-Fi attempt %d/3: %s", attempt + 1, err)
                    await self._drop()
                    if attempt == 2:
                        raise
        except BaseException:
            await self.__aexit__()
            raise

    async def __aexit__(self, *_):
        # Shielded: a cancelled sync must still give the Wi-Fi back.
        await asyncio.shield(self._release())

    async def _find_device(self) -> None:
        for path in (await self._call(ROOT, NM, "GetDevices"))[0]:
            if await self._get(path, ".Device", "DeviceType") == WIFI_DEVICE:
                self.device = path
                return
        raise WifiError(tr("This computer has no usable Wi-Fi"))

    async def _remember_current(self) -> None:
        active = await self._get(self.device, ".Device", "ActiveConnection")
        if active != "/":
            self.previous = await self._get(active, ".Connection.Active", "Connection")
        primary = await self._get(ROOT, "", "PrimaryConnection")
        if active != "/" and active == primary:
            raise WifiError(tr("Home Assistant itself uses this Wi-Fi; connect a network cable first"))

    async def _find_camera(self) -> str:
        wanted = self.ssid.encode()
        wireless = f"{NM}.Device.Wireless"
        end = asyncio.get_running_loop().time() + self.scan_time
        log.info("Waiting for the camera's Wi-Fi (%s)...", self.ssid)
        while asyncio.get_running_loop().time() < end:
            # NetworkManager refuses scans in quick succession; just try again.
            with contextlib.suppress(DBusError):
                await self._call(self.device, wireless, "RequestScan", "a{sv}",
                                 [{"ssids": Variant("aay", [wanted])}])
            for _ in range(4):
                await asyncio.sleep(1)
                for path in (await self._call(self.device, wireless, "GetAllAccessPoints"))[0]:
                    with contextlib.suppress(DBusError):  # it may vanish meanwhile
                        if bytes(await self._get(path, ".AccessPoint", "Ssid")) == wanted:
                            return path
        raise WifiError(tr("The camera's Wi-Fi did not appear"))

    async def _connect(self, point: str) -> None:
        bssid = await self._get(point, ".AccessPoint", "HwAddress")
        log.info("Camera signal: %d%%", await self._get(point, ".AccessPoint", "Strength"))
        settings = {
            "connection": {"id": Variant("s", "gr-sync-camera"),
                           "type": Variant("s", "802-11-wireless"),
                           "autoconnect": Variant("b", False)},
            "802-11-wireless": {"ssid": Variant("ay", self.ssid.encode()),
                                "mode": Variant("s", "infrastructure"),
                                # A fixed BSSID stops background scans, which
                                # interrupt a transfer; 2 disables power saving.
                                "bssid": Variant("ay", bytes.fromhex(bssid.replace(":", ""))),
                                "powersave": Variant("u", 2)},
            "802-11-wireless-security": {"key-mgmt": Variant("s", "wpa-psk"),
                                         "psk": Variant("s", self.password)},
            "ipv4": {"method": Variant("s", "auto"), "never-default": Variant("b", True),
                     "ignore-auto-dns": Variant("b", True)},
            "ipv6": {"method": Variant("s", "ignore")},
        }
        body = await self._call(ROOT, NM, "AddAndActivateConnection2", "a{sa{sv}}ooa{sv}", [
            settings, self.device, point,
            {"persist": Variant("s", "volatile"), "bind-activation": Variant("s", "dbus-client")}])
        self.active = body[1]
        for _ in range(90):
            try:
                state = await self._get(self.active, ".Connection.Active", "State")
            except DBusError:
                state = DEACTIVATED
            if state == ACTIVATED:
                break
            if state == DEACTIVATED:
                raise WifiError(tr("The camera refused the Wi-Fi connection"))
            await asyncio.sleep(0.5)
        else:
            raise WifiError(tr("Connecting to the camera's Wi-Fi took too long"))
        config = await self._get(self.device, ".Device", "Ip4Config")
        addresses = await self._get(config, ".IP4Config", "AddressData")
        if not any(a["address"].value.startswith("192.168.0.") for a in addresses):
            raise WifiError(tr("Unexpected network address on the camera's Wi-Fi"))
        log.info("Connected to the camera's Wi-Fi")

    async def _drop(self) -> None:
        if self.active:
            with contextlib.suppress(DBusError, TimeoutError):
                await self._call(ROOT, NM, "DeactivateConnection", "o", [self.active])
            self.active = None

    async def _release(self) -> None:
        if self.bus is None:
            return
        try:
            await self._drop()
            if self.previous and self.previous != "/":
                current = await self._get(self.device, ".Device", "ActiveConnection")
                using = None
                if current != "/":
                    with contextlib.suppress(DBusError):
                        using = await self._get(current, ".Connection.Active", "Connection")
                if using != self.previous:
                    await self._call(ROOT, NM, "ActivateConnection", "ooo",
                                     [self.previous, self.device, "/"])
                    log.info("Home Assistant's Wi-Fi is back on its own network")
        except (DBusError, TimeoutError) as err:
            log.warning("Restoring the Wi-Fi: %s (NetworkManager retries by itself)", err)
        finally:
            self.bus.disconnect()
            self.bus = None
