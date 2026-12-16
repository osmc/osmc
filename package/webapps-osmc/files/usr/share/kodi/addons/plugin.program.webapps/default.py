import subprocess, sys, urllib.parse
import xbmcgui, xbmcplugin

SITES = "/etc/webapps-osmc/sites.conf"
handle = int(sys.argv[1])
args = urllib.parse.parse_qs(sys.argv[2][1:])

if "url" in args:
    xbmcgui.Dialog().notification("Web Apps", "Opening... press Home or hold Back to return", time=4000)
    subprocess.Popen(["sudo", "-n", "/usr/bin/osmc-browser", args["url"][0]])
    xbmcplugin.endOfDirectory(handle, succeeded=False)
else:
    for line in open(SITES, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "|" not in line:
            continue
        name, url = (s.strip() for s in line.split("|", 1))
        item = xbmcgui.ListItem(name)
        item.setArt({"icon": "DefaultNetwork.png"})
        target = "%s?%s" % (sys.argv[0], urllib.parse.urlencode({"url": url}))
        xbmcplugin.addDirectoryItem(handle, target, item, isFolder=False)
    xbmcplugin.endOfDirectory(handle)
