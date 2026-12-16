"""Gear VR controller -> Linux input events (keys for Kodi, optional air mouse).

The controller does not speak BLE HID; it streams 60-byte notifications on a
custom GATT service once it is put into VR mode and sensor mode. Protocol from
https://github.com/jsyang/gearvr-controller-webbluetooth (MIT).

Kodi mapping: touchpad swipe = arrows, touchpad click / trigger = Enter,
back = Back, home = Home, volume buttons = volume.
Air mouse (gyro -> pointer, trigger/click = left button) is on while
/run/gearvr-osmc/airmouse exists; the archery game creates it.

Pairing: until a controller is remembered, the daemon scans continuously for
PAIR_WINDOW seconds after it starts and asks on screen to hold Home. BlueZ
pairs with "just works" (no PIN), and the controller is trusted so it
reconnects by itself later.
"""
import asyncio, os, struct, subprocess, time
import evdev
from evdev import ecodes as E
from bleak import BleakClient, BleakScanner

NAME = "Gear VR Controller"
NOTIFY = "c8c51726-81bc-483b-a052-f7a14ea3d281"
WRITE = "c8c51726-81bc-483b-a052-f7a14ea3d282"
CMD_SENSOR, CMD_KEEP_ALIVE, CMD_VR_MODE = b"\x01\x00", b"\x04\x00", b"\x08\x00"
STATE = "/var/lib/gearvr-osmc/address"
AIRMOUSE = "/run/gearvr-osmc/airmouse"
GYRO_SCALE = 0.017453292 / 14.285  # raw -> rad/s
IDLE_WAIT = 60  # seconds between scans when no controller is around (Wi-Fi shares the radio)
PAIR_WINDOW = 600  # seconds of continuous scanning after start while nothing is paired
PROMPT_EVERY = 90
START = time.monotonic()

BUTTONS = [  # bit in byte 58 -> (Kodi key, air-mouse key)
    (0, E.KEY_ENTER, E.BTN_LEFT),      # trigger
    (1, E.KEY_HOMEPAGE, E.KEY_HOMEPAGE),
    (2, E.KEY_BACK, E.KEY_BACK),
    (3, E.KEY_ENTER, E.BTN_LEFT),      # touchpad click
    (4, E.KEY_VOLUMEUP, E.KEY_VOLUMEUP),
    (5, E.KEY_VOLUMEDOWN, E.KEY_VOLUMEDOWN),
]
SWIPE = 70  # touchpad units (0..315) for one arrow step


def conf():
    c = {"MOUSE_SPEED": "900", "YAW_AXIS": "2", "PITCH_AXIS": "0", "YAW_SIGN": "-1", "PITCH_SIGN": "-1"}
    try:
        for line in open("/etc/gearvr-osmc.conf"):
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                c[k.strip()] = v.strip()
    except OSError:
        pass
    return {k: float(v) for k, v in c.items()}


