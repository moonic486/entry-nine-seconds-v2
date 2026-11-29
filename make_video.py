#!/usr/bin/env python3
"""
"NINE SECONDS" — a 1080x1920 / 30 fps / 18 s vertical short for the make.fun
bounty "Nine seconds before the deadline".

Everything is drawn here, frame by frame, with Pillow and piped as raw RGB into
ffmpeg.  The official 9:16 transparent referral card is composited by ffmpeg over
the final 2.5 s and the referral code is typed into the card with drawtext, using
the geometry published at https://make.fun/press/llms.txt:

    CX=210 CY=1232 CW=5 CH=78 MID=1271 SIZE=62
    white drawbox over the caret: x=208 y=1230 w=9 h=82

Usage
    python3 make_video.py --render
    python3 make_video.py --preview 0.6,2.4,3.4,9.4,12.2,14.2

The clip opens on a countdown at 10.0 s, dives down a fictional leaderboard to
its very last slot, finds the new entry "NINE SECONDS" at #1,862 and then chases
that row all the way to #01 as the clock reaches 0.0.
"""

import argparse
import math
import os
import random
import subprocess
import sys
import time
import urllib.request
from collections import OrderedDict
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------- #
#  production constants
# --------------------------------------------------------------------------- #

W, H = 1080, 1920
FPS = 30
DUR = 18.0
NFRAMES = int(round(DUR * FPS))          # 540

CARD_LEN = 2.5
CARD_T = DUR - CARD_LEN                  # 15.5
REST = 1.433                             # card's field rests this long in
CODE = "akgb107m"
# 9:16 card geometry, straight from the press kit
CX, CY, CW, CH, MID, SIZE = 210, 1232, 5, 78, 1271, 62

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
BUILD = os.path.join(HERE, "build")
OUT = os.path.join(HERE, "video.mp4")

PRESS_ASSETS = {
    "card9x16.webm": "https://make.fun/press/referral-card/9x16/"
                     "makefun-card-9x16-transparent.webm",
    "JetBrainsMono-Bold.ttf": "https://raw.githubusercontent.com/JetBrains/"
                              "JetBrainsMono/master/fonts/ttf/JetBrainsMono-Bold.ttf",
    "Inter.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/inter/"
                 "Inter%5Bopsz,wght%5D.ttf",
}

# palette
INK = (10, 6, 14)
BG_TOP = (18, 8, 27)
BG_BOT = (5, 2, 9)
MAG = (196, 28, 131)
HOT = (255, 64, 170)
PINK = (255, 176, 216)
PUR = (118, 58, 226)
WHITE = (250, 247, 252)
DIM = (158, 143, 173)
DIM2 = (96, 82, 112)
GOLD = (255, 207, 94)
GREEN = (86, 240, 173)
RED = (255, 78, 96)
PANEL = (13, 7, 19, 238)
LINE = (255, 255, 255, 28)

# board geometry
BX, BY, BW, BH = 56, 392, 960, 1352      # clipped content layer on screen
FY = 1110                                 # focal row centre once settled
BOTTOM_Y = 1640                           # focal row centre at insertion
PITCH = 98

# --------------------------------------------------------------------------- #
#  assets
# --------------------------------------------------------------------------- #


def ensure_assets():
    """Fetch the press-kit card and the two fonts if the checkout lacks them."""
    os.makedirs(ASSETS, exist_ok=True)
    for name, url in PRESS_ASSETS.items():
        path = os.path.join(ASSETS, name)
        if not os.path.exists(path) or os.path.getsize(path) < 1024:
            print("fetching", url, flush=True)
            tmp = path + ".part"
            urllib.request.urlretrieve(url, tmp)
            os.replace(tmp, path)


ensure_assets()
os.makedirs(BUILD, exist_ok=True)

# --------------------------------------------------------------------------- #
#  fonts and text helpers
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=None)
def inter(size, weight=700, opsz=32):
    f = ImageFont.truetype(os.path.join(ASSETS, "Inter.ttf"), int(size))
    try:
        f.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return f


@lru_cache(maxsize=None)
def mono(size):
    return ImageFont.truetype(os.path.join(ASSETS, "JetBrainsMono-Bold.ttf"), int(size))


_LEN = {}


def tlen(font, s):
    key = (id(font), s)
    v = _LEN.get(key)
    if v is None:
        v = font.getlength(s)
        _LEN[key] = v
    return v


_TILES = OrderedDict()
_TILES_MAX = 3000


