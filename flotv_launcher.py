import argparse, math, queue, socket, sys, threading, time
from pathlib import Path
import moderngl, pygame
from flotv import apps, gfx, icons, net, search, sfx, system
from flotv.viewers import Viewer
from flotv.files import FileManager

ADDR = ("127.0.0.1", 47821)
ap = argparse.ArgumentParser()
for flag in ("--windowed", "--return-from-desktop", "--home", "--allow-real-power"):
    ap.add_argument(flag, action="store_true")
args = ap.parse_args()

def send(msg):
    try:
        with socket.create_connection(ADDR, 0.5) as s:
            s.sendall(msg)
        return True
    except OSError:
        return False

if (args.return_from_desktop and send(b"RESTORE")) or (args.home and send(b"HOME")):
    sys.exit()
events = queue.Queue()
server = socket.socket()
if not system.WIN:
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    server.bind(ADDR)
except OSError:
    send(b"RESTORE")
    sys.exit()
server.listen()

def listen():
    while True:
        c, _ = server.accept()
        with c:
            c.settimeout(1)
            try:
                events.put(c.recv(16).decode(errors="ignore"))
            except OSError:
                pass
threading.Thread(target=listen, daemon=True).start()

if system.WIN:
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
pygame.mixer.pre_init(44100, -16, 1, 256)
pygame.init()
sfx.init()
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
flags = pygame.OPENGL | pygame.DOUBLEBUF | (pygame.RESIZABLE if args.windowed else pygame.FULLSCREEN)
pygame.display.set_mode((1366, 768) if args.windowed else (0, 0), flags, vsync=1)
pygame.display.set_caption("floTV")
window = pygame.Window.from_display_module()
ctx = moderngl.create_context()
ctx.enable(moderngl.BLEND)
prog = ctx.program(vertex_shader="""#version 330
in vec2 p; uniform vec4 rect; out vec2 uv;
void main(){uv=p; vec2 q=(rect.xy+p*rect.zw)/vec2(1366,768);
gl_Position=vec4(q.x*2-1,1-q.y*2,0,1);}""", fragment_shader="""#version 330
in vec2 uv; out vec4 o; uniform sampler2D tex; uniform int bg; uniform vec3 accent; uniform float alpha,t;
void main(){
 if(bg==1){float d=(uv.x+uv.y)*.5;
  vec3 c=mix(accent*.38,vec3(.055,.067,.09),smoothstep(0,.6,d));
  c=mix(c,accent*.16,smoothstep(.6,1,d));
  c+=accent*.28*smoothstep(.65,0,distance(uv,vec2(.72+.04*sin(t*.3),.22)));
  o=vec4(c,1);}
 else o=texture(tex,uv)*vec4(1,1,1,alpha);}""")
quad = ctx.buffer(bytes(memoryview(__import__("array").array("f", [0,0, 1,0, 0,1, 1,1]))))
vao = ctx.vertex_array(prog, [(quad, "2f", "p")])

cache = {}
def tex(key, make):
    if key not in cache:
        im = make()
        t = ctx.texture(im.size, 4, im.tobytes())
        t.filter = (moderngl.LINEAR, moderngl.LINEAR)
        cache[key] = t
    return cache[key]

def draw(t, x, y, w=None, h=None, alpha=1.0):
    w, h = w or t.width / 2, h or t.height / 2
    t.use()
    prog["bg"].value, prog["alpha"].value = 0, alpha
    prog["rect"].value = (x, y, w, h)
    vao.render(moderngl.TRIANGLE_STRIP)
    return pygame.Rect(x, y, w, h)

def label(s, x, y, size=18, color=(255, 255, 255, 255), light=False):
    return draw(tex((s, size, color, light), lambda: gfx.text(s, size, color, light)), x, y)

message = ("", 0)
def toast(s):
    global message
    message = (s, time.time() + 3)

launcher = system.Launcher(toast)
settings = system.load_settings()
TEAL, BLUE = (20, 140, 140), (70, 90, 140)

def web(url, slug):
    return lambda: launcher.webapp(url, slug)

def command(cmd):
    return lambda: launcher.run(cmd) if cmd else toast("Preview only on Windows")

def purge():
    for k in [k for k in cache if isinstance(k, tuple) and isinstance(k[1], int)]:
        cache.pop(k).release()

def changed():
    system.save_settings(settings)
    refresh()

