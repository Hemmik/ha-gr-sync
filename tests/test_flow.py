"""End-to-end: the real app and bleak against a fake BlueZ on a private D-Bus."""
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gr_sync"))
os.environ["GR_ALLOWED_CLIENT"] = "127.0.0.1"

import json

import aiomqtt
from aiohttp import web as aioweb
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

    discovering = False

    @dbus_method()
    def StartDiscovery(self):
        if self.discovering:
            raise DBusError("org.bluez.Error.InProgress", "Operation already in progress")
        self.discovering = True
        loop = asyncio.get_running_loop()
        loop.call_later(0.2, lambda: DEVICE.emit_properties_changed({"RSSI": -50}))

    @dbus_method()
    def StopDiscovery(self): self.discovering = False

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
NM = "org.freedesktop.NetworkManager"
NMP = "/org/freedesktop/NetworkManager"
HOME, WLAN = f"{NMP}/Settings/1", f"{NMP}/Devices/3"


class FakeNM:
    """Just enough NetworkManager: wlan0 is on the home network at first."""

    def __init__(self):
        self.active, self.log, self.polls, self.refuse = "home", [], 0, 0

    def prop(self, path, name):
        end = path.rsplit("/", 1)[-1]
        return {
            "DeviceType": lambda: Variant("u", 2 if path == WLAN else 1),
            "ActiveConnection": lambda: Variant("o", f"{NMP}/ActiveConnection/{self.active}" if self.active else "/"),
            "PrimaryConnection": lambda: Variant("o", f"{NMP}/ActiveConnection/wired"),
            "Connection": lambda: Variant("o", HOME if end == "home" else f"{NMP}/Settings/9"),
            "Ssid": lambda: Variant("ay", b"GR_TEST" if end == "2" else b"Thuis"),
            "HwAddress": lambda: Variant("s", "34:90:EA:00:00:01"),
            "Strength": lambda: Variant("y", 70),
            "State": self.state,
            "Ip4Config": lambda: Variant("o", f"{NMP}/IP4Config/1"),
            "AddressData": lambda: Variant("aa{sv}", [{"address": Variant("s", "192.168.0.5")}]),
        }[name]()

    def state(self):
        self.polls += 1
        if self.refuse:
            self.refuse -= 1
            return Variant("u", 4)
        return Variant("u", 2 if self.polls % 3 == 0 else 1)

    def handle(self, m):
        if not (m.path or "").startswith(NMP) or m.message_type is not MessageType.METHOD_CALL:
            return None
        r = lambda sig="", *body: Message.new_method_return(m, sig, list(body))
        if m.member == "Get":
            return r("v", self.prop(m.path, m.body[1]))
        if m.member == "GetDevices":
            return r("ao", [f"{NMP}/Devices/1", WLAN])
        if m.member == "RequestScan":
            return Message.new_error(m, NM + ".Device.NotAllowed", "too soon")
        if m.member == "GetAllAccessPoints":
            return r("ao", [f"{NMP}/AccessPoint/1", f"{NMP}/AccessPoint/2"])
        self.log.append(m.member)
        if m.member == "AddAndActivateConnection2":
            conf, _, _, opts = m.body
            assert conf["ipv4"]["never-default"].value is True
            assert conf["802-11-wireless-security"]["psk"].value == "geheim123"
            assert opts["bind-activation"].value == "dbus-client"
            self.active = "camera"
            return r("ooa{sv}", f"{NMP}/Settings/9", f"{NMP}/ActiveConnection/camera", {})
        if m.member == "DeactivateConnection":
            self.active = None
            return r()
        if m.member == "ActivateConnection":
            assert m.body[0] == HOME
            self.active = "home"
            return r("o", f"{NMP}/ActiveConnection/home")


