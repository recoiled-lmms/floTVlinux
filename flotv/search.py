import os, threading
from pathlib import Path
from .system import HOME, WIN

index = []

def build():
    global index
    found = []
    for root in [HOME] + ([] if WIN else [Path("/mnt"), Path("/run/media")]):
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("AppData", "node_modules", "__pycache__")]
            found += [(n, Path(base, n), n in dirs) for n in dirs + files if not n.startswith(".")]
            if len(found) > 40000:
                break
    index = found

def refresh():
    threading.Thread(target=build, daemon=True).start()

def match(query, known, open_path):
    q = query.lower().strip()
    out = [(n, f"{kind}: {n}", fn) for n, kind, fn in known if q in n.lower()]
    if q:
        hits = [e for e in index if q in e[0].lower()][:100]
        out += [(n, f"{'Folder' if d else 'File'}: {n}  ({p.parent.name})", lambda p=p: open_path(p)) for n, p, d in hits]
    out.sort(key=lambda r: not r[0].lower().startswith(q))
    return [(text, fn) for _, text, fn in out[:40]]