def _tile(s, font, fill, anchor):
    key = (s, id(font), font.size, fill, anchor)
    hit = _TILES.get(key)
    if hit is not None:
        _TILES.move_to_end(key)
        return hit
    bbox = font.getbbox(s, anchor=anchor)
    p = max(6, -bbox[0], -bbox[1]) + 4
    w = int(p + max(bbox[2], 0) + 8)
    h = int(p + max(bbox[3], 0) + 8)
    im = Image.new("RGBA", (max(8, w), max(8, h)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((p, p), s, font=font, fill=fill, anchor=anchor)
    hit = (im, p)
    _TILES[key] = hit
    if len(_TILES) > _TILES_MAX:
        _TILES.popitem(last=False)
    return hit


def T(d, xy, s, font, fill, anchor="ls"):
    """Cached text: render each string once, then paste its alpha tile."""
    s = str(s)
    if not s:
        return
    im, p = _tile(s, font, fill, anchor)
    d._image.paste(im, (int(round(xy[0] - p)), int(round(xy[1] - p))), im)


def tracked(d, xy, s, font, fill, tracking=0.0, anchor="ls"):
    """Draw mono/uppercase text with letter spacing (cached as one tile)."""
    widths = [tlen(font, c) for c in s]
    total = sum(widths) + tracking * max(0, len(s) - 1)
    x, y = xy
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    key = ("trk", s, id(font), font.size, fill, round(tracking, 2))
    hit = _TILES.get(key)
    if hit is not None:
        _TILES.move_to_end(key)
    else:
        p = 8
        im = Image.new("RGBA", (max(8, int(total) + p * 2 + 4),
                                int(font.size * 1.7) + p * 2), (0, 0, 0, 0))
        td = ImageDraw.Draw(im)
        cx = p
        for c, width in zip(s, widths):
            td.text((cx, p + font.size * 1.12), c, font=font, fill=fill, anchor="ls")
            cx += width + tracking
        hit = (im, p)
        _TILES[key] = hit
        if len(_TILES) > _TILES_MAX:
            _TILES.popitem(last=False)
    im, p = hit
    d._image.paste(im, (int(round(x - p)), int(round(y - p))), im)
    return total

def label(d, xy, s, color=DIM, size=17, tracking=2.8, anchor="ls"):
    return tracked(d, xy, s.upper(), mono(size), color, tracking, anchor)


def chip(d, x, y, s, fg=HOT, bg=(196, 28, 131, 42), size=16, pad=12, h=30,
         border=None, tracking=1.6, anchor="lt"):
    """Small rounded pill. (x, y) is the top-left, or the left-middle if anchor='lm'."""
    f = mono(size)
    tw = tlen(f, s.upper()) + tracking * max(0, len(s) - 1)
    if anchor == "lm":
        y -= h // 2
    box = (x, y, x + tw + pad * 2, y + h)
    d.rounded_rectangle(box, radius=h // 2, fill=bg,
                        outline=border, width=1)
    tracked(d, (x + pad, y + h / 2 + size * 0.36), s.upper(), f, fg,
            tracking, anchor="ls")
    return box[2]


# --------------------------------------------------------------------------- #
#  easing / maths
# --------------------------------------------------------------------------- #


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_out5(x):
    x = clamp(x)
    return 1 - (1 - x) ** 5


def ease_in(x):
    x = clamp(x)
    return x ** 3


def ease_in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out_back(x, s=1.70158):
    x = clamp(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def lerp(a, b, p):
    return a + (b - a) * p


def fmt_int(n):
    return f"{int(round(n)):,}"


def fmt_score(n):
    n = max(0, int(round(n)))
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n/1000:.0f}K"
    if n >= 1000:
        return f"{n/1000:.1f}K"
    return str(n)


def rank_text(r):
    r = max(1, int(round(r)))
    if r < 10:
        return f"#{r:02d}"
    if r >= 1000:
        return f"#{r:,}"
    return f"#{r}"


def score_for_rank(r):
    return 500_000.0 / max(1.0, float(r))


# --------------------------------------------------------------------------- #
#  cached glow sprites
# --------------------------------------------------------------------------- #

_SPRITES = OrderedDict()
_SPRITE_MAX = 90


def glow_sprite(s, font, color=WHITE, glow=HOT, radius=14, strength=0.75):
    key = (s, font.size, font.getname(), color, glow, radius, round(strength, 2))
    hit = _SPRITES.get(key)
    if hit is not None:
        _SPRITES.move_to_end(key)
        return hit
    bbox = font.getbbox(s, anchor="lt")
    w, h = int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])
    pad = int(radius * 2.6) + 6
    im = Image.new("RGBA", (max(1, w + pad * 2), max(1, h + pad * 2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    T(d, (pad, pad), s, font=font, fill=color + (255,), anchor="lt")
    alpha = im.getchannel("A")
    halo = Image.new("RGBA", im.size, glow + (0,))
    halo.putalpha(alpha.filter(ImageFilter.GaussianBlur(radius)).point(
        lambda v: int(v * strength)))
    out = Image.alpha_composite(halo, im)
    _SPRITES[key] = out
    if len(_SPRITES) > _SPRITE_MAX:
        _SPRITES.popitem(last=False)
    return out


def paste_center(img, spr, xy, scale=1.0, alpha=1.0):
    x, y = xy
    if scale <= 0.02 or alpha <= 0.01:
        return
    im = spr
    if abs(scale - 1.0) > 0.002:
        im = im.resize((max(1, int(im.width * scale)),
                        max(1, int(im.height * scale))), Image.BILINEAR)
    if alpha < 1.0:
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    img.paste(im, (int(round(x - im.width / 2)), int(round(y - im.height / 2))), im)


# --------------------------------------------------------------------------- #
#  static background
# --------------------------------------------------------------------------- #


def build_background():
    col = Image.new("RGB", (1, H))
    px = col.load()
    for y in range(H):
        f = y / (H - 1)
        px[0, y] = tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * f) for i in range(3))
    bg = col.resize((W, H), Image.BILINEAR)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx, cy, r, c, a in (
        (540, 620, 740, MAG, 78),
        (930, 250, 470, PUR, 62),
        (110, 1380, 600, MAG, 38),
        (600, 1800, 500, PUR, 34),
    ):
        gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c + (a,))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    bg = Image.alpha_composite(bg.convert("RGBA"), glow).convert("RGB")

    # a faint fixed grid
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for x in range(0, W + 1, 54):
        gd.line((x, 0, x, H), fill=(255, 255, 255, 7))
    for y in range(0, H + 1, 54):
        gd.line((0, y, W, y), fill=(255, 255, 255, 7))
    bg = Image.alpha_composite(bg.convert("RGBA"), grid).convert("RGB")

    # dust
    rnd = random.Random(41)
    dust = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dust)
    for _ in range(190):
        x, y = rnd.randrange(W), rnd.randrange(H)
        r = rnd.choice((1, 1, 1, 2))
        a = rnd.randrange(10, 50)
        dd.ellipse((x, y, x + r, y + r), fill=(255, 205, 235, a))
    bg = Image.alpha_composite(bg.convert("RGBA"), dust).convert("RGB")

    # scanlines
    scan = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scan)
    for y in range(0, H, 4):
        sd.line((0, y, W, y), fill=(0, 0, 0, 16))
    bg = Image.alpha_composite(bg.convert("RGBA"), scan).convert("RGB")

    # vignette
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse((-340, -260, W + 340, H + 260), fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(140))
    dark = Image.new("RGBA", (W, H), (2, 1, 4, 255))
    dark.putalpha(vig.point(lambda v: int((255 - v) * 0.80)))
    bg = Image.alpha_composite(bg.convert("RGBA"), dark).convert("RGB")
    return bg


BG = build_background()

