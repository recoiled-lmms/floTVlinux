import os
from pathlib import Path
import pygame
from . import icons, system

def installed():
    if system.WIN:
        found = {}
        for root in ("PROGRAMDATA", "APPDATA"):
            for f in (Path(os.environ.get(root, "")) / "Microsoft/Windows/Start Menu/Programs").rglob("*.lnk"):
                found[f.stem] = str(f)
    else:
        found = {}
        for d in ("/usr/share/applications", "/var/lib/flatpak/exports/share/applications",
                  system.HOME / ".local/share/flatpak/exports/share/applications", system.HOME / ".local/share/applications"):
            for f in Path(d).glob("*.desktop"):
                t = f.read_text(errors="ignore").split("\n[Desktop Action")[0]
                if "\nNoDisplay=true" not in t and "\nHidden=true" not in t:
                    found[desktop_value(t, "Name") or f.stem] = str(f)
    return sorted(found.items(), key=lambda x: x[0].lower())

def desktop_value(text, key):
    return next((l.split("=", 1)[1] for l in text.splitlines() if l.startswith(key + "=")), "")

def runnable(p):
    ext = p.suffix.lower()
    if system.WIN:
        return ext in (".exe", ".lnk", ".bat")
    return p.is_file() and (ext in (".appimage", ".desktop", ".sh") or os.access(p, os.X_OK))

def launch(app, launcher):
    target = app["target"]
    if app["kind"] == "web":
        return launcher.webapp(target, "custom-" + "".join(c for c in app["name"] if c.isalnum()))
    try:
        if system.WIN:
            os.startfile(target, cwd=str(Path(target).parent))
        elif target.endswith(".desktop"):
            launcher.run(["gio", "launch", target])
        else:
            launcher.run(["sh", target] if target.endswith(".sh") else [target])
    except OSError as e:
        launcher.toast(f"Launch failed: {e}"[:80])

def register_icon(app):
    if app["kind"] == "web":
        icons.SITES[app["name"]] = app["target"]
    elif app["target"].endswith(".desktop") and Path(app["target"]).is_file():
        icons.DESKTOP[app["name"]] = desktop_value(Path(app["target"]).read_text(errors="ignore"), "Icon")

def _start(self):
    self.menu("Add an app", [("Website", lambda: self.ask("Website name", self.web)),
              ("Installed app", lambda: self.menu("Installed apps", [(n, lambda n=n, t=t: self.add(n, "open", t)) for n, t in installed()]))])

def _web(self, name):
    def done(url):
        self.add(name, "web", url if "://" in url else "https://" + url)
    self.ask("Website address", done)

def _add(self, name, kind, target):
    names = {a["name"] for a in self.settings["custom"]} | {"YouTube", "Netflix", "BBC iPlayer", "Jellyfin", "Add App"}
    while name in names:
        name += " +"
    self.settings["custom"].append({"name": name, "kind": kind, "target": target})
    self.changed()
    self.toast(f"Added {name}")

def _remove(self, name):
    def go():
        self.settings["custom"] = [a for a in self.settings["custom"] if a["name"] != name]
        self.changed()
    self.menu(name, [("Cancel", lambda: None), ("Remove from floTV", go)])

