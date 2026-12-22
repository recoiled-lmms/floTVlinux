import os, shutil, string, subprocess, threading
from pathlib import Path
import pygame
from send2trash import send2trash
from . import apps, sfx, viewers
from .system import WIN, HOME

def places():
    found = [HOME] + [HOME / n for n in ("Videos", "Music", "Pictures", "Downloads", "Documents")]
    if WIN:
        found += [Path(f"{d}:\\") for d in string.ascii_uppercase]
    else:
        found += [Path("/"), *Path("/mnt").glob("*"), *Path("/run/media").glob("*/*")]
    return [p for p in found if p.is_dir()]

def free_name(target):
    n, out = 2, target
    while os.path.lexists(out):
        out = target.with_name(f"{target.stem} ({n}){target.suffix}")
        n += 1
    return out

def transfer(src, folder, move):
    if src.is_dir() and folder.resolve().is_relative_to(src.resolve()):
        raise OSError("Cannot paste a folder into itself")
    if move and src.parent == folder:
        return
    dst = free_name(folder / src.name)
    if move:
        shutil.move(src, dst)
    elif src.is_dir():
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)

class FileManager:
    def __init__(self, toast, purge, viewer, picker, launcher, config):
        self.viewer, self.picker, self.launcher, self.config = viewer, picker, launcher, config
        self.toast, self.purge = toast, purge
        self.active, self.busy, self.clip = False, False, None
        self.path, self.entries, self.sel, self.mode, self.hits = None, [], 0, "list", []

    def show(self, path):
        self.active = True
        self.go(path if path.is_dir() else None)

    def go(self, path):
        self.path, self.sel, self.mode, self.entries = path, 0, "list", []
        self.purge()
        def load():
            try:
                if path is None:
                    items = places()
                else:
                    items = sorted((p for p in path.iterdir() if not p.name.startswith(".")),
                                   key=lambda p: (not p.is_dir(), p.name.lower()))
                if self.path == path:
                    self.entries = items
            except OSError as e:
                self.toast(f"Cannot open: {e.strerror}")
        threading.Thread(target=load, daemon=True).start()

    def open_path(self, p):
        self.active, self.mode = True, "list"
        if p.is_dir():
            return self.go(p)
        self.path = p.parent
        self.entries = sorted((q for q in p.parent.iterdir() if q.is_file()), key=lambda q: q.name.lower())
        if p in self.entries:
            self.sel = self.entries.index(p)
            self.open()

    def work(self, fn):
        if self.busy:
            return self.toast("Still working...")
        self.busy = True
        def run():
            try:
                fn()
                self.toast("Done")
            except Exception as e:
                self.toast(f"Failed: {e}"[:80])
            self.busy = False
            if self.path:
                self.go(self.path)
        threading.Thread(target=run, daemon=True).start()

    def current(self):
        return self.entries[self.sel] if self.sel < len(self.entries) else None

    def open(self):
        p = self.current()
        if not p:
            return
        if p.is_dir():
            return self.go(p)
        ext = p.suffix.lower()
        if ext in viewers.PHOTO | viewers.TEXT and not (ext == ".sh" and not WIN and os.access(p, os.X_OK)):
            return self.viewer.open(p, [q for q in self.entries if q.is_file()])
        if ext in viewers.MEDIA:
            return viewers.play(p, [q for q in self.entries if q.is_file()], self.launcher, self.config, self.toast)
        def run():
            try:
                if WIN:
                    os.startfile(p)
                else:
                    subprocess.Popen(["xdg-open", str(p)], start_new_session=True)
            except OSError as e:
                self.toast(f"Cannot open: {e.strerror}")
        threading.Thread(target=run, daemon=True).start()

    def up(self):
        if self.path is None:
            self.active = False
        else:
            self.go(None if self.path.parent == self.path else self.path.parent)

    def ask(self, kind, text=""):
        self.mode, self.kind, self.text, self.target = "name", kind, text, self.current()
        pygame.key.start_text_input()

    def actions(self):
        p, out = self.current(), []
        if p:
            out.append(("Open", self.open))
            if apps.runnable(p):
                out.append(("Add to floTV", lambda: self.picker.add(p.stem, "open", str(p))))
        if self.path:
            if p:
                out += [("Copy", lambda: setattr(self, "clip", (p, False))),
                        ("Move", lambda: setattr(self, "clip", (p, True))),
                        ("Rename", lambda: self.ask("rename", p.name)),
                        ("Move to bin", self.confirm)]
            if self.clip:
                out.append(("Paste here", self.paste))
            out.append(("New folder", lambda: self.ask("folder")))
        return out + [("Close files", lambda: setattr(self, "active", False))]

    def confirm(self):
        self.mode, self.target, self.pick = "confirm", self.current(), 0

    def paste(self):
        (src, move), folder = self.clip, self.path
        if move:
            self.clip = None
        self.work(lambda: transfer(src, folder, move))

    def apply(self):
        name, kind, old = self.text.strip(), self.kind, self.target
        self.mode = "list"
        if name in ("", ".", "..") or "/" in name or "\\" in name:
            return self.toast("Invalid name")
        new = self.path / name
        def run():
            if kind == "folder":
                new.mkdir()
            elif new != old:
                if os.path.lexists(new) and name.lower() != old.name.lower():
                    raise OSError("That name already exists")
                old.rename(new)
        self.work(run)

    def rows(self):
        if self.mode == "menu":
            return [n for n, _ in self.actions()]
        if self.mode == "confirm":
            return ["Cancel", f"Move to bin: {self.target.name[:50]}"]
        return [(p.name or str(p)) + ("  /" if p.is_dir() and p.name else "") if self.path else str(p) for p in self.entries]

    def index(self):
        return {"menu": "pick", "confirm": "pick"}.get(self.mode, "sel")

    def activate(self):
        sfx.play("select")
        if self.mode == "list":
            self.open()
        elif self.mode == "menu":
            action = self.actions()[self.pick][1]
            self.mode = "list"
            action()
        elif self.mode == "confirm":
            target, self.mode = self.target, "list"
            if self.pick == 1:
                self.work(lambda: send2trash(str(target)))

    def key(self, k):
        if self.mode == "name":
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.apply()
            elif k == pygame.K_ESCAPE:
                self.mode = "list"
            elif k == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            return
        step = {pygame.K_UP: -1, pygame.K_DOWN: 1, pygame.K_PAGEUP: -10, pygame.K_PAGEDOWN: 10}.get(k)
        if step:
            self.move(step)
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.activate()
        elif k in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_LEFT):
            sfx.play("back")
            if self.mode == "list":
                self.up()
            else:
                self.mode = "list"
        elif k in (pygame.K_RIGHT, pygame.K_m, pygame.K_MENU):
            self.menu()

    def menu(self):
        if self.mode == "list":
            sfx.play("select")
            self.mode, self.pick = "menu", 0

    def move(self, step):
        attr, n = self.index(), len(self.rows())
        new = max(0, min(n - 1, getattr(self, attr) + step))
        if new != getattr(self, attr):
            setattr(self, attr, new)
            sfx.play("move")

    def mouse(self, x, y, button):
        for rect, i in self.hits:
            if rect.collidepoint(x, y):
                setattr(self, self.index(), i)
                if button == 1:
                    self.activate()
                elif button == 3:
                    self.menu()
                return
        if button == 3:
            self.menu()

    def render(self, draw, label, panel):
        draw(panel(1366, 768, (10, 13, 20, 245), 0), 0, 0)
        label(str(self.path or "Places")[-80:], 56, 32, 26)
        rows, chosen = self.rows(), getattr(self, self.index())
        self.hits = []
        if self.mode == "name":
            label("New folder name" if self.kind == "folder" else "Rename to", 56, 120)
            label(self.text[-70:] + "_", 56, 170, 24)
        else:
            first = max(0, chosen - 9)
            for n, name in enumerate(rows[first:first + 11]):
                y = 96 + n * 54
                if first + n == chosen:
                    draw(panel(1254, 46, (255, 122, 124, 110), 12), 56, y)
                label(name[:90], 74, y + 10)
                self.hits.append((pygame.Rect(56, y, 1254, 46), first + n))
        hint = "Working..." if self.busy else "Enter: open   Right / M / right-click: options   Back: up"
        label(hint, 56, 708, 15)