# a few reusable sprites
TITLE_FONT = inter(210, 850)
HERO_NUM_FONT = mono(320)
CLOCK_FONT = mono(190)
LOCK_FONT = inter(132, 900)

# --------------------------------------------------------------------------- #
#  particles / speed lines
# --------------------------------------------------------------------------- #

_rnd = random.Random(20261129)
PARTS = []
for _ in range(120):
    PARTS.append((
        _rnd.uniform(0, W), _rnd.uniform(0, H),
        _rnd.uniform(-22, 22), _rnd.uniform(-60, -14),
        _rnd.choice((1, 1, 2, 2, 3)), _rnd.uniform(0, math.tau),
        _rnd.uniform(0.4, 1.0),
    ))

STREAKS = []
for i in range(34):
    STREAKS.append((
        _rnd.uniform(-40, W), _rnd.uniform(10, 210),
        _rnd.choice((MAG, HOT, WHITE, PINK)),
        _rnd.uniform(0, 1200), _rnd.uniform(0.55, 1.6),
    ))


@lru_cache(maxsize=1)
def pool_sprite():
    r = 540
    im = Image.new("RGBA", (r * 2, r * 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, r * 2 - 1, r * 2 - 1),
                               fill=(196, 28, 131, 30))
    return im.filter(ImageFilter.GaussianBlur(96))


def mix(c, a, base=(12, 6, 18)):
    """Flatten an alpha colour onto the dark ground so we can draw on RGB."""
    a = clamp(a)
    return tuple(int(base[i] + (c[i] - base[i]) * a) for i in range(3))


def draw_particles(img, t, intensity=1.0, dy=0.0):
    if intensity <= 0.02:
        return
    d = ImageDraw.Draw(img)
    for x, y, vx, vy, r, ph, s in PARTS:
        yy = (y + vy * t + dy) % H
        xx = (x + vx * t + math.sin(t * 0.8 + ph) * 14) % W
        a = (28 + 60 * (0.5 + 0.5 * math.sin(t * 2.1 + ph))) * intensity * s / 255.0
        d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=mix(PINK, a))


def draw_streaks(img, t, speed=0.0):
    """Horizontal speed lines; `speed` is extra energy."""
    d = ImageDraw.Draw(img)
    energy = clamp(speed / 900.0)
    for x, y0, c, phase, k in STREAKS:
        y = (y0 + t * (160 + 900 * k) * (0.4 + energy)) % (H + 80) - 40
        ln = 60 + 420 * k * (0.4 + energy) * 1.4
        a = (14 + 60 * energy) * k / 255.0
        d.line((x, y, x + ln, y), fill=mix(c, a), width=1 + int(k * 2))


# --------------------------------------------------------------------------- #
#  story: rank curve and clock
# --------------------------------------------------------------------------- #

RANK_KEYS = [
    (0.0, 1862.0), (3.05, 1862.0), (4.15, 1862.0),
    (5.30, 842.0), (5.70, 842.0),
    (6.65, 237.0), (7.00, 237.0),
    (7.95, 50.0), (8.25, 50.0),
    (8.95, 5.0), (10.55, 5.0),
    (11.55, 1.0), (18.0, 1.0),
]
MILESTONES = [(5.30, 842), (6.65, 237), (7.95, 50), (9.05, 5), (11.55, 1)]


def rank_at(t):
    if t <= RANK_KEYS[0][0]:
        return RANK_KEYS[0][1]
    for (t0, v0), (t1, v1) in zip(RANK_KEYS, RANK_KEYS[1:]):
        if t <= t1:
            if v1 == v0:
                return v0
            return lerp(v0, v1, smooth((t - t0) / (t1 - t0)))
    return RANK_KEYS[-1][1]


def rank_velocity(t):
    h = 1.0 / 60.0
    return (rank_at(t + h) - rank_at(t - h)) / (2 * h)


def clock_at(t):
    if t < 2.0:
        return 10.0
    return max(0.0, 12.0 - t)


def dive_pos(t):
    """Return (virtual rank, screen anchor) for the 2.0-3.05 s camera dive."""
    if t <= 2.42:
        return 1.0, 500.0
    p = ease_in_out((t - 2.42) / 0.63)
    return 1.0 + 1861.0 * p, 500.0 + 1140.0 * p


def focal_y(t):
    if t < 3.05:
        return BOTTOM_Y
    if t < 4.08:
        return BOTTOM_Y
    if t < 4.58:
        return BOTTOM_Y - (BOTTOM_Y - FY) * ease_in_out((t - 4.08) / 0.50)
    r = rank_at(t)
    if r < 5.0:
        # the camera can't scroll above the top: #01 settles at 718
        return FY - (5.0 - r) * PITCH
    return FY


# --------------------------------------------------------------------------- #
#  filler roster
# --------------------------------------------------------------------------- #

NAMES = [
    "ghostbyte", "pixelpilot", "vaporlane", "midnightco", "lofideadline",
    "syntaxghost", "noirradio", "glitchkit", "sablewave", "kitewire",
    "rendermint", "voidpress", "northstar", "aurora", "paperplane",
    "tinysignal", "monoform", "afterhours", "softstatic", "neonpocket",
    "cloudlake", "handshake", "terminal", "lowpoly", "nightshift",
    "cyanide", "wavelength", "dustbunny", "frameone", "slowburn",
    "hotglue", "deadpixel", "orbitkid", "quietstorm", "stereo",
    "blankspace", "coldbrew", "moonunit", "funeral", "typeface",
    "secondwind", "offgrid", "ghostnote", "brightside", "lastcall",
]
AV_COLORS = [
    (196, 28, 131), (118, 58, 226), (32, 146, 168), (206, 94, 44),
    (74, 122, 232), (176, 54, 92), (48, 156, 116), (142, 82, 200),
    (208, 150, 48), (66, 96, 138),
]


def row_data(r):
    i = (int(r) * 17) % len(NAMES)
    name = NAMES[i]
    handle = "@" + name.replace("_", "")[:11]
    color = AV_COLORS[i % len(AV_COLORS)]
    initials = name[:2].upper()
    return name, handle, color, initials


