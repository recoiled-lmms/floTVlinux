import io, math, re, shutil, subprocess, threading, urllib.request
from pathlib import Path
from urllib.parse import urljoin
from PIL import Image
from . import system

SITES = {"YouTube": "https://www.youtube.com/", "Netflix": "https://www.netflix.com/", "BBC iPlayer": "https://www.bbc.co.uk/iplayer",
         "Jellyfin": "http://localhost:8096/web/", "VLC": "https://www.videolan.org/", "Kodi": "https://kodi.tv/",
         "RetroArch": "https://www.retroarch.com/", "Spotify": "https://open.spotify.com/"}
DESKTOP = {}
CACHE = system.CONFIG / "icons"
ready, asked, limit = {}, set(), threading.Semaphore(3)

def crisp(im, size):
    """Enlarge by whole pixels (no smoothing) to at least 256px, then fit to size."""
    im = im.convert("RGBA")
    im = im.crop(im.getbbox())
    side = max(im.size)
    square = Image.new("RGBA", (side, side))
    square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    k = math.ceil(256 / side)
    if k > 1:
        square = square.resize((side * k, side * k), Image.Resampling.NEAREST)
    return square.resize((size, size), Image.Resampling.BOX)

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return r.read(3_000_000), r.geturl()

def favicon(page):
    links = []
    try:
        data, page = fetch(page)
        for tag in re.findall(r"<link\b[^>]*>", data.decode("utf-8", "ignore"), re.I):
            a = {k.lower(): v for k, _, v in re.findall(r"""([\w-]+)\s*=\s*(["'])(.*?)\2""", tag)}
            if "icon" in a.get("rel", "").lower() and a.get("href"):
                n = re.findall(r"\d+", a.get("sizes", ""))
                links.append((int(n[0]) if n else 180 if "apple" in a["rel"] else 16, urljoin(page, a["href"])))
    except (OSError, ValueError):
        pass
    for _, url in sorted(links, reverse=True) + [(0, urljoin(page, "/favicon.ico"))]:
        try:
            im = Image.open(io.BytesIO(fetch(url)[0]))
            im.load()
            return im
        except (OSError, ValueError, SyntaxError):
            pass

def themed(appid):
    roots = (Path("/var/lib/flatpak/exports/share"), system.HOME / ".local/share/flatpak/exports/share", Path("/usr/share"))
    files = [f for r in roots for f in (r / "icons/hicolor").glob(f"*/apps/{appid}.*")]
    pngs = [f for f in files if f.suffix == ".png"]
    svgs = [f for f in files if f.suffix == ".svg"]
    if svgs and shutil.which("rsvg-convert"):
        out = subprocess.run(["rsvg-convert", "-w", "256", "-h", "256", str(svgs[0])], capture_output=True, timeout=10).stdout
        return Image.open(io.BytesIO(out))
    if pngs:
        return Image.open(max(pngs, key=lambda f: int(re.sub(r"\D.*", "", f.parts[-3]) or 0)))

def steam(appid):
    for r in (".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam"):
        c = system.HOME / r / "appcache/librarycache"
        files = list(c.glob(f"{appid}_icon.jpg")) + [f for f in c.glob(f"{appid}/*.jpg") if len(f.stem) == 40]
        if files:
            return Image.open(files[0])

def load(name, cmd):
    path = CACHE / (re.sub(r"\W+", "_", name) + ".png")
    with limit:
        try:
            if path.exists():
                im = Image.open(path)
            elif name in SITES:
                im = favicon(SITES[name])
            elif name in DESKTOP:
                icon = DESKTOP[name]
                im = Image.open(icon) if Path(icon).is_file() else themed(icon)
            elif cmd and cmd[0] == "flatpak":
                im = themed(cmd[2])
            elif cmd and cmd[0] == "steam":
                im = steam(cmd[1].rsplit("/", 1)[1])
            else:
                im = themed("org.gnome.Software") if name == "App Store" else None
            if im:
                im = im.convert("RGBA")
                CACHE.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    im.save(path)
                ready[name] = crisp(im, 176)
        except Exception as e:  # a bad icon must never stop the launcher
            print("Icon:", name, e)

def request(name, cmd=None):
    if name not in asked:
        asked.add(name)
        threading.Thread(target=load, args=(name, cmd), daemon=True).start()
