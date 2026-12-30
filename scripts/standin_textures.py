"""Texture atlases for the modeled stand-ins, cut from the photos in assets/objects/ or drawn here.

    python3 scripts/standin_textures.py [green-plum box-gold ...]        (needs numpy and Pillow)

Pixel picks below are in the photos at half size, upright. Replace them if a photo is replaced.
Writes assets/source/standins/<id>.png and layout.json, which build_standins.py reads.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from asset_inputs import PHOTOS, input_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets/source/standins")
SCALE_LENGTH = 647.7
SADDLE_TO_NUT = 650.0        # scale length plus typical saddle compensation

# ---- guitar: front.JPG, plane coordinates in mm, origin at the saddle, y toward the nut
fret = lambda n: SADDLE_TO_NUT - SCALE_LENGTH * (1 - 2 ** (-n / 12))  # noqa: E731
GUITAR_PICKS = [
    ((1098.5, 727), (-21.5, SADDLE_TO_NUT)), ((1175, 727), (21.5, SADDLE_TO_NUT)),
    ((1110.3, 1315.5), (0, fret(12))), ((1108.7, 1380.4), (0, fret(14))), ((1099.6, 1536.7), (0, fret(20))),
    ((1081.7, 1937.7), (0, 0)), ((688.7, 2080), (-202, -73)), ((1467.3, 2088), (202, -73)),
]
_c1 = lambda pts: [(600 + x / 1.5, 1350 + y / 1.5) for x, y in pts]  # noqa: E731
BODY_LEFT = _c1([(690, 42), (560, 42), (500, 50), (440, 72), (395, 105), (355, 155), (335, 210), (329, 270), (331, 320),
                 (340, 380), (345, 440), (345, 500), (330, 565), (305, 630), (270, 695), (230, 770), (190, 860), (160, 940),
                 (143, 1010), (133, 1085), (136, 1150), (150, 1215), (175, 1270), (210, 1325), (255, 1375), (310, 1415),
                 (370, 1445), (450, 1468), (560, 1485), (700, 1495)])
BODY_RIGHT = _c1([(838, 48), (920, 52), (1000, 64), (1060, 85), (1110, 120), (1145, 170), (1163, 225), (1169, 290),
                  (1164, 350), (1152, 410), (1141, 470), (1136, 530), (1138, 590), (1150, 650), (1172, 710), (1205, 790),
                  (1240, 870), (1272, 950), (1292, 1030), (1301, 1110), (1298, 1170), (1285, 1230), (1260, 1290),
                  (1225, 1345), (1180, 1395), (1130, 1430), (1060, 1460), (970, 1484), (850, 1498)])
STAND_HOOKS = [_c1([(368, 1335), (425, 1335), (425, 1380), (365, 1530), (315, 1530), (318, 1470)]),
               _c1([(1040, 1335), (1095, 1335), (1150, 1470), (1155, 1530), (1105, 1530), (1040, 1380)])]
_c2 = lambda pts: [(1000 + (x - 4) / 2.6, 400 + (y - 4) / 2.6) for x, y in pts]  # noqa: E731
HEAD_RIGHT = _c2([(459, 850), (459, 828), (462, 800), (475, 765), (500, 730), (530, 695), (539, 660), (532, 610), (526, 540),
                  (527, 440), (537, 340), (555, 260), (583, 160), (555, 135), (525, 105), (500, 75), (475, 57), (440, 52),
                  (410, 56), (394, 62)])
TUNERS = _c2([(280, 300), (285, 432), (279, 562), (489, 298), (475, 432), (468, 564)])

# ---- outer corners: top-left, top-right, bottom-right, bottom-left
OD11_TOP = [(222, 569), (1938, 589), (1943, 2314), (188, 2319)]
WHITEBOARD = [(242, 419), (2434, 444), (2388, 1827), (293, 1878)]

# ---- drinks: nothing here is a photo. Outlines are (radius, height) in mm from the base up; "label" is from, to, half width in degrees.
GREEN = [(22, 0), (30, 3), (32.5, 14), (32.5, 118), (31, 126), (27, 133), (19, 143), (16.4, 150), (15, 162), (12.4, 192)]
SHORT = [(24, 0), (31, 3), (33, 12), (33, 98), (31.5, 107), (27, 116), (20, 127), (16, 137), (14, 152), (12.4, 172)]
TALL = [(22, 0), (28.5, 3), (30.5, 14), (30.5, 112), (28.5, 122), (24, 132), (19.5, 141), (17.5, 152), (15.5, 185), (12.4, 222)]
BOTTLES = {
    **{f"green-{k}": {"outline": GREEN, "glass": (22, 104, 46), "shine": (178, 232, 160), "label": (26, 112, 88)} for k in ("plum", "strawberry", "peach")},
    "gold-light": {"outline": TALL, "glass": (172, 150, 84), "shine": (246, 236, 196), "label": (24, 106, 70)},
    "gold": {"outline": SHORT, "glass": (176, 116, 30), "shine": (250, 214, 130), "label": (24, 90, 80)},
    "gold-dark": {"outline": SHORT, "glass": (82, 44, 16), "shine": (206, 142, 84), "label": (24, 90, 80)},
}
CARTONS = {"gold": (193, 218, 296), "light": (256, 192, 248), "green": (212, 146, 226), "brown": (370, 330, 285)}     # width, depth, height as they stand
FLAVOURS = {"plum": (122, 44, 128), "strawberry": (214, 44, 66), "peach": (240, 132, 72)}


def photo(model):
    """Full-resolution upright photo; picks are half size, so callers scale by 2."""
    return ImageOps.exif_transpose(Image.open(input_file(PHOTOS[model]))).convert("RGB")


def homography(src, dst):
    rows, rhs = [], []
    for (x, y), (u, v) in zip(src, dst):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        rhs += [u, v]
    h = np.linalg.lstsq(np.array(rows, float), np.array(rhs, float), rcond=None)[0]
    return np.append(h, 1).reshape(3, 3)


def project(h, pts):
    p = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ h.T
    return p[:, :2] / p[:, 2:]


def warp(im, out_to_photo, size):
    h = np.diag([2, 2, 1]) @ out_to_photo
    return im.transform(size, Image.Transform.PERSPECTIVE, (h / h[2, 2]).ravel()[:8], Image.Resampling.BICUBIC)


def tone(im, gamma, saturation=1.0):
    a = (np.asarray(im, float) / 255) ** gamma
    grey = a.mean(2, keepdims=True)
    return Image.fromarray((np.clip(grey + (a - grey) * saturation, 0, 1) * 255).astype(np.uint8))


def polygon_mask(size, pts, grow=0):
    from PIL import ImageDraw
    m = Image.new("L", size)
    ImageDraw.Draw(m).polygon([tuple(p) for p in pts], fill=255)
    return m.filter(ImageFilter.MaxFilter(grow * 2 + 1)) if grow else m


def inpaint(im, mask):
    """Smooth fill, coarse to fine. Good enough for glare and for the dark sunburst edge."""
    if max(im.size) > 64:
        small = (max(1, im.width // 2), max(1, im.height // 2))
        hole = np.asarray(mask, float)[..., None] / 255
        a = np.asarray(im, float) * (1 - hole)
        num = [np.asarray(Image.fromarray(a[..., c].astype(np.float32)).resize(small, Image.Resampling.BOX)) for c in range(3)]
        den = np.asarray(Image.fromarray((1 - hole[..., 0]).astype(np.float32)).resize(small, Image.Resampling.BOX))
        filled = np.stack(num, -1) / np.maximum(den, 1e-3)[..., None]
        coarse = inpaint(Image.fromarray(np.clip(filled, 0, 255).astype(np.uint8)), Image.fromarray(((den < 0.02) * 255).astype(np.uint8)))
        fill = coarse.resize(im.size, Image.Resampling.BICUBIC)
        return Image.composite(fill, im, mask)
    a, hole = np.asarray(im, float).copy(), np.asarray(mask) > 0
    if hole.any() and not hole.all():
        a[hole] = a[~hole].mean(0)
        for _ in range(400):
            p = np.pad(a, ((1, 1), (1, 1), (0, 0)), "edge")
            a[hole] = ((p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4)[hole]
    return Image.fromarray(a.astype(np.uint8))


def symmetric(left, right, n):
    """Average two half-outlines (x mirrored) at equal arc length. Returns the right half."""
    def resample(p):
        p = np.asarray(p, float)
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        t = np.linspace(0, s[-1], n)
        return np.c_[np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])]
    half = (resample(np.asarray(left) * (-1, 1)) + resample(right)) / 2
    for _ in range(6):                       # round off the hand-picked corners
        half[1:-1] = (half[:-2] + 2 * half[1:-1] + half[2:]) / 4
    return half


def wood(size, base, seed, seam=False):
    rng = np.random.default_rng(seed)
    w, h = size
    grain = np.cumsum(rng.normal(0, 1, w))
    grain -= np.convolve(np.pad(grain, 20, "edge"), np.ones(41) / 41, "valid")
    fine = np.asarray(Image.fromarray(rng.normal(0, 1, (max(2, h // 40), w)).astype(np.float32)).resize(size, Image.Resampling.BICUBIC))
    a = 1 + 0.05 * (grain / grain.std())[None] + 0.06 * fine
    if seam:
        a[:, w // 2 - 1:w // 2 + 2] *= 0.35
    return Image.fromarray(np.clip(np.array(base) * a[..., None], 0, 255).astype(np.uint8))


def speckle(size, base, amount, seed):
    a = np.array(base) * (1 + amount * np.random.default_rng(seed).normal(0, 1, (size[1], size[0], 1)))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))


class Atlas:
    def __init__(self, size):
        self.image, self.rects = Image.new("RGB", (size, size), (20, 20, 20)), {}

    def add(self, name, im, x, y, **extra):
        self.image.paste(im, (x, y))
        n = self.image.width
        self.rects[name] = {"u0": x / n, "u1": (x + im.width) / n, "vTop": 1 - y / n, "vBottom": 1 - (y + im.height) / n, **extra}

    def save(self, name):
        self.image.save(os.path.join(OUT, f"{name}.png"))
        return self.rects


def guitar():
    im = photo("guitar")
    to_plane = homography(*zip(*GUITAR_PICKS))
    to_photo = np.linalg.inv(to_plane)
    err = np.linalg.norm(project(to_plane, [p for p, _ in GUITAR_PICKS]) - [q for _, q in GUITAR_PICKS], axis=1)
    print("guitar photo fit, mm:", err.round(1))
    body = symmetric(project(to_plane, BODY_LEFT), project(to_plane, BODY_RIGHT), 90)
    head = symmetric(project(to_plane, HEAD_RIGHT) * (-1, 1), project(to_plane, HEAD_RIGHT), 60)
    atlas = Atlas(2048)

    def cut(x0, x1, y0, y1, ppm):
        """Plane rectangle -> image, and a function from half-size photo picks to its pixels."""
        px = np.array([[1 / ppm, 0, x0], [0, -1 / ppm, y1], [0, 0, 1]])
        size = (round((x1 - x0) * ppm), round((y1 - y0) * ppm))
        return warp(im, to_photo @ px, size), lambda pts: project(np.linalg.inv(px) @ to_plane, pts)

    top, pix = cut(-212, 212, -212, 302, 3.4)
    def inside(size, outline, x0, y1, margin):
        """Mask of a mirrored half outline, shrunk by `margin` px so no background shows at its rim."""
        full = np.r_[outline, outline[::-1] * (-1, 1)]
        return polygon_mask(size, (full - (x0, y1)) * (3.4, -3.4)).filter(ImageFilter.MinFilter(margin * 2 + 1))

    # The stand is modeled, so paint its hooks out. The background counts as a hole too: it is bright,
    # and would bleed into the dark rim.
    hole = ImageOps.invert(inside(top.size, body, -212, 302, 18))
    for hook in STAND_HOOKS:
        hole.paste(255, (0, 0), polygon_mask(top.size, pix(hook), 14))
    top = inpaint(top, hole)
    atlas.add("top", tone(top, 0.62, 1.12), 0, 0, x0=-212, x1=212, y0=-212, y1=302)
    board, _ = cut(-30, 30, fret(20) - 14, SADDLE_TO_NUT, 3.4)
    atlas.add("board", tone(board, 0.6), 1452, 0, x0=-30, x1=30, y0=fret(20) - 14, y1=SADDLE_TO_NUT)
    y1 = float(head[:, 1].max()) + 3
    face, pix = cut(-56, 56, SADDLE_TO_NUT, y1, 3.4)
    clip = Image.new("L", face.size)          # clip-on tuner hides the top of the headstock: paint it black
    clip.paste(255, (0, 0, face.width, int(pix([(1140, 490)])[0, 1])))
    clip = clip.filter(ImageFilter.GaussianBlur(10))
    face = Image.composite(Image.new("RGB", face.size, (9, 9, 10)), face, clip)
    face = Image.composite(face, Image.new("RGB", face.size, (12, 12, 13)), inside(face.size, head, -56, y1, 3))
    atlas.add("head", tone(face, 0.75), 1662, 0, x0=-56, x1=56, y0=SADDLE_TO_NUT, y1=y1)
    atlas.add("back", wood((380, 1060), (78, 36, 22), 1, seam=True), 1662, 700)
    atlas.add("wood", wood((380, 260), (84, 40, 24), 2), 1662, 1780)
    for i, (name, colour, noise) in enumerate([("cream", (226, 214, 176), 0.01), ("black", (24, 24, 26), 0.05), ("chrome", (190, 194, 200), 0.02),
                                               ("cork", (146, 96, 66), 0.13), ("string", (186, 160, 112), 0.02), ("white", (225, 222, 210), 0.01)]):
        atlas.add(name, speckle((220, 220), colour, noise, i), 10 + i * 240, 1800)
    return atlas.save("guitar"), {
        "body": body.round(2).tolist(), "head": head.round(2).tolist(), "tuners": project(to_plane, TUNERS).round(2).tolist(),
        "nut": SADDLE_TO_NUT, "boardEnd": fret(20) - 14, "neckJoint": fret(14)}


def od11():
    atlas = Atlas(2048)
    n = 1760
    top = warp(photo("od11"), homography([(0, 0), (n, 0), (n, n), (0, n)], OD11_TOP), (n, n))
    atlas.add("top", tone(top, 0.9), 0, 0)
    atlas.add("white", speckle((240, 240), (238, 238, 234), 0.004, 1), 1784, 20)
    atlas.add("black", speckle((240, 240), (22, 22, 24), 0.05, 2), 1784, 300)
    return atlas.save("od11"), {}


def whiteboard():
    atlas = Atlas(2048)
    w, h = 2048, 1365
    board = warp(photo("whiteboard"), homography([(0, 0), (w, 0), (w, h), (0, h)], WHITEBOARD), (w, h))
    a = np.asarray(board, float).min(2)
    local = np.asarray(board.convert("L").filter(ImageFilter.GaussianBlur(45)), float)
    glare = (a > local + 9)
    glare[int(h * 0.4):] = False              # ceiling lights only reflect in the upper part
    glare[:, int(w * 0.72):] = False
    mask = Image.fromarray((glare * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MaxFilter(25))
    atlas.add("face", tone(inpaint(board, mask), 0.85), 0, 0)
    atlas.add("edge", speckle((240, 240), (120, 160, 148), 0.02, 1), 20, 1400)
    atlas.add("chrome", speckle((240, 240), (176, 180, 184), 0.02, 2), 300, 1400)
    return atlas.save("whiteboard"), {}


def label(name, size, k=8):
    """The print on a bottle or a box, `size` in mm at k pixels each. Pillow's own font, so it looks the same everywhere."""
    from PIL import ImageDraw, ImageFont
    w, h = (round(v * k) for v in size)
    kind, _, variant = name.partition("-")
    ground, ink, lines, small = {
        "green": ((240, 246, 238), (16, 92, 48), ("FIZZ", "BUZZ"), "sparkling water"),
        "gold-light": ((246, 238, 214), (20, 44, 84), ("STREAM", "SODA"), "vanilla, piped fresh"),
        "gold": ((22, 104, 184), (255, 214, 74), ("ICED", "TCP"), "SYN · SIP · ACK"),
        "gold-dark": ((150, 28, 32), (248, 232, 200), ("COBOLA",), "since 1959"),
    }[kind if kind == "green" else name]
    im = Image.new("RGB", (w, h), ground)
    d = ImageDraw.Draw(im)

    def text(words, y, tall, wide, colour, bold=0.0):
        """Centred on y, as large as fits; all three in 0..1 of the label."""
        fit = ImageFont.load_default(200)
        x0, y0, x1, y1 = fit.getbbox(words, stroke_width=round(200 * bold))
        points = 200 * min(tall * h / (y1 - y0), wide * w / (x1 - x0))
        d.text((w / 2, y * h), words, fill=colour, font=ImageFont.load_default(points), anchor="mm", stroke_width=round(points * bold), stroke_fill=colour)
    if kind == "green":
        accent = FLAVOURS.get(variant, (60, 160, 90))
        rng = np.random.default_rng(3)
        for x, y, r in np.c_[rng.uniform(0, 1, 26), rng.uniform(0, 0.76, 26), rng.uniform(0.015, 0.05, 26)]:
            d.ellipse((x * w - r * w, y * h - r * w, x * w + r * w, y * h + r * w), outline=tuple((np.array(accent) + 2 * np.array(ground)) // 3), width=k // 2)
        d.rectangle((0, 0.8 * h, w, h), fill=accent)
        text(variant or "1 · 2 · fizz · 4 · buzz", 0.9, 0.11, 0.8, (255, 255, 255), 0.02)
    elif name == "gold-light":
        for n in range(5):                                      # the stream
            x = np.linspace(0, w, 80)
            y = (0.8 + 0.045 * n + 0.022 * np.sin(x / w * 4 * np.pi + n * 0.5)) * h
            d.line(list(zip(x, y)), fill=(20, 44, 84) if n % 2 else (216, 166, 62), width=round(0.028 * h))
    elif name == "gold":
        r = 0.3 * min(w, h)
        d.pieslice((w - 1.35 * r, -0.65 * r, w + 0.65 * r, 1.35 * r), 0, 360, fill=(255, 214, 74))      # a slice of lemon
        for a in np.arange(8) * math.pi / 4:
            d.line((w - 0.35 * r, 0.35 * r, w - 0.35 * r + 0.85 * r * math.cos(a), 0.35 * r + 0.85 * r * math.sin(a)), fill=(255, 244, 190), width=round(0.06 * r))
        d.rectangle((0, 0.9 * h, w, h), fill=(255, 214, 74))
    else:
        for y in (0.07, 0.89):
            d.rectangle((0, y * h, w, (y + 0.04) * h), fill=(248, 232, 200))
    middle = {1: [0.42], 2: [0.27, 0.51]}[len(lines)]
    for words, y in zip(lines, middle):
        text(words, y, 0.3 if len(lines) == 1 else 0.2, 0.84, ink, 0.045)
    text(small, 0.7, 0.075, 0.8, ink, 0.01)
    return im


def bottle(name):
    """Painted glass with a label around it."""
    spec = BOTTLES[name]
    outline = np.array(spec["outline"], float)
    neck = outline[-1, 1]
    top = neck + 16
    w, h = 1000, 900
    angle = ((np.arange(w) + 0.5) / w * 2 - 1) * np.pi       # 0 in the middle is the front
    y = (1 - (np.arange(h) + 0.5) / h) * top
    rng = np.random.default_rng(3)

    # glass: dark where it curves away, two bright streaks a side, a thick base and uneven walls
    facing = np.abs((angle + np.pi / 2) % np.pi - np.pi / 2)             # the same from the front and from behind
    streak = lambda at, wide, k: k * np.exp(-((angle - at + np.pi) % (2 * np.pi) - np.pi) ** 2 / wide ** 2)  # noqa: E731
    light = streak(-0.75, 0.09, 0.8) + streak(0.95, 0.05, 0.45) + streak(2.4, 0.09, 0.7) + streak(-2.2, 0.05, 0.4)
    wavy = np.asarray(Image.fromarray(rng.normal(0, 1, (9, 24)).astype(np.float32)).resize((w, h), Image.Resampling.BICUBIC))
    body = (0.62 + 0.38 * np.cos(facing) ** 0.7)[None] * (1 + 0.1 * wavy)
    body *= (1 - 0.35 * np.exp(-((y - 5) / 4) ** 2) + 0.25 * np.exp(-((y - 12) / 2) ** 2))[:, None]
    body *= (1 - 0.25 * np.exp(-((y - neck - 2) / 1.6) ** 2))[:, None]
    light = light[None] * np.clip(1 + 0.5 * wavy, 0, 1.5) * np.clip((y - 8) / 10, 0, 1)[:, None]
    glass = np.array(spec["glass"]) * body[..., None]
    wrap = glass + (np.array(spec["shine"]) - glass) * np.clip(light, 0, 0.95)[..., None]

    low, high, reach = spec["label"]
    turn = (angle + np.pi / 2) % np.pi - np.pi / 2                          # printed on the front and again on the back
    rows, across = (y > low) & (y < high), np.abs(turn) < math.radians(reach)
    half = int(across.sum()) // 2
    print_ = label(name, (2 * math.radians(reach) * outline[:, 0].max(), high - low)).resize((half, int(rows.sum())), Image.Resampling.LANCZOS)
    paper = np.asarray(print_, float) * (0.8 + 0.2 * np.cos(np.linspace(-1, 1, half) * math.radians(reach)))[None, :, None]
    u = ((turn / math.radians(reach) + 1) / 2 * half).astype(int).clip(0, half - 1)
    wrap[np.ix_(rows, across)] = paper[:, u[across]]

    atlas = Atlas(1024)
    to_image = lambda a: Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))  # noqa: E731
    atlas.add("wrap", to_image(wrap), 0, 0)
    fade = np.linspace(1, 0, 60)[:, None, None] ** 5        # bright lip, dark inside
    dark = np.array(spec["glass"]) * 0.35
    atlas.add("mouth", to_image(np.broadcast_to(dark * (1 - fade) + np.array(spec["shine"]) * 0.85 * fade, (60, 180, 3))), 10, 920)
    atlas.add("base", speckle((180, 60), tuple(int(c * 0.7) for c in spec["glass"]), 0.04, 2), 210, 920)
    finish = [(13.6, neck + 1.5), (13.6, neck + 5), (12.4, neck + 6.5), (12.4, top - 5), (13.2, top - 4), (13.2, top - 1), (12.4, top)]
    return atlas.save(name), {"outside": [*spec["outline"], *finish], "inside": [(12.4, top), (9.8, top), (9.2, top - 1), (9.2, top - 30)]}