def avatar(d, x, y, size, initials, color, alpha=255):
    d.rounded_rectangle((x, y, x + size, y + size), radius=int(size * 0.30),
                        fill=color + (alpha,))
    d.rounded_rectangle((x + 2, y + 2, x + size - 2, y + size - 2),
                        radius=int(size * 0.27), outline=(255, 255, 255, int(alpha * 0.20)),
                        width=1)
    T(d, (x + size / 2, y + size / 2 + 1), initials,
           font=inter(int(size * 0.36), 800), fill=(255, 255, 255, alpha), anchor="mm")


# --------------------------------------------------------------------------- #
#  leaderboard rows
# --------------------------------------------------------------------------- #


def draw_filler(layer, r, y, alpha=1.0, speed=0.0):
    if r < 1:
        return
    cy = y
    if cy + 48 < 0 or cy - 48 > BH:
        return
    d = ImageDraw.Draw(layer)
    a = alpha
    name, handle, color, initials = row_data(r)
    top = int(round(cy - 39))
    box = (6, top, BW - 6, top + 78)
    base = (255, 255, 255, 5 if r % 2 else 8)
    d.rounded_rectangle(box, radius=14, fill=(18, 10, 26, int(120 * a)))
    d.line((14, top + 1, BW - 14, top + 1), fill=base[:3] + (int(base[3] * 30 * a),), width=1)

    col = (208, 195, 219) if r > 10 else (235, 222, 244)
    rcol = DIM
    if r == 1:
        rcol = GOLD
    elif r <= 5:
        rcol = HOT
    tracked(d, (30, cy + 10), rank_text(r), mono(28), rcol + (int(235 * a),), 0.4)
    avatar(d, 168, int(cy - 22), 44, initials, color, int(210 * a))
    T(d, (228, cy - 2), name, font=inter(27, 650), fill=col + (int(235 * a),), anchor="ls")
    T(d, (228, cy + 24), handle, font=mono(14), fill=DIM2 + (int(210 * a),), anchor="ls")
    T(d, (BW - 30, cy - 1), fmt_score(score_for_rank(r)), font=mono(25),
           fill=(228, 216, 238, int(230 * a)), anchor="rs")
    T(d, (BW - 30, cy + 24), "PTS", font=mono(12), fill=DIM2 + (int(200 * a),),
           anchor="rs", )


