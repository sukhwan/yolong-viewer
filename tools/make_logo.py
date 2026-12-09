"""Generate clean vector Yolong logo/icon set from the hand-drawn character."""
import math, os, sys
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QByteArray, Qt
from PIL import Image

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)

INK = "#2B2B2B"
GREEN = "#3FA34D"
GREEN_D = "#2E7D32"
PINK = "#EC407A"
PINK_D = "#AD1457"
ORANGE = "#F7962B"
FOOT = "#FF5A36"

def cloud(cx, cy, r, n, rr, dist):
    pts = [(cx, cy, r)]
    for i in range(n):
        a = math.radians(i * 360 / n - 90)
        pts.append((cx + dist * math.cos(a), cy + dist * math.sin(a), rr))
    outline = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{q:.1f}"/>' for x, y, q in pts)
    return (f'<g fill="{GREEN_D}" stroke="{GREEN_D}" stroke-width="12">{outline}</g>'
            f'<g fill="{GREEN}">{outline}</g>')

def notes(x, y, s=1.0, color=INK):
    return f'''<g transform="translate({x},{y}) scale({s})" fill="{color}" stroke="{color}">
  <ellipse cx="0" cy="40" rx="11" ry="8" transform="rotate(-20 0 40)" stroke="none"/>
  <path d="M10 37 V0 q14 10 18 24" fill="none" stroke-width="5" stroke-linecap="round"/>
  <ellipse cx="44" cy="44" rx="11" ry="8" transform="rotate(-20 44 44)" stroke="none"/>
  <ellipse cx="80" cy="36" rx="11" ry="8" transform="rotate(-20 80 36)" stroke="none"/>
  <path d="M54 41 V6 L90 -2 V33" fill="none" stroke-width="5" stroke-linejoin="round"/>
  <path d="M54 8 L90 0" fill="none" stroke-width="9"/>
</g>'''

def bird(with_notes=True, uid="b", legs=True):
    """Full character in a 512x512 space."""
    bx, by, brx, bry = 292, 372, 100, 70
    s = []
    if with_notes:
        s.append(notes(22, 196, 0.95))
    # legs + feet
    if legs:
      s.append(f'<g stroke="{INK}" stroke-width="7" stroke-linecap="round">'
             f'<path d="M262 432 L256 494"/><path d="M322 432 L328 494"/></g>')
      s.append(f'<g fill="{FOOT}" stroke="{INK}" stroke-width="4">'
             f'<ellipse cx="248" cy="497" rx="15" ry="8"/><ellipse cx="336" cy="497" rx="15" ry="8"/></g>')
    # tail
    tail = "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in
                   [(392, 352, 17), (404, 336, 14), (412, 356, 13), (398, 370, 12)])
    s.append(f'<g fill="{GREEN_D}" stroke="{GREEN_D}" stroke-width="10">{tail}</g><g fill="{GREEN}">{tail}</g>')
    # hair
    s.append(cloud(214, 118, 70, 11, 27, 70))
    # neck: dark outline, orange back, white front
    neck = "M212 160 C212 230 230 285 258 330"
    s.append(f'<path d="{neck}" fill="none" stroke="{INK}" stroke-width="40" stroke-linecap="round"/>')
    s.append(f'<path d="{neck}" fill="none" stroke="{ORANGE}" stroke-width="28" stroke-linecap="round"/>')
    s.append(f'<path d="{neck}" transform="translate(-6 1)" fill="none" stroke="#FFFFFF" stroke-width="18" stroke-linecap="round"/>')
    # body with longitude stripes
    s.append(f'<clipPath id="{uid}body"><ellipse cx="{bx}" cy="{by}" rx="{brx}" ry="{bry}"/></clipPath>')
    s.append(f'<ellipse cx="{bx}" cy="{by}" rx="{brx}" ry="{bry}" fill="{GREEN}"/>')
    s.append(f'<g clip-path="url(#{uid}body)" fill="none" stroke="#FFFFFF" stroke-width="15">'
             f'<ellipse cx="{bx}" cy="{by}" rx="26" ry="{bry+6}"/>'
             f'<ellipse cx="{bx}" cy="{by}" rx="68" ry="{bry+6}"/>'
             '</g>')
    s.append(f'<ellipse cx="{bx}" cy="{by}" rx="{brx}" ry="{bry}" fill="none" stroke="{INK}" stroke-width="7"/>')
    # face
    s.append(f'<ellipse cx="210" cy="128" rx="37" ry="45" fill="#FFFFFF" stroke="{INK}" stroke-width="7"/>')
    s.append(f'<circle cx="203" cy="106" r="7" fill="{INK}"/>')
    s.append(f'<circle cx="205" cy="104" r="2.2" fill="#FFFFFF"/>')
    # singing mouth
    s.append(f'<circle cx="221" cy="157" r="20" fill="{PINK}" stroke="{INK}" stroke-width="6"/>')
    s.append(f'<circle cx="223" cy="159" r="9" fill="{PINK_D}"/>')
    s.append(f'<circle cx="212" cy="148" r="4" fill="#FFFFFF" opacity="0.8"/>')
    # cheek
    s.append(f'<ellipse cx="236" cy="128" rx="7" ry="4" fill="{PINK}" opacity="0.35"/>')
    return "\n".join(s)