def texture(im):
    t = ctx.texture(im.size, 4, im.tobytes())
    t.filter = (moderngl.LINEAR, moderngl.LINEAR)
    return t

def panel(w, h, fill, radius):
    return tex(("fm", w, fill), lambda: gfx.panel(w, h, fill, radius))

viewer = Viewer(toast)
picker = apps.Picker(settings, changed, toast)
files = FileManager(toast, purge, viewer, picker, launcher, system.CONFIG)

def overlay():
    return next((o for o in (picker, viewer, files) if o.active), None)

def options_for_tile():
    if row >= 0 and shown():
        name = shown()[row][1][col][0]
        if any(a["name"] == name for a in settings["custom"]):
            picker.remove(name)

def toggle_kiosk():
    settings["kiosk"] = not settings.get("kiosk", True)
    system.save_settings(settings)
sfx.enabled = settings.get("sfx", True)

def media():
    start = system.HOME / "Videos" if system.WIN else Path("/mnt/microsd")
    files.show(start)

def toggle_sfx():
    sfx.enabled = settings["sfx"] = not sfx.enabled
    system.save_settings(settings)

def desktop_mode():
    if not tray:
        return toast("Tray unavailable, staying in floTV")
    try:
        system.make_shortcut(Path(__file__).resolve())
    except OSError as e:
        toast(f"Shortcut failed: {e}")
    window.hide()

def power(verb):
    if system.WIN and not args.allow_real_power:
        return toast(f"Preview: {verb} (use --allow-real-power)")
    win = {"reboot": ["shutdown", "/r", "/t", "0"], "poweroff": ["shutdown", "/s", "/t", "0"],
           "suspend": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]}
    launcher.run(win[verb] if system.WIN else ["systemctl", verb])

favourites = [
    ("YouTube", (220, 45, 75), "play", web("https://www.youtube.com", "youtube")),
    ("Netflix", (185, 20, 30), "play", web("https://www.netflix.com/browse", "netflix")),
    ("BBC iPlayer", (225, 40, 140), "play", web("https://www.bbc.co.uk/iplayer", "bbc-iplayer")),
    ("Jellyfin", (105, 70, 210), "play", web("http://localhost:8096", "jellyfin")),
    ("Local Media", TEAL, "folder", media),
    ("App Store", (20, 160, 100), "letter", command(None if system.WIN else ["gnome-software"])),
    ("Desktop Mode", BLUE, "screen", desktop_mode),
    ("Add App", BLUE, "plus", lambda: picker.start())]

rows, cmds = [], {}
def refresh():
    global rows
    colors = [(230, 120, 30), (30, 130, 210), (110, 60, 170), (30, 170, 90)]
    installed = [(n, colors[i % 4], "letter", command(c)) for i, (n, c) in enumerate(system.flatpaks())]
    cmds.update(system.flatpaks())
    for n, c in enumerate(settings.setdefault("custom", [])):
        apps.register_icon(c)
        cmds.pop(c["name"], None)
        installed.insert(n, (c["name"], colors[n % 4], "letter", lambda c=c: apps.launch(c, launcher)))
    rows = [("Favourite Apps", favourites), ("Installed Apps", installed)]
    if settings["show_steam_library"]:
        cmds.update(system.steam_games())
        rows.append(("Steam Library", [(n, BLUE, "letter", command(c)) for n, c in system.steam_games()]))

tray = None
try:
    import pystray
    def post(name):
        return lambda *_: events.put(name)
    tray = pystray.Icon("floTV", gfx.tray_icon(), "floTV", pystray.Menu(
        pystray.MenuItem("Return to floTV", post("RESTORE"), default=True),
        pystray.MenuItem("Open Settings", post("SETTINGS")),
        pystray.MenuItem("Quit", post("QUIT"))))
    threading.Thread(target=tray.run, daemon=True).start()
except Exception as e:  # backend errors differ per desktop
    print("Tray unavailable:", e)

page, password, ssid = "main", "", ""
view, row, col, tab, drawer, choice = "Home", 0, 0, 0, False, 0
scroll_y, open_x, accent = 0.0, 0.0, [0.8, 0.2, 0.3]
scales, scroll_x, hits = {}, {}, []

def shown():
    return [r for r in rows if r[1] and (view == "Home" or r[0].startswith({"Apps": "Installed"}.get(view, view)))]

def tabs():
    return ["Home", "Apps"] + (["Steam"] if settings["show_steam_library"] else []) + ["Settings"]