def draw_focal(row, t, rank, s, age):
    """Draw the chased entry on its own strip (row is BW x 220, centre y=110)."""
    d = ImageDraw.Draw(row)
    cy = 110
    name, handle, color, initials = "NINE SECONDS", "@caski", MAG, "9S"
    pulse = 0.5 + 0.5 * math.sin(t * 5.2)
    hot = rank <= 50
    border = (255, 105, 190, 255) if hot else (255, 255, 255, 90)

    # fake bloom: several rounded outlines
    for wdt, al in ((16, 10), (9, 18), (4, 34)):
        d.rounded_rectangle((8, cy - 60, BW - 8, cy + 60), radius=22,
                            outline=MAG + (int(al * (0.7 + 0.3 * pulse)),), width=wdt)
    d.rounded_rectangle((8, cy - 60, BW - 8, cy + 60), radius=22,
                        fill=(27, 11, 36, 248), outline=border, width=2)
    # magenta spine + inner top light
    d.rounded_rectangle((8, cy - 60, 18, cy + 60), radius=5, fill=MAG + (255,))
    d.line((28, cy - 59, BW - 26, cy - 59), fill=(255, 160, 215, 45), width=1)

    # rank block
    tracked(d, (30, cy + 14), rank_text(rank), mono(48), WHITE, 0.2)

    avatar(d, 214, cy - 36, 72, initials, MAG, 255)
    T(d, (214 + 36, cy + 2), "9", font=inter(30, 900), fill=WHITE, anchor="mm")

    T(d, (306, cy - 7), name, font=inter(39, 850), fill=WHITE, anchor="ls")
    sub = f"{handle}  ·  IN AT 9.0s"
    T(d, (307, cy + 30), sub, font=mono(15), fill=(215, 176, 205), anchor="ls")

    sc = fmt_score(score_for_rank(rank))
    T(d, (BW - 34, cy - 4), sc, font=mono(38), fill=WHITE, anchor="rs")
    T(d, (BW - 34, cy + 30), "PTS", font=mono(12), fill=DIM, anchor="rs")

    # state badge
    if rank <= 1:
        txt, bg = "CHAMPION", (255, 207, 94, 180)
    elif rank <= 5:
        txt, bg = "TOP 05", (255, 64, 170, 165)
    elif rank <= 50:
        txt, bg = "TOP 50", (255, 64, 170, 135)
    else:
        txt, bg = "NEW", (255, 64, 170, 160)
    chip(d, BW - 262, cy - 54, txt, fg=(255, 225, 240), bg=bg, size=13, pad=10, h=24)

    # insertion pop
    if age < 0.35:
        p = age / 0.35
        for k in range(3):
            rr = int(60 + 260 * p + k * 20)
            d.ellipse((BW // 2 - rr, cy - rr, BW // 2 + rr, cy + rr),
                      outline=HOT + (int(70 * (1 - p)),), width=2)


@lru_cache(maxsize=1)
def ghost_rows():
    """A handful of pre-rendered blurred rows for the warp field."""
    out = []
    for i in range(14):
        im = Image.new("RGBA", (BW, 56), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        r = 1070 + i * 37
        name, handle, color, initials = row_data(r)
        d.rounded_rectangle((4, 2, BW - 4, 54), radius=12,
                            fill=(255, 255, 255, 14), outline=(255, 120, 195, 34), width=1)
        d.rounded_rectangle((150, 12, 182, 44), radius=8, fill=color + (120,))
        d.text((166, 28), initials, font=inter(12, 800), fill=(255, 255, 255, 150), anchor="mm")
        d.text((196, 34), name, font=inter(22, 650), fill=(238, 228, 245, 175), anchor="ls")
        out.append(im.filter(ImageFilter.GaussianBlur(1.4)))
    return out


def draw_warp(layer, t, speed, cam_rank=None, anchor=0):
    """At chase speed the other rows become a fast, smeared wall of rows."""
    e = clamp((speed - 60) / 140)
    if e <= 0.01:
        return
    d = ImageDraw.Draw(layer)
    for i in range(34):
        k = ((i * 37) % 100) / 100.0
        y = int((i * 71 + t * (300 + 520 * k)) % (BH + 160)) - 80
        x0 = int((i * 151) % 520)
        ln = int(120 + 700 * ((i * 53) % 100) / 100.0)
        c = (HOT, WHITE, MAG, PINK)[i % 4]
        a = int((18 + 62 * e) * (0.35 + 0.65 * k))
        d.line((x0, y, min(BW - 4, x0 + ln), y), fill=c + (a,),
               width=2 if i % 3 else 5)
    rows = ghost_rows()
    for i, im in enumerate(rows):
        y = int((i * 98 + t * 650) % (14 * 98)) - 80
        layer.alpha_composite(im, (0, y))
        slot = round((y + 28 - anchor) / PITCH)
        r = int(clamp(round(cam_rank) + slot, 1, 1862))
        tracked(d, (22, y + 36), rank_text(r), mono(24),
                (255, 215, 240, 200), 0.4)
        T(d, (BW - 20, y + 34), fmt_score(score_for_rank(r)), font=mono(20),
          fill=(245, 235, 250, 165), anchor="rs")


# --------------------------------------------------------------------------- #
#  HUD
# --------------------------------------------------------------------------- #


def draw_top(img, t, rank, clock):
    d = ImageDraw.Draw(img)
    # brand + bounty
    label(d, (56, 94), "MAKE.FUN  ·  BOUNTY 2026.11.29", color=HOT, size=16, tracking=3.2)
    T(d, (54, 156), "DEADLINE BOARD", font=inter(58, 880), fill=WHITE, anchor="ls")
    T(d, (56, 198), "1,862 ENTRIES  ·  $100 POOL  ·  50 PAID PLACES",
           font=mono(18), fill=DIM, anchor="ls")

    # countdown
    bx0, by0, bx1, by1 = 774, 70, 1008, 206
    urgent = clock <= 3.05
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=18, fill=(12, 5, 18, 235),
                        outline=mix(HOT if urgent else MAG, 190/255 if urgent else 90/255), width=2)
    label(d, (bx0 + 20, by0 + 34), "TIME LEFT", color=DIM, size=12, tracking=2.2)
    col = RED if clock <= 1.0 else (HOT if urgent else WHITE)
    s = f"{clock:.1f}"
    T(d, (bx0 + 20, by1 - 22), s, font=mono(54), fill=col, anchor="ls")
    T(d, (bx1 - 22, by1 - 24), "SEC", font=mono(13), fill=DIM, anchor="rs")
    if urgent:
        d.rectangle((bx0, by1 - 4, bx0 + (bx1 - bx0) * (1 - clock / 3.05), by1), fill=RED)

    # progress rail: log scale from 1,862 to #01
    px0, px1, py = 56, 1016, 248
    d.rounded_rectangle((px0, py - 3, px1, py + 3), radius=3, fill=mix(WHITE, 22/255))
    for value in (1862, 1000, 500, 100, 50, 10, 1):
        p = (math.log(1862) - math.log(value)) / (math.log(1862) - math.log(1))
        x = px0 + p * (px1 - px0)
        d.line((x, py - 7, x, py + 7), fill=mix(WHITE, 55/255), width=1)
        T(d, (x, py + 25), f"#{value:,}" if value >= 1000 else f"#{value:02d}" if value < 10 else f"#{value}",
               font=mono(10), fill=DIM2, anchor="ms")
    r = clamp(rank, 1, 1862)
    p = (math.log(1862) - math.log(r)) / (math.log(1862) - math.log(1))
    x = px0 + p * (px1 - px0)
    d.line((px0, py, x, py), fill=MAG, width=6)
    d.ellipse((x - 8, py - 8, x + 8, py + 8), fill=HOT)
    d.ellipse((x - 3, py - 3, x + 3, py + 3), fill=WHITE)


@lru_cache(maxsize=1)
def panel_sprite():
    """The static board chrome, drawn once."""
    pw, ph = 984, 1464
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox, oy = -48, -292
    d.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=28, fill=PANEL,
                        outline=(255, 255, 255, 26), width=1)
    d.line((24, 1, pw - 24, 1), fill=(255, 120, 195, 60), width=1)
    d.text((24, 30), "LIVE LEADERBOARD", font=inter(26, 800), fill=WHITE, anchor="ls")
    d.text((pw - 24, 30), "UPDATED 0.1s AGO", font=mono(13), fill=DIM, anchor="rs")
    d.ellipse((pw - 136, 19, pw - 126, 29), fill=GREEN)
    for xy, txt, anc in (((24, 80), "RANK", "ls"), ((188, 80), "BUILDER", "ls"),
                         ((pw - 24, 80), "SCORE", "rs")):
        tracked(d, xy, txt, mono(12), DIM2, 2.0, anchor=anc)
    d.line((16, 96, pw - 16, 96), fill=(255, 255, 255, 20), width=1)
    return im


def draw_panel(img):
    spr = panel_sprite()
    img.paste(spr, (48, 292), spr)


def draw_prize(img, t):
    """$100 / 50 spots panel, 2.0-3.0 s."""
    if t < 2.0 or t > 3.05:
        return
    pin = smooth((t - 2.0) / 0.26)
    pout = smooth((t - 2.46) / 0.24)
    if pout > 0.99:
        return
    e = ease_out_back(pin)
    drop = (1 - e) * 120 - pout * 300
    alpha = 1.0

    pw, ph = 968, 560
    lay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=34, fill=(21, 6, 27, 255),
                        outline=(255, 120, 195, 170), width=2)
    d.rounded_rectangle((0, 0, 8, ph - 1), radius=4, fill=MAG + (255,))
    # right-hand magenta bloom, flattened to opaque before pasting
    bloom = mix(MAG, 0.16, base=(21, 6, 27))
    d.ellipse((pw - 360, -80, pw + 100, ph - 40), fill=bloom)
    d.rounded_rectangle((0, 0, pw - 1, ph - 1), radius=34,
                        outline=(255, 120, 195, 170), width=2)
    label(d, (42, 62), "THE PRIZE", color=HOT, size=16, tracking=4.0)
    T(d, (34, 268), "$100", font=inter(190, 900), fill=WHITE, anchor="ls")
    T(d, (42, 310), "USDC PRIZE POOL", font=mono(18), fill=DIM, anchor="ls")
    d.line((42, 366, pw - 42, 366), fill=(255, 255, 255, 42), width=1)
    T(d, (42, 466), "50", font=inter(120, 900), fill=HOT, anchor="ls")
    T(d, (212, 464), "SPOTS", font=inter(52, 800), fill=WHITE, anchor="ls")
    T(d, (42, 526), "PAID PLACES  ·  ONE BOARD  ·  NINE SECONDS",
      font=mono(15), fill=DIM, anchor="ls")
    chip(d, pw - 250, 50, "LIVE", fg=(255, 235, 245), bg=(255, 64, 170, 90),
         size=14, pad=12, h=28)
    if alpha < 1:
        lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
    img.paste(lay, (56, int(330 + drop)), lay)


