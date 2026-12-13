#!/usr/bin/env python3
"""One 1024x1024 PNG: a perfectly innocent cat, wrapped in toilet paper.

Pure standard library, deterministic, no network. The scene is drawn with
flat shapes at 2x supersampling and box-downsampled for anti-aliasing.
"""
import math
import os
import struct
import zlib
from pathlib import Path

SS = 2
W = H = 1024
SW = W * SS

INK = (43, 34, 38)
WALL_TOP = (31, 105, 116)
WALL_BOT = (22, 82, 95)
GLOW = (255, 238, 196)
FLOOR = (176, 120, 74)
FLOOR_D = (150, 98, 58)
BASE = (240, 226, 198)
ORANGE = (242, 143, 54)
ORANGE_D = (196, 98, 36)
ORANGE_L = (250, 170, 92)
CREAM = (255, 240, 214)
PINK = (244, 140, 150)
NOSE = (224, 92, 108)
PAPER = (252, 252, 250)
PAPER_SH = (214, 220, 224)
PAPER_LINE = (168, 178, 186)
CORE = (176, 128, 84)
CORE_D = (120, 82, 50)
SHADOW = (16, 58, 68)


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SW * 3)

    def span(self, x0, x1, y, color, alpha=255):
        if y < 0 or y >= SW:
            return
        x0 = max(0, int(x0))
        x1 = min(SW - 1, int(x1))
        if x1 < x0:
            return
        base = (y * SW + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            a = alpha / 255.0
            for i in range(base, base + n * 3, 3):
                self.px[i] = int(self.px[i] * (1 - a) + color[0] * a)
                self.px[i + 1] = int(self.px[i + 1] * (1 - a) + color[1] * a)
                self.px[i + 2] = int(self.px[i + 2] * (1 - a) + color[2] * a)

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self.span(x0 * SS, x1 * SS, y, color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=255):
        for yy in range(int(y0), int(y1) + 1):
            dy = 0
            if yy < y0 + r:
                dy = (y0 + r) - yy
            elif yy > y1 - r:
                dy = yy - (y1 - r)
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0
            for y in range(yy * SS, yy * SS + SS):
                self.span((x0 + inset) * SS, (x1 - inset) * SS, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            for y in range(yy * SS, yy * SS + SS):
                self.span((cx - dx) * SS, (cx + dx) * SS, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if y1 == y2:
                    continue
                if min(y1, y2) <= yy < max(y1, y2):
                    xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                for y in range(yy * SS, yy * SS + SS):
                    self.span(xs[i] * SS, xs[i + 1] * SS, y, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=255):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * 2))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, color, alpha)

    def path(self, pts, width, color, alpha=255):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], width, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=255):
        steps = 90
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def outline_ellipse(self, cx, cy, rx, ry, width, color):
        self.arc(cx, cy, rx, ry, 0, 2 * math.pi, width, color)


