"""End-to-end: the real app and bleak against a fake BlueZ on a private D-Bus."""
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gr_sync"))
os.environ["GR_ALLOWED_CLIENT"] = "127.0.0.1"

from aiohttp.test_utils import TestClient, TestServer
from dbus_fast import BusType, DBusError, Message, MessageType, PropertyAccess, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property

HCI, DEV = "/org/bluez/hci0", "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF"
R = PropertyAccess.READ
SERVICE = "0f291746-0c80-4726-87a7-3c501fd3b4b6"


class Manager(ServiceInterface):
    agent = None

    def __init__(self):
        super().__init__("org.bluez.AgentManager1")

    @dbus_method()
    def RegisterAgent(self, path: "o", cap: "s"):
        Manager.agent = path

    @dbus_method()
    def UnregisterAgent(self, path: "o"):
        Manager.agent = None


class Adapter(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Adapter1")
        self.removed = False

    @dbus_method()
    def SetDiscoveryFilter(self, f: "a{sv}"): pass

    @dbus_method()
    def StartDiscovery(self):
        loop = asyncio.get_running_loop()
        loop.call_later(0.2, lambda: DEVICE.emit_properties_changed({"RSSI": -50}))

    @dbus_method()
    def StopDiscovery(self): pass

    @dbus_method()
    def RemoveDevice(self, d: "o"):
        self.removed = True

    @dbus_property(access=R)
    def Powered(self) -> "b": return True

    @dbus_property(access=R)
    def Roles(self) -> "as": return ["central", "peripheral"]

    @dbus_property(access=R)
    def Discovering(self) -> "b": return True

    @dbus_property(access=R)
    def Address(self) -> "s": return "11:22:33:44:55:66"


class Device(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Device1")
        self.paired = self.trusted = self.connected = False
        self.fail_connects = 1  # first connection drops, as on a weak link

    @dbus_method()
    async def Pair(self):
        got = await BUS.call(Message(destination=CLIENT[0], path=Manager.agent,
                                     interface="org.bluez.Agent1", member="RequestPasskey",
                                     signature="o", body=[DEV]))
        if got.message_type is MessageType.ERROR or got.body[0] != 12345:
            raise DBusError("org.bluez.Error.AuthenticationFailed", "Authentication Failed")
        self.paired = True

    @dbus_method()
    def Connect(self):
        if self.fail_connects:
            self.fail_connects -= 1
            raise DBusError("org.bluez.Error.Failed", "Software caused connection abort")
        self.connected = True
        self.emit_properties_changed({"Connected": True, "ServicesResolved": True})

    @dbus_method()
    def Disconnect(self):
        self.connected = False
        self.emit_properties_changed({"Connected": False, "ServicesResolved": False})

    @dbus_property(access=R)
    def Address(self) -> "s": return "AA:BB:CC:DD:EE:FF"

    @dbus_property(access=R)
    def Name(self) -> "s": return "GR_TEST"

    @dbus_property(access=R)
    def Alias(self) -> "s": return "GR_TEST"

    @dbus_property(access=R)
    def Adapter(self) -> "o": return HCI

    @dbus_property(access=R)
    def RSSI(self) -> "n": return -50

    @dbus_property(access=R)
    def UUIDs(self) -> "as": return []

    @dbus_property(access=R)
    def Paired(self) -> "b": return self.paired

    @dbus_property(access=R)
    def Connected(self) -> "b": return self.connected

    @dbus_property(access=R)
    def ServicesResolved(self) -> "b": return self.connected

    @dbus_property()
    def Trusted(self) -> "b": return self.trusted

    @Trusted.setter
    def Trusted(self, v: "b"): self.trusted = v


class Service(ServiceInterface):
    def __init__(self): super().__init__("org.bluez.GattService1")

    @dbus_property(access=R)
    def UUID(self) -> "s": return SERVICE

    @dbus_property(access=R)
    def Device(self) -> "o": return DEV

    @dbus_property(access=R)
    def Primary(self) -> "b": return True


class Char(ServiceInterface):
    def __init__(self, uuid, value):
        super().__init__("org.bluez.GattCharacteristic1")
        self.uuid, self.value = uuid, value

    @dbus_method()
    def ReadValue(self, o: "a{sv}") -> "ay":
        if not DEVICE.paired:
            raise DBusError("org.bluez.Error.NotPermitted", "Not paired")
        return self.value

    @dbus_method()
    def WriteValue(self, v: "ay", o: "a{sv}"): self.value = bytes(v)

    @dbus_property(access=R)
    def UUID(self) -> "s": return self.uuid

    @dbus_property(access=R)
    def Service(self) -> "o": return DEV + "/service0001"

    @dbus_property(access=R)
    def Flags(self) -> "as": return ["read", "write"]

    @dbus_property(access=R)
    def MTU(self) -> "q": return 100


CLIENT = [None]


async def main(tmp):
    global BUS, DEVICE
    from app import camera as cam
    from app.main import build_app

    BUS = await MessageBus(bus_type=BusType.SYSTEM).connect()

    def spy(msg):
        if msg.member == "RegisterAgent":
            CLIENT[0] = msg.sender
    BUS.add_message_handler(spy)
    DEVICE, adapter = Device(), Adapter()
    mode = Char(cam.OPMODE, bytes([2]))
    BUS.export("/org/bluez", Manager())
    BUS.export(HCI, adapter)
    BUS.export(DEV, DEVICE)
    BUS.export(DEV + "/service0001", Service())
    for i, c in enumerate([Char(cam.BATTERY, bytes([83, 0])), mode,
                           Char(cam.SSID, b"GR_TEST\0")]):
        BUS.export(f"{DEV}/service0001/char{i:04}", c)
    await BUS.request_name("org.bluez")

    camera = cam.Camera(Path(tmp) / "camera.json")
    camera.retry_delay = 0.1
    async with TestClient(TestServer(build_app(camera))) as web:
        async def state():
            return await (await web.get("/api/state")).json()

        async def run(action, code=None):
            assert (await web.post(f"/api/run/{action}")).status == 200
            for _ in range(200):
                s = await state()
                if s["prompt"] and code:
                    bad = await web.post("/api/answer", json={"value": "12"})
                    assert bad.status == 400
                    await web.post("/api/answer", json={"value": code})
                    code = None
                if not s["busy"]:
                    print(action, "->", s["ok"], s["result"])
                    return s
                await asyncio.sleep(0.05)
            raise AssertionError(f"{action} hangs: {s}")

        assert "GR Sync" in await (await web.get("/")).text()
        assert not (await run("status"))["ok"]                    # not paired yet
        s = await run("pair", "999999")                           # wrong code
        assert not s["ok"] and "Authentication" in s["result"]
        assert not (await state())["paired"]
        assert (await run("pair", "012345"))["ok"]                # leading zero
        assert DEVICE.trusted and Manager.agent is None
        s = await run("status")                                   # survives one drop
        assert s["ok"] and "83%" in s["result"] and "GR_TEST" in s["result"]
        assert (await run("wake"))["ok"] and mode.value == bytes([1])
        assert "stond al aan" in (await run("wake"))["result"]
        assert cam.Camera(Path(tmp) / "camera.json").state["address"]  # persisted
        assert (await run("forget"))["ok"] and adapter.removed
        assert not (await state())["paired"]
    import app.main as m
    m.INGRESS_PROXY = "172.30.32.2"
    async with TestClient(TestServer(m.build_app(camera))) as web:
        assert (await web.get("/api/state")).status == 403
    print("OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        conf = Path(tmp) / "bus.conf"
        conf.write_text(f"""<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><type>session</type>
<listen>unix:path={tmp}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow receive_sender="*"/><allow eavesdrop="true"/>
<allow own="*"/><allow user="*"/></policy></busconfig>""")
        daemon = subprocess.Popen(["dbus-daemon", f"--config-file={conf}", "--nofork",
                                   "--print-address=1"], stdout=subprocess.PIPE)
        daemon.stdout.readline()
        os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = f"unix:path={tmp}/bus"
        try:
            asyncio.run(asyncio.wait_for(main(tmp), 90))
        finally:
            daemon.terminate()
