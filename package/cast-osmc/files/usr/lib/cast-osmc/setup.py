"""Turn on the Kodi services Android phones use to find and cast to the box."""
import json, socket, time


def conf():
    c = {"NAME": "OSMC TV", "WEB_PASSWORD": "osmc"}
    for line in open("/etc/cast-osmc.conf"):
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            c[k.strip()] = v.strip()
    return c


def rpc(method, params, tries=60):
    """Kodi JSON-RPC over TCP 9090 (on by default for local programs)."""
    msg = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for _ in range(tries):
        try:
            with socket.create_connection(("127.0.0.1", 9090), timeout=10) as s:
                s.sendall(msg)
                return s.recv(65536)
        except OSError:
            time.sleep(5)
    raise SystemExit("Kodi JSON-RPC not reachable")


c = conf()
settings = [
    ("services.devicename", c["NAME"]),
    ("services.zeroconf", True),
    # DLNA: phones push video/music/photos (BubbleUPnP, Web Video Caster, gallery apps)
    ("services.upnp", True),
    ("services.upnprenderer", True),
    ("services.upnpcontroller", True),
    # Kore / Yatse remotes and their "Share to Kodi" for YouTube and other links
    ("services.webserverusername", "osmc"),
    ("services.webserverpassword", c["WEB_PASSWORD"]),
    ("services.webserverauthentication", True),
    ("services.webserver", True),
    ("services.esenabled", True),
    ("services.esallinterfaces", True),
    ("services.airplay", True),
]
for key, value in settings:
    rpc("Settings.SetSettingValue", {"setting": key, "value": value})