def cup():
    """A red cup: moulded rings, brighter where it faces the light."""
    w, h = 1000, 600
    angle = ((np.arange(w) + 0.5) / w * 2 - 1) * np.pi
    t = 1 - (np.arange(h) + 0.5) / h
    shade = 0.82 + 0.18 * np.cos(2 * angle)[None] + 0.25 * np.exp(-((angle + 0.7) / 0.12) ** 2)[None] + 0.2 * np.exp(-((angle - 2.4) / 0.12) ** 2)[None]
    rings = sum(0.22 * np.exp(-((t - at) / 0.008) ** 2) - 0.25 * np.exp(-((t - at + 0.02) / 0.01) ** 2) for at in (0.22, 0.5, 0.74, 0.8, 0.86))
    wall = np.array((206, 20, 30)) * (shade * (1 + rings[:, None]))[..., None]
    atlas = Atlas(1024)
    atlas.add("wall", Image.fromarray(np.clip(wall, 0, 255).astype(np.uint8)), 0, 0)
    atlas.add("white", speckle((300, 200), (236, 236, 232), 0.006, 1), 10, 620)
    atlas.add("red", speckle((300, 200), (178, 12, 20), 0.02, 2), 330, 620)
    return atlas.save("cup"), {"top": 47.5, "bottom": 31.5, "height": 120}


