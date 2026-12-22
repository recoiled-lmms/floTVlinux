from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

LOGO = Path(__file__).resolve().parent.parent / "assets" / "flotv-logo.png"
CORAL = (255, 122, 124, 255)

def font(size, light=False):
    names = ("segoeuil.ttf", "DejaVuSans-ExtraLight.ttf") if light else ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf")
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default(size)

def text(s, size, color=(255, 255, 255, 255), light=False):
    f = font(size * 2, light)
    box = f.getbbox(s)
    im = Image.new("RGBA", (box[2] + 4, size * 3))
    ImageDraw.Draw(im).text((0, 0), s, font=f, fill=color)
    return im

def panel(w, h, fill, radius, outline=None):
    im = Image.new("RGBA", (w * 2, h * 2))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius * 2, fill, outline, 5)
    return im

def card(title, color, emblem, icon=None):
    dark = tuple(c // 3 for c in color)
    mask = Image.new("L", (280, 280))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 279, 279), 48, 255)
    ramp = Image.linear_gradient("L").rotate(45).resize((280, 280))
    face = Image.composite(Image.new("RGB", (280, 280), dark), Image.new("RGB", (280, 280), color), ramp).convert("RGBA")
    d = ImageDraw.Draw(face)
    if icon:
        face.alpha_composite(icon, (52, 52))
    elif emblem == "play":
        d.rounded_rectangle((68, 90, 212, 190), 28, "white")
        d.polygon([(122, 113), (122, 167), (170, 140)], color)
    elif emblem == "folder":
        d.rounded_rectangle((68, 76, 146, 130), 12, "white")
        d.rounded_rectangle((68, 100, 212, 204), 16, "white")
    elif emblem == "plus":
        d.line((140, 76, 140, 204), "white", 18)
        d.line((76, 140, 204, 140), "white", 18)
    elif emblem == "screen":
        d.rounded_rectangle((60, 70, 220, 176), 12, outline="white", width=12)
        d.line((100, 208, 180, 208), "white", 12)
    else:
        d.text((140, 140), title[:1], font=font(140), fill="white", anchor="mm")
    out = Image.new("RGBA", (328, 328))
    ImageDraw.Draw(out).rounded_rectangle((28, 36, 300, 314), 48, (0, 0, 0, 110))
    out.paste(face, (24, 24), mask)
    return out

def ring():
    im = Image.new("RGBA", (328, 328))
    ImageDraw.Draw(im).rounded_rectangle((21, 21, 306, 306), 51, outline="white", width=5)
    return im

def status(level=3, bt=True):
    im = Image.new("RGBA", (220, 48))
    d = ImageDraw.Draw(im)
    for n, r in enumerate((8, 18, 28)):
        d.arc((30 - r, 36 - r, 30 + r, 36 + r), 225, 315, "white" if n < level else (255, 255, 255, 60), 4)
    d.line([(90, 14), (112, 34), (101, 44), (101, 4), (112, 14), (90, 34)], "white" if bt else (255, 255, 255, 60), 4)
    d.rounded_rectangle((150, 12, 196, 36), 5, outline="white", width=4)
    d.rectangle((156, 18, 182, 30), "white")
    d.rectangle((198, 19, 203, 29), "white")
    return im

def search():
    im = Image.new("RGBA", (48, 48))
    d = ImageDraw.Draw(im)
    d.ellipse((6, 6, 32, 32), outline="white", width=5)
    d.line((29, 29, 43, 43), "white", 5)
    return im

def logo():
    try:
        im = Image.open(LOGO).convert("RGBA")
        im = im.crop(im.getchannel("A").getbbox())
        return im.resize((round(im.width * 64 / im.height), 64), Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return text("floTV", 28)

def tray_icon():
    out = panel(32, 32, "#0e1117", 7)  # 64x64, radius 14
    try:
        im = Image.open(LOGO).convert("RGBA")
        px = [p if p[0] > 180 and p[1] < p[0] - 50 and p[2] < p[0] - 50 else (0, 0, 0, 0) for p in im.getdata()]
        im.putdata(px)
        tv = im.crop(im.getbbox())
        tv.thumbnail((54, 54), Image.Resampling.LANCZOS)
    except (OSError, ValueError, SystemError):
        tv = text("TV", 17, CORAL)
        tv = tv.crop(tv.getbbox())
    out.alpha_composite(tv, ((64 - tv.width) // 2, (64 - tv.height) // 2))
    return out
