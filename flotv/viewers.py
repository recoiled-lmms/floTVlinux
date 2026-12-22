import shutil, threading, time
import pygame
from PIL import Image, ImageOps

PHOTO = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
MEDIA = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".ts", ".mpg", ".wmv", ".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a", ".aac"}
TEXT = {".txt", ".md", ".log", ".json", ".ini", ".cfg", ".conf", ".py", ".sh", ".xml", ".yml", ".yaml", ".toml", ".csv", ".srt", ".html", ".css", ".js"}
KEYS = "SPACE cycle pause\nENTER cycle pause\nLEFT seek -10\nRIGHT seek 10\nUP add volume 5\nDOWN add volume -5\nESC quit\nBS quit\nm cycle mute\nj cycle sub\na cycle audio\nPGUP playlist-prev\nPGDWN playlist-next\n"

def play(path, siblings, launcher, config, toast):
    mpv = shutil.which("mpv")
    if not mpv:
        return toast("Install mpv to play media")
    config.mkdir(parents=True, exist_ok=True)
    (config / "mpv-input.conf").write_text(KEYS)
    queue = [p for p in siblings if p.suffix.lower() in MEDIA] or [path]
    launcher.close_web()
    launcher.run([mpv, "--fs", "--force-window=yes", "--osd-bar", f"--input-conf={config / 'mpv-input.conf'}",
                  f"--playlist-start={queue.index(path)}", "--", *map(str, queue)], web=True)

class Viewer:
    def __init__(self, toast):
        self.toast, self.active, self.kind, self.tex = toast, False, "", None

    def open(self, path, siblings):
        self.active, self.kind = True, "photo" if path.suffix.lower() in PHOTO else "text"
        self.files = [p for p in siblings if p.suffix.lower() in PHOTO] if self.kind == "photo" else [path]
        self.i, self.slide, self.size, self.query, self.typing = self.files.index(path), False, 20, "", False
        self.load()

    def load(self):
        path = self.path = self.files[self.i]
        self.image = self.lines = None
        self.zoom, self.dx, self.dy, self.top, self.next_at = 1, 0, 0, 0, time.time() + 5
        def work():
            try:
                if self.kind == "photo":
                    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
                    im.thumbnail((2732, 2732))
                    if path == self.path:
                        self.image = im
                else:
                    with open(path, "rb") as f:
                        data = f.read(1_000_000)
                    text = data.decode("utf-8-sig", "replace").replace("\0", "").expandtabs(4)
                    lines = [l[i:i + 100] for l in text.splitlines() for i in range(0, max(1, len(l)), 100)]
                    if path == self.path:
                        self.lines = lines
            except Exception as e:
                self.toast(f"Cannot open: {e}"[:80])
        threading.Thread(target=work, daemon=True).start()

    def step(self, n):
        self.i = (self.i + n) % len(self.files)
        self.load()

    def scroll(self, n):
        self.top = max(0, min(len(self.lines or []) - 1, self.top + n))

    def find(self):
        total = len(self.lines or [])
        for n in range(1, total + 1):
            i = (self.top + n) % total
            if self.query.lower() in self.lines[i].lower():
                self.top = i
                return
        self.toast("Not found")

    def type(self, text):
        if self.typing:
            self.query += text
        elif self.kind == "text" and text == "/":
            self.typing, self.query = True, ""
        elif text in "+=-":
            self.wheel(-1 if text == "-" else 1)

    def wheel(self, y):
        if self.kind == "photo":
            self.zoom = max(1, min(6, self.zoom * 1.25 ** y))
        else:
            self.scroll(-3 * y)

    def key(self, k):
        if self.typing:
            if k == pygame.K_BACKSPACE:
                self.query = self.query[:-1]
            elif k in (pygame.K_RETURN, pygame.K_ESCAPE):
                self.typing = False
                if k == pygame.K_RETURN:
                    self.find()
        elif k in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
            if self.zoom > 1:
                self.zoom, self.dx, self.dy = 1, 0, 0
            else:
                self.active = False
        elif self.kind == "text":
            self.scroll({pygame.K_UP: -1, pygame.K_DOWN: 1, pygame.K_LEFT: -20, pygame.K_RIGHT: 20,
                         pygame.K_PAGEUP: -20, pygame.K_PAGEDOWN: 20}.get(k, 0))
            if k == pygame.K_n and self.query:
                self.find()
            elif k in (pygame.K_RETURN, pygame.K_m):
                self.typing, self.query = True, ""
        else:
            x = (k == pygame.K_RIGHT) - (k == pygame.K_LEFT)
            y = (k == pygame.K_DOWN) - (k == pygame.K_UP)
            if self.zoom > 1:
                self.dx -= x * 120
                self.dy -= y * 120
            elif x:
                self.step(x)
            elif y:
                self.wheel(-y)
            if k == pygame.K_r and self.image:
                self.image = self.image.rotate(-90, expand=True)
                self.tex = None
            elif k == pygame.K_RETURN:
                self.slide, self.next_at = not self.slide, time.time() + 5

    def mouse(self, x, y, button):
        if button == 3:
            self.active = False
        elif button == 1 and self.kind == "photo":
            if 455 < x < 911:
                self.key(pygame.K_RETURN)
            else:
                self.step(-1 if x < 455 else 1)

    def render(self, draw, label, panel, texture):
        draw(panel(1366, 768, (5, 7, 10, 255), 0), 0, 0)
        if self.kind == "photo":
            if self.slide and time.time() > self.next_at:
                self.step(1)
            if self.image:
                if self.tex is None or self.shown is not self.image:
                    if self.tex:
                        self.tex.release()
                    self.tex, self.shown = texture(self.image), self.image
                w, h = self.image.size
                s = min(1366 / w, 768 / h) * self.zoom
                draw(self.tex, 683 - w * s / 2 + self.dx, 384 - h * s / 2 + self.dy, w * s, h * s)
            hint = f"{self.path.name[:50]}   Left/Right: photo   Up/Down: zoom   R: rotate   Enter: slideshow"
        else:
            for n, line in enumerate((self.lines or [])[self.top:self.top + int(660 / (self.size * 1.5))]):
                if line:
                    label(line, 56, 40 + n * self.size * 1.5, self.size)
            hint = f"Find: {self.query}_" if self.typing else f"Line {self.top + 1}   Enter or /: find   N: next   +/-: text size"
            if self.kind == "text":
                self.size = max(14, min(32, round(self.size * self.zoom)))
                self.zoom = 1
        label(hint, 56, 728, 15)
