#!/usr/bin/python3
"""Build channels.m3u (TV + radio) for pvr.iptvsimple, keeping only streams that answer.

Usage: gen_playlist.py OUTDIR
TV comes from pinned.m3u plus the iptv-org category playlists in sources.conf;
radio from the radio-browser.info API. Every URL is probed and dead ones are dropped,
so each OTA build (weekly at least) prunes stale channels.
"""
import concurrent.futures, ipaddress, json, os, re, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (X11; Linux armv7l) Kodi/21"


def get(url, n=None, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(n) if n else r.read()


def parse_m3u(text, group=None):
    out, info = [], None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            info = line
        elif line and not line.startswith("#") and info:
            if group:
                info = re.sub(r'group-title="[^"]*"', "", info).replace("#EXTINF:-1", '#EXTINF:-1 group-title="%s"' % group, 1)
            out.append((info, line))
            info = None
    return out


def ip_host(url):
    try:
        ipaddress.ip_address(urllib.parse.urlparse(url).hostname or "")
        return True
    except ValueError:
        return False


def alive(entry):
    url = entry[1]
    try:
        status, head = get(url, 2048)
        if status != 200:
            return False
        if ".m3u8" in url or ".m3u" in url:
            return b"#EXTM3U" in head
        return len(head) > 0
    except Exception:
        return False


def conf():
    cats, radio = [], {"limit": "300"}
    for line in open(os.path.join(HERE, "sources.conf")):
        line = line.split("#", 1)[0].strip()
        if line.startswith("category="):
            cats.append(line[9:])
        elif "=" in line:
            k, v = line.split("=", 1)
            radio[k.strip()] = v.strip()
    return cats, radio


def main(outdir):
    cats, rc = conf()
    tv = parse_m3u(open(os.path.join(HERE, "pinned.m3u")).read())
    seen = {u for _, u in tv}
    for cat in cats:
        try:
            _, body = get("https://iptv-org.github.io/iptv/categories/%s.m3u" % cat, timeout=30)
        except Exception as e:
            print("skip category %s: %s" % (cat, e))
            continue
        for info, url in parse_m3u(body.decode("utf-8", "replace"), cat.capitalize()):
            # raw-IP hosts are mostly unofficial restreams; geo-blocked/"Not 24/7" ones are unreliable
            if url in seen or ip_host(url) or "[Geo-blocked]" in info or "[Not 24/7]" in info:
                continue
            seen.add(url)
            tv.append((info, url))
    q = urllib.parse.urlencode({"order": "votes", "reverse": "true", "hidebroken": "true",
                                "limit": rc["limit"], "codec": rc.get("codec", "MP3")})
    radio = []
    try:
        _, body = get("https://de1.api.radio-browser.info/json/stations/search?" + q, timeout=30)
        for s in json.loads(body):
            url = s.get("url_resolved") or s.get("url")
            if url and url not in seen:
                seen.add(url)
                name = s["name"].strip().replace(",", " ")
                info = '#EXTINF:-1 radio="true" tvg-logo="%s" group-title="Radio %s",%s' % (
                    s.get("favicon", ""), s.get("countrycode") or "World", name)
                radio.append((info, url))
    except Exception as e:
        print("radio-browser failed: %s" % e)
    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        tv_ok = [e for e, ok in zip(tv, ex.map(alive, tv)) if ok]
        radio_ok = [e for e, ok in zip(radio, ex.map(alive, radio)) if ok]
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "channels.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for info, url in tv_ok + radio_ok:
            f.write("%s\n%s\n" % (info, url))
    print("TV %d/%d alive, radio %d/%d alive" % (len(tv_ok), len(tv), len(radio_ok), len(radio)))
    if not tv_ok:
        sys.exit("no live TV streams found, refusing to ship an empty playlist")


if __name__ == "__main__":
    main(sys.argv[1])