def svg(w, h, body, defs=""):
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
            f'<defs>{defs}</defs>\n{body}\n</svg>\n')

BG_DEFS = ('<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
           '<stop offset="0" stop-color="#E6F6FF"/><stop offset="1" stop-color="#D6F0DA"/></linearGradient>'
           '<clipPath id="tile"><rect x="16" y="16" width="480" height="480" rx="108"/></clipPath>')

files = {}
# 1) character only (transparent)
files["yolong_character.svg"] = svg(512, 512, bird())
# 2) app icon (large sizes)
files["yolong_icon.svg"] = svg(512, 512,
    '<rect x="16" y="16" width="480" height="480" rx="108" fill="url(#bg)"/>'
    '<g clip-path="url(#tile)"><g transform="translate(-22 38) scale(1.24)">' + bird(False, "i") + '</g>'
    + notes(52, 70, 0.9) + '</g>'
    '<rect x="16" y="16" width="480" height="480" rx="108" fill="none" stroke="#000" stroke-opacity="0.08" stroke-width="4"/>',
    BG_DEFS)
# 3) small icon (16-48 px): head mark only
files["yolong_icon_small.svg"] = svg(512, 512,
    '<rect x="16" y="16" width="480" height="480" rx="108" fill="url(#bg)"/>'
    '<g clip-path="url(#tile)"><g transform="translate(-232 -6) scale(2.25)">' + bird(False, "s") + '</g></g>',
    BG_DEFS)
# 3b) image-viewer icon: bird popping out of a tilted photo frame
FRAME_DEFS = ('<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
              '<stop offset="0" stop-color="#7CC4F2"/><stop offset="1" stop-color="#D4EEFF"/></linearGradient>')
def photo_card(x, y, w, h, rx, angle=0, pad=22):
    cx, cy = x + w / 2, y + h / 2
    ix, iy, iw, ih = x + pad, y + pad, w - 2 * pad, h - 2 * pad
    hill = (f'M{ix} {iy + ih * 0.72} Q{ix + iw * 0.33} {iy + ih * 0.48} {ix + iw} {iy + ih * 0.66} '
            f'V{iy + ih} H{ix} Z')
    return (f'<g transform="rotate({angle} {cx} {cy})">'
            f'<rect x="{x + 6}" y="{y + 10}" width="{w}" height="{h}" rx="{rx}" fill="#000" opacity="0.18"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="#FFFFFF" stroke="#C5CFD6" stroke-width="4"/>'
            f'<rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="6" fill="url(#sky)"/>'
            f'<path d="{hill}" fill="#9ED37F"/>'
            f'<circle cx="{ix + iw * 0.86}" cy="{iy + ih * 0.2}" r="{ih * 0.08}" fill="#FFD54F"/>'
            '</g>')
files["yolong_icon_frame.svg"] = svg(512, 512,
    photo_card(46, 180, 420, 300, 24, -5)
    + '<g transform="translate(60 5) scale(0.84)">' + bird(False, "f") + '</g>'
    + notes(34, 70, 0.85),
    FRAME_DEFS)
files["yolong_icon_frame_small.svg"] = svg(512, 512,
    photo_card(24, 200, 464, 290, 30, 0, 26)
    + '<g transform="translate(-65 -10) scale(1.5)">' + bird(False, "g", legs=False) + '</g>',
    FRAME_DEFS)
