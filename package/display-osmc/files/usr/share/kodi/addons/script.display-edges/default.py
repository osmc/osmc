import subprocess
import xbmc, xbmcgui

HELPER = ["sudo", "-n", "/usr/bin/osmc-display-edges"]
EDGES = ("Left", "Right", "Top", "Bottom")
dialog = xbmcgui.Dialog()


def current():
    try:
        return [int(v) for v in subprocess.check_output(HELPER, universal_newlines=True).split()]
    except (OSError, subprocess.CalledProcessError, ValueError):
        return [0, 0, 0, 0]


def save(values):
    try:
        subprocess.check_call(HELPER + [str(v) for v in values])
    except (OSError, subprocess.CalledProcessError):
        dialog.ok("Display Edges", "Could not save the edges.")
        return
    if dialog.yesno("Display Edges", "Saved. The new edges apply after a restart.", nolabel="Later", yeslabel="Restart now"):
        xbmc.executebuiltin("Reboot")


def edit():
    values = current()
    while True:
        items = ["%s edge: %d px" % (e, v) for e, v in zip(EDGES, values)]
        items += ["Save and apply", "Cancel"]
        choice = dialog.select("Edges for all apps (pixels moved inwards)", items)
        if choice < 0 or choice == 5:
            return
        if choice == 4:
            save(values)
            return
        entered = dialog.numeric(0, "%s edge (0-500 px)" % EDGES[choice], str(values[choice]))
        if entered.isdigit():
            values[choice] = min(int(entered), 500)


choice = dialog.select("Display Edges", [
    "Adjust edges for all apps (restart needed)",
    "Fine-tune Kodi's screen live (Kodi only)",
    "Reset edges for all apps",
])
if choice == 0:
    edit()
elif choice == 1:
    xbmc.executebuiltin("ActivateWindow(screencalibration)")
elif choice == 2 and dialog.yesno("Display Edges", "Remove all edge adjustments?"):
    save([0, 0, 0, 0])
