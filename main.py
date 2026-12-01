#!/usr/bin/env python3
"""Melody in Frame: Show Your SYMPHONY Prelude Notes.

Renders the entrant's "Your Melody" section as one image:
  * the eight-note prelude melody on a treble staff,
  * the Melody No. (Prelude Pass number) shown large and legible,
  * the note names and solfege under the staff so every note reads at a glance.

Pure Python standard library only (the grader sandbox is python:3.13-slim,
no Pillow, no network). Deterministic: the same input always writes the same
bytes. Writes $MAKEFUN_OUTPUT_DIR/entry.png (default /output/entry.png),
1024x1024 RGB PNG, well under the 1 MiB gate.
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------- canvas
SS = 2                      # supersample factor (rendered at 2048, downsampled to 1024)
W = H = 1024
CW, CH = W * SS, H * SS     # canvas size in device pixels

NAVY_TOP = (10, 15, 46)
NAVY_BOT = (26, 34, 80)
IVORY = (251, 247, 238)
IVORY_EDGE = (238, 231, 214)
INK = (20, 27, 61)
INK_SOFT = (72, 80, 118)
GOLD = (176, 141, 60)
GOLD_DARK = (138, 109, 31)
GOLD_SOFT = (201, 170, 96)
STAFF = (42, 51, 88)


class Canvas:
    """RGB canvas of bytearray rows, drawn in 1x coordinates (scaled by SS)."""

    def __init__(self):
        self.rows = [bytearray(CW * 3) for _ in range(CH)]

    # -- low level ------------------------------------------------------
    def _set(self, x, y, color):
        if 0 <= x < CW and 0 <= y < CH:
            i = x * 3
            row = self.rows[y]
            row[i] = color[0]
            row[i + 1] = color[1]
            row[i + 2] = color[2]

    def _span(self, y, x0, x1, color):
        """Fill [x0, x1) on device row y with a solid color."""
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW, x1)
        if x1 <= x0:
            return
        row = self.rows[y]
        row[x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)

    def vgrad(self, top, bottom):
        """Vertical gradient, one solid color per device row."""
        for y in range(CH):
            t = y / (CH - 1)
            c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self.rows[y][:] = bytes(c) * CW

    # -- shapes ---------------------------------------------------------
    def disk(self, cx, cy, r, color):
        """Filled circle; cx, cy, r in 1x coordinates."""
        cx, cy, r = cx * SS, cy * SS, r * SS
        r = max(1.0, r)
        ri = int(math.ceil(r))
        y0, y1 = int(cy) - ri, int(cy) + ri
        for y in range(y0, y1 + 1):
            dy = y - cy
            dx = math.sqrt(max(0.0, r * r - dy * dy))
            self._span(y, int(cx - dx), int(cx + dx) + 1, color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        """A line with round caps, drawn as disks along the segment."""
        x0, y0, x1, y1 = x0 * SS, y0 * SS, x1 * SS, y1 * SS
        r = max(1.0, width * SS / 2.0)
        length = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(length / max(1.0, r * 0.6)))
        for i in range(steps + 1):
            t = i / steps
            self.disk((x0 + (x1 - x0) * t) / SS, (y0 + (y1 - y0) * t) / SS,
                      width / 2.0, color)

    def polyline(self, points, width, color):
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            self.thick_line(x0, y0, x1, y1, width, color)

    def bezier(self, p0, p1, p2, width, color, steps=48):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            pts.append((x, y))
        self.polyline(pts, width, color)

    def rect(self, x0, y0, x1, y1, color):
        x0, y0 = int(x0 * SS), int(y0 * SS)
        x1, y1 = int(x1 * SS), int(y1 * SS)
        for y in range(y0, y1):
            self._span(y, x0, x1, color)

    def rounded_rect(self, x0, y0, x1, y1, r, color):
        """Filled rounded rect, 1x coordinates."""
        x0, y0, x1, y1, r = x0 * SS, y0 * SS, x1 * SS, y1 * SS, r * SS
        for y in range(int(y0), int(y1)):
            # horizontal extent of the rounded rect on this row
            if y < y0 + r:
                dy = (y0 + r) - y
                dx = r - math.sqrt(max(0.0, r * r - dy * dy))
                xa, xb = x0 + dx, x1 - dx
            elif y >= y1 - r:
                dy = y - (y1 - r)
                dx = r - math.sqrt(max(0.0, r * r - dy * dy))
                xa, xb = x0 + dx, x1 - dx
            else:
                xa, xb = x0, x1
            self._span(y, int(xa), int(xb), color)

    def ellipse(self, cx, cy, rx, ry, angle_deg, color):
        """Filled rotated ellipse; angle in degrees, clockwise tilt."""
        a = math.radians(angle_deg)
        ca, sa = math.cos(a), math.sin(a)
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        x0, x1 = int(cx - rx - 2), int(cx + rx + 2)
        y0, y1 = int(cy - ry - 2), int(cy + ry + 2)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                dx, dy = x - cx, y - cy
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1.0:
                    self._set(x, y, color)

    def diamond(self, cx, cy, r, color):
        self.polyline([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy),
                       (cx, cy - r)], max(1.5, r * 0.28), color)


# ---------------------------------------------------------------- stroke font
# Single-stroke capitals + digits on a 10 x 12 grid (baseline y = 12).
# Each glyph is a list of strokes; each stroke a list of (x, y) points.
GLYPHS = {
    'A': [[(1, 12), (5, 0), (9, 12)], [(3, 8), (7, 8)]],
    'B': [[(1, 0), (1, 12)],
          [(1, 0), (7, 0), (9, 2), (9, 5), (7, 6), (1, 6)],
          [(1, 6), (7, 6), (9, 8), (9, 11), (7, 12), (1, 12)]],
    'C': [[(9, 2), (7, 0), (3, 0), (1, 2), (1, 10), (3, 12), (7, 12), (9, 10)]],
    'D': [[(1, 0), (1, 12)], [(1, 0), (6, 0), (9, 3), (9, 9), (6, 12), (1, 12)]],
    'E': [[(1, 0), (1, 12)], [(1, 0), (9, 0)], [(1, 6), (7, 6)], [(1, 12), (9, 12)]],
    'F': [[(1, 0), (1, 12)], [(1, 0), (9, 0)], [(1, 6), (7, 6)]],
    'G': [[(9, 2), (7, 0), (3, 0), (1, 2), (1, 10), (3, 12), (7, 12), (9, 10),
           (9, 6), (6, 6)]],
    'H': [[(1, 0), (1, 12)], [(9, 0), (9, 12)], [(1, 6), (9, 6)]],
    'I': [[(5, 0), (5, 12)], [(2, 0), (8, 0)], [(2, 12), (8, 12)]],
    'J': [[(8, 0), (8, 10), (6, 12), (3, 12), (1, 10)]],
    'K': [[(1, 0), (1, 12)], [(9, 0), (1, 6)], [(3, 8), (9, 12)]],
    'L': [[(1, 0), (1, 12)], [(1, 12), (9, 12)]],
    'M': [[(1, 12), (1, 0), (5, 7), (9, 0), (9, 12)]],
    'N': [[(1, 12), (1, 0), (9, 12), (9, 0)]],
    'O': [[(3, 0), (7, 0), (9, 2), (9, 10), (7, 12), (3, 12), (1, 10), (1, 2), (3, 0)]],
    'P': [[(1, 0), (1, 12)], [(1, 0), (7, 0), (9, 2), (9, 5), (7, 6), (1, 6)]],
    'Q': [[(3, 0), (7, 0), (9, 2), (9, 10), (7, 12), (3, 12), (1, 10), (1, 2), (3, 0)],
          [(6, 8), (9, 12)]],
    'R': [[(1, 0), (1, 12)], [(1, 0), (7, 0), (9, 2), (9, 5), (7, 6), (1, 6)],
          [(4, 6), (9, 12)]],
    'S': [[(9, 1), (7, 0), (3, 0), (1, 2), (1, 5), (3, 6), (7, 6), (9, 7),
           (9, 10), (7, 12), (3, 12), (1, 11)]],
    'T': [[(1, 0), (9, 0)], [(5, 0), (5, 12)]],
    'U': [[(1, 0), (1, 9), (3, 12), (7, 12), (9, 9), (9, 0)]],
    'V': [[(1, 0), (5, 12), (9, 0)]],
    'W': [[(1, 0), (3, 12), (5, 6), (7, 12), (9, 0)]],
    'X': [[(1, 0), (9, 12)], [(9, 0), (1, 12)]],
    'Y': [[(1, 0), (5, 6), (9, 0)], [(5, 6), (5, 12)]],
    'Z': [[(1, 0), (9, 0), (1, 12), (9, 12)]],
    '0': [[(3, 0), (7, 0), (9, 2), (9, 10), (7, 12), (3, 12), (1, 10), (1, 2), (3, 0)]],
    '1': [[(2, 2), (5, 0), (5, 12)], [(2, 12), (8, 12)]],
    '2': [[(2, 1), (4, 0), (7, 0), (9, 2), (9, 4), (8, 6), (1, 12), (9, 12)]],
    '3': [[(2, 1), (4, 0), (7, 0), (9, 2), (9, 5), (6, 6), (9, 7), (9, 10),
           (7, 12), (4, 12), (2, 11)], [(4, 6), (7, 6)]],
    '4': [[(7, 0), (1, 8), (9, 8)], [(7, 0), (7, 12)]],
    '5': [[(9, 0), (1, 0), (1, 6), (7, 6), (9, 8), (9, 10), (7, 12), (1, 12)]],
    '6': [[(9, 1), (7, 0), (3, 0), (1, 2), (1, 10), (3, 12), (7, 12), (9, 10),
           (9, 7), (7, 6), (3, 6), (1, 8)]],
    '7': [[(1, 0), (9, 0), (5, 12)]],
    '8': [[(3, 0), (7, 0), (9, 2), (9, 5), (7, 6), (3, 6), (1, 5), (1, 2), (3, 0)],
          [(3, 6), (7, 6), (9, 8), (9, 10), (7, 12), (3, 12), (1, 10), (1, 8), (3, 6)]],
    '9': [[(3, 0), (7, 0), (9, 2), (9, 6), (7, 7), (3, 7), (1, 5), (1, 2), (3, 0)],
          [(9, 1), (9, 10), (7, 12), (4, 12), (2, 11)]],
    '-': [[(2, 6), (8, 6)]],
    '/': [[(2, 12), (8, 0)]],
    '#': [[(3, 0), (3, 12)], [(7, 0), (7, 12)],
          [(0, 4), (10, 4)], [(0, 8), (10, 8)]],
    '(': [[(7, 0), (4, 2), (3, 6), (4, 10), (7, 12)]],
    ')': [[(3, 0), (6, 2), (7, 6), (6, 10), (3, 12)]],
    "'": [[(5, 0), (4, 4)]],
    '+': [[(5, 1), (5, 11)], [(0, 6), (10, 6)]],
}
# Dots: character -> (cx, cy, r) in grid units.
DOTS = {'.': (5, 11, 1.3), ':': None, '\u00b7': (5, 5.5, 1.3)}
ADVANCE = 10.0   # grid units per character cell (glyphs are 10 wide)


def text_width(text, cap_height, tracking=0.0):
    """Width in 1x pixels of `text` at the given cap height."""
    scale = cap_height / 12.0
    w = 0.0
    for ch in text:
        if ch == ' ':
            w += ADVANCE * 0.6 * scale
        elif ch in GLYPHS or ch in DOTS:
            w += ADVANCE * scale
        else:
            w += ADVANCE * scale
        w += tracking
    return w - tracking if text else 0.0


def draw_text(cv, text, x, y_top, cap_height, color, tracking=0.0, align='left'):
    """Draw text; (x, y_top) is the top-left (or centre/top for align='center').

    y_top is the cap-top line; baseline sits at y_top + cap_height.
    """
    scale = cap_height / 12.0
    width = max(0.12 * cap_height, 1.6)   # stroke width
    total = text_width(text, cap_height, tracking)
    if align == 'center':
        x = x - total / 2.0
    elif align == 'right':
        x = x - total
    cx = x
    for ch in text:
        if ch == ' ':
            cx += ADVANCE * 0.6 * scale + tracking
            continue
        if ch == ':':
            for cy in (4.0, 11.0):
                cv.disk(cx + 5 * scale, y_top + cy * scale, 1.3 * scale, color)
        elif ch in DOTS and DOTS[ch] is not None:
            dx, dy, dr = DOTS[ch]
            cv.disk(cx + dx * scale, y_top + dy * scale, dr * scale, color)
        elif ch in GLYPHS:
            for stroke in GLYPHS[ch]:
                pts = [(cx + px * scale, y_top + py * scale) for px, py in stroke]
                cv.polyline(pts, width, color)
        cx += ADVANCE * scale + tracking
    return total


# ---------------------------------------------------------------- melody data
# The entrant's personal eight-note prelude melody (C major), with its
# Prelude Pass number. The program runs offline in the grader sandbox, so
# the melody is carried in the repository, as the entry's own data.
MELODY_NO = "0417"
NOTES = [  # (name, solfege, staff offset in half-spaces from the top line F5)
    ("C", "DO", 33),
    ("E", "MI", 11),
    ("G", "SOL", -11),
    ("A", "LA", -22),
    ("G", "SOL", -11),
    ("E", "MI", 11),
    ("D", "RE", 22),
    ("C", "DO", 33),
]


# ---------------------------------------------------------------- drawing
def draw_treble_clef(cv, cx, y_top_line, spacing):
    """Stylised treble clef: spiral around the G line, stem, top curl, tail."""
    g_line = y_top_line + 3 * spacing          # second line from the bottom
    w = 6.0
    # Lower spiral: Archimedean, ~1.7 turns, centred on the G line.
    pts = []
    turns = 1.7
    steps = 60
    for i in range(steps + 1):
        t = i / steps
        ang = t * turns * 2 * math.pi + math.pi * 0.5
        # radius shrinks towards the centre as the spiral winds in
        r = 26.0 - 23.0 * t
        pts.append((cx + r * math.cos(ang), g_line + r * math.sin(ang) * 0.92))
    cv.polyline(pts, w, INK)
    # Main stem: from the top curl, sweeping down through the spiral to the tail.
    cv.bezier((cx + 2, y_top_line - 46), (cx - 12, y_top_line - 8),
              (cx + 1, g_line - 6), w, INK)
    cv.bezier((cx + 1, g_line - 6), (cx + 10, g_line + 26),
              (cx - 2, y_top_line + 4 * spacing + 34), w, INK)
    # Top hook curling back.
    cv.bezier((cx + 2, y_top_line - 46), (cx + 16, y_top_line - 40),
              (cx + 14, y_top_line - 22), w * 0.9, INK)
    # Tail hook at the bottom.
    cv.bezier((cx - 2, y_top_line + 4 * spacing + 34),
              (cx + 2, y_top_line + 4 * spacing + 48),
              (cx + 16, y_top_line + 4 * spacing + 40), w * 0.9, INK)


def draw_note(cv, x, y_head, stem_down=True):
    """One quarter note: tilted filled head, stem, no flag."""
    cv.ellipse(x, y_head, 13.0, 9.5, -18, INK)
    stem_x = x - 11.0
    stem_len = 3.5 * 22.0
    if stem_down:
        cv.thick_line(stem_x, y_head - 2, stem_x, y_head + stem_len, 5.0, INK)
    else:
        cv.thick_line(stem_x + 22.0, y_head + 2, stem_x + 22.0,
                      y_head - stem_len, 5.0, INK)


def render():
    cv = Canvas()
    cv.vgrad(NAVY_TOP, NAVY_BOT)

    # -- the framed card -------------------------------------------------
    card = (48, 48, 976, 976)
    cv.rounded_rect(*card, 26, IVORY)
    # thin gold frame just inside the card edge
    x0, y0, x1, y1 = 62, 62, 962, 962
    cv.rect(x0, y0, x1, y0 + 2, GOLD_SOFT)
    cv.rect(x0, y1 - 2, x1, y1, GOLD_SOFT)
    cv.rect(x0, y0, x0 + 2, y1, GOLD_SOFT)
    cv.rect(x1 - 2, y0, x1, y1, GOLD_SOFT)
    # corner diamonds on the gold frame
    for (dx, dy) in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        cv.diamond(dx, dy, 7, GOLD)

    cx = 512.0

    # -- header ----------------------------------------------------------
    draw_text(cv, "SYMPHONY \u00b7 PRELUDE", cx, 92, 19, GOLD_DARK,
              tracking=6.0, align='center')
    draw_text(cv, "YOUR MELODY", cx, 124, 68, INK, tracking=3.0, align='center')
    draw_text(cv, "EIGHT-NOTE PRELUDE \u00b7 KEY OF C MAJOR", cx, 208, 17,
              INK_SOFT, tracking=3.0, align='center')

    # gold divider with a centre diamond
    cv.rect(352, 244, 656, 246, GOLD_SOFT)
    cv.diamond(cx, 245, 6, GOLD)

    # -- Melody No. ------------------------------------------------------
    draw_text(cv, "MELODY NO.", cx, 272, 19, GOLD_DARK, tracking=5.0,
              align='center')
    draw_text(cv, MELODY_NO, cx, 296, 112, INK, tracking=10.0, align='center')
    draw_text(cv, "PRELUDE PASS", cx, 424, 15, INK_SOFT, tracking=4.0,
              align='center')

    # -- staff -----------------------------------------------------------
    spacing = 22.0
    top_line = 500.0
    staff_x0, staff_x1 = 130.0, 930.0
    for i in range(5):
        y = top_line + i * spacing
        cv.rect(staff_x0, y - 1, staff_x1, y + 1, STAFF)

    draw_treble_clef(cv, 178, top_line, spacing)
    # time signature 4/4 after the clef
    draw_text(cv, "4", 232, top_line + 8, 20, INK, align='center')
    draw_text(cv, "4", 232, top_line + 52, 20, INK, align='center')

    # phrase slur above the notes
    note_x0, note_x1 = 300.0, 890.0
    step = (note_x1 - note_x0) / 7.0
    cv.bezier((note_x0 - 16, top_line - 26), (cx, top_line - 78),
              (note_x1 + 16, top_line - 26), 3.5, INK)

    # the eight notes
    half = spacing / 2.0
    note_xs = []
    for i, (name, sol, off) in enumerate(NOTES):
        x = note_x0 + i * step
        y_head = top_line + (off / 11.0) * half  # off is in half-spaces
        note_xs.append(x)
        if off == -22:  # A5 sits on a ledger line above the staff
            cv.rect(x - 21, y_head - 1, x + 21, y_head + 1, STAFF)
        draw_note(cv, x, y_head, stem_down=True)

    # -- note names / solfege under the staff ---------------------------
    for i, (name, sol, _off) in enumerate(NOTES):
        x = note_xs[i]
        draw_text(cv, str(i + 1), x, 636, 13, GOLD_DARK, tracking=0.0,
                  align='center')
        draw_text(cv, name, x, 656, 42, INK, align='center')
        draw_text(cv, sol, x, 706, 13, INK_SOFT, tracking=1.0, align='center')

    # -- footer ----------------------------------------------------------
    cv.rect(352, 752, 656, 754, GOLD_SOFT)
    cv.diamond(cx, 753, 6, GOLD)
    draw_text(cv, "PRELUDE PASS \u00b7 SYMPHONY", cx, 782, 21, INK,
              tracking=3.0, align='center')
    draw_text(cv, "EIGHT NOTES \u00b7 ONE PASS \u00b7 SHOWN IN FULL", cx, 824, 14,
              INK_SOFT, tracking=2.0, align='center')
    draw_text(cv, "SYMPHONY PRELUDE \u00b7 BNB CHAIN", cx, 856, 13, INK_SOFT,
              tracking=2.0, align='center')
    return cv


def downsample(cv):
    """Average each 2x2 block of the supersampled canvas into one RGB pixel."""
    out_rows = []
    for y in range(H):
        r0 = cv.rows[2 * y]
        r1 = cv.rows[2 * y + 1]
        row = bytearray(W * 3)
        for x in range(W):
            i = x * 6
            row[x * 3] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) // 4
            row[x * 3 + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4]) // 4
            row[x * 3 + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5]) // 4
        out_rows.append(bytes(row))
    return out_rows


def write_png(path, rows):
    raw = b"".join(b"\x00" + row for row in rows)
    data = zlib.compress(raw, 6)

    def chunk(tag, payload):
        c = struct.pack(">I", len(payload)) + tag + payload
        return c + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", data)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    cv = render()
    rows = downsample(cv)
    size = write_png(path, rows)
    print("wrote %s (%dx%d, %d bytes)" % (path, W, H, size))


if __name__ == "__main__":
    main()
