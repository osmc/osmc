"""Run Chromium full screen under cage; quit back to Kodi on Home/Exit or a held Back."""
import os, selectors, subprocess, time
import evdev

E = evdev.ecodes
QUIT = {E.KEY_HOMEPAGE, E.KEY_EXIT}
BACK = {E.KEY_ESC, E.KEY_BACK}
# YouTube's TV interface only loads for TV user agents
TV_UA = "Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/537.36 (KHTML, like Gecko) Version/6.0 TV Safari/537.36"

url = os.environ["URL"]
cmd = ["cage", "-s", "--", "chromium", "--kiosk", "--noerrdialogs", "--disable-infobars",
       "--no-first-run", "--ozone-platform=wayland", "--autoplay-policy=no-user-gesture-required",
       "--user-data-dir=" + os.path.expanduser("~/.config/webapps-chromium")]
if "youtube.com/tv" in url:
    cmd.append("--user-agent=" + TV_UA)
browser = subprocess.Popen(cmd + [url])

sel = selectors.DefaultSelector()
for path in evdev.list_devices():
    try:
        dev = evdev.InputDevice(path)
        if E.EV_KEY in dev.capabilities():
            sel.register(dev, selectors.EVENT_READ)
    except OSError:
        pass

back_down = None
while browser.poll() is None:
    for key, _ in sel.select(timeout=0.5):
        try:
            events = list(key.fileobj.read())
        except OSError:
            sel.unregister(key.fileobj)
            continue
        for ev in events:
            if ev.type != E.EV_KEY:
                continue
            if ev.code in QUIT and ev.value == 1:
                browser.terminate()
            elif ev.code in BACK:
                if ev.value == 1:
                    back_down = time.time()
                elif ev.value == 0:
                    back_down = None
    if back_down and time.time() - back_down > 1.5:
        browser.terminate()
        back_down = None
try:
    browser.wait(10)
except subprocess.TimeoutExpired:
    browser.kill()
