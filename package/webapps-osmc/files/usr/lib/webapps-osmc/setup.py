"""Enable the Web Apps add-on and ask Kodi to install YouTube from the official repo."""
import json, socket, subprocess, time


def rpc(method, params, tries=60):
    """Kodi JSON-RPC over TCP 9090 (on by default for local programs)."""
    msg = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for _ in range(tries):
        try:
            with socket.create_connection(("127.0.0.1", 9090), timeout=10) as s:
                s.sendall(msg)
                return json.loads(s.recv(65536))
        except (OSError, ValueError):
            time.sleep(5)
    raise SystemExit("Kodi JSON-RPC not reachable")


rpc("Addons.SetAddonEnabled", {"addonid": "plugin.program.webapps", "enabled": True})
if "error" in rpc("Addons.GetAddonDetails", {"addonid": "plugin.video.youtube"}):
    # Kodi shows a one-time "Install YouTube?" confirmation on screen
    subprocess.call(["kodi-send", "--action=InstallAddon(plugin.video.youtube)"])