def goto(name):
    global page, choice
    page, choice = name, 0
    if name == "wifi":
        net.scan_wifi()
    elif name == "bt":
        net.scan_bt()

def toggle_steam():
    settings["show_steam_library"] = not settings["show_steam_library"]
    system.save_settings(settings)
    refresh()

def ask(name):
    global ssid
    ssid = name
    picker.ask(f"Password for {name} (blank if saved)", lambda pw: net.connect_wifi(name, pw), secret=True)

def to_desktop():
    global drawer
    drawer = False
    desktop_mode()

def drawer_items():
    if page == "wifi":
        return [("Rescan", net.scan_wifi)] + [(f"{'* ' if on else ''}{n[:22]}  {sig}%", lambda n=n: ask(n)) for n, sig, on in net.state["wifi"]]
    if page == "bt":
        return [("Rescan", net.scan_bt)] + [(n[:28], lambda m=m, n=n: net.pair(m, n)) for m, n in net.state["bt"]]
    if page == "password":
        return [("Connect", connect)]
    steam = "On" if settings["show_steam_library"] else "Off"
    return [("Wi-Fi", lambda: goto("wifi")), ("Bluetooth", lambda: goto("bt")),
            (f"Show Steam Library: {steam}", toggle_steam), ("Restart", lambda: power("reboot")),
            ("Shut Down", lambda: power("poweroff")), ("Sleep", lambda: power("suspend")), ("Desktop Mode", to_desktop), (f"Sounds: {'On' if sfx.enabled else 'Off'}", toggle_sfx), (f"Lock web apps fullscreen: {'On' if settings.get('kiosk', True) else 'Off'}", toggle_kiosk)]

def connect():
    net.connect_wifi(ssid, password)
    goto("wifi")

def open_panel(name):
    global drawer
    drawer = True
    goto(name)

def open_search():
    search.refresh()
    known = [(t[0], "App", t[3]) for _, items in rows for t in items]
    known += [(n, "Installed app", lambda n=n, t=t: apps.launch({"name": n, "kind": "open", "target": t}, launcher)) for n, t in apps.installed()]
    known += [(n, "Setting", lambda p=p: open_panel(p)) for n, p in (("Wi-Fi", "wifi"), ("Bluetooth", "bt"), ("Sound, power and home screen settings", "main"))]
    picker.ask("Search", None, live=lambda q: search.match(q, known, files.open_path))

def select():
    global view, col, drawer
    if drawer:
        options = drawer_items()
        options[min(choice, len(options) - 1)][1]()
    elif row < 0 and tab < 0:
        open_search()
    elif row < 0 and tab >= len(tabs()):
        open_panel("wifi" if tab == len(tabs()) else "bt")
    elif row < 0:
        if tabs()[tab] == "Settings":
            drawer = True
            goto("main")
        else:
            view, col = tabs()[tab], 0
    elif shown():
        shown()[row][1][col][3]()

def key(k):
    global row, col, tab, drawer, choice, password
    dx = (k == pygame.K_RIGHT) - (k == pygame.K_LEFT)
    dy = (k == pygame.K_DOWN) - (k == pygame.K_UP)
    if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
        select()
    elif drawer and page == "password":
        if k == pygame.K_BACKSPACE:
            password = password[:-1]
        elif k == pygame.K_ESCAPE:
            goto("wifi")
    elif k in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
        if drawer and page != "main":
            goto("main")
        elif drawer:
            drawer = False
        else:
            launcher.close_web()
            row = col = 0
    elif drawer:
        choice = (choice + dy) % len(drawer_items())
    elif k in (pygame.K_s, pygame.K_SLASH):
        open_search()
    elif k == pygame.K_r:
        refresh()
    elif k in (pygame.K_m, pygame.K_MENU):
        options_for_tile()
    elif row < 0:
        tab = max(-1, min(len(tabs()) + 1, tab + dx))
        if dy > 0 and shown():
            row = col = 0
    elif shown():
        row = max(-1, min(len(shown()) - 1, row + dy))
        if row >= 0:
            col = max(0, min(len(shown()[row][1]) - 1, col + dx))

def point(pos, click):
    global row, col, tab, choice, drawer
    w, h = window.size
    x, y = pos[0] * 1366 / w, pos[1] * 768 / h
    for rect, kind, a, b in reversed(hits):
        if rect.collidepoint(x, y) and (not drawer or kind == "opt"):
            if kind == "card":
                row, col = a, b
            elif kind == "top":
                row, tab = -1, a
            elif kind == "tab":
                row, tab = -1, a
            else:
                choice = a
            if click:
                select()
            return
    if click and drawer and x < 946:
        drawer = False

