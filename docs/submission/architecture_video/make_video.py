"""Architecture / workflow animation for the Reonic Site Visit Copilot demo video.

Renders 1920x1080 @ 30 fps with Pillow (2x supersampled) and encodes H.264 with the ffmpeg from imageio-ffmpeg.
    uv run --with pillow --with imageio-ffmpeg python make_video.py out.mp4
    uv run --with pillow --with imageio-ffmpeg python make_video.py --preview 10,25,50 previews/
All example data is fictional (the D5 demo scene: Petra Kraus, Frankfurt pan tiles, 42 degree roof).
Numbers on the closing card come from eval/run_eval.py on main (cache-only, 11 test visits).
"""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, S, FPS = 1920, 1080, 2, 30
DUR = 89.0
FONTS = "C:/Windows/Fonts/"

BG = (11, 16, 32)
CARD = (24, 31, 56)
CARD2 = (30, 39, 70)
EDGE = (52, 64, 107)
TEXT = (229, 231, 235)
MUTED = (148, 163, 184)
INDIGO = (129, 140, 248)
VIOLET = (167, 139, 250)
TEAL = (45, 212, 191)
AMBER = (251, 191, 36)
PINK = (244, 114, 182)
GREEN = (74, 222, 128)
RED = (248, 113, 113)
GOLD = (250, 204, 21)
BLUE = (96, 165, 250)
WHITE = (255, 255, 255)

_fonts: dict = {}


def font(name: str, size: float) -> ImageFont.FreeTypeFont:
    key = (name, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(FONTS + name, int(size * S))
    return _fonts[key]


REG, SEMI, BOLD, MONO = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "consola.ttf"


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def prog(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def mix(c, a, bg=BG):
    a = clamp(a)
    return tuple(int(bg[i] + (c[i] - bg[i]) * a) for i in range(3))


def lerp(a, b, x):
    return a + (b - a) * x


class Canvas:
    def __init__(self, img):
        self.img = img
        self.d = ImageDraw.Draw(img)

    def rect(self, x0, y0, x1, y1, r=14, fill=None, outline=None, width=2, alpha=1.0, bg=BG):
        if alpha <= 0.01:
            return
        self.d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S,
                                 fill=mix(fill, alpha, bg) if fill else None,
                                 outline=mix(outline, alpha, bg) if outline else None, width=int(width * S))

    def circle(self, cx, cy, r, fill=None, outline=None, width=2, alpha=1.0, bg=BG):
        if alpha <= 0.01:
            return
        self.d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S],
                       fill=mix(fill, alpha, bg) if fill else None,
                       outline=mix(outline, alpha, bg) if outline else None, width=int(width * S))

    def text(self, x, y, s, f, color=TEXT, alpha=1.0, anchor="la", bg=BG):
        if alpha <= 0.01:
            return
        self.d.text((x * S, y * S), s, font=f, fill=mix(color, alpha, bg), anchor=anchor)

    def tw(self, s, f):
        return self.d.textlength(s, font=f) / S

    def line(self, pts, color, width=3, alpha=1.0, bg=BG):
        if alpha <= 0.01:
            return
        self.d.line([(x * S, y * S) for x, y in pts], fill=mix(color, alpha, bg), width=int(width * S), joint="curve")

    def arrow(self, pts, color, width=3, alpha=1.0, head=11, dashed=False, grow=1.0):
        if alpha <= 0.01 or grow <= 0:
            return
        pts = partial_path(pts, grow)
        if dashed:
            for seg in dash_path(pts, 12, 9):
                self.line(seg, color, width, alpha)
        else:
            self.line(pts, color, width, alpha)
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        ang = math.atan2(y1 - y0, x1 - x0)
        p = [(x1, y1), (x1 - head * math.cos(ang - 0.45), y1 - head * math.sin(ang - 0.45)),
             (x1 - head * math.cos(ang + 0.45), y1 - head * math.sin(ang + 0.45))]
        self.d.polygon([(x * S, y * S) for x, y in p], fill=mix(color, alpha))