def bez(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


# cat body geometry (shared by the body shape and the paper bands)
BODY_CX, BODY_CY, BODY_RX, BODY_RY = 622, 692, 252, 238


def body_half(y):
    t = (y - BODY_CY) / BODY_RY
    return BODY_RX * math.sqrt(max(0.0, 1 - t * t))


def paper_band(c, y_mid, height, slope):
    """One toilet-paper wrap across the cat's torso, clipped to the body."""
    top, bot = [], []
    for i in range(41):
        f = i / 40
        y_t = y_mid - height / 2
        y_b = y_mid + height / 2
        x_t = BODY_CX - body_half(y_t) + 2 * body_half(y_t) * f
        x_b = BODY_CX - body_half(y_b) + 2 * body_half(y_b) * f
        sag = 14 * math.sin(math.pi * f)          # paper sags in the middle
        top.append((x_t, y_t + slope * (x_t - BODY_CX) + sag))
        bot.append((x_b, y_b + slope * (x_b - BODY_CX) + sag))
    c.poly(top + bot[::-1], PAPER)
    c.path(top, 6, PAPER_LINE)
    c.path(bot, 6, PAPER_LINE)
    # perforation lines: short dashed cuts across the sheet, widely spaced
    for i in range(1, 5):
        f = i / 5
        x = BODY_CX - body_half(y_mid) + 2 * body_half(y_mid) * f
        y = y_mid + slope * (x - BODY_CX) + 14 * math.sin(math.pi * f)
        for k in range(3):
            y0 = y - height / 2 + 9 + k * (height - 18) / 3
            c.line(x, y0, x, y0 + (height - 18) / 6, 5, PAPER_LINE)


def draw():
    c = Canvas()
    # room: teal wall, warm floor, plain baseboard
    for yy in range(0, 792):
        t = yy / 791
        col = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                    for i in range(3))
        c.rect(0, yy, 1023, yy, col)
    c.rect(0, 792, 1023, 1023, FLOOR)
    for yy in (852, 922, 986):
        c.rect(0, yy, 1023, yy + 5, FLOOR_D)
    c.rect(0, 764, 1023, 792, BASE)
    # a soft halo of light behind the blameless cat
    c.ellipse(622, 470, 355, 405, GLOW, alpha=34)
    # floor shadow under cat and roll
    c.ellipse(622, 928, 300, 42, SHADOW, alpha=90)
    c.ellipse(188, 884, 140, 30, SHADOW, alpha=90)

    # (the paper strand from roll to cat is drawn over the haunch below,
    #  once the cat exists, so the connection stays visible)

    # ---- the cat: prim sit, everything neat except the paper ------------
    # tail curled tidily around the right side, tip resting by the paws
    tail = (bez((838, 800), (905, 860), (880, 925), (800, 938)) +
            bez((800, 938), (750, 945), (715, 938), (700, 922))[1:])
    c.path(tail, 52, INK)
    c.path(tail, 42, ORANGE)
    for p in ((878, 862), (862, 902), (820, 930)):
        c.line(p[0] - 14, p[1] - 16, p[0] + 16, p[1] + 14, 11, ORANGE_D)
    c.circle(700, 922, 21, CREAM)

    # haunches and torso
    c.ellipse(448, 822, 112, 100, ORANGE)
    c.ellipse(796, 822, 112, 100, ORANGE)
    c.ellipse(BODY_CX, BODY_CY, BODY_RX, BODY_RY, ORANGE)
    c.outline_ellipse(BODY_CX, BODY_CY, BODY_RX, BODY_RY, 7, INK)
    for s in (-1, 1):  # a few tabby stripes low on each haunch
        for k in range(2):
            c.line(BODY_CX + s * (196 + k * 26), 866 + k * 8,
                   BODY_CX + s * (176 + k * 26), 892 + k * 8, 10, ORANGE_D)
    # cream chest, visible above the top wrap
    c.ellipse(622, 548, 104, 118, CREAM)

    # ears (behind the head)
    for s in (-1, 1):
        ear = [(622 + s * 168, 268), (622 + s * 138, 92), (622 + s * 38, 196)]
        c.poly(ear, ORANGE)
        c.path(ear + [ear[0]], 7, INK)
        inner = [(622 + s * 138, 240), (622 + s * 124, 138), (622 + s * 66, 202)]
        c.poly(inner, PINK)
    # head
    c.ellipse(622, 338, 198, 172, ORANGE)
    c.outline_ellipse(622, 338, 198, 172, 7, INK)
    c.ellipse(622, 420, 118, 78, CREAM)               # muzzle / chin patch
    for dx in (-52, 0, 52):                            # forehead stripes
        c.line(622 + dx, 196, 622 + dx, 240, 13, ORANGE_D)
    for s in (-1, 1):                                  # cheek stripes
        c.line(622 + s * 178, 368, 622 + s * 140, 378, 11, ORANGE_D)
        c.line(622 + s * 172, 404, 622 + s * 138, 408, 11, ORANGE_D)

    # a stray strip of paper draped over one ear, hanging by the cheek
    drape = bez((512, 150), (452, 210), (438, 300), (462, 392))
    c.path(drape, 58, PAPER_LINE)
    c.path(drape, 48, PAPER)
    # three evenly spaced rows of dashed perforation cuts, matching the
    # body wraps, so the strip reads as toilet paper rather than a bandage
    for p in ((484, 190), (468, 262), (458, 334)):
        for dx in (-18, -6, 6):
            c.line(p[0] + dx, p[1], p[0] + dx + 9, p[1], 5, PAPER_LINE)
    torn = [(440, 386), (486, 380), (480, 416), (470, 400), (460, 420),
            (450, 402), (442, 418)]
    c.poly(torn, PAPER)                       # ragged torn lower end
    c.path(torn + [torn[0]], 5, PAPER_LINE)

    # face: eyes serenely closed, tiny contented mouth -- too calm
    for s in (-1, 1):
        c.arc(622 + s * 82, 336, 42, 30, math.pi * 0.12, math.pi * 0.88,
              11, INK)
        c.ellipse(622 + s * 132, 408, 30, 17, PINK, alpha=130)   # blush
    c.poly([(622 - 17, 392), (622 + 17, 392), (622, 412)], NOSE)
    c.arc(604, 414, 19, 15, math.pi * 0.05, math.pi * 0.95, 7, INK)
    c.arc(640, 414, 19, 15, math.pi * 0.05, math.pi * 0.95, 7, INK)
    for s in (-1, 1):                                  # whiskers
        for dy, tilt in ((-16, -14), (2, 0), (20, 14)):
            c.line(622 + s * 92, 402 + dy, 622 + s * 196, 402 + dy + tilt,
                   5, CREAM)

    # ---- the evidence, part 2: three wraps of paper around the torso ----
    paper_band(c, 606, 64, -0.045)
    paper_band(c, 696, 66, 0.05)
    paper_band(c, 788, 64, -0.03)
    # loose torn end flopping over the right side
    end = [(838, 652), (896, 676), (884, 806), (862, 782), (846, 812),
           (828, 780)]
    c.poly(end, PAPER)
    c.path(end + [end[0]], 6, PAPER_LINE)
    for yy in (706, 752):                     # dashed perforation cuts
        for dx in (0, 16, 32):
            c.line(840 + dx, yy + dx // 8, 851 + dx, yy + dx // 8, 5,
                   PAPER_LINE)
    # the strand that ties the crime together: from the roll, across the
    # floor and up the left haunch into the lowest wrap
    strand = (bez((268, 848), (352, 918), (448, 908), (478, 856)) +
              bez((478, 856), (492, 818), (452, 792), (414, 780))[1:])
    c.path(strand, 60, PAPER_LINE)
    c.path(strand, 50, PAPER)
    for p in ((352, 900), (438, 884)):        # dashed perforation cuts
        for dy in (-14, -3, 8):
            c.line(p[0], p[1] + dy, p[0], p[1] + dy + 7, 5, PAPER_LINE)

    # front legs and paws, placed neatly together in front of the wraps
    for s in (-1, 1):
        c.rrect(622 + s * 62 - 30, 796, 622 + s * 62 + 30, 916, 28, ORANGE_L)
        c.ellipse(622 + s * 62, 912, 54, 34, CREAM)
        c.outline_ellipse(622 + s * 62, 912, 54, 34, 6, INK)
        for dx in (-18, 18):
            c.line(622 + s * 62 + dx, 892, 622 + s * 62 + dx, 912, 5, INK)

    # ---- the evidence, part 3: the nearly-empty roll itself -------------
    c.circle(188, 758, 122, PAPER)
    c.outline_ellipse(188, 758, 122, 122, 7, PAPER_LINE)
    c.arc(188, 758, 96, 96, math.pi * 0.7, math.pi * 2.25, 6, PAPER_SH)
    c.arc(188, 758, 74, 74, math.pi * 1.1, math.pi * 2.6, 6, PAPER_SH)
    c.circle(188, 758, 46, CORE)
    c.outline_ellipse(188, 758, 46, 46, 6, CORE_D)
    c.circle(188, 758, 21, CORE_D)
    return c


def png_bytes(c):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        r0 = (2 * y) * SW * 3
        r1 = (2 * y + 1) * SW * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            for ch in range(3):
                raw.append((c.px[i0 + ch] + c.px[i0 + 3 + ch] +
                            c.px[i1 + ch] + c.px[i1 + 3 + ch] + 2) // 4)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def main():
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "entry.png"
    target.write_bytes(png_bytes(draw()))
    os.chmod(target, 0o644)


if __name__ == "__main__":
    main()
