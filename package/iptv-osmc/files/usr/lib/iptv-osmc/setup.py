"""Configure pvr.iptvsimple for the bundled playlist and enable it and pvr.plutotv.

Runs as osmc after Kodi starts. The instance settings file is only written when it
is missing or was written by us, so changes made in Kodi's own settings stay put
unless they replace the playlist path.
"""
import json, os, socket, time

PLAYLIST = "/usr/share/iptv-osmc/channels.m3u"
SETTINGS = os.path.expanduser("~/.kodi/userdata/addon_data/pvr.iptvsimple/instance-settings-1.xml")
XML = """<settings version="2">
    <setting id="kodi_addon_instance_name">OSMC Live TV</setting>
    <setting id="kodi_addon_instance_enabled">true</setting>
    <setting id="m3uPathType">0</setting>
    <setting id="m3uPath">%s</setting>
    <setting id="m3uRefreshMode">1</setting>
    <setting id="m3uRefreshIntervalMins">360</setting>
    <setting id="startNum">1</setting>
    <setting id="numberByOrder">true</setting>
    <setting id="logoFromEpg">0</setting>
</settings>
""" % PLAYLIST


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


def main():
    current = open(SETTINGS).read() if os.path.exists(SETTINGS) else ""
    if not current or PLAYLIST in current:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        if current != XML:
            # disable first so the client re-reads its settings
            rpc("Addons.SetAddonEnabled", {"addonid": "pvr.iptvsimple", "enabled": False})
            with open(SETTINGS, "w") as f:
                f.write(XML)
    for addon in ("pvr.iptvsimple", "pvr.plutotv"):
        rpc("Addons.SetAddonEnabled", {"addonid": addon, "enabled": True})


if __name__ == "__main__":
    main()
