#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted robot's first sourdough.

Draws one deterministic 1024x1024 PNG using only the Python standard
library: a supersampled software framebuffer, shape primitives, soft
shading, and a hand-written PNG encoder (zlib + struct).
No network, no randomness from the clock, no external images.
Output: $MAKEFUN_OUTPUT_DIR/entry.png (default /output/entry.png).
"""
import math
import os
import struct
import zlib

SS = 2                      # supersampling factor
SIZE = 1024
W = H = SIZE * SS
buf = bytearray(W * H * 3)

# ---------------------------------------------------------------- palette
OUTLINE = (96, 58, 36)      # warm brown cartoon outline
CREAM_HI = (255, 248, 233)
CREAM_LO = (240, 216, 182)
TEAL = (62, 124, 118)
TEAL_DK = (40, 88, 86)
SCREEN_HI = (46, 74, 78)
SCREEN_LO = (23, 42, 48)
GLOW = (255, 199, 88)
CORAL = (240, 122, 96)
PINK = (248, 158, 140)
WOOD_HI = (196, 132, 76)
WOOD_LO = (150, 92, 50)
CRUST_HI = (228, 160, 80)
CRUST_LO = (172, 98, 40)
FLOUR = (255, 252, 244)
APRON_HI = (96, 156, 142)
APRON_LO = (66, 122, 112)


def lerp(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


# ------------------------------------------------------------- framebuffer
def span(y, x0, x1, color, alpha=255):
    """Fill a horizontal span in supersampled pixel coordinates."""
    if y < 0 or y >= H:
        return
    if x0 < 0:
        x0 = 0
    if x1 > W:
        x1 = W
    if x1 <= x0:
        return
    base = (y * W + x0) * 3
    n = x1 - x0
    if alpha >= 255:
        buf[base:base + n * 3] = bytes(color) * n
    elif alpha > 0:
        ia = 255 - alpha
        r, g, b = color
        for i in range(base, base + n * 3, 3):
            buf[i] = (r * alpha + buf[i] * ia) // 255
            buf[i + 1] = (g * alpha + buf[i + 1] * ia) // 255
            buf[i + 2] = (b * alpha + buf[i + 2] * ia) // 255


def blend_px(x, y, color, alpha):
    if 0 <= x < W and 0 <= y < H and alpha > 0:
        i = (y * W + x) * 3
        if alpha >= 255:
            buf[i], buf[i + 1], buf[i + 2] = color
        else:
            ia = 255 - alpha
            buf[i] = (color[0] * alpha + buf[i] * ia) // 255
            buf[i + 1] = (color[1] * alpha + buf[i + 1] * ia) // 255
            buf[i + 2] = (color[2] * alpha + buf[i + 2] * ia) // 255


# --------------------------------------------------------------- primitives
# All shape coordinates below are in 1024x1024 design space.
def ellipse(cx, cy, rx, ry, color, alpha=255, grad=None, clip=None):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    if clip:
        y0 = max(y0, int(clip[1] * SS)); y1 = min(y1, int(clip[3] * SS))
    for y in range(y0, y1 + 1):
        t = (y - cy) / ry if ry else 0.0
        if abs(t) > 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        c = lerp(color, grad, (t + 1.0) / 2.0) if grad else color
        xa, xb = int(cx - dx), int(cx + dx)
        if clip:
            xa = max(xa, int(clip[0] * SS)); xb = min(xb, int(clip[2] * SS))
        span(y, xa, xb, c, alpha)


def circle(cx, cy, r, color, alpha=255, grad=None):
    ellipse(cx, cy, r, r, color, alpha, grad)


def rrect(x0, y0, x1, y1, r, color, alpha=255, grad=None):
    x0, y0, x1, y1, r = x0 * SS, y0 * SS, x1 * SS, y1 * SS, r * SS
    for y in range(int(y0), int(y1) + 1):
        if y < y0 + r:
            dy = (y0 + r - y) / r
            inset = r - r * math.sqrt(max(0.0, 1.0 - dy * dy))
        elif y > y1 - r:
            dy = (y - (y1 - r)) / r
            inset = r - r * math.sqrt(max(0.0, 1.0 - dy * dy))
        else:
            inset = 0.0
        t = (y - y0) / max(1.0, (y1 - y0))
        c = lerp(color, grad, t) if grad else color
        span(y, int(x0 + inset), int(x1 - inset), c, alpha)


def poly(points, color, alpha=255, grad=None):
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    y_top, y_bot = min(ys), max(ys)
    for y in range(int(y_top), int(y_bot) + 1):
        nodes = []
        n = len(pts)
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            if (ay <= y < by) or (by <= y < ay):
                nodes.append(ax + (y - ay) * (bx - ax) / (by - ay))
        nodes.sort()
        t = (y - y_top) / max(1.0, (y_bot - y_top))
        c = lerp(color, grad, t) if grad else color
        for i in range(0, len(nodes) - 1, 2):
            span(y, int(nodes[i]), int(nodes[i + 1]), c, alpha)


def _rot_bbox(cx, cy, hw, hh, ang):
    ca, sa = abs(math.cos(ang)), abs(math.sin(ang))
    ex = hw * ca + hh * sa
    ey = hw * sa + hh * ca
    return (int((cx - ex) * SS), int((cy - ey) * SS),
            int((cx + ex) * SS), int((cy + ey) * SS))


def rot_ellipse(cx, cy, rx, ry, deg, color, alpha=255, grad=None):
    ang = math.radians(deg)
    ca, sa = math.cos(ang), math.sin(ang)
    x0, y0, x1, y1 = _rot_bbox(cx, cy, rx, ry, ang)
    for y in range(y0, y1 + 1):
        dy = y / SS - cy
        for x in range(x0, x1 + 1):
            dx = x / SS - cx
            lx = dx * ca + dy * sa
            ly = -dx * sa + dy * ca
            q = (lx / rx) ** 2 + (ly / ry) ** 2
            if q <= 1.0:
                c = lerp(color, grad, (ly / ry + 1.0) / 2.0) if grad else color
                blend_px(x, y, c, alpha)


def rot_rrect(cx, cy, w, h, r, deg, color, alpha=255, grad=None):
    ang = math.radians(deg)
    ca, sa = math.cos(ang), math.sin(ang)
    hw, hh = w / 2.0, h / 2.0
    x0, y0, x1, y1 = _rot_bbox(cx, cy, hw, hh, ang)
    for y in range(y0, y1 + 1):
        dy = y / SS - cy
        for x in range(x0, x1 + 1):
            dx = x / SS - cx
            lx = dx * ca + dy * sa
            ly = -dx * sa + dy * ca
            qx = abs(lx) - (hw - r)
            qy = abs(ly) - (hh - r)
            sdf = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
            if sdf <= 0.0:
                c = lerp(color, grad, (ly / hh + 1.0) / 2.0) if grad else color
                blend_px(x, y, c, alpha)


def capsule(x0, y0, x1, y1, r, color, alpha=255):
    bx0 = int((min(x0, x1) - r) * SS)
    bx1 = int((max(x0, x1) + r) * SS)
    by0 = int((min(y0, y1) - r) * SS)
    by1 = int((max(y0, y1) + r) * SS)
    vx, vy = x1 - x0, y1 - y0
    vv = vx * vx + vy * vy or 1.0
    r2 = r * r
    for y in range(by0, by1 + 1):
        py = y / SS
        for x in range(bx0, bx1 + 1):
            px = x / SS
            t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / vv))
            ddx = px - (x0 + t * vx)
            ddy = py - (y0 + t * vy)
            if ddx * ddx + ddy * ddy <= r2:
                blend_px(x, y, color, alpha)


def bezier(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


def stroke(points, r, color, alpha=255):
    for i in range(len(points) - 1):
        capsule(points[i][0], points[i][1],
                points[i + 1][0], points[i + 1][1], r, color, alpha)
    for px, py in points[::max(1, len(points) // 8)]:
        circle(px, py, r, color, alpha)


def arc(cx, cy, rx, ry, a0, a1, r, color, alpha=255, n=36):
    pts = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    stroke(pts, r, color, alpha)


def star(cx, cy, r, color, alpha=255):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    poly(pts, color, alpha)


class LCG:
    """Tiny deterministic pseudo-random generator (fixed seed)."""
    def __init__(self, seed):
        self.s = seed & 0x7FFFFFFF

    def next(self):
        self.s = (1103515245 * self.s + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF

    def between(self, a, b):
        return a + (b - a) * self.next()


def speckles(rng, cx, cy, rx, ry, count, rmin, rmax, color, alpha):
    for _ in range(count):
        a = rng.next() * 2 * math.pi
        d = math.sqrt(rng.next())
        circle(cx + rx * d * math.cos(a), cy + ry * d * math.sin(a),
               rng.between(rmin, rmax), color, alpha)


# ------------------------------------------------------------------- scene
def draw_background():
    # warm wall
    for y in range(0, int(800 * SS)):
        t = y / (800 * SS)
        span(y, 0, W, lerp((250, 222, 178), (233, 172, 120), t))
    # wooden floor
    for y in range(int(800 * SS), H):
        t = (y - 800 * SS) / (224 * SS)
        span(y, 0, W, lerp((198, 140, 90), (158, 100, 60), t))
    for fy in (852, 908, 968):
        rrect(0, fy, 1024, fy + 4, 2, (110, 64, 38), 120)
    for fx, fy in ((180, 800), (620, 852), (330, 908), (800, 908), (140, 968), (560, 968)):
        rrect(fx, fy, fx + 4, fy + 52, 2, (110, 64, 38), 90)
    rrect(0, 788, 1024, 802, 2, (255, 240, 214), 200)   # baseboard

    # tiled backsplash
    rrect(0, 512, 1024, 612, 0, (246, 226, 192), 160)
    for tx in range(64, 1024, 64):
        rrect(tx, 512, tx + 3, 612, 1, (214, 182, 140), 130)
    rrect(0, 560, 1024, 563, 1, (214, 182, 140), 130)

    # kitchen counters left and right (robot stands in front, centre)
    for x0, x1 in ((28, 356), (668, 996)):
        rrect(x0 - 6, 606, x1 + 6, 640, 10, OUTLINE)
        rrect(x0 - 6, 606, x1 + 6, 636, 10, WOOD_HI, 255, WOOD_LO)
        rrect(x0, 636, x1, 792, 6, (238, 210, 170), 255, (220, 184, 140))
        mid = (x0 + x1) // 2
        rrect(x0 + 22, 662, mid - 14, 766, 10, (228, 196, 152), 255, (210, 172, 126))
        rrect(mid + 14, 662, x1 - 22, 766, 10, (228, 196, 152), 255, (210, 172, 126))
        circle(mid - 34, 714, 8, TEAL)
        circle(mid + 34, 714, 8, TEAL)

    # arched window, morning light
    ellipse(212, 222, 122, 122, OUTLINE)
    rrect(90, 222, 334, 528, 8, OUTLINE)
    ellipse(212, 222, 112, 112, (255, 240, 204), 255, (252, 210, 156))
    rrect(100, 222, 324, 518, 6, (255, 236, 198), 255, (250, 204, 150))
    circle(272, 196, 52, (255, 214, 130), 110)          # sun glow
    circle(272, 196, 34, (255, 226, 156))
    ellipse(150, 505, 130, 62, (168, 186, 130), clip=(100, 110, 324, 518))
    ellipse(305, 518, 120, 54, (146, 172, 116), clip=(100, 110, 324, 518))
    rrect(204, 116, 220, 518, 6, (122, 88, 58))         # mullions
    rrect(100, 316, 324, 332, 6, (122, 88, 58))
    rrect(78, 518, 346, 542, 10, WOOD_HI, 255, WOOD_LO)  # sill
    # small herb pot on the sill
    poly([(128, 486), (176, 486), (168, 520), (136, 520)], (196, 110, 72))
    for lx, ly, lr in ((136, 466, 20), (160, 452, 24), (178, 470, 18)):
        ellipse(lx, ly, lr, lr * 0.72, (104, 156, 96))

    # shaft of sunlight across the room
    poly([(330, 250), (640, 800), (440, 820), (215, 460)], (255, 246, 214), 34)

    # wall clock
    circle(848, 142, 58, OUTLINE)
    circle(848, 142, 52, (255, 246, 228))
    for i in range(12):
        a = math.radians(i * 30)
        circle(848 + 42 * math.sin(a), 142 - 42 * math.cos(a), 3.4, (150, 110, 74))
    capsule(848, 142, 848, 108, 5, OUTLINE)
    capsule(848, 142, 876, 154, 5, OUTLINE)
    circle(848, 142, 7, CORAL)

    # mixing bowl with eggs on the right counter
    ellipse(838, 612, 86, 16, (120, 76, 44), 90)
    poly([(764, 566), (912, 566), (884, 612), (792, 612)], OUTLINE)
    poly([(770, 568), (906, 568), (882, 608), (794, 608)], (206, 112, 78), 255, (178, 90, 60))
    ellipse(838, 568, 68, 14, (250, 238, 210))
    for exx, eyy in ((806, 556), (838, 548), (870, 556)):
        ellipse(exx, eyy, 17, 21, (255, 248, 232))
        ellipse(exx - 5, eyy - 7, 6, 8, (255, 255, 255), 180)


def draw_flour_sack(rng):
    ellipse(222, 926, 158, 26, (90, 50, 30), 80)        # shadow
    # slumped sack body lying on its side, defeated
    rot_rrect(208, 856, 268, 154, 58, -9, OUTLINE)
    rot_rrect(208, 856, 258, 144, 54, -9, (224, 194, 150), 255, (198, 162, 114))
    # wrinkle strokes
    stroke(bezier((118, 812), (150, 850), (150, 884), (126, 912)), 4,
           (178, 142, 96), 170)
    stroke(bezier((262, 796), (288, 834), (288, 872), (268, 902)), 4,
           (178, 142, 96), 150)
    # folded cuff and dark mouth at the right end
    rot_rrect(326, 828, 66, 128, 28, -9, (206, 172, 124))
    rot_ellipse(348, 824, 27, 52, -9, (110, 80, 50))
    ellipse(368, 890, 40, 15, FLOUR)
    # label with a wheat stalk
    rot_rrect(188, 852, 106, 84, 12, -9, (250, 238, 210))
    capsule(188, 884, 182, 822, 4, (196, 146, 72))
    for i in range(4):
        wy = 876 - i * 15
        ellipse(172, wy, 13, 7, (222, 172, 88))
        ellipse(198, wy - 6, 13, 7, (222, 172, 88))
    # patch
    rot_rrect(104, 902, 54, 38, 8, 10, (198, 132, 96))
    # spilled flour mound + trail to the robot's feet
    ellipse(384, 910, 92, 28, FLOUR)
    ellipse(338, 892, 64, 30, FLOUR)
    ellipse(442, 924, 76, 18, FLOUR, 220)
    speckles(rng, 368, 906, 150, 32, 80, 1.5, 4.5, FLOUR, 200)
    speckles(rng, 208, 824, 116, 56, 44, 1.5, 4.0, FLOUR, 165)


def draw_rolling_pin(rng):
    ellipse(812, 940, 130, 20, (90, 50, 30), 70)
    capsule(716, 928, 908, 900, 19, OUTLINE)
    capsule(716, 928, 908, 900, 16, (216, 170, 116))
    capsule(688, 934, 720, 928, 8, (160, 104, 62))
    capsule(904, 901, 938, 894, 8, (160, 104, 62))
    speckles(rng, 812, 912, 90, 16, 36, 1.5, 4.0, FLOUR, 190)


def draw_robot(rng):
    ellipse(512, 928, 238, 34, (90, 50, 30), 85)        # ground shadow

    # legs and feet (wide, proud stance)
    capsule(462, 776, 444, 884, 34, OUTLINE)
    capsule(462, 776, 444, 884, 29, TEAL_DK)
    capsule(562, 776, 584, 884, 34, OUTLINE)
    capsule(562, 776, 584, 884, 29, TEAL_DK)
    ellipse(432, 902, 62, 26, OUTLINE)
    ellipse(432, 898, 58, 23, TEAL_DK, 255, (28, 64, 64))
    ellipse(600, 902, 62, 26, OUTLINE)
    ellipse(600, 898, 58, 23, TEAL_DK, 255, (28, 64, 64))
    ellipse(414, 890, 26, 9, (120, 170, 164), 160)
    ellipse(582, 890, 26, 9, (120, 170, 164), 160)
    speckles(rng, 500, 905, 170, 22, 60, 1.5, 4.0, FLOUR, 180)

    # arms raised high, holding the board (drawn before torso/head overlap)
    for sx, ex, ey, hx, hy in ((414, 330, 462, 388, 262),
                               (612, 698, 442, 652, 306)):
        capsule(sx, 596, ex, ey, 34, OUTLINE)
        capsule(sx, 596, ex, ey, 28, CREAM_LO)
        capsule(ex, ey, hx, hy, 30, OUTLINE)
        capsule(ex, ey, hx, hy, 24, CREAM_HI)
        circle(ex, ey, 27, OUTLINE)
        circle(ex, ey, 22, TEAL)
        circle(ex, ey, 9, TEAL_DK)
    speckles(rng, 350, 380, 46, 90, 34, 1.5, 4.0, FLOUR, 170)
    speckles(rng, 690, 380, 46, 84, 34, 1.5, 4.0, FLOUR, 170)

    # torso
    rrect(392, 538, 632, 806, 76, OUTLINE)
    rrect(398, 544, 626, 800, 70, CREAM_HI, 255, CREAM_LO)
    ellipse(512, 792, 104, 26, (226, 196, 156), 160)    # belly shading
    for shx in (404, 620):
        circle(shx, 592, 29, OUTLINE)
        circle(shx, 592, 24, TEAL)
        circle(shx, 592, 9, TEAL_DK)

    # apron
    capsule(452, 556, 468, 606, 13, TEAL_DK)            # straps
    capsule(572, 556, 556, 606, 13, TEAL_DK)
    apron = [(446, 596), (578, 596), (606, 748), (592, 794),
             (432, 794), (418, 748)]
    poly([(x, y + 5) for x, y in apron], OUTLINE)
    poly(apron, APRON_HI, 255, APRON_LO)
    rrect(446, 588, 578, 618, 14, TEAL)                 # apron bib top
    # little stitched heart on the bib
    circle(500, 600, 9, (250, 238, 210))
    circle(518, 600, 9, (250, 238, 210))
    poly([(492, 604), (526, 604), (509, 624)], (250, 238, 210))
    # pocket with a wooden spoon peeking out
    capsule(548, 706, 584, 640, 9, (170, 112, 64))
    rot_ellipse(586, 632, 11, 17, 24, (196, 140, 84))
    rrect(464, 692, 560, 770, 16, OUTLINE)
    rrect(470, 698, 554, 764, 12, (76, 134, 122), 255, (58, 110, 100))
    for dx in range(482, 548, 16):                      # stitching
        capsule(dx, 710, dx + 8, 710, 2.6, (250, 238, 210), 200)
    # flour battle damage on the apron: patches, a handprint, speckles
    for px, py, pr in ((462, 646, 26), (492, 658, 22), (476, 634, 18),
                       (536, 750, 20), (560, 738, 16), (470, 778, 24),
                       (502, 786, 20), (448, 706, 15)):
        ellipse(px, py, pr, pr * 0.68, FLOUR, 165)
    ellipse(540, 656, 17, 20, FLOUR, 225)               # handprint palm
    for fx, fy in ((522, 630), (536, 624), (550, 626), (562, 634)):
        capsule(540, 650, fx, fy, 5.5, FLOUR, 225)
    speckles(rng, 512, 700, 86, 96, 110, 1.5, 4.5, FLOUR, 190)

    # neck + collar
    rrect(484, 512, 540, 562, 12, TEAL_DK)
    ellipse(512, 556, 58, 18, TEAL)

    # antenna (ball peeks below the board)
    capsule(512, 344, 512, 302, 7, TEAL_DK)
    circle(512, 292, 17, OUTLINE)
    circle(512, 292, 14, CORAL)
    circle(506, 286, 5, (255, 214, 190))

    # ear caps
    for ex in (380, 644):
        circle(ex, 458, 36, OUTLINE)
        circle(ex, 458, 31, TEAL)
        circle(ex, 458, 14, CORAL)

    # head
    rrect(378, 332, 646, 552, 88, OUTLINE)
    rrect(385, 339, 639, 545, 82, CREAM_HI, 255, CREAM_LO)
    ellipse(446, 386, 52, 30, (255, 255, 250), 130)     # enamel highlight
    # flour cap dumped on top of the head
    ellipse(590, 346, 44, 20, FLOUR, 215)
    ellipse(620, 362, 27, 16, FLOUR, 195)
    ellipse(548, 342, 30, 16, FLOUR, 205)
    speckles(rng, 560, 380, 80, 44, 46, 1.5, 4.0, FLOUR, 200)

    # face screen
    rrect(418, 378, 606, 516, 58, TEAL_DK)
    rrect(425, 385, 599, 509, 52, SCREEN_HI, 255, SCREEN_LO)
    # one glowing eye, squinting with pride (happy arc, thin and clear)
    arc(512, 456, 48, 38, 190, 350, 17, GLOW, 42)      # soft glow
    arc(512, 456, 48, 38, 192, 348, 10.5, GLOW)
    arc(512, 456, 48, 38, 210, 330, 5, (255, 240, 196))
    circle(566, 428, 5, (255, 240, 196))                # sparkle tick
    # smug little smile, well below the eye
    stroke(bezier((490, 490), (504, 502), (522, 502), (536, 488)), 6.5,
           (255, 232, 190))
    # blush
    ellipse(452, 484, 20, 11, PINK, 165)
    ellipse(572, 484, 20, 11, PINK, 165)
    # flour smudge across the screen corner + cheek streak
    rot_ellipse(442, 400, 28, 15, -18, FLOUR, 150)
    rot_ellipse(604, 470, 20, 44, 14, FLOUR, 150)
    speckles(rng, 470, 430, 66, 52, 22, 1.4, 3.4, FLOUR, 155)


def draw_board_and_loaf(rng):
    # board, tilted so the loaf is sliding toward the low (right) end
    rot_rrect(512, 242, 574, 46, 20, 10, OUTLINE)
    rot_rrect(512, 240, 562, 38, 17, 10, (214, 158, 98), 255, WOOD_LO)
    for off in (-14, 0, 14):                            # wood grain
        a = math.radians(10)
        gx, gy = -math.sin(a) * off, math.cos(a) * off
        capsule(512 - 252 * math.cos(a) + gx, 240 - 252 * math.sin(a) + gy,
                512 + 252 * math.cos(a) + gx, 240 + 252 * math.sin(a) + gy,
                2.6, (132, 82, 44), 130)
    # loaf shadow on the board
    rot_ellipse(592, 242, 168, 24, 10, (96, 54, 26), 110)

    # the sourdough itself: oversized, golden, tipping as it slides
    rot_ellipse(588, 164, 182, 94, 17, OUTLINE)
    rot_ellipse(588, 162, 175, 88, 17, CRUST_HI, 255, CRUST_LO)
    # pale flour dusting on top of the crust
    rot_ellipse(552, 104, 92, 30, 13, FLOUR, 60)
    rot_ellipse(652, 122, 58, 24, 19, FLOUR, 52)
    # one long scored slash along the top, pale inside (classic sourdough)
    stroke(bezier((478, 158), (548, 124), (636, 116), (700, 136)), 11,
           (122, 70, 30), 210)
    stroke(bezier((482, 152), (550, 119), (636, 111), (696, 130)), 7,
           (248, 224, 174))
    stroke(bezier((512, 138), (578, 110), (646, 106), (692, 120)), 4,
           (255, 240, 205), 200)
    # crust highlight + speckles
    rot_ellipse(514, 140, 76, 26, 15, (255, 206, 128), 70)
    speckles(rng, 588, 152, 150, 66, 34, 1.6, 3.8, (255, 230, 190), 120)

    # mittens gripping the board edge, fingers curled over the front
    for hx, hy in ((388, 262), (652, 306)):
        circle(hx, hy, 36, OUTLINE)
        circle(hx, hy, 31, CREAM_HI)
        for fi in range(3):
            capsule(hx - 18 + fi * 17, hy - 6, hx - 20 + fi * 17, hy - 34,
                    8.5, OUTLINE)
            capsule(hx - 18 + fi * 17, hy - 6, hx - 20 + fi * 17, hy - 33,
                    6.5, TEAL)

    # crumbs escaping off the low end + motion ticks
    for cx, cy, cr in ((782, 318, 10), (812, 362, 8), (756, 372, 7), (798, 412, 6)):
        circle(cx, cy, cr, CRUST_LO)
        circle(cx - cr * 0.3, cy - cr * 0.3, cr * 0.55, CRUST_HI)

    # steam curls (one heart-shaped) + proud sparkles
    stroke(bezier((452, 84), (424, 58), (478, 44), (452, 16)), 7,
           (255, 250, 238), 175)
    stroke(bezier((648, 92), (622, 64), (674, 52), (650, 24)), 7,
           (255, 250, 238), 175)
    circle(536, 38, 13, (250, 170, 150), 190)           # heart steam
    circle(560, 38, 13, (250, 170, 150), 190)
    poly([(524, 44), (572, 44), (548, 72)], (250, 170, 150), 190)
    star(292, 150, 24, (255, 214, 120))
    star(748, 108, 20, (255, 214, 120))
    star(706, 252, 15, (255, 226, 150))
    star(330, 300, 14, (255, 226, 150))


def draw_atmosphere(rng):
    # flour motes drifting in the sunlight
    speckles(rng, 430, 430, 300, 300, 52, 1.4, 3.2, (255, 250, 236), 82)
    speckles(rng, 512, 240, 330, 150, 34, 1.4, 3.2, FLOUR, 105)


# ------------------------------------------------------------------- output
def downscale_and_grade():
    """Box-downscale 2x and apply a warm vignette."""
    out = bytearray(SIZE * SIZE * 3)
    cx = cy = SIZE / 2.0
    maxd = math.hypot(cx, cy)
    for y in range(SIZE):
        dy = (y - cy) / maxd
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        orow = y * SIZE * 3
        for x in range(SIZE):
            dx = (x - cx) / maxd
            vig = 1.0 - 0.15 * (dx * dx + dy * dy) * 2.0
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            o = orow + 3 * x
            for c in range(3):
                v = (buf[i0 + c] + buf[i0 + 3 + c] +
                     buf[i1 + c] + buf[i1 + 3 + c]) // 4
                out[o + c] = max(0, min(255, int(v * vig)))
    return out


def write_png(path, pixels):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)                                   # filter: none
        raw.extend(pixels[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    rng = LCG(20261215)
    draw_background()
    draw_flour_sack(rng)
    draw_rolling_pin(rng)
    draw_robot(rng)
    draw_board_and_loaf(rng)
    draw_atmosphere(rng)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), downscale_and_grade())


if __name__ == "__main__":
    main()