refresh()
search.refresh()
threading.Thread(target=net.poll, daemon=True).start()
clock = pygame.time.Clock()
running = True
while running:
    dt = clock.tick(60) / 1000
    for e in pygame.event.get():
        if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_q and e.mod & pygame.KMOD_CTRL):
            running = False
        elif overlay() is not files and overlay() and e.type in (pygame.KEYDOWN, pygame.TEXTINPUT, pygame.MOUSEWHEEL, pygame.MOUSEBUTTONDOWN):
            o = overlay()
            if e.type == pygame.KEYDOWN:
                o.key(pygame.K_RETURN if e.key == pygame.K_KP_ENTER else e.key)
                sfx.play("move")
            elif e.type == pygame.TEXTINPUT:
                o.type(e.text)
            elif e.type == pygame.MOUSEWHEEL:
                o.wheel(e.y)
            elif e.button in (1, 3):
                o.mouse(e.pos[0] * 1366 / window.size[0], e.pos[1] * 768 / window.size[1], e.button)
        elif overlay() is not files and overlay():
            pass
        elif files.active and e.type == pygame.KEYDOWN:
            files.key(e.key)
        elif files.active and e.type == pygame.TEXTINPUT:
            if files.mode == "name":
                files.text += e.text
        elif files.active and e.type == pygame.MOUSEWHEEL:
            files.move(-e.y)
        elif files.active and e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            button = getattr(e, "button", 0)
            if button not in (4, 5):
                files.mouse(e.pos[0] * 1366 / window.size[0], e.pos[1] * 768 / window.size[1], button)
        elif e.type == pygame.TEXTINPUT and drawer and page == "password":
            password += e.text
        elif e.type == pygame.KEYDOWN:
            before = (row, col, tab, choice, drawer)
            key(e.key)
            if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                sfx.play("select")
            elif e.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                sfx.play("back")
            elif before != (row, col, tab, choice, drawer):
                sfx.play("move")
        elif e.type == pygame.MOUSEMOTION:
            point(e.pos, False)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3 and not drawer:
            point(e.pos, False)
            options_for_tile()
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:  # also touch taps
            sfx.play("select")
            point(e.pos, True)
    while not events.empty():
        msg = events.get()
        if msg == "QUIT":
            running = False
            continue
        launcher.close_web()
        files.active = viewer.active = picker.active = False
        window.show()
        window.restore()
        window.focus()
        refresh()
        row = col = 0
        drawer = msg == "SETTINGS"
        goto("main")
    if net.state["prompt"]:
        (title, choices), net.state["prompt"] = net.state["prompt"], None
        cancel = lambda: net.answers.put("")
        if choices:
            picker.menu(title, [(c, lambda c=c: net.answers.put(c)) for c in choices], cancel)
        else:
            picker.ask(title, net.answers.put, cancel=cancel)
    visible = shown()
    row = min(row, len(visible) - 1)
    if row >= 0:
        col = min(col, len(visible[row][1]) - 1)
    ease = 1 - math.exp(-12 * dt)
    target = visible[row][1][col][1] if row >= 0 and visible else BLUE
    accent = [a + (c / 255 - a) * ease for a, c in zip(accent, target)]
    scroll_y += (max(0, row - 1) * 220 - scroll_y) * ease
    open_x += (drawer - open_x) * ease

    ctx.viewport = (0, 0, *ctx.screen.size) if not args.windowed else (0, 0, *window.size)
    prog["bg"].value, prog["rect"].value = 1, (0, 0, 1366, 768)
    prog["accent"].value, prog["t"].value = tuple(accent), time.time() % 600
    vao.render(moderngl.TRIANGLE_STRIP)
    hits = []
    focused = None
    for i, (title, items) in enumerate(visible):
        y = 112 + i * 220 - scroll_y
        fade = max(0, min(1, (y - 40) / 70))
        if not fade or y > 768:
            continue
        draw(tex(title, lambda: gfx.text(title, 20)), 56, y, alpha=fade)
        sx = scroll_x.get(title, 0)
        sx += ((max(0, col - 6) * 164 if i == row else sx) - sx) * ease
        scroll_x[title] = sx
        for j, (name, color, emblem, _) in enumerate(items):
            x = 56 + j * 164 - sx
            if x < -240 or x > 1366:
                continue
            active = i == row and j == col
            s = scales.get((title, j), 1)
            s += ((1.1 if active else 1) - s) * ease
            scales[title, j] = s
            box = (x + 70 - 82 * s, y + 106 - 82 * s, 164 * s, 164 * s)
            icons.request(name, cmds.get(name))
            icon = icons.ready.get(name)
            t = tex((name, color, emblem, bool(icon)), lambda: gfx.card(name, color, emblem, icon))
            hits.append((pygame.Rect(x, y + 36, 140, 140), "card", i, j))
            short = name if len(name) <= 15 else name[:13] + "..."
            label(short, x + 4, y + 188, 14, (255, 255, 255, int(255 * fade)))
            if active:
                focused = (t, box, fade)
            else:
                draw(t, *box, alpha=fade)
    if focused:
        draw(focused[0], *focused[1], alpha=focused[2])
        draw(tex("ring", gfx.ring), *focused[1], alpha=focused[2])

    mark = tex("logo", gfx.logo)
    x = draw(mark, 56, 28).right + 22
    hits.append((draw(tex("search", gfx.search), x, 32).inflate(12, 12), "top", -1, 0))
    if row < 0 and tab < 0:
        draw(tex("ring-s", lambda: gfx.panel(36, 36, (255, 255, 255, 60), 18)), x - 6, 26)
    x += 44
    for i, name in enumerate(tabs()):
        active = name == view
        ink = (14, 17, 23, 255) if active else (255, 255, 255, 255)
        width = tex((name, 17, ink, False), lambda: gfx.text(name, 17, ink)).width / 2 + 30
        if active or (row < 0 and i == tab):
            fill = "white" if active else (255, 255, 255, 60)
            ringed = "#ff7a7c" if row < 0 and i == tab else None
            draw(tex(("pill", width, active, ringed), lambda: gfx.panel(int(width), 34, fill, 17, ringed)), x, 27)
        label(name, x + 15, 32, 17, ink)
        hits.append((pygame.Rect(x, 27, width, 34), "tab", i, 0))
        x += width + 8
    if row < 0 and tab >= len(tabs()):
        draw(tex("ring-s", lambda: gfx.panel(36, 36, (255, 255, 255, 60), 18)), 1090 + (tab - len(tabs())) * 40, 26)
    level, bton = net.state["level"], net.state["bton"]
    draw(tex(("status", level, bton), lambda: gfx.status(level, bton)), 1100, 32)
    hits.append((pygame.Rect(1096, 28, 36, 34), "top", len(tabs()), 0))
    hits.append((pygame.Rect(1136, 28, 36, 34), "top", len(tabs()) + 1, 0))
    for bat in Path("/sys/class/power_supply").glob("BAT*/capacity"):
        label(bat.read_text().strip() + "%", 1062, 35, 13)
    label(time.strftime("%H:%M"), 1225, 24, 32, light=True)

    if open_x > 0.01:
        left = 1366 - 420 * open_x
        draw(tex("drawer", lambda: gfx.panel(420, 768, (10, 13, 20, 225), 0)), left, 0)
        label("Settings", left + 32, 40, 28)
        options = drawer_items()
        choice = min(choice, len(options) - 1)
        first = max(0, choice - 7)
        if page == "password":
            label(f"Password for {ssid[:22]}", left + 32, 96)
            label("*" * len(password[-28:]) + "_", left + 32, 134)
        for n, (name, _) in enumerate(options[first:first + 8]):
            y = (190 if page == "password" else 110) + n * 64
            if first + n == choice:
                draw(tex("sel", lambda: gfx.panel(372, 50, (255, 255, 255, 45), 12)), left + 24, y)
            label(name, left + 40, y + 11)
            hits.append((pygame.Rect(left + 24, y, 372, 50), "opt", first + n, 0))
        if page != "main":
            label(net.state["status"][:40], left + 32, 660, 15)
            label("Esc: back", left + 32, 700, 14)
    if files.active:
        files.render(draw, label, panel)
    for o in (viewer, picker):
        if o.active:
            if o is viewer and o.kind == "text" and getattr(o, "seen", None) != (o.path, o.top, o.size):
                o.seen = (o.path, o.top, o.size)
                purge()
            o.render(draw, label, panel, texture)
    if time.time() < message[1]:
        label(message[0], 56, 724)
    pygame.display.flip()

if tray:
    tray.stop()
pygame.quit()