# 4) horizontal logo (transparent)
files["yolong_logo_horizontal.svg"] = svg(1280, 512,
    '<g transform="translate(30 0)">' + bird(True, "h") + '</g>' +
    f'<text x="530" y="270" font-family="Malgun Gothic, Apple SD Gothic Neo, sans-serif" font-size="150" font-weight="700" fill="{INK}">요롱이</text>'
    f'<text x="538" y="360" font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="66" font-weight="600" fill="{GREEN_D}" letter-spacing="6">YOLONG</text>')
# 5) representative / social image 1200x630
files["yolong_cover.svg"] = svg(1200, 630,
    '<rect width="1200" height="630" fill="url(#bg2)"/>'
    '<circle cx="330" cy="330" r="250" fill="#FFFFFF" opacity="0.6"/>'
    '<g transform="translate(70 50) scale(1.06)">' + bird(True, "c") + '</g>'
    f'<text x="640" y="300" font-family="Malgun Gothic, sans-serif" font-size="128" font-weight="700" fill="{INK}">요롱이</text>'
    f'<text x="646" y="388" font-family="Malgun Gothic, sans-serif" font-size="52" font-weight="400" fill="{GREEN_D}">단디두 ♪</text>',
    '<linearGradient id="bg2" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0" stop-color="#E6F6FF"/><stop offset="1" stop-color="#DDF3E0"/></linearGradient>')

for name, text in files.items():
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(text)

app = QGuiApplication([])

from PySide6.QtGui import QPainterPath
def render(name, w, h):
    mask = name in ("yolong_icon.svg", "yolong_icon_small.svg")
    cut = 490 if name == "yolong_icon_frame_small.svg" else None
    r = QSvgRenderer(QByteArray(files[name].encode("utf-8")))
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    r.render(p)
    if mask:
        k = w / 512
        path = QPainterPath(); path.addRoundedRect(16*k, 16*k, 480*k, 480*k, 108*k, 108*k)
        m = QImage(w, h, QImage.Format_ARGB32); m.fill(Qt.transparent)
        mp = QPainter(m); mp.setRenderHint(QPainter.Antialiasing); mp.fillPath(path, Qt.black); mp.end()
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn); p.drawImage(0, 0, m)
    if cut:  # hide the body below the photo card
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(0, int(cut * w / 512), w, h, Qt.transparent)
    p.end()
    return img

def to_pil(img, path):
    img.save(path)
    return Image.open(path).convert("RGBA")

render("yolong_character.svg", 1024, 1024).save(os.path.join(OUT, "yolong_character_1024.png"))
render("yolong_logo_horizontal.svg", 1280, 512).save(os.path.join(OUT, "yolong_logo_horizontal.png"))
render("yolong_cover.svg", 1200, 630).save(os.path.join(OUT, "yolong_cover_1200x630.png"))
big = render("yolong_icon.svg", 1024, 1024)
big.save(os.path.join(OUT, "yolong_icon_1024.png"))
render("yolong_icon.svg", 256, 256).save(os.path.join(OUT, "yolong_icon_256.png"))

def make_ico(small_svg, big_svg, ico_name, preview_name):
    frames = []
    tmp = os.path.join(OUT, "_tmp.png")
    for size in (16, 24, 32, 48, 64, 128, 256):
        src = small_svg if size <= 48 else big_svg
        frames.append(to_pil(render(src, size, size), tmp).copy())
    os.remove(tmp)
    frames[-1].save(os.path.join(OUT, ico_name), format="ICO",
                    sizes=[f.size for f in frames], append_images=frames[:-1])
    # preview sheet of icon sizes
    sheet = Image.new("RGBA", (16 + sum(f.width + 16 for f in frames), 288), (255, 255, 255, 255))
    x = 16
    for f in frames:
        sheet.alpha_composite(f, (x, 272 - f.height))
        x += f.width + 16
    sheet.save(os.path.join(OUT, preview_name))

make_ico("yolong_icon_small.svg", "yolong_icon.svg", "yolong.ico", "_preview_icon_sizes.png")
render("yolong_icon_frame.svg", 1024, 1024).save(os.path.join(OUT, "yolong_icon_frame_1024.png"))
render("yolong_icon_frame.svg", 256, 256).save(os.path.join(OUT, "yolong_icon_frame_256.png"))
make_ico("yolong_icon_frame_small.svg", "yolong_icon_frame.svg", "yolong_frame.ico", "_preview_frame_sizes.png")
print("done")