def can():
    """A slim white can: a nutrition panel and some stripes."""
    from PIL import ImageDraw
    face = speckle((1000, 700), (226, 228, 230), 0.008, 1)
    d = ImageDraw.Draw(face)
    rng = np.random.default_rng(5)
    for x0 in (60, 560):
        d.rectangle((x0, 90, x0 + 210, 610), outline=(40, 40, 44), width=5)
        d.rectangle((x0 + 12, 106, x0 + 150, 128), fill=(30, 30, 34))
        for k in range(18):
            y = 150 + k * 25
            d.line((x0 + 12, y + 14, x0 + 198, y + 14), fill=(120, 120, 124), width=2)
            d.rectangle((x0 + 14, y, x0 + 14 + int(rng.uniform(60, 130)), y + 7), fill=(70, 70, 76))
            d.rectangle((x0 + 172, y, x0 + 194, y + 7), fill=(70, 70, 76))
        d.rectangle((x0 + 270, 60, x0 + 420, 120), fill=(168, 30, 36))
        d.rectangle((x0 + 270, 130, x0 + 420, 150), fill=(40, 70, 150))
        for k in range(9):
            d.rectangle((x0 + 270, 190 + k * 30, x0 + 270 + int(rng.uniform(90, 150)), 200 + k * 30), fill=(90, 90, 96))
    atlas = Atlas(1024)
    atlas.add("face", face, 0, 0)
    atlas.add("metal", speckle((300, 200), (186, 190, 194), 0.03, 2), 10, 720)
    atlas.add("dark", speckle((100, 100), (20, 20, 22), 0.05, 2), 330, 720)
    return atlas.save("can"), {"radius": 28.5, "height": 156}