class Picker:
    def __init__(self, settings, changed, toast):
        self.settings, self.changed, self.toast, self.active = settings, changed, toast, False

    def menu(self, title, options, cancel=None):
        self.active, self.title, self.options, self.sel = True, title, options, 0
        self.typing, self.live, self.cancel = False, None, cancel

    def ask(self, title, done, secret=False, live=None, cancel=None):
        self.menu(title, live("") if live else [], cancel)
        self.typing, self.done, self.secret, self.live = True, done, secret, live
        self.text, self.pad, self.kx, self.ky, self.upper = "", True, 0, 1, False
        self.opened = pygame.time.get_ticks()
        pygame.key.start_text_input()

    start, web, add, remove = _start, _web, _add, _remove

    def grid(self):
        rows = ["1234567890", "qwertyuiop", "asdfghjkl@", "zxcvbnm._-", "!#$%&*+=?/", ":;,'()<>[]"]
        return [[c.upper() if self.upper else c for c in r] for r in rows] + [["Shift", "Space", "Delete", "Done"]]

    def edit(self, text):
        self.text, self.sel = text, 0
        if self.live:
            self.options = self.live(text)

    def submit(self):
        if self.live:
            if self.options:
                self.active = False
                self.options[self.sel][1]()
        elif self.text.strip() or self.secret:
            self.active = False
            self.done(self.text)

    def press(self, c):
        if c == "Shift":
            self.upper = not self.upper
        elif c == "Delete":
            self.edit(self.text[:-1])
        elif c == "Done":
            self.submit()
        else:
            self.edit(self.text + (" " if c == "Space" else c))

    def activate(self):
        if not self.typing:
            if self.options:
                self.active = False
                self.options[self.sel][1]()
        elif self.pad and self.ky < 7:
            self.press(self.grid()[self.ky][self.kx])
        else:
            self.submit()

    def type(self, text):
        if self.typing and pygame.time.get_ticks() - self.opened > 50:
            self.pad = False
            self.edit(self.text + text)

    def wheel(self, y):
        if self.options:
            self.sel = max(0, min(len(self.options) - 1, self.sel - y))

    def key(self, k):
        dx = (k == pygame.K_RIGHT) - (k == pygame.K_LEFT)
        dy = (k == pygame.K_DOWN) - (k == pygame.K_UP)
        if k == pygame.K_RETURN:
            self.activate()
        elif k == pygame.K_ESCAPE or (k == pygame.K_BACKSPACE and not self.typing):
            self.active = False
            if self.cancel:
                self.cancel()
        elif k == pygame.K_BACKSPACE:
            self.edit(self.text[:-1])
        elif self.typing and (dx or dy):
            self.pad = True
            if self.ky == 7:
                if dy < 0 and self.sel == 0:
                    self.ky = 6
                else:
                    self.wheel(-dy)
            else:
                self.ky = max(0, min(7 if self.options else 6, self.ky + dy))
                if self.ky < 7:
                    self.kx = max(0, min(len(self.grid()[self.ky]) - 1, self.kx + dx))
        elif dy:
            self.wheel(-dy)

    def mouse(self, x, y, button):
        if button == 3:
            return self.key(pygame.K_ESCAPE)
        for rect, kind, value in self.hits:
            if rect.collidepoint(x, y):
                if kind == "key":
                    self.press(value)
                else:
                    self.sel = value
                    if self.live:
                        self.submit()
                    else:
                        self.activate()
                return

    def render(self, draw, label, panel, texture):
        draw(panel(1366, 768, (10, 13, 20, 240), 0), 0, 0)
        label(self.title[:60], 333, 30, 24)
        self.hits = []
        top, count = 100, 11
        if self.typing:
            label(("*" * len(self.text) if self.secret else self.text)[-50:] + "_", 333, 76, 22)
            for r, row in enumerate(self.grid()):
                w = 700 / len(row)
                for c, ch in enumerate(row):
                    x, y = 333 + c * w, 118 + r * 40
                    if self.pad and (c, r) == (self.kx, self.ky):
                        draw(panel(int(w) - 6, 36, (255, 122, 124, 140), 10), x, y)
                    label(ch, x + 14, y + 6, 17)
                    self.hits.append((pygame.Rect(x, y, w, 40), "key", ch))
            top, count = 416, 6
        first = max(0, self.sel - count + 1)
        for n, (name, _) in enumerate(self.options[first:first + count]):
            y = top + n * 54
            if first + n == self.sel and (not self.typing or self.live):
                draw(panel(700, 46, (255, 122, 124, 110), 12), 333, y)
            label(name[:60], 351, y + 10)
            self.hits.append((pygame.Rect(333, y, 700, 46), "item", first + n))