def draw_bottom(img, t):
    d = ImageDraw.Draw(img)
    T(d, (56, 1802), "MAKE.FUN  ·  POST-X-NINE-SECONDS-BEFORE-THE-20261129-0600",
           font=mono(12), fill=DIM2, anchor="ls")
    T(d, (1024, 1802), "A FICTIONAL LEADERBOARD", font=mono(12), fill=DIM2, anchor="rs")


def draw_milestone_rings(img, t):
    for tm, value in MILESTONES:
        if value <= 1:
            continue
        dt = t - tm
        if 0 <= dt < 0.55:
            e = dt / 0.55
            dd = ImageDraw.Draw(img)
            for k in range(3):
                r = int(120 + 460 * ease_out(e) + k * 40)
                a = (80 * (1 - e) / (k + 1)) / 255.0
                dd.ellipse((540 - r, 1110 - r * 0.55, 540 + r, 1110 + r * 0.55),
                           outline=mix(HOT, a, base=(24, 10, 32)), width=3)


def draw_milestone_text(img, t):
    for tm, value in MILESTONES:
        if value <= 1:
            continue
        dt = t - tm
        if 0 <= dt < 0.55:
            e = dt / 0.55
            d = ImageDraw.Draw(img)
            s = f"{value:,}" if value >= 1000 else f"{value:02d}" if value < 10 else str(value)
            T(d, (540, 880 - 26 * e), f"#{s}", font=mono(58),
              fill=(255, 220, 240, int(230 * (1 - e))), anchor="mm")


# --------------------------------------------------------------------------- #
#  scenes
# --------------------------------------------------------------------------- #


def open_scene(img, t):
    draw_streaks(img, t, 420 + 220 * math.sin(t * 2))
    draw_particles(img, t, 1.0)
    d = ImageDraw.Draw(img)

    # centred magenta pool (blurred once, pasted)
    pool = pool_sprite()
    img.paste(pool, (int(540 - pool.width / 2), int(940 - pool.height / 2)), pool)

    # top line
    a = smooth((t - 0.10) / 0.35)
    label(d, (540, 342), "MAKE.FUN  ·  BOUNTY 2026.11.29", color=HOT,
          size=17, tracking=6.0, anchor="ms")

    # title crash
    p = smooth((t - 0.28) / 0.45)
    if p > 0:
        e = ease_out5(p)
        nx = 540 - 360 * (1 - e)
        ny = 560
        T(d, (nx, ny), "NINE", font=inter(250, 900), fill=WHITE, anchor="ms")
        sx = 540 + 300 * (1 - e)
        T(d, (sx, 782), "SECONDS", font=inter(196, 900), fill=WHITE, anchor="ms")
        # underline sweep
        if p > 0.55:
            q = smooth((p - 0.55) / 0.45)
            d.line((160, 830, 160 + 760 * q, 830), fill=HOT, width=5)

    # countdown slam
    q = smooth((t - 0.12) / 0.34)
    if q > 0:
        e = ease_out_back(q, 2.2)
        spr = glow_sprite("10.0", HERO_NUM_FONT, color=WHITE, glow=HOT, radius=44, strength=0.9)
        paste_center(img, spr, (540, 1120), scale=1.0 + 1.6 * (1 - e), alpha=min(1, q * 2.5))
        d = ImageDraw.Draw(img)
        label(d, (540, 1284), "SECONDS TO THE DEADLINE", color=(255, 200, 228),
              size=18, tracking=5.0, anchor="ms")
        if t > 0.75:
            T(d, (540, 1388), "$100 POOL   ·   50 SPOTS   ·   1,862 ENTRIES",
                   font=mono(17), fill=DIM, anchor="mm")

    # little corner ticks
    d.line((56, 88, 150, 88), fill=(255, 255, 255, 90), width=2)
    d.line((56, 88, 56, 170), fill=(255, 255, 255, 90), width=2)
    d.line((1024, 1832, 930, 1832), fill=(255, 255, 255, 90), width=2)
    d.line((1024, 1832, 1024, 1750), fill=(255, 255, 255, 90), width=2)


def draw_summit(img, t, rank):
    """The top of the board, shown once only a handful of rows remain above."""
    if t < 8.6 or t >= 12.0 or rank > 9:
        return
    d = ImageDraw.Draw(img)
    n = max(1, int(round(rank)))
    label(d, (540, 440), "THE SUMMIT", color=HOT, size=15, tracking=6.0, anchor="ms")
    d.line((150, 440, 400, 440), fill=mix(HOT, 0.35, base=(24, 10, 32)), width=1)
    d.line((680, 440, 930, 440), fill=mix(HOT, 0.35, base=(24, 10, 32)), width=1)
    spr = glow_sprite(f"TOP {n:02d}", inter(104, 900), color=WHITE, glow=MAG,
                      radius=12, strength=0.55)
    paste_center(img, spr, (540, 545))
    label(d, (540, 632), "1,862 ENTRIES  ·  50 PAID SPOTS  ·  0.0s TO LOCK",
          color=DIM, size=13, tracking=3.2, anchor="ms")
    d.line((190, 674, 890, 674), fill=mix(HOT, 0.30, base=(24, 10, 32)), width=1)


