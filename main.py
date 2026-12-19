#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

A procedural one-frame gag drawn with nothing but the Python standard
library: a big orange cat caught sitting on a keyboard, one paw still
planted on ENTER, the other raised in denial, while the monitor behind
it glows with the gibberish e-mail it just sent to the boss.

The picture is rasterised at 2x and box-downsampled to 1024x1024 for
smooth edges, then encoded as a PNG by hand (zlib + struct), so the
entry needs no third-party packages at all.
"""

import math
import os
import struct
import sys
import zlib

SS = 2                      # supersampling factor
W = 1024 * SS               # canvas width  (2048)
H = 1024 * SS               # canvas height (2048)


def C(hex_color):
    """'#rrggbb' -> (r, g, b) tuple."""
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class Canvas:
    """A tiny RGB rasteriser: spans, ellipses, polygons, thick lines."""

    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.px = bytearray(width * height * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        self.px[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def blend_span(self, y, x0, x1, color, alpha):
        """Alpha-blend a horizontal span (for glows and shadows)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        inv = 1.0 - alpha
        base = (y * self.w + x0) * 3
        for k in range(x1 - x0 + 1):
            i = base + k * 3
            self.px[i] = int(self.px[i] * inv + color[0] * alpha)
            self.px[i + 1] = int(self.px[i + 1] * inv + color[1] * alpha)
            self.px[i + 2] = int(self.px[i + 2] * inv + color[2] * alpha)

    # -- shapes --------------------------------------------------------
    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0), int(y1) + 1):
            self.span(y, x0, x1, color)

    def gradient(self, top, bottom):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t)
                        for i in range(3))
            self.span(y, 0, self.w - 1, col)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        y0 = max(0, int(cy - ry))
        y1 = min(self.h - 1, int(cy + ry))
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            if alpha >= 1.0:
                self.span(y, cx - dx, cx + dx, color)
            else:
                self.blend_span(y, cx - dx, cx + dx, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, points, color, clip=None):
        """Scanline polygon fill; clip=(cx, cy, rx, ry) keeps it inside
        an ellipse (used for tabby stripes on the round head)."""
        ys = [p[1] for p in points]
        y0 = max(0, int(min(ys)))
        y1 = min(self.h - 1, int(max(ys)))
        n = len(points)
        for y in range(y0, y1 + 1):
            nodes = []
            for i in range(n):
                x_a, y_a = points[i]
                x_b, y_b = points[(i + 1) % n]
                if y_a == y_b:
                    continue
                if (y_a <= y < y_b) or (y_b <= y < y_a):
                    t = (y - y_a) / (y_b - y_a)
                    nodes.append(x_a + t * (x_b - x_a))
            nodes.sort()
            lo, hi = 0, self.w - 1
            if clip is not None:
                cx, cy, rx, ry = clip
                t = (y - cy) / ry
                if abs(t) > 1.0:
                    continue
                dx = rx * math.sqrt(1.0 - t * t)
                lo, hi = cx - dx, cx + dx
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, max(nodes[i], lo), min(nodes[i + 1], hi), color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        """A line with round caps, drawn as a quad plus two circles."""
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2.0, dx / length * width / 2.0
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                      (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)
        self.circle(x0, y0, width / 2.0, color)
        self.circle(x1, y1, width / 2.0, color)

    def polyline(self, points, width, color):
        for i in range(len(points) - 1):
            self.thick_line(points[i][0], points[i][1],
                            points[i + 1][0], points[i + 1][1],
                            width, color)

    def rounded_rect(self, x0, y0, x1, y1, radius, color):
        r = min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
        self.rect(x0 + r, y0, x1 - r, y1, color)
        self.rect(x0, y0 + r, x1, y1 - r, color)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, color)

    def outlined_ellipse(self, cx, cy, rx, ry, fill, outline, ow):
        self.ellipse(cx, cy, rx + ow, ry + ow, outline)
        self.ellipse(cx, cy, rx, ry, fill)

    def outlined_polygon(self, points, fill, outline, ow):
        self.polygon(points, fill)
        n = len(points)
        for i in range(n):
            a = points[i]
            b = points[(i + 1) % n]
            self.thick_line(a[0], a[1], b[0], b[1], ow * 2, outline)


