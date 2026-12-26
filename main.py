#!/usr/bin/env python3
"""Eight Arms, One Ramen Pot.

A focused octopus chef in a hachimaki headband runs a busy ramen counter:
one arm waves, one lifts a noodle strainer out of the big pot, one ladles
broth, one works chopsticks, one serves a steaming bowl, one holds up a
halved egg, one wipes the counter and one rings the service bell.

Pure standard library: a tiny supersampling rasterizer (2x, box-downsampled
for anti-aliasing) plus a hand-written PNG encoder (zlib + struct), so it
runs anywhere python3 does, PIL or no PIL. Fully deterministic.
"""

import math
import os
import struct
import zlib

W = H = 1024          # final image size (the gate wants exactly this)
SS = 2                # supersampling factor for anti-aliased edges

# --- warm ramen-shop palette -------------------------------------------------
INK      = (74, 32, 40)      # soft dark plum-brown outlines
WALL_TOP = (58, 36, 52)      # dusky plum at the top of the wall
WALL_BOT = (122, 62, 48)     # warm brick brown near the counter
WOOD_D   = (92, 52, 34)
WOOD     = (146, 90, 52)
WOOD_L   = (196, 138, 84)
CREAM    = (252, 238, 205)
PAPER    = (250, 226, 178)
INDIGO   = (43, 62, 110)     # noren curtain / happi coat
INDIGO_D = (32, 46, 86)
CORAL    = (238, 110, 88)    # the octopus
CORAL_D  = (205, 78, 66)
CORAL_L  = (250, 160, 128)
SUCKER   = (252, 205, 178)
RED      = (198, 48, 44)     # headband disc, lantern red
LANTERN  = (246, 150, 62)
GLOW     = (255, 190, 96)
BROTH    = (240, 166, 72)
BROTH_L  = (252, 205, 110)
NOODLE   = (250, 214, 130)
BOWL     = (38, 74, 104)     # deep blue ramen bowls
BOWL_L   = (64, 112, 148)
GREEN    = (92, 160, 84)
STEAM    = (255, 248, 235)
METAL    = (150, 158, 168)
METAL_D  = (96, 104, 116)
GOLD     = (240, 188, 72)


