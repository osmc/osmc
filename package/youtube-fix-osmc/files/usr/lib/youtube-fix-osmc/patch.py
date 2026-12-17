#!/usr/bin/python3
"""Patch a crash in the Kodi YouTube add-on (plugin.video.youtube 7.4.x).

When Kodi has no container ID stored for the add-on, get_container_info()
returns False, and is_plugin_path() then calls False.startswith(...):

    AttributeError: 'bool' object has no attribute 'startswith'

That kills searches and some list pages at the end of the request. The fix
makes is_plugin_path() answer "not a plugin path" for an empty value.

Kodi replaces the add-on's files on every update, so this runs at boot and
again whenever the add-on's addon.xml changes (youtube-fix-osmc.path).
Usage: patch.py [--revert]
"""
import os, re, sys, time

ADDON = "/home/osmc/.kodi/addons/plugin.video.youtube"
TARGET = os.path.join(ADDON, "resources/lib/youtube_plugin/kodion/context/xbmc/xbmc_context.py")
MARK = "# youtube-fix-osmc"
DEF = re.compile(r"^(?P<indent>[ \t]*)def is_plugin_path\(self, uri\b[^\n]*:\n", re.M)


def wait_for_target(seconds=60):
    """Kodi may still be unpacking an update when addon.xml changes."""
    for _ in range(seconds):
        if os.path.isfile(TARGET):
            return True
        time.sleep(1)
    return False


def write(text):
    tmp = TARGET + ".youtube-fix"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, TARGET)


def main():
    revert = "--revert" in sys.argv
    if not os.path.isdir(ADDON):
        print("YouTube add-on not installed, nothing to do")
        return 0
    if not wait_for_target():
        print("%s not found; add-on layout changed, not patching" % TARGET)
        return 0
    text = open(TARGET, encoding="utf-8").read()

    if revert:
        new = re.sub(r"^[ \t]*if not uri:  %s\n[ \t]*return False  %s\n" % (MARK, MARK), "", text, flags=re.M)
        if new != text:
            write(new)
            print("Removed the fix")
        return 0

    if MARK in text:
        print("Already patched")
        return 0
    m = DEF.search(text)
    if not m:
        print("is_plugin_path() not found; this add-on version needs no patch or is unknown")
        return 0
    body = text[m.end():]
    first = body.split("\n", 1)[0]
    if re.match(r"\s*if not uri\b", first):
        print("The add-on already handles an empty uri, nothing to do")
        return 0
    inner = re.match(r"[ \t]*", first).group(0) or m.group("indent") + "    "
    guard = "%sif not uri:  %s\n%s    return False  %s\n" % (inner, MARK, inner, MARK)
    write(text[:m.end()] + guard + body)
    print("Patched %s" % TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main())