class FakeGR:
    def __init__(self):
        self.files, self.finished, self.slow, self.other = {}, 0, False, []
        self.reserved, self.done, self.refuse_mark = [], [], False
        self.drop, self.ranges, self.requests = 0, True, 0  # drop: bytes sent before cutting the line

    async def photos(self, _):
        dirs = {}
        for f in self.files:
            d, n = f.split("/", 1)
            dirs.setdefault(d, []).append(n)
        return aioweb.json_response({"dirs": [{"name": d, "files": n} for d, n in dirs.items()]})

    async def photo(self, request):
        if self.slow:
            await asyncio.sleep(30)
        self.requests += 1
        body, start = self.files[request.match_info["f"]], 0
        if self.ranges and "Range" in request.headers:
            start = int(request.headers["Range"][6:-1])
        r = aioweb.StreamResponse(status=206 if start else 200)
        r.content_length = len(body) - start
        if start:
            r.headers["Content-Range"] = f"bytes {start}-{len(body) - 1}/{len(body)}"
        await r.prepare(request)
        if self.drop and len(body) - start > self.drop:
            await r.write(body[start:start + self.drop])
            await asyncio.sleep(0.1)
            request.transport.close()
            return r
        await r.write(body[start:])
        return r

    async def transfers(self, request):
        q = request.query
        names = self.reserved if q["status"] == "untransferred" else self.done
        rows = [{"index": i, "filepath": n, "size": "full"} for i, n in enumerate(names, 1)]
        rows = [r for r in rows if r["index"] > int(q["after"])][:2]  # small pages
        return aioweb.json_response({"errCode": 200, "transfers": rows})

    async def mark(self, request):
        assert (await request.text()) == "status=transferred"
        if self.refuse_mark:
            return aioweb.json_response({"errCode": 500})
        self.reserved.remove(request.match_info["f"])
        self.done.append(request.match_info["f"])
        return aioweb.json_response({"errCode": 200})

    async def finish(self, _):
        self.finished += 1
        return aioweb.json_response({})

    def app(self):
        @aioweb.middleware
        async def record(request, handler):
            self.other.append(request.method)
            return await handler(request)
        app = aioweb.Application(middlewares=[record])
        app.add_routes([aioweb.get("/v1/transfers", self.transfers),
                        aioweb.put("/v1/photos/{f:.+}/transfer", self.mark),
                        aioweb.get("/v1/photos", self.photos),
                        aioweb.get("/v1/photos/{f:.+}", self.photo),
                        aioweb.post("/v1/device/finish", self.finish)])
        return app


