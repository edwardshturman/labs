"""Texture atlases for the modeled stand-ins, cut from the photos in assets/objects/.

    python3 scripts/standin_textures.py        (needs numpy and Pillow)

Pixel picks below are in the photos at half size, upright. Replace them if a photo is replaced.
Writes assets/source/standins/<id>.png and layout.json, which build_standins.py reads.
"""
import json
import os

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


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    layout = {}
    for name, make in (("guitar", guitar), ("od11", od11), ("whiteboard", whiteboard)):
        rects, shape = make()
        layout[name] = {"rects": rects, "shape": shape}
    json.dump(layout, open(os.path.join(OUT, "layout.json"), "w"), indent=1)
