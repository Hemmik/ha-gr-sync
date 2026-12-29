"""BlueZ pairing: an Agent1 that asks the person for the camera's passkey.

BlueZ uses the agent registered by the D-Bus client that calls Pair(), so the
agent and the Pair() call must share one bus connection. bleak opens its own
connection, hence the direct D-Bus calls here.
"""
from __future__ import annotations

import asyncio
import logging

from dbus_fast import BusType, DBusError, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method

log = logging.getLogger("gr_sync")
AGENT_PATH = "/nl/hemmik/grsync/agent"
REJECTED = "org.bluez.Error.Rejected"
CANCELED = "org.bluez.Error.Canceled"


class Prompt:
    """One question for the person, answered through the web page."""

    def __init__(self) -> None:
        self.kind: str | None = None  # "passkey" or "confirm"
        self.code: str | None = None
        self._future: asyncio.Future | None = None

    async def ask(self, kind: str, code: str | None = None, timeout: float = 60):
        self.cancel()
        future = asyncio.get_running_loop().create_future()
        self._future, self.kind, self.code = future, kind, code
        try:
            return await asyncio.wait_for(future, timeout)
        except (TimeoutError, asyncio.CancelledError):
            raise DBusError(CANCELED, "no answer") from None
        finally:
            if self._future is future:
                self._future = self.kind = self.code = None

    def answer(self, value) -> bool:
        if self._future and not self._future.done():
            self._future.set_result(value)
            return True
        return False

    def cancel(self) -> None:
        if self._future and not self._future.done():
            self._future.cancel()


class Agent(ServiceInterface):
    def __init__(self, prompt: Prompt, device_path: str) -> None:
        super().__init__("org.bluez.Agent1")
        self.prompt = prompt
        self.device_path = device_path

    def _check(self, device: str) -> None:
        if device != self.device_path:
            raise DBusError(REJECTED, "unexpected device")

    async def _passkey(self, device: str) -> str:
        self._check(device)
        log.info("De camera vraagt om een code: vul de zes cijfers van het camerascherm in")
        return await self.prompt.ask("passkey")

    @dbus_method()
    async def RequestPasskey(self, device: "o") -> "u":
        return int(await self._passkey(device))

    @dbus_method()
    async def RequestPinCode(self, device: "o") -> "s":
        return await self._passkey(device)

    @dbus_method()
    async def RequestConfirmation(self, device: "o", passkey: "u"):
        self._check(device)
        if not await self.prompt.ask("confirm", f"{passkey:06d}"):
            raise DBusError(REJECTED, "code rejected")

    @dbus_method()
    def DisplayPasskey(self, device: "o", passkey: "u", entered: "q"):
        self._check(device)
        log.info("Vul deze code in op de camera: %06d", passkey)

    @dbus_method()
    def DisplayPinCode(self, device: "o", pincode: "s"):
        self._check(device)
        log.info("Vul deze code in op de camera: %s", pincode)

    @dbus_method()
    def RequestAuthorization(self, device: "o"):
        raise DBusError(REJECTED, "not requested")

    @dbus_method()
    def AuthorizeService(self, device: "o", uuid: "s"):
        raise DBusError(REJECTED, "not requested")

    @dbus_method()
    def Cancel(self):
        self.prompt.cancel()

    @dbus_method()
    def Release(self):
        self.prompt.cancel()


async def call(bus, path, interface, member, signature="", body=(), timeout=30):
    reply = await asyncio.wait_for(
        bus.call(
            Message(
                destination="org.bluez",
                path=path,
                interface=interface,
                member=member,
                signature=signature,
                body=list(body),
            )
        ),
        timeout,
    )
    if reply.message_type is MessageType.ERROR:
        raise DBusError(reply.error_name, str(reply.body[0]) if reply.body else "")
    return reply.body


async def get_prop(bus, path, name):
    body = await call(
        bus, path, "org.freedesktop.DBus.Properties", "Get", "ss",
        ["org.bluez.Device1", name],
    )
    return body[0].value


async def is_paired(device_path: str) -> bool:
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        return bool(await get_prop(bus, device_path, "Paired"))
    except DBusError:
        return False
    finally:
        bus.disconnect()


async def pair(device_path: str, prompt: Prompt) -> None:
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        if not await get_prop(bus, device_path, "Paired"):
            bus.export(AGENT_PATH, Agent(prompt, device_path))
            await call(bus, "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                       "os", [AGENT_PATH, "KeyboardDisplay"])
            try:
                await call(bus, device_path, "org.bluez.Device1", "Pair", timeout=90)
            finally:
                prompt.cancel()
                try:
                    await call(bus, "/org/bluez", "org.bluez.AgentManager1",
                               "UnregisterAgent", "o", [AGENT_PATH])
                except DBusError:
                    pass
        await call(bus, device_path, "org.freedesktop.DBus.Properties", "Set", "ssv",
                   ["org.bluez.Device1", "Trusted", Variant("b", True)])
        try:
            await call(bus, device_path, "org.bluez.Device1", "Disconnect")
        except DBusError:
            pass
    finally:
        bus.disconnect()


async def forget(device_path: str) -> None:
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        await call(bus, device_path.rsplit("/", 1)[0], "org.bluez.Adapter1",
                   "RemoveDevice", "o", [device_path])
    finally:
        bus.disconnect()