def language_tests():
    """Every text shown to people has a Dutch version with the same placeholders."""
    import ast
    import re

    from app import i18n
    used = set()
    for file in Path(i18n.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if not (isinstance(node, ast.Call) and node.args):
                continue
            f = node.func
            is_log = isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "log" \
                and f.attr in ("info", "warning", "error")
            if (is_log or isinstance(f, ast.Name) and f.id == "tr") and isinstance(node.args[0], ast.Constant):
                used.add(node.args[0].value)
    missing = used - set(i18n.NL) - {"%s"}
    assert not missing and len(used) > 50, missing
    for en, nl in i18n.NL.items():
        assert re.findall(r"%[\d.]*[a-z%]", en) == re.findall(r"%[\d.]*[a-z%]", nl), en
    assert i18n.tr("Photo %d of %d (%d%%)", 1, 2, 30) == "Photo 1 of 2 (30%)"
    i18n.language = "nl"  # the other tests check the Dutch texts
    assert i18n.tr("Photo %d of %d (%d%%)", 1, 2, 30) == "Foto 1 van 2 (30%)"
    print("language OK")


def presence_tests():
    from app.presence import DEAF_AFTER, RETRIES, RETRY, SETTLE, Presence
    p = Presence(3600, {}, 0)
    t = 0
    def run(seconds, camera, others=True):
        """Advance in 30 s steps; return the times a sync was wanted."""
        nonlocal t
        fired = []
        for _ in range(int(seconds // 30)):
            t += 30
            if others:
                p.heard(False, t)
            if camera and t % 240 == 0:       # sparse, as measured
                p.heard(True, t)
            if p.tick(t):
                fired.append(t)
                p.synced(run.ok, t)
        return fired
    run.ok = True
    assert run(86400, camera=True) == [] and not p.away       # always home: nothing
    assert run(3000, camera=False) == [] and not p.away       # short trip
    assert run(1200, camera=True) == []
    assert run(7200, camera=False) == [] and p.away           # long trip
    start = t
    fired = run(3600, camera=True)
    assert len(fired) == 1 and SETTLE <= fired[0] - start <= SETTLE + 300
    assert run(20000, camera=False, others=False) == [] and not p.away  # Bluetooth down
    assert run(3000, camera=True) == [] and not p.away
    run(7200, camera=False)
    run.ok = False
    fired = run(20000, camera=True)                           # failing: limited retries
    assert len(fired) == RETRIES and fired[1] - fired[0] == RETRY, fired
    p = Presence(3600, {"away": True}, t)
    p.heard(True, t)
    for _ in range(20):                                       # folder unavailable: keeps trying
        p.synced(False, t, camera_used=False)
    assert p.due == t + RETRY
    p = Presence(3600, {"away": True, "pending": False}, t)   # restarted while away
    run.ok = True
    assert len(run(3600, camera=True)) == 1
    wall = [1e9]                                              # long and short absences
    for days, ask in ((1, False), (3, True)):
        p = Presence(3600, {}, t, 2 * 86400, lambda: wall[0])
        for _ in range(40):
            t += 100; wall[0] += 100
            p.heard(False, t)
            assert not p.tick(t)
        assert p.away
        wall[0] += days * 86400
        p = Presence(3600, p.state, t, 2 * 86400, lambda: wall[0])  # restart in between
        p.heard(True, t)
        assert p.ask is ask and p.tick(t + SETTLE)
        p.synced(True, t + SETTLE)
        assert not p.ask
    print("presence OK")


async def watcher_test(tmp, mode, network):
    """Listening makes way for a sync and carries on afterwards."""
    from app import camera as cam, presence
    from app.main import build_app

    camera = cam.Camera(Path(tmp) / "camera.json")
    synced = []

    async def sync():
        synced.append(await camera.status())
        return "ok"

    camera.sync = sync
    camera.store = None
    camera.state["presence"] = {"away": True, "pending": False}
    presence.SETTLE = 0
    app = build_app(camera, 60)
    app["api"].bridge.run = lambda: asyncio.sleep(0)
    watcher = app["api"].watcher
    watcher.interval = 0.05
    async with TestClient(TestServer(app)) as web:
        for _ in range(100):
            await asyncio.sleep(0.05)
            if synced and watcher.scanner:
                break
        assert len(synced) == 1 and watcher.scanner, (synced, watcher.scanner)
        await asyncio.sleep(1)
        assert len(synced) == 1 and app["api"].bridge.state["home"] == "ON"
        assert (await web.post("/api/run/status")).status == 200
        await asyncio.sleep(1.5)
        assert app["api"].ok and watcher.scanner, app["api"].result
    assert ADAPTER.discovering is False
    print("watcher OK")


async def sync_tests(tmp, mode, network):
    from amqtt.broker import Broker
    from app import camera as cam, wifi
    from app.main import build_app
    from app.photos import PhotoStore

    nm, gr, media = FakeNM(), FakeGR(), Path(tmp) / "media"
    nmbus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    nmbus.add_message_handler(nm.handle)
    await nmbus.request_name(NM)
    broker = Broker({"listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:18831"}},
                     "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
    await broker.start()
    os.environ["GR_MQTT"] = json.dumps({"host": "127.0.0.1", "port": 18831})
    seen = {}

    async def listen(client):
        async for m in client.messages:
            seen[str(m.topic)] = m.payload.decode()

    server = TestServer(gr.app())
    await server.start_server()
    store = PhotoStore(media, Path(tmp) / "known.json", max_photos=3)
    media.mkdir()
    camera = cam.Camera(Path(tmp) / "camera.json", store=store, url=str(server.make_url("/")).rstrip("/"))
    camera.retry_delay = 0.1
    async with aiomqtt.Client("127.0.0.1", 18831) as mq, TestClient(TestServer(build_app(camera))) as web:
        await mq.subscribe("#")
        listener = asyncio.create_task(listen(mq))

        async def sync(via_mqtt=False, wait=True):
            mode.value, network.value = bytes([2]), bytes([0])
            if via_mqtt:
                await mq.publish("gr_sync/command", "sync")
                await asyncio.sleep(0.4)
            else:
                assert (await web.post("/api/run/sync")).status == 200
            while wait:
                s = await (await web.get("/api/state")).json()
                if not s["busy"]:
                    print("sync ->", s["ok"], s["result"])
                    return s
                await asyncio.sleep(0.05)

        have = lambda: sorted(str(p.relative_to(media)) for p in media.rglob("*") if p.is_file())
        gr.files = {"100RICOH/R0000001.JPG": b"a" * 9, "100RICOH/R0000001.DNG": b"raw"}
        s = await sync()
        assert s["ok"] and "overgeslagen" in s["result"] and have() == []
        assert mode.value == network.value == bytes([1]) and gr.finished == 1 and nm.active == "home"

        gr.files |= {"100RICOH/R0000002.JPG": b"b" * 700000, "100RICOH/R0000002.DNG": b"raw2",
                     "100RICOH/../../evil.JPG": b"x"}
        nm.refuse = 1  # first Wi-Fi attempt is refused
        assert "1 nieuwe foto" in (await sync(via_mqtt=True))["result"]
        assert have() == ["100RICOH/R0000002.JPG"]
        assert "Geen nieuwe" in (await sync())["result"]

        gr.files = {}                                   # unreadable card: nothing forgotten
        await sync()
        gr.files = {f"100RICOH/R000000{i}.JPG": b"n%d" % i for i in range(1, 6)}  # formatted: 1, 2 known
        s = await sync()
        assert "3 nieuwe" in s["result"], s
        gr.files = {"100RICOH/R0000009.JPG": b"9"}
        await sync()
        gr.files = {f"100RICOH/R000000{i}.JPG": b"z%d" % i for i in (2, 6, 7, 8)}
        assert "nog 1" in (await sync())["result"]       # capped at three
        assert "1 nieuwe" in (await sync())["result"]
        assert (media / "100RICOH/R0000002.JPG").read_bytes()[:1] == b"b"      # not overwritten
        assert (media / "100RICOH/R0000002_2.JPG").read_bytes() == b"z2"

        gr.files["100RICOH/R0000010.JPG"], gr.slow = b"slow", True
        done = gr.finished
        mode.value = bytes([2])
        await web.post("/api/run/sync")
        await asyncio.sleep(5)
        await web.post("/api/run/stop")
        await asyncio.sleep(0.5)
        s = await (await web.get("/api/state")).json()
        assert s["result"] == "Gestopt" and nm.active == "home" and gr.finished == done + 1, (s, nm.active)
        assert not [f for f in have() if f.endswith(".part")]
        gr.slow = False
        assert "1 nieuwe" in (await sync())["result"]    # retried after the stop

        store.retry_delay = 0.05
        big = os.urandom(1_000_000)
        gr.files["100RICOH/R0000011.JPG"], gr.drop = big, 150_000
        assert "1 nieuwe" in (await sync())["result"]    # resumed until complete
        assert (media / "100RICOH/R0000011.JPG").read_bytes() == big
        gr.files["100RICOH/R0000012.JPG"], gr.ranges = big, False
        gr.requests = 0
        s = await sync()                                 # no resume possible: gives up
        assert "viel steeds weg" in s["result"] and gr.requests == 5, (s, gr.requests)
        assert not (media / "100RICOH/R0000012.JPG").exists()
        gr.drop = 0
        assert "1 nieuwe" in (await sync())["result"]

        # The folder: unusable, then a network drive that disappears.
        finished, gr.files["100RICOH/R0000013.JPG"] = gr.finished, b"thirteen"
        good, store.target = store.target, Path("/proc/none")
        s = await sync()
        assert "Kan niet schrijven" in s["result"] and gr.finished == finished, s
        assert mode.value == bytes([2])                  # the camera was not woken
        store.target = good
        store._mount = lambda: good
        assert await store.check() is True
        store._mount = lambda: None
        s = await sync()
        assert "netwerkschijf" in s["result"] and gr.finished == finished, s
        store._mount = lambda: good
        real, store._store = store._store, lambda name: (_ for _ in ()).throw(OSError(5, "Input/output error"))
        assert "Input/output" in (await sync())["result"]  # drive fails halfway: photo not lost
        store._store = real
        assert "1 nieuwe" in (await sync())["result"]
        assert not store.work.exists() and not list(media.rglob(".*"))

        # Back from a holiday: count, then choose.
        api = web.server.app["api"]
        async def act(start):
            mode.value, network.value = bytes([2]), bytes([0])
            start()
            while api.busy:
                await asyncio.sleep(0.05)
            print(api.result)
            return api.result
        gr.files |= {f"100RICOH/R00001{i}.JPG": b"h%d" % i for i in (20, 21)}
        before = have()
        assert "2 nieuw" in await act(lambda: api.automatic(True)) and have() == before
        assert json.loads(seen["gr_sync/state"])["waiting"] == 2
        assert "2 nieuw" in await act(lambda: api.automatic(False))   # still a question
        assert "2 foto" in api.bridge.state["status"] and store.waiting() == 2
        gr.files["100RICOH/R0000122.JPG"], finished = b"later", gr.finished
        assert "Overgeslagen: 2" in await act(lambda: api.start("skip"))
        assert gr.finished == finished and store.waiting() == 0        # camera not needed
        assert "1 nieuwe" in await act(lambda: api.automatic(False))   # only the later one
        gr.files["100RICOH/R0000123.JPG"] = b"by hand"
        assert "Overgeslagen: 1" in await act(lambda: api.start("skip"))
        assert gr.finished == finished + 2 and "Geen nieuwe" in (await sync())["result"]
        gr.files["100RICOH/R0000124.JPG"] = b"copy"
        await act(lambda: api.automatic(True))
        assert "1 nieuwe" in (await sync())["result"] and store.waiting() == 0
        assert "Geen nieuwe" in await act(lambda: api.automatic(True))

        assert set(gr.other) == {"GET", "POST"}          # own way of working: only reads

        # The camera's transfer list. Three new: one taken by a phone, one unlisted DNG.
        new = {f"100RICOH/R00002{i}.JPG": b"t%d" % i for i in range(30, 34)}
        gr.files |= new | {"100RICOH/R0000230.DNG": b"raw"}
        gr.done, gr.reserved = ["100RICOH/R0000230.JPG"], ["100RICOH/R0000230.DNG", *list(new)[1:]]
        gr.reserved.insert(0, "100RICOH/R0000123.JPG")   # older, skipped, now chosen by hand
        await act(lambda: api.start("inspect"))
        assert "5 open en 1 als overgezet" in api.result, api.result
        assert set(gr.other) == {"GET", "POST"} and len(gr.reserved) == 5
        store.camera_list = True
        assert "nog 1" in await act(lambda: api.automatic(True))      # does not ask
        assert "1 nieuwe" in (await sync())["result"]
        assert (media / "100RICOH/R0000231.JPG").exists() and (media / "100RICOH/R0000123.JPG").exists()
        assert not (media / "100RICOH/R0000230.JPG").exists()
        assert set(gr.done) == {"100RICOH/R0000123.JPG", *new}
        assert gr.reserved == ["100RICOH/R0000230.DNG"]
        gr.files["100RICOH/R0000240.JPG"], gr.refuse_mark = b"q", True
        gr.reserved.append("100RICOH/R0000240.JPG")
        assert "1 nieuwe" in (await sync())["result"]    # refusal: photo is kept
        assert "Geen nieuwe" in (await sync())["result"]  # and not copied twice
        gr.refuse_mark = False
        await sync()                                     # marked at last
        assert gr.done[-1] == "100RICOH/R0000240.JPG" and not store._unmarked()
        gr.files["100RICOH/R0000250.JPG"] = b"skip me"
        gr.reserved.append("100RICOH/R0000250.JPG")
        assert "Overgeslagen: 1" in await act(lambda: api.start("skip"))
        assert gr.done[-1] == "100RICOH/R0000250.JPG" and "Geen nieuwe" in (await sync())["result"]
        assert gr.reserved == ["100RICOH/R0000230.DNG"]  # another format stays
        store.camera_list = False

        mode.value = bytes([0])                          # person is taking photos
        await web.post("/api/run/sync")
        await asyncio.sleep(1.5)
        s = await (await web.get("/api/state")).json()
        assert "opnamestand" in s["result"], s
        state = json.loads(seen["gr_sync/state"])
        assert state["photos"] == 0 and state["battery"] == "Vol" and "T" in state["last_sync"], state
        assert state["status"].startswith("Mislukt")
        assert len(json.loads(seen["homeassistant/device/gr_sync/config"])["cmps"]) == 8
        assert seen["gr_sync/online"] == "online"
        await web.close()
        await asyncio.sleep(0.5)
        assert seen["gr_sync/online"] == "offline", seen
        listener.cancel()
    await server.close()
    await broker.shutdown()
    nmbus.disconnect()


async def main(tmp):
    global BUS, DEVICE, ADAPTER
    language_tests()
    presence_tests()
    from app import camera as cam
    from app.main import build_app

    BUS = await MessageBus(bus_type=BusType.SYSTEM).connect()

    def spy(msg):
        if msg.member == "RegisterAgent":
            CLIENT[0] = msg.sender
    BUS.add_message_handler(spy)
    DEVICE, adapter = Device(), Adapter()
    ADAPTER = adapter
    mode = Char(cam.OPMODE, bytes([2]))
    BUS.export("/org/bluez", Manager())
    BUS.export(HCI, adapter)
    BUS.export(DEV, DEVICE)
    BUS.export(DEV + "/service0001", Service())
    network = Char(cam.NETWORK, bytes([0]))
    for i, c in enumerate([Char(cam.BATTERY, bytes([100])), mode, network, Char(cam.PASSWORD, b"geheim123"),
                           Char(cam.SSID, b"GR_TEST\0")]):
        BUS.export(f"{DEV}/service0001/char{i:04}", c)
    await BUS.request_name("org.bluez")

    camera = cam.Camera(Path(tmp) / "camera.json")
    camera.retry_delay = 0.1
    first_app = build_app(camera)
    first_app["api"].bridge.run = lambda: asyncio.sleep(0)  # only sync_tests uses MQTT
    async with TestClient(TestServer(first_app)) as web:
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
        assert s["ok"] and "Accu vol" in s["result"] and "GR_TEST" in s["result"]
        assert (await run("wake"))["ok"] and mode.value == bytes([1])
        assert "stond al aan" in (await run("wake"))["result"]
        assert cam.Camera(Path(tmp) / "camera.json").state["address"]  # persisted
        await sync_tests(tmp, mode, network)
        await watcher_test(tmp, mode, network)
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
            asyncio.run(asyncio.wait_for(main(tmp), 170))
        finally:
            daemon.terminate()