@lru_cache(maxsize=1)
def lock_sprite():
    lay = Image.new("RGBA", (780, 180), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rounded_rectangle((8, 8, 771, 171), radius=18,
                         fill=MAG + (235,), outline=WHITE, width=4)
    ld.text((390, 74), "LOCKED", font=inter(86, 900), fill=WHITE, anchor="mm")
    ld.text((390, 136), "0.0s  ·  #01  ·  FINAL", font=mono(19),
            fill=(255, 235, 246), anchor="mm")
    return lay.rotate(-5, expand=True, resample=Image.BICUBIC)


def board_scene(img, t):
    rank = rank_at(t)
    clock = clock_at(t)
    vel = 1600.0 if 2.45 <= t < 3.05 else abs(rank_velocity(t))
    d0 = ImageDraw.Draw(img)

    # subtle energy behind the panel
    draw_streaks(img, t, vel * 1.1 if t > 3 else 0)

    draw_panel(img)
    layer = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))

    focal_visible = t >= 3.05
    if focal_visible:
        fy = focal_y(t)
        anchor, cam_rank = fy - BY, rank
    else:
        cam_rank, anchor = dive_pos(t)
        anchor -= BY

    # neighbours
    base = int(math.floor(cam_rank))
    fade = 1.0 - clamp((vel - 60) / 150.0)
    if fade > 0.02:
        for r in range(base - 13, base + 14):
            if r < 1 or r > 1862:
                continue
            if focal_visible and r == int(round(rank)):
                continue
            y = anchor + (r - cam_rank) * PITCH
            if y < -60 or y > BH + 60:
                continue
            draw_filler(layer, r, y, alpha=fade, speed=vel)

    draw_warp(layer, t, vel, cam_rank, anchor)

    if focal_visible:
        age = t - 3.05
        strip = Image.new("RGBA", (BW, 220), (0, 0, 0, 0))
        draw_focal(strip, t, rank, vel, age)
        fy = focal_y(t)
        ybase = fy - 392 - 110
        # after-images: outline ghosts and streaks, never duplicate text
        ghost = clamp((vel - 20) / 180.0)
        if ghost > 0.03:
            dd = ImageDraw.Draw(layer)
            for k, off in enumerate((-96, -76, 76, 96)):
                al = int(34 * ghost * (1 - abs(off) / 130))
                dd.rounded_rectangle((8, ybase + 110 + off - 60,
                                      BW - 8, ybase + 110 + off + 60),
                                     radius=22, outline=HOT + (al,), width=2)
            for k in range(2):
                yy = int(ybase + 110 + (-66 if k == 0 else 66))
                dd.line((10, yy, BW - 10, yy), fill=HOT + (int(22 * ghost),), width=2)
        layer.alpha_composite(strip, (0, int(ybase)))


    draw_milestone_rings(img, t)
    if 3.05 <= t < 3.55:
        e = (t - 3.05) / 0.5
        od = ImageDraw.Draw(img)
        for k in range(4):
            r = int(120 + 700 * ease_out(e) + k * 30)
            a = max(0.0, (120 - k * 20) * (1 - e)) / 255.0
            od.ellipse((540 - r, 1640 - r * 0.35, 540 + r, 1640 + r * 0.35),
                       outline=mix(HOT, a, base=(28, 12, 36)), width=4)
    img.paste(layer, (BX, BY), layer)

    draw_top(img, t, cam_rank, clock)
    draw_prize(img, t)
    draw_summit(img, t, cam_rank)
    draw_milestone_text(img, t)

    draw_bottom(img, t)

    # lock stamp
    if 12.0 <= t < 12.45:
        q = smooth((t - 12.0) / 0.16)
        fade = 1.0 - smooth((t - 12.24) / 0.20)
        if q > 0 and fade > 0.01:
            spr = lock_sprite()
            im = spr
            if q < 0.999:
                s = 0.75 + 0.25 * ease_out_back(q)
                im = spr.resize((max(1, int(spr.width * s)), max(1, int(spr.height * s))),
                                Image.BILINEAR)
                al = min(1.0, q * 3) * fade
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v, a=al: int(v * a)))
            elif fade < 0.999:
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v, a=fade: int(v * a)))
            img.paste(im, (int(540 - im.width / 2), int(520 - im.height / 2)), im)


def outro_scene(img, t):
    """Dark result card over the frozen locked board, 12.55-15.5 s."""
    dark = clamp((t - 12.55) / 0.24)
    ov = Image.new("RGB", (W, H), (7, 2, 11))
    if dark >= 0.999:
        img.paste(ov, (0, 0))
    else:
        img.paste(Image.blend(img, ov, dark), (0, 0))

    a = smooth((t - 12.92) / 0.45)
    if a <= 0.01:
        return
    d = ImageDraw.Draw(img)

    # faint oversized ring
    rr = 520 + 12 * math.sin(t * 1.8)
    d.ellipse((540 - rr, 780 - rr, 540 + rr, 780 + rr),
              outline=mix(MAG, 0.34 * a, base=(7, 2, 11)), width=2)
    d.ellipse((540 - rr * 0.72, 780 - rr * 0.72, 540 + rr * 0.72, 780 + rr * 0.72),
              outline=mix(MAG, 0.22 * a, base=(7, 2, 11)), width=1)

    label(d, (540, 356), "FINAL RESULT  ·  LOCKED AT 0.0", color=HOT,
          size=17, tracking=5.5, anchor="ms")
    label(d, (540, 404), "FINAL RANK  #01  ·  1,862 ENTRIES", color=(255, 200, 230),
          size=15, tracking=3.4, anchor="ms")

    # giant 0.0
    p = smooth((t - 12.98) / 0.40)
    e = ease_out_back(p, 1.4)
    spr = glow_sprite("0.0", HERO_NUM_FONT, color=WHITE, glow=HOT, radius=40, strength=0.9)
    paste_center(img, spr, (520, 700), scale=0.86 + 0.14 * e, alpha=min(1, p * 3) * a)
    d = ImageDraw.Draw(img)
    T(d, (828, 738), "s", font=inter(70, 800), fill=HOT, anchor="ms")

    # name
    q = smooth((t - 13.20) / 0.38)
    if q > 0:
        T(d, (540, 968 + 24 * (1 - q)), "NINE SECONDS", font=inter(78, 880),
               fill=WHITE, anchor="ms")
        d.line((300, 1012, 780, 1012), fill=(255, 110, 190, int(150 * q)), width=2)
        label(d, (540, 1064), "LOCKED AT THE DEADLINE", color=(255, 196, 226),
              size=19, tracking=5.0, anchor="ms")

    # stats
    s = smooth((t - 13.42) / 0.36)
    if s > 0:
        cols = (("1,862", "ENTRIES"), ("50", "PAID SPOTS"), ("$100", "PRIZE POOL"))
        xs = (232, 540, 848)
        for (big, small), x in zip(cols, xs):
            T(d, (x, 1204), big, font=inter(54, 850), fill=WHITE, anchor="ms")
            label(d, (x, 1248), small, color=DIM, size=13, tracking=3.2, anchor="ms")
        for x in (386, 694):
            d.line((x, 1170, x, 1250), fill=mix(WHITE, 34/255, base=(7,2,11)), width=1)

    # footer
    if s > 0.5:
        label(d, (540, 1782), "MAKE.FUN  ·  NINE SECONDS BEFORE THE DEADLINE",
              color=DIM2, size=12, tracking=3.0, anchor="ms")