def path_len(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def point_at(pts, f):
    total = path_len(pts)
    target = clamp(f) * total
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if target <= seg or i == len(pts) - 2:
            u = 0 if seg == 0 else clamp(target / seg)
            return (lerp(pts[i][0], pts[i + 1][0], u), lerp(pts[i][1], pts[i + 1][1], u))
        target -= seg
    return pts[-1]


def partial_path(pts, f):
    if f >= 1:
        return pts
    total, target, out = path_len(pts), clamp(f) * path_len(pts), [pts[0]]
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if target <= seg:
            u = 0 if seg == 0 else target / seg
            out.append((lerp(pts[i][0], pts[i + 1][0], u), lerp(pts[i][1], pts[i + 1][1], u)))
            return out if len(out) > 1 else [pts[0], pts[0]]
        out.append(pts[i + 1])
        target -= seg
    return out


def dash_path(pts, on, off):
    total = path_len(pts)
    segs, pos = [], 0.0
    while pos < total:
        a, b = pos / total, min(pos + on, total) / total
        segs.append([point_at(pts, a), point_at(pts, b)])
        pos += on + off
    return segs


# --------------------------------------------------------------------------------------------------- layout

INPUTS = [  # key, title, subtitle, colour
    ("photos", "Photos", "phone camera, on site", TEAL),
    ("talk", "Meeting conversation", "transcript with speakers", AMBER),
    ("voice", "Voice notes", "consultant memos, ≤ 2 min", AMBER),
    ("checklist", "Checklist", "the company's own JSON", INDIGO),
    ("msg", "Homeowner messages", "email · WhatsApp · website", PINK),
]
IN_X0, IN_X1, IN_Y0, IN_H, IN_GAP = 40, 352, 190, 104, 20


def in_box(i):
    y = IN_Y0 + i * (IN_H + IN_GAP)
    return IN_X0, y, IN_X1, y + IN_H


STAGES = {  # key: (box, number, title, sub lines, colour)
    "ingest": ((392, 190, 590, 790), "1", "Ingest", [], INDIGO),
    "stt": ((630, 215, 840, 305), "", "Speech-to-text", ["voice notes · gpt-transcribe"], AMBER),
    "tfacts": ((900, 215, 1150, 355), "5", "Transcript facts", ["speaker roles · exact quotes", "hedges & corrections kept"], AMBER),
    "triage": ((630, 555, 790, 695), "2", "Photo triage", ["OpenCV gates", "cheap model sorts"], TEAL),
    "slots": ((810, 555, 970, 695), "3", "Slots", ["photo → image item", "empty? check again"], TEAL),
    "pfacts": ((990, 555, 1150, 695), "4", "Photo facts", ["strong model reads", "digits read twice"], TEAL),
    "answer": ((1450, 190, 1870, 268), "7", "Item answering", ["answers from claims, not model text"], INDIGO),
    "flags": ((1450, 286, 1870, 364), "9a", "Flag rules", ["asbestos · fuses · distances · conflicts"], INDIGO),
    "ground": ((1450, 382, 1870, 460), "8", "Grounding verifier", ["every quote and photo checked"], INDIGO),
    "assembly": ((1450, 478, 1870, 556), "9b", "Checklist assembly", ["conditions · required · output JSON"], INDIGO),
    "ui": ((1450, 690, 1870, 900), "", "VisitLens", [], VIOLET),
    "refine": ((900, 835, 1220, 915), "10", "Refine", ["reruns only what changed"], VIOLET),
}
STORE = (1290, 455, 110)
INGEST_LINES = ["checked by content", "duplicates kept once", "bad input listed,", "not crashed on",
                "checklist → topics", "mapped at runtime"]

# step: (start, end, heading, caption)
STEPS = [
    (5, 14, "On site: capture the visit",
     "The consultant walks the house: photos with the phone, the conversation with the homeowner and short voice "
     "notes. The checklist comes from the installer company."),
    (14, 20, "Ingest: every file checked",
     "Ingest checks each file by its content, keeps duplicates once and lists bad input instead of crashing. "
     "It maps this checklist's items to topics at runtime: nothing is hardcoded."),
    (20, 30, "Talk lane: who said what",
     "The talk lane runs first. A text model finds who is speaking and extracts facts with exact quotes, keeping "
     "hedges and self-corrections. Voice notes are transcribed first."),
    (30, 41, "Photo lane: what the photos show",
     "A cheap vision model sorts the photos; the strong model reads only what becomes an answer. "
     "Digits are read twice and kept only when both reads agree."),
    (41, 52, "Fact Store: facts become claims",
     "Every fact lands in the Fact Store with its kind, speaker and evidence. Code turns facts into claims: "
     "later beats earlier, measured beats guessed, disagreements stay visible."),
    (52, 62, "Code decides: answers, flags, grounding",
     "From here on, code decides. Answers come from claims, flag rules read the claims, and the grounding "
     "verifier checks every quote and photo against its source."),
    (62, 71, "VisitLens: the planner reviews",
     "The planner gets a filled checklist with evidence behind every answer, the flags, and the follow-up "
     "questions still open. Homeowner messages show up next to the visit."),
    (71, 81, "Refine: add more, rerun only what changed",
     "Still on site? Record a voice note and take photos at the same time. Refine reruns only what changed, "
     "and a clear spoken \u201cno\u201d closes the matching photo item."),
]


def step_at(t):
    for i, (a, b, *_rest) in enumerate(STEPS):
        if a <= t < b:
            return i
    return None


def appear(t, t0, dur=0.6):
    return ease(prog(t, t0, t0 + dur))


# --------------------------------------------------------------------------------------------------- icons

def icon(c: Canvas, kind, cx, cy, color, a, t):
    if kind == "photos":
        c.rect(cx - 22, cy - 15, cx + 22, cy + 17, 6, outline=color, width=3, alpha=a, bg=CARD)
        c.rect(cx - 9, cy - 21, cx + 5, cy - 15, 2, fill=color, alpha=a, bg=CARD)
        c.circle(cx, cy + 1, 9, outline=color, width=3, alpha=a, bg=CARD)
        flash = (t * 0.8) % 1.0
        if flash < 0.18:
            c.circle(cx + 15, cy - 8, 3 + 20 * flash, outline=WHITE, width=2, alpha=a * (1 - flash / 0.18), bg=CARD)
    elif kind == "talk":
        for i in range(9):
            h = 6 + 14 * abs(math.sin(t * 5 + i * 0.9)) * (0.6 + 0.4 * math.sin(i))
            c.rect(cx - 24 + i * 6, cy - h, cx - 21 + i * 6, cy + h, 1, fill=color, alpha=a, bg=CARD)
    elif kind == "voice":
        c.rect(cx - 7, cy - 20, cx + 7, cy + 4, 7, fill=color, alpha=a, bg=CARD)
        c.d.arc([(cx - 13) * S, (cy - 10) * S, (cx + 13) * S, (cy + 12) * S], 0, 180, fill=mix(color, a, CARD),
                width=3 * S)
        c.line([(cx, cy + 12), (cx, cy + 19)], color, 3, a, bg=CARD)
        pulse = (t * 0.7) % 1.0
        c.circle(cx, cy - 6, 14 + 14 * pulse, outline=color, width=2, alpha=a * (1 - pulse) * 0.7, bg=CARD)
    elif kind == "checklist":
        for i in range(3):
            y = cy - 14 + i * 13
            c.rect(cx - 20, y - 4, cx - 12, y + 4, 2, outline=color, width=2, alpha=a, bg=CARD)
            c.line([(cx - 6, y), (cx + 20, y)], color, 3, a, bg=CARD)
    elif kind == "msg":
        c.rect(cx - 21, cy - 14, cx + 21, cy + 14, 4, outline=color, width=3, alpha=a, bg=CARD)
        c.line([(cx - 20, cy - 12), (cx, cy + 2), (cx + 20, cy - 12)], color, 3, a, bg=CARD)


# --------------------------------------------------------------------------------------------------- pieces

def stage_box(c: Canvas, t, key, a, active):
    (x0, y0, x1, y1), num, title, sub, color = STAGES[key]
    if a <= 0.01:
        return
    if active:
        pulse = 0.5 + 0.5 * math.sin(t * 4)
        for g in range(1, 6):
            c.rect(x0 - g * 2, y0 - g * 2, x1 + g * 2, y1 + g * 2, 14 + g * 2, outline=color, width=2,
                   alpha=a * (0.30 - g * 0.05) * (0.6 + 0.4 * pulse))
    c.rect(x0, y0, x1, y1, 14, fill=CARD2 if active else CARD, outline=color if active else EDGE, width=2, alpha=a)
    bg = CARD2 if active else CARD
    tx = x0 + 14
    if num:
        f = font(BOLD, 15)
        wnum = c.tw(num, f) + 14
        c.rect(tx, y0 + 12, tx + wnum, y0 + 36, 8, fill=color, alpha=a, bg=bg)
        c.text(tx + wnum / 2, y0 + 24, num, f, BG, a, anchor="mm", bg=color)
        tx += wnum + 9
    c.text(tx, y0 + 24, title, font(SEMI, 21), TEXT, a, anchor="lm", bg=bg)
    for i, s in enumerate(sub):
        c.text(x0 + 14, y0 + 50 + i * 21, s, font(REG, 15.5), MUTED, a, bg=bg)


def chip(c: Canvas, x, y, lines, a, width=None, accent=AMBER, size=15):
    """A callout: lines are (text, colour). Returns its height."""
    if a <= 0.01:
        return 0
    f = font(MONO, size)
    w = width or max(c.tw(s, f) for s, _ in lines) + 28
    h = len(lines) * (size + 6) + 18
    c.rect(x, y, x + w, y + h, 10, fill=(17, 23, 44), outline=accent, width=2, alpha=a)
    c.rect(x, y + 8, x + 4, y + h - 8, 2, fill=accent, alpha=a)
    for i, (s, col) in enumerate(lines):
        c.text(x + 16, y + 10 + i * (size + 6), s, f, col, a, bg=(17, 23, 44))
    return h


def packet(c: Canvas, t, pts, t0, dur, color, size=7, square=False):
    f = prog(t, t0, t0 + dur)
    if f <= 0 or f >= 1:
        return
    x, y = point_at(pts, ease(f))
    fade = min(1.0, f * 6, (1 - f) * 6)
    c.circle(x, y, size * 2.2, fill=color, alpha=0.18 * fade)
    if square:
        c.rect(x - size, y - size, x + size, y + size, 3, fill=color, alpha=fade)
        c.rect(x - size + 3, y - size + 3, x + size - 3, y + size - 3, 2, fill=WHITE, alpha=0.35 * fade, bg=color)
    else:
        c.circle(x, y, size, fill=color, alpha=fade)


def wrap(c: Canvas, s, f, maxw):
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if c.tw(trial, f) <= maxw:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


# --------------------------------------------------------------------------------------------------- paths

def card_right(i):
    x0, y0, x1, y1 = in_box(i)
    return (x1, (y0 + y1) / 2)


def box(key):
    return STAGES[key][0]


P = {
    "in_photos": [card_right(0), (392, card_right(0)[1])],
    "in_talk": [card_right(1), (392, card_right(1)[1])],
    "in_voice": [card_right(2), (392, card_right(2)[1])],
    "in_checklist": [card_right(3), (392, card_right(3)[1])],
    "ing_stt": [(590, 260), (630, 260)],
    "ing_tfacts": [(590, 330), (900, 330)],
    "stt_tfacts": [(840, 260), (900, 260)],
    "ing_triage": [(590, 625), (630, 625)],
    "triage_slots": [(790, 625), (810, 625)],
    "slots_pfacts": [(970, 625), (990, 625)],
    "tfacts_store": [(1150, 285), (1220, 285), (1222, 372)],
    "pfacts_store": [(1150, 625), (1220, 625), (1222, 538)],
    "store_answer": [(1400, 455), (1425, 455), (1425, 229), (1450, 229)],
    "answer_flags": [(1660, 268), (1660, 286)],
    "flags_ground": [(1660, 364), (1660, 382)],
    "ground_assembly": [(1660, 460), (1660, 478)],
    "assembly_ui": [(1870, 517), (1898, 517), (1898, 795), (1870, 795)],
    "msg_ui": [(196, 790), (196, 938), (1660, 938), (1660, 900)],
    "ui_refine": [(1450, 875), (1220, 875)],
    "refine_store": [(1060, 835), (1060, 760), (1290, 760), (1290, 565)],
}
# packets in the full chain from the store to the UI
CHAIN = ["store_answer", "answer_flags", "flags_ground", "ground_assembly", "assembly_ui"]


# --------------------------------------------------------------------------------------------------- frame

def draw_frame(t: float) -> Image.Image:
    img = Image.new("RGB", (W * S, H * S), BG)
    c = Canvas(img)
    # faint dot grid
    for gx in range(40, W, 40):
        for gy in range(40, H, 40):
            c.d.point((gx * S, gy * S), fill=(24, 31, 54))

    if t < 5.2:
        intro(c, t)
    G = ease(prog(t, 5.0, 5.8)) * (1 - ease(prog(t, 81.0, 82.0)))
    if G > 0.01:
        diagram(c, t, G)
    if t >= 81.5:
        outro(c, t)
    return img.reduce(S)


def intro(c: Canvas, t):
    a = ease(prog(t, 0.2, 1.2)) * (1 - ease(prog(t, 4.3, 5.0)))
    a2 = ease(prog(t, 0.9, 1.9)) * (1 - ease(prog(t, 4.3, 5.0)))
    a3 = ease(prog(t, 1.7, 2.7)) * (1 - ease(prog(t, 4.3, 5.0)))
    rise = 20 * (1 - ease_out(prog(t, 0.2, 1.4)))
    c.text(W / 2, 430 + rise, "Reonic Site Visit Copilot", font(BOLD, 76), WHITE, a, anchor="mm")
    c.text(W / 2, 520 + rise, "How a site visit becomes a filled checklist", font(REG, 38), MUTED, a2, anchor="mm")
    items = [("photos", TEAL), ("conversation", AMBER), ("voice notes", AMBER), ("evidence-backed checklist", VIOLET)]
    f = font(SEMI, 24)
    widths = [c.tw(s, f) + 36 for s, _ in items]
    gap = 46
    x = W / 2 - (sum(widths) + gap * (len(items) - 1)) / 2
    for i, ((s, col), w) in enumerate(zip(items, widths)):
        ai = a3 * ease(prog(t, 1.7 + i * 0.25, 2.4 + i * 0.25))
        c.rect(x, 600, x + w, 648, 24, fill=CARD, outline=col, width=2, alpha=ai)
        c.text(x + w / 2, 624, s, f, col, ai, anchor="mm", bg=CARD)
        if i < len(items) - 1:
            c.arrow([(x + w + 8, 624), (x + w + gap - 8, 624)], MUTED, 2, ai, head=8)
        x += w + gap


def diagram(c: Canvas, t, G):
    si = step_at(t)
    cur = STEPS[si] if si is not None else None

    # ---- heading + caption
    if cur:
        a0, b0, head, cap = cur
        ha = G * ease(prog(t, a0, a0 + 0.5)) * (1 - ease(prog(t, b0 - 0.35, b0)))
        fpill = font(BOLD, 16)
        label = f"STEP {si + 1} OF {len(STEPS)}"
        pw = c.tw(label, fpill) + 26
        c.rect(50, 52, 50 + pw, 84, 16, fill=VIOLET, alpha=ha)
        c.text(50 + pw / 2, 68, label, fpill, BG, ha, anchor="mm", bg=VIOLET)
        c.text(50 + pw + 18, 68, head, font(BOLD, 40), WHITE, ha, anchor="lm")
        fcap = font(REG, 26)
        lines = wrap(c, cap, fcap, 1800)
        c.rect(40, 965, 1880, 965 + 30 + 36 * len(lines), 16, fill=(16, 22, 42), outline=EDGE, width=1, alpha=ha)
        for i, s in enumerate(lines):
            c.text(64, 980 + i * 36, s, fcap, TEXT, ha, bg=(16, 22, 42))

    # ---- group headers
    gm = G * appear(t, 20)
    c.text(630, 150, "MODELS PERCEIVE", font(BOLD, 16), MUTED, gm)
    c.line([(790, 150 + 2), (1150, 152)], EDGE, 1, gm)
    gc = G * appear(t, 52)
    c.text(1450, 150, "CODE DECIDES", font(BOLD, 16), MUTED, gc)
    c.line([(1590, 152), (1870, 152)], EDGE, 1, gc)
    c.text(50, 150, "ON SITE", font(BOLD, 16), MUTED, G * appear(t, 5.2))

    # ---- connectors (drawn first, under boxes)
    def conn(key, t0, color=EDGE, dashed=False, a=1.0):
        grow = ease(prog(t, t0, t0 + 0.7))
        c.arrow(P[key], color, 2.5, G * a * min(1, grow * 3), head=10, dashed=dashed, grow=grow)

    for i, k in enumerate(["in_photos", "in_talk", "in_voice", "in_checklist"]):
        conn(k, 14.2 + i * 0.15)
    conn("ing_stt", 20.3)
    conn("stt_tfacts", 20.6)
    conn("ing_tfacts", 20.6)
    c.text(640, 316, "meeting transcript", font(REG, 13), MUTED, G * appear(t, 21))
    conn("ing_triage", 30.3)
    conn("triage_slots", 30.7)
    conn("slots_pfacts", 31.1)
    conn("tfacts_store", 41.3)
    conn("pfacts_store", 41.3)
    conn("store_answer", 52.2)
    conn("answer_flags", 52.8)
    conn("flags_ground", 53.4)
    conn("ground_assembly", 54.0)
    conn("assembly_ui", 62.2)
    conn("msg_ui", 67.0, PINK, dashed=True, a=0.8)
    c.text(360, 916, "homeowner messages: analysed, shown next to the visit", font(REG, 14), PINK,
           G * 0.9 * appear(t, 67.6))
    conn("ui_refine", 71.6, VIOLET)
    conn("refine_store", 74.2, VIOLET)

    # ---- input cards
    for i, (key, title, sub, col) in enumerate(INPUTS):
        a = G * appear(t, 5.4 + i * 0.9, 0.7)
        if a <= 0.01:
            continue
        x0, y0, x1, y1 = in_box(i)
        slide = 30 * (1 - ease_out(prog(t, 5.4 + i * 0.9, 6.3 + i * 0.9)))
        x0 -= slide
        x1 -= slide
        hl = (si == 0 and 5.4 + i * 0.9 <= t < 6.9 + i * 0.9) or (si == 7 and key in ("photos", "voice"))
        c.rect(x0, y0, x1, y1, 16, fill=CARD, outline=col if hl else EDGE, width=2, alpha=a)
        c.circle(x0 + 46, (y0 + y1) / 2, 30, fill=(32, 41, 74), alpha=a, bg=CARD)
        icon(c, key, x0 + 46, (y0 + y1) / 2, col, a, t)
        c.text(x0 + 90, y0 + 36, title, font(SEMI, 20), TEXT, a, anchor="lm", bg=CARD)
        c.text(x0 + 90, y0 + 66, sub, font(REG, 15), MUTED, a, anchor="lm", bg=CARD)

    # ---- stages
    show = {"ingest": 14, "stt": 20, "tfacts": 20.3, "triage": 30, "slots": 30.4, "pfacts": 30.8,
            "answer": 52, "flags": 52.6, "ground": 53.2, "assembly": 53.8, "ui": 62, "refine": 71}
    active = {
        "ingest": si == 1, "stt": si == 2 and t < 24, "tfacts": si == 2,
        "triage": si == 3 and t < 34, "slots": si == 3 and 33 <= t < 36.5, "pfacts": si == 3 and t >= 35.5,
        "answer": si == 5 and t < 56 or si == 7 and 77.2 <= t < 78.4,
        "flags": si == 5 and 53.2 <= t < 58, "ground": si == 5 and t >= 55,
        "assembly": si == 5 and t >= 56.5, "ui": si == 6 or (si == 7 and t >= 78.8), "refine": si == 7,
    }
    for key, t0 in show.items():
        stage_box(c, t, key, G * appear(t, t0), bool(active.get(key)))

    # ingest bullet lines
    for i, s in enumerate(INGEST_LINES):
        a = G * appear(t, 15.2 + i * 0.45)
        bg = CARD2 if si == 1 else CARD
        indent = 14 if s[0].islower() and i in (3, 5) else 0
        if not indent:
            c.circle(410, 252 + i * 30 + 1, 3.5, fill=INDIGO, alpha=a, bg=bg)
        c.text(422, 252 + i * 30, s, font(REG, 15.5), TEXT, a, anchor="lm", bg=bg)

    # VisitLens contents
    ui_contents(c, t, G)

    # Fact Store
    store(c, t, G, si)

    # code badges
    badges = [("quotes checked vs source", GREEN), ("no evidence → missing", GOLD),
              ("unsure → needs a human", BLUE), ("signature → a human", BLUE)]
    for i, (s, col) in enumerate(badges):
        a = G * appear(t, 56.5 + i * 0.6) * (1 - 0.0)
        x = 1450 + (i % 2) * 215
        y = 576 + (i // 2) * 50
        c.rect(x, y, x + 205, y + 40, 20, fill=CARD, outline=col, width=2, alpha=a)
        c.circle(x + 18, y + 20, 5, fill=col, alpha=a, bg=CARD)
        c.text(x + 30, y + 20, s, font(SEMI, 13.5), TEXT, a, anchor="lm", bg=CARD)

    # ---- packets
    for i, (k, col) in enumerate([("in_photos", TEAL), ("in_talk", AMBER), ("in_voice", AMBER), ("in_checklist", INDIGO)]):
        for j in range(2):
            packet(c, t, P[k], 14.6 + i * 0.35 + j * 1.2, 1.1, col, square=(k == "in_photos"))
    packet(c, t, P["ing_stt"], 21.0, 0.6, AMBER)
    packet(c, t, P["stt_tfacts"], 21.8, 0.6, AMBER)
    for j in range(3):
        packet(c, t, P["ing_tfacts"], 21.2 + j * 0.5, 1.0, AMBER)
    for j in range(4):
        packet(c, t, P["ing_triage"], 31.2 + j * 0.45, 0.5, TEAL, square=True)
        packet(c, t, P["triage_slots"], 33.4 + j * 0.45, 0.4, TEAL, square=True)
        packet(c, t, P["slots_pfacts"], 35.4 + j * 0.45, 0.4, TEAL, square=True)
    for j in range(3):
        packet(c, t, P["tfacts_store"], 41.6 + j * 0.4, 0.9, AMBER)
        packet(c, t, P["pfacts_store"], 41.8 + j * 0.4, 0.9, TEAL)
    seq = [(k, 0.75 if k in ("store_answer", "assembly_ui") else 0.45) for k in CHAIN[:4]]
    for j in range(3):
        t0 = 52.8 + j * 1.1
        for k, d in seq:
            packet(c, t, P[k], t0, d, INDIGO)
            t0 += d
    for j in range(2):
        packet(c, t, P["assembly_ui"], 62.4 + j * 0.6, 0.9, VIOLET)
    for j in range(2):
        packet(c, t, P["msg_ui"], 67.6 + j * 0.7, 1.8, PINK)
    # refine loop
    packet(c, t, P["ui_refine"], 72.4, 0.8, AMBER)
    packet(c, t, P["ui_refine"], 72.9, 0.8, TEAL, square=True)
    packet(c, t, P["refine_store"], 74.6, 1.2, VIOLET)
    t0 = 76.0
    for k in CHAIN:
        d = 0.5 if k != "assembly_ui" else 0.8
        packet(c, t, P[k], t0, d, VIOLET)
        t0 += d

    # ---- callout chips
    callouts(c, t, G)


def store(c: Canvas, t, G, si):
    cx, cy, r = STORE
    a = G * appear(t, 41, 0.8)
    if a <= 0.01:
        return
    act = si == 4 or (si == 7 and 75.6 <= t < 77)
    if act:
        pulse = 0.5 + 0.5 * math.sin(t * 4)
        for g in range(1, 7):
            c.circle(cx, cy, r + g * 3, outline=VIOLET, width=2, alpha=a * (0.32 - g * 0.045) * (0.6 + 0.4 * pulse))
    c.circle(cx, cy, r, fill=CARD2 if act else CARD, outline=VIOLET if act else EDGE, width=3, alpha=a)
    bg = CARD2 if act else CARD
    # orbiting facts
    for i in range(10):
        ang = t * (0.6 + (i % 3) * 0.15) + i * 0.63
        rr = r - 16 - (i % 3) * 9
        col = [AMBER, TEAL, AMBER, TEAL, INDIGO][i % 5]
        fa = a * appear(t, 42.0 + i * 0.25)
        c.circle(cx + rr * math.cos(ang), cy + rr * math.sin(ang), 4.5, fill=col, alpha=fa * 0.9, bg=bg)
    f = font(BOLD, 15)
    c.rect(cx - 16, cy - 50, cx + 16, cy - 26, 8, fill=VIOLET, alpha=a, bg=bg)
    c.text(cx, cy - 38, "6", f, BG, a, anchor="mm", bg=VIOLET)
    c.text(cx, cy - 4, "Fact Store", font(SEMI, 24), TEXT, a, anchor="mm", bg=bg)
    c.text(cx, cy + 26, "facts → claims", font(REG, 16), MUTED, a, anchor="mm", bg=bg)
    c.text(cx, cy + 48, "+ cross-check", font(REG, 16), MUTED, a, anchor="mm", bg=bg)


def ui_contents(c: Canvas, t, G):
    (x0, y0, x1, y1), *_ = STAGES["ui"]
    a = G * appear(t, 62.3)
    if a <= 0.01:
        return
    bg = CARD2 if 62 <= t < 71 or t >= 78.8 else CARD
    c.text(x1 - 16, y0 + 24, "filled checklist", font(REG, 15), MUTED, a, anchor="rm", bg=bg)
    rows = [("Roof pitch", "42°", GREEN, 63.0), ("Tile type", "conflict", RED, 63.5),
            ("Heating nameplate photo", "missing", GOLD, 64.0), ("Customer signature", "needs human", BLUE, 64.5)]
    for i, (name, status, col, t0) in enumerate(rows):
        ra = a * appear(t, t0, 0.5)
        y = y0 + 58 + i * 30
        c.circle(x0 + 22, y + 10, 5, fill=col, alpha=ra, bg=bg)
        c.text(x0 + 36, y + 10, name, font(REG, 16), TEXT, ra, anchor="lm", bg=bg)
        sw = c.tw(status, font(SEMI, 14)) + 18
        c.rect(x1 - 16 - sw, y, x1 - 16, y + 21, 10, fill=col, alpha=ra * 0.22, bg=bg)
        c.text(x1 - 16 - sw / 2, y + 10, status, font(SEMI, 14), col, ra, anchor="mm", bg=bg)
    # follow-up line, then the refine result row
    fa = a * appear(t, 65.3) * (1 - appear(t, 78.6, 0.5))
    c.text(x0 + 22, y0 + 186, "Follow-up: \u201cPlease send a photo of the heating nameplate.\u201d", font(REG, 14.5),
           GOLD, fa, anchor="lm", bg=bg)
    na = a * appear(t, 79.0, 0.6)
    y = y0 + 176
    c.circle(x0 + 22, y + 10, 5, fill=MUTED, alpha=na, bg=bg)
    c.text(x0 + 36, y + 10, "Solar thermal photos", font(REG, 16), TEXT, na, anchor="lm", bg=bg)
    status = "not applicable"
    sw = c.tw(status, font(SEMI, 14)) + 18
    c.rect(x1 - 16 - sw, y, x1 - 16, y + 21, 10, fill=GREEN, alpha=na * 0.22, bg=bg)
    c.text(x1 - 16 - sw / 2, y + 10, status, font(SEMI, 14), GREEN, na, anchor="mm", bg=bg)


def fly(t, start, end_pt, t0, dur=1.2):
    """Chip position: from start towards end_pt (shrinking) between t0 and t0 + dur."""
    f = ease(prog(t, t0, t0 + dur))
    return lerp(start[0], end_pt[0], f), lerp(start[1], end_pt[1], f), 1 - f


def callouts(c: Canvas, t, G):
    cx, cy, _ = STORE
    # talk lane chips: shown in step 3, fly into the store at the start of step 5
    talk = [
        ((630, 372), 23.0, [("\u201cFrankfurt pan tiles, I think.\u201d  (homeowner)", AMBER),
                            ("→ tile type = frankfurt pan · hedged", TEXT)]),
        ((630, 446), 25.6, [("voice note: \u201c\u2026 forty-two degrees\u201d", AMBER),
                            ("→ roof pitch = 42° · measured · consultant", TEXT)]),
    ]
    for (x, y), t0, lines in talk:
        x2, y2, k = fly(t, (x, y), (cx - 60, cy - 30), 41.2)
        a = G * appear(t, t0) * k
        chip(c, x2, y2, lines, a, accent=AMBER)
    photo = [
        ((630, 715), 36.6, [("roof photo", TEAL), ("→ tile type = beaver tail · observed", TEXT)]),
        ((630, 789), 38.4, [("meter photo → meter number", TEAL),
                            ("read by two models, kept only if both agree", TEXT)]),
    ]
    for (x, y), t0, lines in photo:
        x2, y2, k = fly(t, (x, y), (cx - 60, cy + 10), 41.6)
        a = G * appear(t, t0) * k
        chip(c, x2, y2, lines, a, accent=TEAL)
    # conflict in the store
    a = G * appear(t, 45.5) * (1 - appear(t, 61.5))
    c.arrow([(1290, 712), (1290, 568)], RED, 2, a * 0.8, head=9, dashed=True)
    chip(c, 1060, 712, [("tile type: CONFLICT", RED), ("photo: beaver tail · observed", TEAL),
                        ("talk:  frankfurt pan · hedged", AMBER), ("→ both sides kept, planner decides", TEXT)],
         a, width=360, accent=RED)
    # refine: photo while recording, then the clear "no"
    a = G * appear(t, 72.0) * (1 - appear(t, 80.6, 0.4))
    chip(c, 1236, 778, [("Site Assistant", VIOLET), ("recording + Take photo", AMBER)],
         a, width=200, accent=VIOLET, size=13)
    a = G * appear(t, 74.8) * (1 - appear(t, 80.6, 0.4))
    chip(c, 380, 820, [("voice note: \u201cThere is no solar thermal system.\u201d", AMBER),
                       ("→ solar thermal photos: not applicable (confirm)", TEXT)], a, accent=AMBER)


def outro(c: Canvas, t):
    a = ease(prog(t, 81.6, 82.6))
    c.text(W / 2, 250, "Models perceive. Code decides.", font(BOLD, 64), WHITE, a, anchor="mm")
    c.text(W / 2, 330, "Every answer points to its evidence: a photo, a quote, a voice note.", font(REG, 32), MUTED,
           ease(prog(t, 82.2, 83.2)), anchor="mm")
    tiles = [("0 of 180", "invented answers on items at risk", GREEN),
             ("837 / 837", "evidence links valid", GREEN),
             ("4 s", "cached rerun of all 11 test visits", VIOLET)]
    for i, (big, small, col) in enumerate(tiles):
        ta = ease(prog(t, 83.0 + i * 0.4, 83.8 + i * 0.4))
        x = W / 2 - 3 * 300 / 2 - 30 + i * 330
        rise = 18 * (1 - ease_out(prog(t, 83.0 + i * 0.4, 84.0 + i * 0.4)))
        c.rect(x, 430 + rise, x + 300, 610 + rise, 20, fill=CARD, outline=col, width=2, alpha=ta)
        c.text(x + 150, 500 + rise, big, font(BOLD, 50), col, ta, anchor="mm", bg=CARD)
        c.text(x + 150, 568 + rise, small, font(REG, 17), MUTED, ta, anchor="mm", bg=CARD)
    fa = ease(prog(t, 84.6, 85.6))
    c.text(W / 2, 680, "Evaluation on 11 test visits from the LLM cache ($0 new spend).", font(REG, 20), MUTED, fa,
           anchor="mm")
    c.text(W / 2, 724, "Every model call: one wrapper with disk cache · cost log · Langfuse trace.", font(REG, 20),
           MUTED, fa, anchor="mm")
    ea = ease(prog(t, 85.6, 86.6))
    c.text(W / 2, 850, "Reonic Site Visit Copilot", font(BOLD, 40), WHITE, ea, anchor="mm")
    c.text(W / 2, 900, "CSEE × OpenAI Hackathon Munich 2026", font(REG, 22), MUTED, ea, anchor="mm")


# --------------------------------------------------------------------------------------------------- main

def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "--preview":
        out = Path(sys.argv[3])
        out.mkdir(parents=True, exist_ok=True)
        for s in sys.argv[2].split(","):
            draw_frame(float(s)).save(out / f"frame_{float(s):05.1f}.png")
        return
    import imageio_ffmpeg

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "architecture_workflow.mp4")
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
           "-preset", "medium", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(DUR * FPS)
    for i in range(n):
        proc.stdin.write(draw_frame(i / FPS).tobytes())
        if i % 150 == 0:
            print(f"{i}/{n}", flush=True)
    proc.stdin.close()
    proc.wait()
    print("wrote", out, proc.returncode)


if __name__ == "__main__":
    main()