class Canvas:
    """RGB framebuffer at SS x final size; all coords in final pixels."""

    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.px = bytearray(self.w * self.h * 3)

    # -- low level span fills (the fast path everything else builds on) --
    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.px[i:i + n * 3] = bytes(color) * n

    def _span_alpha(self, y, x0, x1, color, alpha):
        """Blend a solid colour over a span; per-channel translate tables
        keep this at C speed instead of a per-pixel Python loop."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        seg = self.px[i:i + n * 3]
        tables = self._alpha_tables(color, alpha)
        out = bytearray(n * 3)
        for ch in range(3):
            out[ch::3] = bytes(seg[ch::3]).translate(tables[ch])
        self.px[i:i + n * 3] = out

    _table_cache = {}

    @classmethod
    def _alpha_tables(cls, color, alpha):
        """Cached per-channel blend tables (building 256-entry tables for
        every scanline was the renderer's main cost)."""
        key = (color, round(alpha, 3))
        if key not in cls._table_cache:
            keep = 1.0 - alpha
            cls._table_cache[key] = tuple(
                bytes(int(v * keep + color[ch] * alpha) for v in range(256))
                for ch in range(3))
        return cls._table_cache[key]

    # -- shapes -----------------------------------------------------------
    def rect(self, x0, y0, x1, y1, color, alpha=None):
        ya, yb = int(round(y0 * SS)), int(round(y1 * SS))
        xa, xb = int(round(x0 * SS)), int(round(x1 * SS))
        for y in range(ya, yb + 1):
            if alpha is None:
                self._span(y, xa, xb, color)
            else:
                self._span_alpha(y, xa, xb, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None, y_lo=None, y_hi=None):
        """Filled ellipse, optionally clipped to a y band (bowl bodies,
        bell domes and other half-shapes)."""
        ya = int(math.floor((cy - ry) * SS))
        yb = int(math.ceil((cy + ry) * SS))
        if y_lo is not None:
            ya = max(ya, int(round(y_lo * SS)))
        if y_hi is not None:
            yb = min(yb, int(round(y_hi * SS)))
        for y in range(ya, yb + 1):
            dy = (y / SS - cy) / ry
            if abs(dy) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - dy * dy)
            xa = int(round((cx - half) * SS))
            xb = int(round((cx + half) * SS))
            if alpha is None:
                self._span(y, xa, xb, color)
            else:
                self._span_alpha(y, xa, xb, color, alpha)

    def circle(self, cx, cy, r, color, alpha=None):
        self.ellipse(cx, cy, r, r, color, alpha=alpha)

    def polygon(self, pts, color, alpha=None):
        """Scanline polygon fill."""
        ys = [p[1] for p in pts]
        ya = int(math.floor(min(ys) * SS))
        yb = int(math.ceil(max(ys) * SS))
        n = len(pts)
        for y in range(ya, yb + 1):
            fy = y / SS
            nodes = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= fy < y1) or (y1 <= fy < y0):
                    nodes.append(x0 + (fy - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                xa = int(round(nodes[i] * SS))
                xb = int(round(nodes[i + 1] * SS))
                if alpha is None:
                    self._span(y, xa, xb, color)
                else:
                    self._span_alpha(y, xa, xb, color, alpha)

    def stamp_line(self, pts, r0, r1, color, alpha=None):
        """Tapered thick polyline: stamps circles along each segment.
        This is how the octopus arms and steam curls get their curve."""
        total = 0.0
        segs = []
        for i in range(len(pts) - 1):
            d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            segs.append(d)
            total += d
        done = 0.0
        for i, d in enumerate(segs):
            steps = max(1, int(d / max(2.0, min(r0, r1) * 0.45)))
            for s in range(steps + 1):
                t = s / steps
                x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t
                y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t
                r = r0 + (r1 - r0) * ((done + d * t) / total if total else 0)
                self.circle(x, y, r, color, alpha=alpha)
            done += d

    def line(self, p0, p1, width, color, alpha=None):
        self.stamp_line([p0, p1], width / 2, width / 2, color, alpha=alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=None):
        pts = []
        steps = max(8, int(abs(a1 - a0) * r / 6))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.stamp_line(pts, width / 2, width / 2, color, alpha=alpha)

    def gradient_wall(self, top, bottom):
        for y in range(self.h):
            t = y / (self.h - 1)
            c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self._span(y, 0, self.w - 1, c)

    def downsample(self):
        """Box-average SSxSS blocks down to the final 1024x1024 RGB bytes."""
        src, sw = self.px, self.w
        out = bytearray(W * H * 3)
        for y in range(H):
            r0 = (2 * y) * sw * 3
            r1 = (2 * y + 1) * sw * 3
            o = y * W * 3
            for x in range(W):
                i = x * 6
                j = o + x * 3
                out[j]     = (src[r0 + i]     + src[r0 + i + 3] +
                              src[r1 + i]     + src[r1 + i + 3]) >> 2
                out[j + 1] = (src[r0 + i + 1] + src[r0 + i + 4] +
                              src[r1 + i + 1] + src[r1 + i + 4]) >> 2
                out[j + 2] = (src[r0 + i + 2] + src[r0 + i + 5] +
                              src[r1 + i + 2] + src[r1 + i + 5]) >> 2
        return bytes(out)


def write_png(path, rgb):
    """Minimal PNG writer: filter-0 rows, one IDAT, zlib from stdlib."""
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


# --- scene pieces ------------------------------------------------------------

def steam(cv, cx, cy, height=110, sway=26, width=10):
    """A rising S-curl of translucent steam."""
    pts = []
    for i in range(21):
        t = i / 20
        pts.append((cx + sway * math.sin(t * math.pi * 1.6), cy - height * t))
    cv.stamp_line(pts, width / 2, width * 0.22, STEAM, alpha=0.45)


def lantern(cv, cx, cy):
    """Paper lantern with a warm halo, hanging from the top beam."""
    cv.circle(cx, cy, 150, GLOW, alpha=0.16)
    cv.circle(cx, cy, 105, GLOW, alpha=0.18)
    cv.line((cx, 40), (cx, cy - 92), 5, INK)
    cv.ellipse(cx, cy, 66, 88, INK)
    cv.ellipse(cx, cy, 60, 82, LANTERN)
    cv.ellipse(cx - 16, cy - 18, 34, 56, (255, 196, 110))
    for k in (-0.62, -0.32, 0.0, 0.32, 0.62):      # paper ribs
        pts = []
        for i in range(17):
            t = i / 16
            ang = -math.pi / 2 + t * math.pi
            pts.append((cx + 60 * k * math.cos(ang) * 1.55,
                        cy + 82 * math.sin(ang)))
        cv.stamp_line(pts, 2.2, 2.2, (214, 104, 44))
    cv.rect(cx - 26, cy - 100, cx + 26, cy - 82, INK)
    cv.rect(cx - 26, cy + 82, cx + 26, cy + 98, INK)
    cv.line((cx, cy + 98), (cx, cy + 128), 4, RED)
    cv.circle(cx, cy + 136, 8, RED)


def menu_board(cv, cx, cy):
    """Vertical wooden menu plaque with brush-stroke lines and a red stamp."""
    cv.rect(cx - 44, cy - 120, cx + 44, cy + 120, INK)
    cv.rect(cx - 38, cy - 114, cx + 38, cy + 114, PAPER)
    cv.rect(cx - 38, cy - 114, cx + 38, cy - 84, RED)
    cv.circle(cx, cy - 99, 10, CREAM)
    for row in range(5):
        y = cy - 58 + row * 34
        cv.rect(cx - 24, y, cx + 24 - (row % 3) * 9, y + 9, (96, 64, 48))
        cv.rect(cx - 24, y + 15, cx + 6, y + 21, (150, 110, 76))


def bowl(cv, cx, cy, w, toppings=True):
    """A ramen bowl: blue body, glowing broth, egg / narutomaki / greens.
    cy is the rim centre; the body hangs below it."""
    h = w * 0.64
    cv.ellipse(cx, cy, w / 2 + 5, h / 2 + 5, INK, y_lo=cy - 4)
    cv.ellipse(cx, cy, w / 2, h / 2, BOWL, y_lo=cy - 4)
    cv.ellipse(cx, cy + h * 0.16, w * 0.36, h * 0.30, BOWL_L, y_lo=cy + 6)
    cv.rect(cx - w * 0.16, cy + h / 2 - 4, cx + w * 0.16, cy + h / 2 + 10, INK)
    cv.rect(cx - w * 0.13, cy + h / 2 - 2, cx + w * 0.13, cy + h / 2 + 8, BOWL)
    # rim + broth
    cv.ellipse(cx, cy, w / 2 + 5, w * 0.17 + 5, INK)
    cv.ellipse(cx, cy, w / 2, w * 0.17, CREAM)
    cv.ellipse(cx, cy, w * 0.44, w * 0.145, BROTH)
    cv.ellipse(cx - w * 0.12, cy - w * 0.03, w * 0.26, w * 0.08, BROTH_L)
    if not toppings:
        return
    # noodle swirls on the surface
    for dx, dy, r in ((-0.24, 0.01, 0.13), (0.05, 0.05, 0.15), (0.27, -0.02, 0.11)):
        cv.arc(cx + dx * w, cy + dy * w, r * w, 0.3, 5.6, 5, NOODLE)
    # halved egg
    ex, ey = cx - w * 0.30, cy - w * 0.045
    cv.ellipse(ex, ey, w * 0.105, w * 0.075, (255, 252, 240))
    cv.ellipse(ex, ey, w * 0.055, w * 0.042, (246, 158, 44))
    # narutomaki with its pink swirl
    nx, ny = cx + w * 0.30, cy + w * 0.03
    cv.ellipse(nx, ny, w * 0.085, w * 0.062, (255, 250, 244))
    cv.arc(nx, ny, w * 0.038, 0.0, 5.2, 5, (240, 120, 140))
    # spring-onion confetti + a nori sheet standing at the back
    cv.polygon([(cx + w * 0.10, cy - w * 0.05), (cx + w * 0.30, cy - w * 0.20),
                (cx + w * 0.38, cy - w * 0.02), (cx + w * 0.18, cy + w * 0.02)],
               (34, 58, 46))
    for dx, dy in ((-0.08, -0.05), (0.02, -0.08), (0.14, 0.06), (-0.16, 0.06)):
        cv.circle(cx + dx * w, cy + dy * w, 6, GREEN)


def arm(cv, pts, r0=34, r1=20):
    """One octopus arm: dark underlay, coral body, pale suckers along it."""
    cv.stamp_line(pts, r0 + 6, r1 + 6, INK)
    cv.stamp_line(pts, r0, r1, CORAL)
    # suckers: offset toward the underside of the curve
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        d = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(d / 46))
        for s in range(1, steps + 1):
            t = s / (steps + 1)
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t + (r0 + (r1 - r0) * t) * 0.42
            cv.circle(x, y, 7.5, SUCKER)
            cv.circle(x, y, 3.5, CORAL_D)


def noodle_strands(cv, x0, x1, y_top, y_bot, count=7):
    """Wavy hanging noodles between a strainer/chopsticks and the bowl."""
    for k in range(count):
        x = x0 + (x1 - x0) * (k / (count - 1) if count > 1 else 0.5)
        pts = []
        for i in range(15):
            t = i / 14
            pts.append((x + 5 * math.sin(t * 9 + k * 1.7),
                        y_top + (y_bot - y_top) * t))
        cv.stamp_line(pts, 3.4, 3.4, NOODLE)


def sparkle(cv, cx, cy, r=16, color=(255, 226, 150)):
    cv.polygon([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy),
                (cx + r * 0.28, cy + r * 0.28), (cx, cy + r),
                (cx - r * 0.28, cy + r * 0.28), (cx - r, cy),
                (cx - r * 0.28, cy - r * 0.28)], color)