# ----------------------------------------------------------------------
# A chunky 5x7 bitmap font, just enough for keycaps and screen gibberish.
# Each glyph is 7 rows of 5 bits.
# ----------------------------------------------------------------------
FONT = {
    "A": [0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    "B": [0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E],
    "C": [0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E],
    "D": [0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C],
    "E": [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F],
    "F": [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10],
    "G": [0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F],
    "H": [0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
    "I": [0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E],
    "J": [0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C],
    "K": [0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11],
    "L": [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F],
    "M": [0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11],
    "N": [0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11],
    "O": [0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    "P": [0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10],
    "Q": [0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D],
    "R": [0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11],
    "S": [0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E],
    "T": [0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04],
    "U": [0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
    "V": [0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04],
    "W": [0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11],
    "X": [0x11, 0x0A, 0x04, 0x04, 0x04, 0x0A, 0x11],
    "Y": [0x11, 0x0A, 0x04, 0x04, 0x04, 0x04, 0x04],
    "Z": [0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F],
    "0": [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E],
    "1": [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
    "2": [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F],
    "3": [0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E],
    "4": [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02],
    "5": [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
    "6": [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E],
    "7": [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
    "8": [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E],
    "9": [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
    ";": [0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x08],
    ":": [0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x00],
    ".": [0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x04],
    ",": [0x00, 0x00, 0x00, 0x00, 0x04, 0x04, 0x08],
    "!": [0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04],
    "?": [0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04],
    "-": [0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00],
    "'": [0x04, 0x04, 0x08, 0x00, 0x00, 0x00, 0x00],
    "/": [0x01, 0x01, 0x02, 0x04, 0x08, 0x10, 0x10],
    "(": [0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02],
    ")": [0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08],
    " ": [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],
}


def text_width(text, scale):
    return len(text) * 6 * scale - scale


def draw_text(cv, x, y, text, scale, color):
    """Draw text with its top-left corner at (x, y); scale = px per bit."""
    cx = x
    for ch in text.upper():
        glyph = FONT.get(ch, FONT[" "])
        for row in range(7):
            bits = glyph[row]
            for col in range(5):
                if bits & (0x10 >> col):
                    cv.rect(cx + col * scale, y + row * scale,
                            cx + (col + 1) * scale - 1,
                            y + (row + 1) * scale - 1, color)
        cx += 6 * scale
    return cx


# ----------------------------------------------------------------------
# The scene.  Everything below is designed on a 1024x1024 grid and
# scaled by SS when it reaches the canvas.
# ----------------------------------------------------------------------

INK = C("#33200f")        # warm dark-brown outline
FUR = C("#f6a83b")        # orange tabby
FUR_DARK = C("#d97c16")   # tabby stripes
CREAM = C("#fff1d6")      # muzzle, belly, paws
PINK = C("#f78fb3")       # nose, inner ears, toe beans
WHITE = C("#ffffff")


def draw_scene(cv):
    def E(cx, cy, rx, ry, col, alpha=1.0):
        cv.ellipse(cx * SS, cy * SS, rx * SS, ry * SS, col, alpha)

    def OE(cx, cy, rx, ry, fill, ow=5):
        cv.outlined_ellipse(cx * SS, cy * SS, rx * SS, ry * SS,
                            fill, INK, ow * SS)

    def R(x0, y0, x1, y1, col):
        cv.rect(x0 * SS, y0 * SS, x1 * SS, y1 * SS, col)

    def RR(x0, y0, x1, y1, r, col):
        cv.rounded_rect(x0 * SS, y0 * SS, x1 * SS, y1 * SS, r * SS, col)

    def PL(points, col, clip=None):
        pts = [(x * SS, y * SS) for x, y in points]
        cl = None
        if clip is not None:
            cl = tuple(v * SS for v in clip)
        cv.polygon(pts, col, cl)

    def OPL(points, fill, ow=5):
        pts = [(x * SS, y * SS) for x, y in points]
        cv.outlined_polygon(pts, fill, INK, ow * SS)

    def TL(x0, y0, x1, y1, w, col):
        cv.thick_line(x0 * SS, y0 * SS, x1 * SS, y1 * SS, w * SS, col)

    def LINE(points, w, col):
        cv.polyline([(x * SS, y * SS) for x, y in points], w * SS, col)

    def TX(x, y, text, scale, col):
        draw_text(cv, x * SS, y * SS, text, scale * SS, col)

    # ---- room: dark wall lit by the monitor -------------------------
    cv.gradient(C("#232c52"), C("#0c0f26"))
    E(512, 320, 560, 330, C("#2e6ea8"), alpha=0.35)   # screen glow
    E(512, 320, 420, 250, C("#57b7e8"), alpha=0.25)

    # ---- monitor -----------------------------------------------------
    RR(30, 24, 994, 596, 30, C("#14161f"))            # bezel shadow
    RR(38, 30, 986, 588, 28, C("#262b38"))            # bezel
    R(66, 58, 958, 560, C("#0d2f47"))                 # screen
    R(66, 58, 958, 122, C("#175173"))                 # mail header bar
    for i, dot in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        E(96 + i * 34, 90, 11, 11, C(dot))
    TX(212, 76, "NEW MAIL", 4, C("#cfeeff"))

    # the big green SEND button the paw has just mashed
    RR(88, 140, 300, 208, 16, C("#15803d"))
    RR(88, 140, 300, 200, 16, C("#22c55e"))
    PL([(118, 158), (118, 190), (150, 174)], WHITE)   # paper plane
    TX(168, 156, "SEND", 6, WHITE)

    # addressee + the gibberish that went out
    TX(90, 232, "TO: BOSS", 5, C("#ffffff"))
    TX(90, 282, "SUBJECT:", 3, C("#6fc3e7"))
    gibberish = ["ASDFGHJKL;", "QWERTYUIOP", "HJKLHJKLHJ",
                 "ZZZZ;;;;ZZ"]
    for i, line in enumerate(gibberish):
        TX(90, 318 + i * 44, line, 4, C("#7dffcb"))
    # a few more lines peeking out on the right of the cat
    for i, line in enumerate(["ASDF;", ";;;;;", "HJKL;", "ZZZZ;"]):
        TX(866, 318 + i * 44, line, 3, C("#3f9e7a"))

    # red SENT! stamp slapped over the mail, slightly crooked
    stamp = [(70, 512), (290, 494), (300, 562), (80, 580)]
    PL(stamp, C("#3d0d14"))
    for i in range(4):
        a, b = stamp[i], stamp[(i + 1) % 4]
        TL(a[0], a[1], b[0], b[1], 7, C("#ff4757"))
    TX(98, 516, "SENT!", 6, C("#ff4757"))

    # sticky note on the bezel: the rule being broken
    PL([(58, 566), (188, 554), (198, 672), (68, 684)], C("#fde047"))
    PL([(58, 566), (188, 554), (190, 586), (60, 598)], C("#facc15"))
    TX(84, 596, "NO", 5, C("#713f12"))
    TX(80, 634, "SIT!", 5, C("#713f12"))

    # ---- keyboard, big in the foreground ----------------------------
    PL([(48, 1024), (976, 1024), (908, 684), (116, 684)], C("#1c1f28"))
    PL([(74, 1006), (950, 1006), (892, 700), (132, 700)], C("#333947"))
    key_face = C("#ece9e0")
    key_side = C("#b7b2a4")
    key_ink = C("#3c4048")
    rows = [  # (top y, key height, left x, right x, labels)
        (716, 46, 168, 856, "QWERTYUIOP"),
        (778, 52, 150, 874, "ASDFGHJKL;"),
        (846, 58, 132, 648, "ZXCVBNM,."),
    ]
    for top, kh, left, right, labels in rows:
        n = len(labels)
        kw = (right - left) / n
        for i, ch in enumerate(labels):
            x0 = left + i * kw + 5
            x1 = left + (i + 1) * kw - 5
            RR(x0, top + 7, x1, top + kh + 7, 9, key_side)
            RR(x0, top, x1, top + kh, 9, key_face)
            TX(x0 + kw / 2 - 10, top + kh / 2 - 14, ch, 4, key_ink)
    # bottom row: modifiers and a wide spacebar
    RR(140, 928, 258, 992, 10, key_side)
    RR(140, 920, 258, 984, 10, key_face)
    TX(168, 940, "CTRL", 4, key_ink)
    RR(278, 928, 640, 992, 10, key_side)
    RR(278, 920, 640, 984, 10, key_face)
    RR(660, 928, 884, 992, 10, key_side)
    RR(660, 920, 884, 984, 10, key_face)
    TX(716, 940, "ALT", 4, key_ink)

    # the ENTER key, glowing under the guilty paw
    E(800, 878, 180, 68, C("#ffd60a"), alpha=0.35)
    RR(664, 852, 948, 916, 12, C("#991b1b"))
    RR(664, 844, 948, 908, 12, C("#ef4444"))
    TX(688, 862, "ENTER", 5, WHITE)
    for ang in (-50, -25, 0, 25, 50):                 # impact rays
        rad = math.radians(ang - 90)
        TL(838 + 96 * math.cos(rad), 876 + 62 * math.sin(rad),
           838 + 132 * math.cos(rad), 876 + 88 * math.sin(rad),
           8, C("#ffd60a"))

    # soft shadow where the cat is parked on the keys
    E(600, 880, 330, 120, C("#000000"), alpha=0.35)

    # ---- tail curling round the right side of the keyboard ----------
    tail = [(300, 962), (470, 992), (660, 992), (806, 962)]
    LINE(tail, 58, INK)
    LINE(tail, 42, FUR)
    for tx_, ty_ in ((430, 984), (560, 990), (690, 982)):
        TL(tx_ - 8, ty_ - 20, tx_ + 10, ty_ + 20, 12, FUR_DARK)
    E(806, 962, 32, 28, CREAM)                        # cream tail tip

    # ---- body: a round loaf sitting on the keys ---------------------
    OE(600, 678, 230, 190, FUR, ow=6)
    E(600, 742, 142, 112, CREAM)                      # belly
    for sx in (-1, 1):                                # flank stripes
        for i in range(3):
            y = 630 + i * 48
            TL(600 + sx * 192, y, 600 + sx * 150, y + 20, 14, FUR_DARK)
    # hind foot splayed on the left keys, toes out
    OE(352, 928, 92, 46, FUR, ow=5)
    for i in range(3):
        TL(300 + i * 44, 902, 300 + i * 44, 928, 6, INK)

    # ---- the guilty arm: paw still planted on ENTER -----------------
    TL(764, 628, 834, 846, 100, INK)
    TL(764, 628, 834, 846, 80, FUR)
    OE(838, 878, 84, 54, FUR, ow=5)                   # paw on the key
    for i in range(3):                                # toe separations
        TL(786 + i * 48, 842, 786 + i * 48, 874, 6, INK)
    E(838, 896, 30, 17, PINK)                         # pad squashed flat

    # ---- ears --------------------------------------------------------
    OPL([(392, 318), (424, 118), (566, 224)], FUR, ow=6)
    OPL([(828, 318), (796, 118), (654, 224)], FUR, ow=6)
    PL([(432, 278), (448, 172), (522, 232)], PINK)
    PL([(788, 278), (772, 172), (698, 232)], PINK)

    # ---- head: huge, close-up, caught mid-denial --------------------
    OE(610, 448, 272, 238, FUR, ow=6)
    head_clip = (610, 448, 272, 238)
    for dx in (-72, 0, 72):                           # forehead stripes
        PL([(610 + dx - 17, 206), (610 + dx + 17, 206),
            (610 + dx + 9, 292), (610 + dx - 9, 292)],
           FUR_DARK, clip=head_clip)
    for sx in (-1, 1):                                # cheek stripes
        for i in range(2):
            y = 452 + i * 54
            TL(610 + sx * 262, y, 610 + sx * 206, y + 14, 14, FUR_DARK)

    # raised, pleading eyebrows: the whole denial in two arcs
    for cx in (498, 722):
        brow = [(cx + 74 * math.cos(math.radians(a)),
                 352 - 34 * math.sin(math.radians(a)))
                for a in range(180, -1, -15)]
        LINE(brow, 15, INK)

    # enormous innocent eyes, pupils up toward the viewer
    for cx in (498, 722):
        OE(cx, 438, 64, 80, WHITE, ow=5)
        E(cx, 426, 40, 52, C("#1f9d63"))              # green iris
        E(cx, 422, 25, 36, C("#101418"))              # pupil
        E(cx - 14, 402, 13, 13, WHITE)                # highlights
        E(cx + 12, 442, 7, 7, WHITE)
        lid = [(cx + 66 * math.cos(math.radians(a)),
                438 - 82 * math.sin(math.radians(a)))
               for a in range(165, 14, -15)]
        LINE(lid, 9, INK)                             # upper eyelid

    # cream muzzle, pink nose, wobbly flat mouth
    E(610, 572, 152, 96, CREAM)
    E(452, 548, 44, 26, PINK, alpha=0.55)             # blush
    E(768, 548, 44, 26, PINK, alpha=0.55)
    OPL([(576, 532), (644, 532), (610, 570)], PINK, ow=4)
    TL(610, 570, 610, 588, 7, INK)
    LINE([(548, 600), (578, 590), (610, 600), (642, 590), (672, 600)],
         8, INK)                                      # nervous flat mouth

    # whiskers, bristling
    for sx in (-1, 1):
        for dy, tilt in ((-26, -34), (0, -6), (26, 24)):
            TL(610 + sx * 96, 566 + dy,
               610 + sx * 300, 566 + dy + tilt, 6, C("#fff7e6"))

    # ---- the denying paw, raised palm-out beside the face -----------
    TL(388, 664, 292, 500, 100, INK)
    TL(388, 664, 292, 500, 80, FUR)
    OE(282, 448, 64, 76, FUR, ow=5)
    E(282, 472, 30, 26, PINK)                         # main pad
    for dx, dy in ((-38, -44), (0, -56), (38, -44)):  # toe beans
        E(282 + dx, 448 + dy, 15, 19, PINK)
    for ang in (150, 180, 210):                       # "stop!" motion arcs
        rad = math.radians(ang)
        TL(282 + 96 * math.cos(rad), 448 + 96 * math.sin(rad),
           282 + 128 * math.cos(rad), 448 + 128 * math.sin(rad),
           9, C("#ffd60a"))

    # sweat drop flying off: caught!
    PL([(918, 238), (884, 306), (952, 306)], C("#57c8f8"))
    E(918, 306, 35, 35, C("#57c8f8"))
    E(904, 296, 10, 14, WHITE)

    # a keycap popped clean off, tumbling through the air
    cap = [(884, 612), (956, 590), (974, 658), (902, 682)]
    OPL(cap, key_face, ow=4)
    TX(912, 614, "A", 5, key_ink)
    TL(852, 600, 822, 578, 7, C("#ffd60a"))
    TL(862, 646, 826, 646, 7, C("#ffd60a"))


# ----------------------------------------------------------------------
# Output: box-downsample the supersampled canvas and write a PNG using
# only zlib/struct, so the entry runs anywhere Python 3 does.
# ----------------------------------------------------------------------

def downsample(cv, factor):
    """Average each factor x factor block into one output pixel."""
    ow, oh = cv.w // factor, cv.h // factor
    out = bytearray(ow * oh * 3)
    src = cv.px
    stride = cv.w * 3
    area = factor * factor
    for y in range(oh):
        rows = [src[(y * factor + dy) * stride:(y * factor + dy + 1) * stride]
                for dy in range(factor)]
        base = y * ow * 3
        for x in range(ow):
            i = x * factor * 3
            r = g = b = 0
            for row in rows:
                for dx in range(factor):
                    j = i + dx * 3
                    r += row[j]
                    g += row[j + 1]
                    b += row[j + 2]
            o = base + x * 3
            out[o] = r // area
            out[o + 1] = g // area
            out[o + 2] = b // area
    return ow, oh, out


def png_bytes(width, height, rgb):
    """Encode raw RGB rows as a PNG (filter 0 on every scanline)."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    canvas = Canvas(W, H)
    draw_scene(canvas)
    width, height, rgb = downsample(canvas, SS)
    data = png_bytes(width, height, rgb)

    # The grader reads /output/entry.png; fall back to beside this file
    # when /output is not writable (local runs).
    out_path = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        with open(out_path, "wb") as fh:
            fh.write(data)
    except OSError:
        here = os.path.dirname(os.path.abspath(__file__))
        out_path = os.path.join(here, "entry.png")
        with open(out_path, "wb") as fh:
            fh.write(data)
    print("wrote %s (%dx%d, %d bytes)" % (out_path, width, height, len(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