def kraft(size, seed, marks=()):
    """Brown board: faint flutes and fibres. `marks` are torn strips of white tape, as polygons in 0..1."""
    from PIL import ImageDraw
    w, h = size
    rng = np.random.default_rng(seed)
    flutes = 1 + 0.018 * np.sin(np.arange(h) / 7 * 2 * np.pi)[:, None]
    blotch = np.asarray(Image.fromarray(rng.normal(0, 1, (6, 8)).astype(np.float32)).resize(size, Image.Resampling.BICUBIC))
    fibre = np.asarray(Image.fromarray(rng.normal(0, 1, (h, max(2, w // 12))).astype(np.float32)).resize(size, Image.Resampling.BICUBIC))
    im = Image.fromarray(np.clip(np.array((178, 138, 92)) * (flutes * (1 + 0.035 * blotch + 0.03 * fibre))[..., None], 0, 255).astype(np.uint8))
    for mark in marks:
        pts = np.array(mark, float) * size
        edge = [a + (b - a) * k / 8 + rng.normal(0, 0.006 * w, 2) for a, b in zip(pts, np.roll(pts, -1, 0)) for k in range(8)]
        ImageDraw.Draw(im).polygon([tuple(p) for p in edge], fill=(226, 224, 216))
    return im


def crumple(size, colour, shine, seed):
    """Creased paper or plastic: ridges of folded noise."""
    rng = np.random.default_rng(seed)
    a = np.zeros(size[::-1])
    for cells, k in ((5, 1), (11, 0.6), (23, 0.35)):
        n = np.asarray(Image.fromarray(rng.normal(0, 1, (cells, cells)).astype(np.float32)).resize(size, Image.Resampling.BICUBIC))
        a += k * (1 - 2 * np.abs(n).clip(0, 1))
    a = (a - a.min()) / (a.max() - a.min())
    return Image.fromarray(np.clip(np.array(colour) * (0.75 + 0.4 * a[..., None]) + np.array(shine) * (a[..., None] ** 9), 0, 255).astype(np.uint8))


def carton(kind):
    w, d, h = CARTONS[kind]
    atlas = Atlas(1024)
    if kind == "brown":
        atlas.add("front", kraft((480, 370), 1), 0, 0)
        atlas.add("side", kraft((480, 370), 2), 490, 0)
        atlas.add("ink", kraft((200, 200), 3), 0, 860)
    else:
        drink = {"light": "gold-light"}.get(kind, kind)
        for name, wide, x in (("front", w, 0), ("side", d, 512)):
            on_end = kind == "gold"                              # this one stands on its end, so the print runs downwards
            im = label(drink, (h, wide) if on_end else (wide, h), 4)
            k = min(500 / wide, 560 / h)
            atlas.add(name, (im.transpose(Image.Transpose.ROTATE_270) if on_end else im).resize((round(wide * k), round(h * k)), Image.Resampling.LANCZOS), x, 0)
        atlas.add("ink", speckle((200, 160), {"gold": (22, 104, 184), "light": (20, 44, 84), "green": (176, 214, 196)}[kind], 0.012, 3), 0, 860)
    atlas.add("inside", kraft((480, 200), 4, [[(0.14, 0.3), (0.2, 0.26), (0.36, 0.62), (0.31, 0.7)]] if kind == "brown" else []), 0, 580)
    atlas.add("flap", kraft((480, 230), 5, [[(0.08, 0.2), (0.1, 0.18), (0.22, 0.62), (0.2, 0.64)], [(0.17, 0.18), (0.19, 0.17), (0.27, 0.42), (0.26, 0.44)],
                                              [(0.72, 0.66), (0.86, 0.6), (0.8, 0.82), (0.77, 0.86)]] if kind == "brown" else []), 512, 580)
    atlas.add("edge", speckle((100, 100), (150, 112, 72), 0.12, 6), 210, 860)
    atlas.add("paper", crumple((160, 160), (170, 138, 100), (30, 26, 20), 7), 320, 860)
    atlas.add("bag", crumple((160, 160), (26, 27, 32), (190, 195, 205), 8), 490, 860)
    return atlas.save(f"box-{kind}"), {"size": [w, d, h]}


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    makers = {"guitar": guitar, "od11": od11, "whiteboard": whiteboard, "cup": cup, "can": can,
              **{k: lambda k=k: bottle(k) for k in BOTTLES}, **{f"box-{k}": lambda k=k: carton(k) for k in CARTONS}}
    path = os.path.join(OUT, "layout.json")
    layout = json.load(open(path)) if sys.argv[1:] and os.path.exists(path) else {}
    for name in sys.argv[1:] or makers:
        rects, shape = makers[name]()
        layout[name] = {"rects": rects, "shape": shape}
    json.dump(layout, open(path, "w"), indent=1)