# --------------------------------------------------------------------------- #
#  frame assembly
# --------------------------------------------------------------------------- #


def lock_shake(t):
    if not (11.98 <= t < 12.62):
        return 0.0, 0.0
    dt = t - 11.98
    amp = 17 * math.exp(-dt * 7.0)
    return amp * math.sin(dt * 71.0), amp * math.sin(dt * 53.0 + 1.3)


def flash_amount(t):
    a = 0.0
    if 1.93 <= t < 2.12:
        p = (t - 1.93) / 0.19
        a = max(a, math.sin(math.pi * clamp(p)) * 0.96)
    if 11.985 <= t < 12.55:
        dt = t - 11.985
        a = max(a, 0.55 * math.exp(-dt * 12.0))
    return clamp(a)


def render_frame(t):
    img = BG.copy()
    if t < 2.0:
        open_scene(img, t)
    else:
        if t < 12.45:
            board_scene(img, t)
        elif t < 13.2:
            board_scene(img, 12.45)
        if t >= 12.55:
            outro_scene(img, t)

    dx, dy = lock_shake(t)
    if abs(dx) > 0.2 or abs(dy) > 0.2:
        img = img.transform((W, H), Image.AFFINE, (1, 0, -dx, 0, 1, -dy),
                            resample=Image.BILINEAR, fillcolor=(0, 0, 0))

    fa = flash_amount(t)
    if fa > 0.005:
        img = Image.blend(img, Image.new("RGB", (W, H), (255, 246, 252)), fa)

    # last half second before the card: let the hero breathe, then dim a touch
    if 15.2 < t < 15.5:
        p = (t - 15.2) / 0.3
        img = Image.blend(img, Image.new("RGB", (W, H), (10, 3, 14)), 0.35 * p)
    return img


# --------------------------------------------------------------------------- #
#  ffmpeg
# --------------------------------------------------------------------------- #


def filter_graph():
    text_y = f"{MID}-(ascent-descent)/2"
    return (
        "[0:v]setsar=1,fps=30,format=yuva420p,split[clip][soft];"
        "[soft]gblur=sigma=28,eq=saturation=0.35,"
        f"fade=t=in:st={CARD_T}:d=0.8:alpha=1[softb];"
        "[clip][softb]overlay[bg];"
        f"[1:v]format=yuva420p,setpts=PTS-STARTPTS+{CARD_T}/TB[card];"
        "[bg][card]overlay=eof_action=pass,"
        f"drawbox=x={CX-2}:y={CY-2}:w={CW+4}:h={CH+4}:color=white:t=fill:"
        f"enable='gte(t,{CARD_T + REST:.3f})',"
        f"drawtext=fontfile={os.path.join(ASSETS, 'JetBrainsMono-Bold.ttf')}:"
        f"text={CODE}:fontsize={SIZE}:fontcolor=0x191419:x={CX}:y={text_y}:"
        f"enable='gte(t,{CARD_T + REST:.3f})'[v]"
    )


def ffmpeg_cmd(out_path):
    return [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-c:v", "libvpx-vp9", "-i", os.path.join(ASSETS, "card9x16.webm"),
        "-filter_complex", filter_graph(),
        "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-profile:v", "high", "-level", "4.2",
        "-x264-params", "keyint=60:min-keyint=30:scenecut=40",
        "-movflags", "+faststart", "-t", f"{DUR:.3f}",
        out_path,
    ]


def render_video(out_path=OUT):
    cmd = ffmpeg_cmd(out_path)
    print(" ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    worst = 0.0
    try:
        for i in range(NFRAMES):
            t = i / FPS
            a = time.time()
            frame = render_frame(t)
            raw = frame.tobytes()
            worst = max(worst, time.time() - a)
            proc.stdin.write(raw)
            if i % 30 == 0:
                el = time.time() - t0
                print(f"frame {i:3d}/{NFRAMES}  t={t:5.2f}  "
                      f"{1000 * el / max(1, i + 1):5.1f} ms/frame  worst {1000*worst:.0f} ms",
                      flush=True)
    finally:
        if proc.stdin:
            proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise SystemExit(f"ffmpeg exited {rc}")
    print(f"wrote {out_path} in {time.time()-t0:.1f}s", flush=True)


def preview(times):
    os.makedirs(os.path.join(BUILD, "preview"), exist_ok=True)
    for t in times:
        a = time.time()
        img = render_frame(t)
        path = os.path.join(BUILD, "preview", f"f{t:05.2f}.png")
        img.save(path)
        print(f"{path}  {1000*(time.time()-a):.0f} ms", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--preview", default="")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    if args.preview:
        preview([float(x) for x in args.preview.split(",") if x.strip()])
    if args.render:
        render_video(args.out)
    if not args.render and not args.preview:
        ap.print_help()


if __name__ == "__main__":
    main()
