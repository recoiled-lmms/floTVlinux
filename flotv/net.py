import os, queue, re, select, subprocess, threading, time
from .system import WIN

state = {"wifi": [], "bt": [], "status": "", "busy": False, "prompt": None, "level": 0, "bton": False}
answers = queue.Queue()

def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=40)

def job(message, work):
    if state["busy"]:
        return
    state.update(busy=True, status=message)
    def go():
        try:
            state["status"] = work()
        except (OSError, subprocess.SubprocessError) as e:
            state["status"] = f"Failed: {type(e).__name__}"
        state["busy"] = False
    threading.Thread(target=go, daemon=True).start()

def scan_wifi():
    def work():
        if WIN:
            state["wifi"] = [("Home Fibre", 92, True), ("BT-Guest", 61, False), ("Cottage 2.4G", 44, False)]
            return "Preview networks"
        r = sh("nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi", "list")
        nets = {}
        for line in r.stdout.splitlines():
            p = [s.replace("\\:", ":").replace("\\\\", "\\") for s in re.split(r"(?<!\\):", line)]
            if len(p) == 3 and p[1] and (p[1] not in nets or p[0] == "yes"):
                nets[p[1]] = (p[1], int(p[2] or 0), p[0] == "yes")
        state["wifi"] = sorted(nets.values(), key=lambda n: (not n[2], -n[1]))
        return r.stderr.strip()[:40] or f"{len(nets)} networks"
    job("Scanning...", work)

def connect_wifi(ssid, password):
    def work():
        if WIN:
            return f"Preview: connected to {ssid}"
        r = sh("nmcli", "dev", "wifi", "connect", ssid, *(["password", password] if password else []))
        return "Connected" if r.returncode == 0 else "Could not connect, check password"
    job("Connecting...", work)

def scan_bt():
    def work():
        if WIN:
            state["bt"] = [("AA:BB:CC:00:00:01", "LOGIK TV Remote"), ("AA:BB:CC:00:00:02", "Soundbar")]
            return "Preview devices"
        sh("bluetoothctl", "power", "on")
        sh("bluetoothctl", "--timeout", "10", "scan", "on")
        out = sh("bluetoothctl", "devices").stdout
        state["bt"] = sorted(re.findall(r"Device ([0-9A-F:]{17}) (.+)", out), key=lambda d: "remote" not in d[1].lower())
        return f"{len(state['bt'])} devices"
    job("Scanning (put remote in pairing mode)...", work)

def prompt(title, options=None):
    while not answers.empty():
        answers.get()
    state["prompt"] = (title, options)
    try:
        return answers.get(timeout=60)
    except queue.Empty:
        return ""

def agent(mac):
    import pty
    main, side = pty.openpty()
    p = subprocess.Popen(["bluetoothctl", "--agent", "KeyboardDisplay"], stdin=side, stdout=side, stderr=side)
    os.close(side)
    def send(line):
        os.write(main, (line + "\n").encode())
    try:
        for line in ("default-agent", "scan on"):
            send(line)
        time.sleep(3)
        send(f"pair {mac}")
        buf, end = "", time.time() + 90
        while time.time() < end:
            if not select.select([main], [], [], 1)[0]:
                continue
            buf += re.sub(r"\x1b\[[0-9;]*[A-Za-z]|[\x01\x02\r]", "", os.read(main, 4096).decode(errors="ignore"))
            if m := re.search(r"Enter (PIN code|passkey)", buf):
                code, buf = prompt(f"Enter the device's {m[1]}"), ""
                if not code:
                    return False
                send(code)
            elif m := re.search(r"Confirm passkey (\d+)", buf):
                reply, buf = prompt(f"Does the device show {m[1]}?", ["yes", "no"]), ""
                send(reply or "no")
            elif re.search(r"(Authorize service|Accept pairing).*yes/no", buf):
                buf = ""
                send("yes")
            elif m := re.search(r"(?:Passkey|PIN code): (\d+)", buf):
                state["status"], buf = f"Type {m[1]} on the device, then Enter", ""
            elif "Pairing successful" in buf or "AlreadyExists" in buf:
                send(f"trust {mac}")
                send(f"connect {mac}")
                buf = ""
            elif "Connection successful" in buf:
                return True
            elif "Failed to" in buf:
                return False
        return False
    finally:
        p.kill()
        p.wait()
        os.close(main)

def pair(mac, name):
    def work():
        if WIN:
            return f"Preview: paired {name}"
        return f"Connected {name}" if agent(mac) else f"Could not connect {name}"
    job(f"Pairing {name}...", work)

def poll():
    while True:
        try:
            if WIN:
                state["level"], state["bton"] = 3, True
            else:
                out = sh("nmcli", "-t", "-f", "ACTIVE,SIGNAL", "dev", "wifi", "list", "--rescan", "no").stdout
                sig = next((int(l[4:]) for l in out.splitlines() if l.startswith("yes:")), 0)
                state["level"] = 0 if not sig else 1 + (sig > 40) + (sig > 70)
                state["bton"] = "Powered: yes" in sh("bluetoothctl", "show").stdout
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        time.sleep(10)
