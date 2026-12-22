import json, os, re, shutil, signal, subprocess, sys, threading
from pathlib import Path

WIN = os.name == "nt"
HOME = Path.home()
CONFIG = HOME / ".config" / "flotv"

def load_settings():
    try:
        return {"show_steam_library": False, **json.loads((CONFIG / "settings.json").read_text())}
    except (OSError, ValueError):
        return {"show_steam_library": False}

def save_settings(s):
    CONFIG.mkdir(parents=True, exist_ok=True)
    (CONFIG / "settings.json").write_text(json.dumps(s, indent=2))

def spawn(cmd):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if WIN:
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(cmd, **kw)

def find_browser():
    for name in ("google-chrome-stable", "google-chrome", "chrome", "chromium", "msedge", "microsoft-edge"):
        if p := shutil.which(name):
            return p
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        for tail in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            p = Path(os.environ.get(root, "")) / tail
            if WIN and p.is_file():
                return str(p)

class Launcher:
    def __init__(self, toast):
        self.toast, self.web = toast, None

    def run(self, cmd, web=False):
        if cmd[0] == "steam" and not shutil.which("steam"):
            cmd = ["flatpak", "run", "com.valvesoftware.Steam", *cmd[1:]]
        def job():
            try:
                p = spawn(cmd)
                if web:
                    self.web = p
            except OSError as e:
                self.toast(f"Launch failed: {e}")
        threading.Thread(target=job, daemon=True).start()

    def webapp(self, url, slug):
        browser = find_browser()
        if not browser:
            return self.toast("Install Chromium, Chrome or Edge")
        self.close_web()
        profile = CONFIG / "webapps" / slug
        profile.mkdir(parents=True, exist_ok=True)
        cmd = [browser, f"--app={url}", f"--user-data-dir={profile}", "--kiosk" if load_settings().get("kiosk", True) else "--start-fullscreen",
               "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
        if not WIN:
            cmd += ["--ozone-platform=wayland", "--ignore-gpu-blocklist"]
        self.run(cmd, web=True)

    def close_web(self):
        p, self.web = self.web, None
        if p and p.poll() is None:
            try:
                if WIN:
                    spawn(["taskkill", "/PID", str(p.pid), "/T", "/F"])
                else:
                    os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

def flatpaks():
    if WIN:
        return [(n, None) for n in ("VLC", "Kodi", "RetroArch", "Spotify")]
    found = {}
    for d in (Path("/var/lib/flatpak"), HOME / ".local/share/flatpak"):
        for f in (d / "exports/share/applications").glob("*.desktop"):
            keys, section = {}, ""
            for line in f.read_text(errors="ignore").splitlines():
                if line.startswith("["):
                    section = line
                elif section == "[Desktop Entry]" and "=" in line:
                    k, v = line.split("=", 1)
                    keys[k] = v
            if "true" not in (keys.get("NoDisplay"), keys.get("Hidden")):
                found[f.stem] = keys.get("Name", f.stem)
    return sorted(((n, ["flatpak", "run", i]) for i, n in found.items()), key=lambda x: x[0].lower())

def steam_games():
    if WIN:
        return [(n, None) for n in ("Portal 2", "Hades", "Stardew Valley", "Celeste")]
    libs, games = set(), {}
    for r in (".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam"):
        root = HOME / r
        libs.add(root)
        vdf = root / "steamapps/libraryfolders.vdf"
        if vdf.is_file():
            libs.update(Path(p) for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors="ignore")))
    for lib in libs:
        for f in (lib / "steamapps").glob("appmanifest_*.acf"):
            d = dict(re.findall(r'"(appid|name)"\s+"([^"]*)"', f.read_text(errors="ignore")))
            name = d.get("name", "")
            if "appid" in d and name and not name.startswith(("Proton ", "Steam Linux Runtime", "Steamworks Common")):
                games[d["appid"]] = name
    return [(n, ["steam", f"steam://rungameid/{i}"]) for i, n in games.items()]

def make_shortcut(script):
    desk = HOME / "Desktop"
    desk.mkdir(exist_ok=True)
    if WIN:
        q = lambda s: str(s).replace("'", "''")
        link = desk / "Return to floTV.lnk"
        if not link.exists():
            ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(link)}');"
                  f"$s.TargetPath='{q(sys.executable)}';"
                  f"$s.Arguments='\"{q(script)}\" --return-from-desktop';$s.Save()")
            spawn(["powershell", "-NoProfile", "-Command", ps])
        return
    installed = Path("/usr/local/share/flotv/flotv_launcher.py")
    target = installed if installed.exists() else script
    text = ("[Desktop Entry]\nType=Application\nName=Return to floTV\n"
            f'Exec=python3 "{target}" --return-from-desktop\nTerminal=false\n')
    for f in (HOME / ".local/share/applications/return-to-flotv.desktop", desk / "Return to floTV.desktop"):
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
            f.chmod(0o755)