def draw():
    cv = Canvas()

    # ---- room: warm wall, beam, noren curtain, menus, lanterns ----
    cv.gradient_wall(WALL_TOP, WALL_BOT)
    for x in range(0, 1025, 128):                     # wall planks
        cv.rect(x, 0, x + 4, 760, (0, 0, 0), alpha=0.14)
    cv.rect(0, 0, 1024, 48, WOOD_D)                   # top beam
    cv.rect(0, 48, 1024, 58, INK)
    for i in range(5):                                # noren strips
        x = 212 + i * 122
        cv.rect(x, 58, x + 104, 196, INDIGO_D)
        cv.rect(x, 58, x + 104, 188, INDIGO)
        cv.circle(x + 52, 124, 23, CREAM)
        cv.circle(x + 52, 124, 14, INDIGO)
        cv.circle(x + 52, 124, 6, CREAM)
    menu_board(cv, 66, 392)
    menu_board(cv, 958, 392)
    lantern(cv, 138, 168)
    lantern(cv, 886, 168)

    # ---- six back arms, each already busy (wipe + bell come later) ----
    arm(cv, [(338, 344), (252, 336), (196, 326), (178, 288)], 32, 19)   # waving
    arm(cv, [(330, 468), (262, 520), (238, 556)], 34, 21)                # strainer
    arm(cv, [(344, 528), (262, 632), (330, 662), (388, 636)], 34, 20)   # ladle
    arm(cv, [(680, 528), (772, 624), (722, 636), (688, 592)], 34, 20)   # chopsticks
    arm(cv, [(692, 436), (800, 468), (846, 548)], 34, 21)                # serving bowl
    arm(cv, [(664, 306), (722, 252), (752, 226)], 30, 18)                # egg aloft
    # wave motion arcs by the raised tip, clear of the lantern
    for r in (32, 52):
        cv.arc(178, 288, r, 2.35, 3.95, 7, CREAM, alpha=0.8)

    # ---- body: happi coat + cream apron behind the counter ----
    cv.polygon([(392, 560), (632, 560), (676, 772), (348, 772)], INK)
    cv.polygon([(400, 566), (624, 566), (664, 766), (360, 766)], INDIGO)
    cv.polygon([(452, 580), (572, 580), (596, 766), (428, 766)], CREAM)
    cv.polygon([(452, 580), (512, 668), (572, 580), (548, 572),
                (512, 626), (476, 572)], INDIGO_D)    # coat collar V
    cv.circle(512, 700, 17, RED)                      # apron emblem
    cv.circle(512, 700, 10, CREAM)

    # ---- the head: big, round, unmistakably octopus ----
    cv.ellipse(512, 398, 232, 214, INK)
    cv.ellipse(512, 398, 224, 206, CORAL)
    cv.ellipse(428, 316, 128, 104, CORAL_L, alpha=0.55)   # warm highlight
    for x, y, r in ((350, 446, 13), (674, 446, 13)):        # head spots
        cv.circle(x, y, r, CORAL_D, alpha=0.5)
    # cheeks
    cv.ellipse(392, 486, 34, 20, (246, 140, 120), alpha=0.8)
    cv.ellipse(632, 486, 34, 20, (246, 140, 120), alpha=0.8)

    # ---- hachimaki headband with knot and fluttering tails ----
    band = []
    for i in range(25):
        a = math.pi * (0.84 - 0.68 * i / 24)          # symmetric arc over the brow
        band.append((512 + 218 * math.cos(a), 420 - 196 * math.sin(a)))
    cv.stamp_line(band, 30, 30, INK)
    cv.stamp_line(band, 23, 23, (252, 248, 238))
    cv.circle(512, 224, 25, RED)                      # rising-sun disc
    cv.arc(512, 224, 25, 0, 6.29, 5, INK)
    # knot + cloth tails fluttering off the right end of the band
    for tail in ([(704, 322), (772, 300), (816, 326)],
                 [(706, 340), (766, 360), (798, 398)]):
        cv.stamp_line(tail, 19, 13, INK)
        cv.stamp_line(tail, 13, 8, (252, 248, 238))
    cv.circle(704, 326, 23, INK)
    cv.circle(704, 326, 17, (252, 248, 238))

    # ---- focused face: brows down, eyes on the pots, set mouth ----
    cv.stamp_line([(398, 392), (462, 414)], 13, 13, INK)   # brows, angled in
    cv.stamp_line([(626, 392), (562, 414)], 13, 13, INK)
    for ex in (438, 586):                                  # eyes glancing down-left
        cv.ellipse(ex, 452, 34, 40, (255, 252, 246))
        cv.arc(ex, 452, 36, 0, 6.29, 6, INK)
        cv.circle(ex - 9, 464, 17, INK)
        cv.circle(ex - 15, 456, 6, (255, 255, 255))
    # small determined mouth: a tight wavy line
    mouth = [(478 + i * 9, 540 + (7 if i % 2 else -3)) for i in range(9)]
    cv.stamp_line(mouth, 6, 6, INK)
    # one bead of sweat: eight arms and still rushed
    cv.polygon([(706, 372), (728, 414), (684, 414)], (150, 210, 240))
    cv.circle(706, 412, 22, (150, 210, 240))
    cv.circle(698, 404, 7, (230, 248, 255))

    # ---- props in the back arms ----
    # strainer lifting noodles out of where the pot will be
    noodle_strands(cv, 196, 272, 566, 668, count=8)
    cv.ellipse(234, 556, 62, 26, INK)
    cv.ellipse(234, 554, 56, 21, METAL)
    cv.ellipse(234, 552, 46, 15, NOODLE)
    for dx in (-32, -16, 0, 16, 32):                  # strainer mesh hint
        cv.line((234 + dx, 540), (234 + dx, 566), 4, METAL_D)
    cv.line((286, 548), (330, 520), 11, WOOD_D)       # handle into the arm
    # ladle pouring a stream of broth into the middle bowl
    cv.line((388, 636), (406, 626), 13, WOOD_D)
    cv.ellipse(428, 614, 45, 31, INK)
    cv.ellipse(428, 612, 39, 26, METAL)
    cv.ellipse(434, 607, 30, 17, BROTH_L)
    cv.stamp_line([(464, 632), (462, 686), (464, 738)], 8, 5, BROTH_L)
    for x, y in ((442, 668), (474, 700), (448, 722)):
        cv.circle(x, y, 6, BROTH_L)
    # chopsticks hoisting noodles over the right bowl
    noodle_strands(cv, 604, 666, 652, 744, count=7)
    cv.line((692, 576), (616, 668), 10, WOOD_D)
    cv.line((710, 588), (650, 672), 10, WOOD_D)
    cv.ellipse(634, 656, 34, 16, NOODLE)              # the lifted bundle
    # serving bowl held high on the right, steaming
    bowl(cv, 856, 500, 196)
    steam(cv, 822, 462, height=96, sway=20)
    steam(cv, 888, 458, height=116, sway=-18)
    # halved egg presented proudly, top right
    cv.ellipse(762, 208, 40, 48, INK)
    cv.ellipse(762, 208, 34, 42, (255, 252, 240))
    cv.circle(762, 214, 19, (246, 158, 44))
    cv.circle(755, 206, 6, (255, 214, 130))
    sparkle(cv, 818, 168, 17)
    sparkle(cv, 706, 150, 12)

    # ---- counter: top surface, plank front, indigo banner ----
    cv.rect(0, 748, 1024, 806, WOOD_L)
    cv.rect(0, 748, 1024, 760, (224, 172, 112))
    cv.rect(0, 800, 1024, 1024, WOOD)
    for x in range(64, 1024, 128):
        cv.rect(x, 806, x + 5, 1024, WOOD_D)
    cv.rect(0, 800, 1024, 812, INK)
    cv.rect(352, 852, 672, 986, INDIGO_D)             # shop banner
    cv.rect(362, 862, 662, 976, INDIGO)
    # banner emblem: a little steaming bowl, not another target
    cv.ellipse(512, 928, 52, 36, CREAM, y_lo=928)
    cv.rect(456, 920, 568, 932, CREAM)
    cv.rect(492, 960, 532, 970, CREAM)
    for dx in (-24, 0, 24):
        cv.arc(512 + dx, 902, 13, 3.4, 6.0, 6, CREAM)
    for x in (416, 608):                              # small red banner studs
        cv.circle(x, 919, 11, RED)

    # ---- the big pot on the left of the counter ----
    cv.rect(128, 656, 348, 796, INK)
    cv.rect(136, 664, 340, 788, METAL_D)
    cv.rect(136, 664, 196, 788, METAL)                # sheen down one side
    cv.arc(124, 716, 30, 1.2, 5.1, 13, INK)           # handles
    cv.arc(352, 716, 30, -2.0, 1.9, 13, INK)
    cv.ellipse(238, 660, 116, 34, INK)
    cv.ellipse(238, 658, 108, 29, METAL)
    cv.ellipse(238, 658, 96, 24, BROTH)
    cv.ellipse(206, 652, 52, 14, BROTH_L)
    for x, y, r in ((196, 662, 9), (252, 650, 7), (288, 664, 8)):
        cv.circle(x, y, r, BROTH_L)                   # simmering bubbles
    cv.rect(204, 704, 272, 752, CREAM)                # paper label on the pot
    cv.rect(216, 716, 260, 724, RED)
    cv.rect(224, 732, 252, 739, (96, 64, 48))
    steam(cv, 164, 622, height=104, sway=-20)
    steam(cv, 316, 618, height=92, sway=18)

    # ---- front arms first, so the counter bowls hide their origins ----
    cv.polygon([(118, 856), (252, 840), (272, 912), (140, 932)], INK)
    cv.polygon([(126, 862), (244, 848), (260, 904), (148, 922)],
               (240, 246, 250))                              # the cloth
    cv.line((146, 882), (248, 868), 7, (120, 170, 220))
    cv.line((154, 902), (254, 888), 7, (120, 170, 220))
    arm(cv, [(372, 800), (282, 850), (222, 880)], 32, 20)   # wipe arm on cloth
    sparkle(cv, 104, 828, 15)
    sparkle(cv, 302, 834, 11)

    arm(cv, [(748, 826), (826, 792), (868, 756)], 32, 19)   # bell arm
    cv.ellipse(898, 796, 58, 16, INK)                        # bell base
    cv.ellipse(898, 792, 52, 13, GOLD)
    cv.ellipse(898, 792, 46, 44, INK, y_hi=792)
    cv.ellipse(898, 792, 40, 38, GOLD, y_hi=792)
    cv.ellipse(882, 768, 15, 20, (255, 226, 150))
    cv.circle(898, 748, 11, INK)                             # button being pressed
    cv.circle(898, 748, 7, RED)
    for r in (30, 50):                                       # ding! arcs
        cv.arc(898, 748, r, -2.4, -0.75, 6, CREAM, alpha=0.85)

    # ---- bowls on the counter, ready to go out ----
    bowl(cv, 478, 786, 216)
    steam(cv, 448, 742, height=92, sway=18)
    steam(cv, 512, 738, height=110, sway=-16)
    bowl(cv, 700, 790, 200)
    steam(cv, 724, 746, height=96, sway=20)

    # ---- warm vignette to pull the eye to the chef ----
    for i in range(26):
        a = 0.05 * (1 - i / 26)
        cv.rect(0, i * 6, 1024, i * 6 + 6, (30, 14, 20), alpha=a)
        cv.rect(0, 1024 - i * 6 - 6, 1024, 1024 - i * 6, (30, 14, 20), alpha=a)
        cv.rect(i * 6, 0, i * 6 + 6, 1024, (30, 14, 20), alpha=a)
        cv.rect(1024 - i * 6 - 6, 0, 1024 - i * 6, 1024, (30, 14, 20), alpha=a)

    return cv.downsample()


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), draw())


if __name__ == "__main__":
    main()