def notify(msg):
    subprocess.call(["kodi-send", "--action=Notification(Gear VR controller,%s,6000)" % msg],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Mapper:
    def __init__(self, cfg):
        self.cfg = cfg
        keys = {k for _, a, b in BUTTONS for k in (a, b)} | {E.KEY_UP, E.KEY_DOWN, E.KEY_LEFT, E.KEY_RIGHT}
        self.ui = evdev.UInput({E.EV_KEY: sorted(keys), E.EV_REL: [E.REL_X, E.REL_Y]},
                               name="Gear VR Controller (gearvr-osmc)")
        self.held, self.touch, self.last = set(), None, time.time()
        self.frac = [0.0, 0.0]

    def key(self, code, down):
        if down != (code in self.held):
            self.ui.write(E.EV_KEY, code, 1 if down else 0)
            (self.held.add if down else self.held.discard)(code)

    def tap(self, code):
        self.key(code, True)
        self.ui.syn()
        self.key(code, False)

    def feed(self, d):
        if len(d) < 60:
            return
        air = os.path.exists(AIRMOUSE)
        for bit, kodi, mouse in BUTTONS:
            pressed = bool(d[58] & (1 << bit))
            code = mouse if air else kodi
            other = kodi if air else mouse
            if other != code:
                self.key(other, False)
            # trigger and touchpad click share a code: down if either is pressed
            if code in (E.KEY_ENTER, E.BTN_LEFT):
                pressed = bool(d[58] & 0b1001)
            self.key(code, pressed)
        x = ((d[54] & 0xF) << 6) + ((d[55] & 0xFC) >> 2)
        y = ((d[55] & 0x3) << 8) + d[56]
        if x == 0 and y == 0:
            self.touch = None
        elif self.touch is None:
            self.touch = [x, y]
        elif not air:
            dx, dy = x - self.touch[0], y - self.touch[1]
            if abs(dx) >= SWIPE or abs(dy) >= SWIPE:
                if abs(dx) > abs(dy):
                    self.tap(E.KEY_RIGHT if dx > 0 else E.KEY_LEFT)
                else:
                    self.tap(E.KEY_DOWN if dy > 0 else E.KEY_UP)
                self.touch = [x, y]
        now = time.time()
        dt, self.last = min(now - self.last, 0.1), now
        if air:
            gyro = struct.unpack_from("<3h", d, 10)
            c = self.cfg
            for i, (axis, sign) in enumerate(((c["YAW_AXIS"], c["YAW_SIGN"]), (c["PITCH_AXIS"], c["PITCH_SIGN"]))):
                rate = gyro[int(axis)] * GYRO_SCALE * sign
                if abs(rate) < 0.02:  # ignore drift
                    rate = 0
                self.frac[i] += rate * dt * c["MOUSE_SPEED"]
            mx, my = int(self.frac[0]), int(self.frac[1])
            self.frac = [self.frac[0] - mx, self.frac[1] - my]
            if mx:
                self.ui.write(E.EV_REL, E.REL_X, mx)
            if my:
                self.ui.write(E.EV_REL, E.REL_Y, my)
        self.ui.syn()


def saved_address():
    try:
        return open(STATE).read().strip() or None
    except OSError:
        return None


class Pairing:
    """Scan for an unpaired controller, prompting on screen while in the pairing window."""
    def __init__(self):
        self.prompted = 0.0

    def in_window(self):
        return time.monotonic() - START < PAIR_WINDOW

    async def scan(self):
        if self.in_window() and time.monotonic() - self.prompted > PROMPT_EVERY:
            notify("Hold Home until the light blinks to pair")
            self.prompted = time.monotonic()
        print("Scanning for %s (hold its home button to pair)" % NAME)
        return await BleakScanner.find_device_by_filter(lambda d, ad: NAME in (d.name or ""), timeout=20)


async def run(mapper, pairing):
    target = saved_address()
    new = target is None
    if new:
        target = await pairing.scan()
        if target is None:
            await asyncio.sleep(1 if pairing.in_window() else IDLE_WAIT)
            return
        notify("Found, pairing...")
    addr = getattr(target, "address", target)
    async with BleakClient(target, timeout=20) as client:
        try:
            await client.pair()
        except Exception:
            pass  # already bonded, or the stack pairs on demand
        # trusted devices may reconnect without the daemon asking
        subprocess.call(["bluetoothctl", "trust", addr], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        await client.start_notify(NOTIFY, lambda _, data: mapper.feed(data))
        await client.write_gatt_char(WRITE, CMD_VR_MODE, response=True)
        await client.write_gatt_char(WRITE, CMD_SENSOR, response=True)
        if new:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            open(STATE, "w").write(addr)
            notify("Paired")
        else:
            notify("Connected")
        print("Connected to %s" % addr)
        while client.is_connected:
            await asyncio.sleep(10)
            await client.write_gatt_char(WRITE, CMD_KEEP_ALIVE, response=True)


async def main():
    mapper = Mapper(conf())
    pairing = Pairing()
    failures = 0
    while True:
        try:
            await run(mapper, pairing)
            failures = 0
        except Exception as e:
            print("Controller error: %s" % e)
            failures += 1
            if failures >= 5:  # address went stale (re-paired controller): rescan
                try:
                    os.remove(STATE)
                except OSError:
                    pass
                failures = 0
        for code in list(mapper.held):
            mapper.key(code, False)
        mapper.ui.syn()
        # a sleeping controller refuses connections: retry gently
        await asyncio.sleep(3 if failures == 0 else IDLE_WAIT // 4)


if __name__ == "__main__":
    asyncio.run(main())
