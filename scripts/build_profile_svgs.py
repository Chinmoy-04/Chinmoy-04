#!/usr/bin/env python3
"""Build the contribution-graph SVGs for the profile README.

Writes, each in a -dark and a -light version, to profile/svg/:
  hero                 name lit up square by square (plus photo portrait, if any)
  about, stack, ...    full-width pixel section headings
  stack-board          the tech stack as a board of tiles that light up
  project-<key>        one card per featured project, with its real commit history

`--fetch-activity` first refreshes profile/activity.json (per-day commit counts
for each project repo, last 52 weeks) from the GitHub API, using GH_TOKEN.

Every SVG is static and GitHub-safe: no script, no external fonts or images,
CSS @keyframes only, each animation plays once and holds its last frame, and
prefers-reduced-motion shows the last frame at once. The un-animated style of
every element IS the end state; animations only describe how it gets there.

Standard library only. Pillow is needed only when profile/src/photo.jpg exists.
"""
import base64
import datetime
import io
import json
import os
import random
import sys
import time
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
PHOTO = ROOT / "profile" / "src" / "photo.jpg"
OUT = ROOT / "profile" / "svg"
ACTIVITY = ROOT / "profile" / "activity.json"
ICONS = json.loads((Path(__file__).with_name("stack_icons.json")).read_text(encoding="utf-8"))

# GitHub's own contribution colours (Primer --contribution-default-bgColor-0..4),
# read from the live profile page, plus the page background and text colours.
THEMES = {
    "dark": {
        "bg": "#0d1117", "fg": "#f0f6fc", "muted": "#9198a1", "border": "#3d444d",
        "levels": ["#151b23", "#033a16", "#196c2e", "#2ea043", "#56d364"],
    },
    "light": {
        "bg": "#ffffff", "fg": "#1f2328", "muted": "#59636e", "border": "#d1d9e0",
        "levels": ["#eff2f5", "#aceebb", "#4ac26b", "#2da44e", "#116329"],
    },
}
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"

ROLE = "AI Agents · Computer Vision · RAG"
SCHOOL = "M.Sc. AI and Data Science · TH Deggendorf & University of South Bohemia"
HEADINGS = {
    "about": "ABOUT",
    "stack": "TECH STACK",
    "projects": "FEATURED PROJECTS",
    "stats": "GITHUB STATS",
}

# 5x7 pixel font (I and space are 3 wide).
GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"],
    "J": ["..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    " ": ["...", "...", "...", "...", "...", "...", "..."],
}


def text_cells(text):
    """Return (lit cells as (col, row), width in columns) for text in the pixel font."""
    cells, x = [], 0
    for ch in text:
        glyph = GLYPHS[ch]
        for r, line in enumerate(glyph):
            cells += [(x + c, r) for c, px in enumerate(line) if px == "#"]
        x += len(glyph[0]) + 1
    return cells, x - 1


def load_photo_levels(path, n=24, cutoff=2, gamma=1.0):
    """Photo -> n*n contribution levels (darker pixel = brighter green) and a JPEG data URI."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side))

    small = ImageOps.autocontrast(img.convert("L").resize((n, n), Image.LANCZOS), cutoff=cutoff)
    levels = []
    for v in small.getdata():
        dark = (1 - v / 255) ** gamma
        levels.append(min(4, int(dark * 5)))

    buf = io.BytesIO()
    img.resize((360, 360), Image.LANCZOS).save(buf, "JPEG", quality=72, optimize=True)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    return [levels[r * n:(r + 1) * n] for r in range(n)], uri


class Delays:
    """Quantise animation delays to 20 ms steps and emit one CSS class per step used."""

    def __init__(self):
        self.used = set()

    def __call__(self, seconds):
        step = round(seconds / 0.02)
        self.used.add(step)
        return f"d{step}"

    def css(self):
        return "".join(f".d{s}{{animation-delay:{s * 0.02:.2f}s}}" for s in sorted(self.used))


def style(theme, extra, delays):
    lv = theme["levels"]
    return (
        "<style>"
        + "".join(f".l{i}{{fill:{c}}}" for i, c in enumerate(lv))
        + ".n{animation:on .35s ease-out both}"
        + f".t{{animation:lit .5s ease-out both}}@keyframes lit{{0%{{opacity:0;fill:{lv[1]}}}45%{{opacity:1;fill:{lv[2]}}}}}"
        + "@keyframes on{from{opacity:0}}"
        + extra
        + delays.css()
        + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        + "</style>"
    )


def cell(x, y, size, cls, rx=2):
    return f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="{rx}" class="{cls}"/>'


def empty_grid(w, h, pitch, size, fill, rx=2):
    return (
        f'<defs><pattern id="g" width="{pitch}" height="{pitch}" patternUnits="userSpaceOnUse">'
        f'<rect width="{size}" height="{size}" rx="{rx}" fill="{fill}"/></pattern></defs>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
    )


def svg_open(w, h, label):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{escape(label)}"><title>{escape(label)}</title>'
    )


# ---------------------------------------------------------------- hero
SIZE, GAP = 11, 4                      # GitHub's cell size and spacing
PITCH = SIZE + GAP
COLS, ROWS = 70, 26
PHOTO_COL, PHOTO_ROW, PHOTO_N = 1, 1, 24
NAME_COL = 28
WORDS = [("CHINMOY", 5), ("BORA", 14)]  # (text, top row)


def build_hero(theme, photo):
    rng = random.Random(4)
    delays = Delays()
    gw, gh = COLS * PITCH - GAP, ROWS * PITCH - GAP
    W, H = gw, gh + 100
    lv = theme["levels"]

    # Letters, and one clear cell of halo around each word's bounding box.
    # Beside the photo the words are left-aligned; with no photo each is centred.
    letters, clear = [], set()
    for word, top in WORDS:
        cells, width = text_cells(word)
        col = NAME_COL if photo else (COLS - width) // 2
        letters += [(col + c, top + r, r) for c, r in cells]
        clear |= {(c, r) for c in range(col - 1, col + width + 1)
                  for r in range(top - 1, top + 8)}
    first_col = min(c for c, _, _ in letters)
    in_photo = lambda c, r: photo and PHOTO_COL <= c < PHOTO_COL + PHOTO_N and PHOTO_ROW <= r < PHOTO_ROW + PHOTO_N

    body = []
    # Background noise: real-looking activity, never above level 3, swept in week by week.
    for c in range(COLS):
        for r in range(ROWS):
            level = rng.choices([0, 1, 2, 3], [52, 26, 14, 8])[0]
            if level and (c, r) not in clear and not in_photo(c, r):
                d = delays(0.1 + c * 0.014 + r * 0.003 + rng.random() * 0.08)
                body.append(cell(c * PITCH, r * PITCH, SIZE, f"l{level} n {d}"))

    # Name: lights up square by square, column-major like the real graph.
    for c, r, row in letters:
        k = (c - first_col) * 7 + row
        body.append(cell(c * PITCH, r * PITCH, SIZE, f"l4 t {delays(1.1 + k * 0.0045)}"))

    extra = (
        f".tx{{font-family:{FONT};animation:on .6s ease-out both}}"
        ".ph{opacity:0;animation:off .4s ease-in both}@keyframes off{from{opacity:1}}"
        f".p{{stroke:{theme['bg']};stroke-width:4;paint-order:stroke;animation:on .3s ease-out both}}"
    )

    # Photo: shows ~1 s, then dissolves edges-inward into 24x24 squares, then the image fades.
    if photo:
        levels, uri = photo
        x0, y0 = PHOTO_COL * PITCH, PHOTO_ROW * PITCH
        side = PHOTO_N * PITCH - GAP
        body.append(f'<clipPath id="pc"><rect x="{x0}" y="{y0}" width="{side}" height="{side}" rx="4"/></clipPath>')
        body.append(f'<image href="{uri}" x="{x0}" y="{y0}" width="{side}" height="{side}" '
                    f'clip-path="url(#pc)" class="ph {delays(2.3)}"/>')
        for r in range(PHOTO_N):
            for c in range(PHOTO_N):
                ring = min(r, c, PHOTO_N - 1 - r, PHOTO_N - 1 - c)
                d = delays(1.0 + ring * 0.1 + rng.random() * 0.12)
                body.append(cell(x0 + c * PITCH, y0 + r * PITCH, SIZE, f"l{levels[r][c]} p {d}"))

    # Role, school and the Less ... More legend, under the grid.
    ty = gh + 50
    body.append(f'<text x="0" y="{ty}" font-size="32" font-weight="600" fill="{theme["fg"]}" '
                f'class="tx {delays(2.4)}">{escape(ROLE)}</text>')
    body.append(f'<text x="0" y="{ty + 38}" font-size="22" fill="{theme["muted"]}" '
                f'class="tx {delays(2.5)}">{escape(SCHOOL)}</text>')
    lx = W - 58 - (5 * PITCH - GAP)
    legend = [f'<text x="{lx - 10}" y="{ty - 4}" font-size="18" text-anchor="end" fill="{theme["muted"]}">Less</text>']
    legend += [f'<rect x="{lx + i * PITCH}" y="{ty - 17}" width="{SIZE}" height="{SIZE}" rx="2" fill="{lv[i]}"/>' for i in range(5)]
    legend.append(f'<text x="{W}" y="{ty - 4}" font-size="18" text-anchor="end" fill="{theme["muted"]}">More</text>')
    body.append(f'<g class="tx {delays(2.5)}">' + "".join(legend) + "</g>")

    return (
        svg_open(W, H, f"Chinmoy Jyoti Bora. {ROLE}. {SCHOOL}.")
        + style(theme, extra, delays)
        + empty_grid(gw, gh, PITCH, SIZE, lv[0])
        + "".join(body)
        + "</svg>"
    )




# Every section SVG shares the hero's width, so with width="100%" they all
# scale by the same factor and their cells line up in size down the page.
WIDTH = COLS * PITCH - GAP


def fmt(n):
    return f"{n:g}"


# ---------------------------------------------------------------- headings
H_SIZE, H_GAP = 8, 2
H_PITCH = H_SIZE + H_GAP


def build_heading(theme, text, label):
    """Pixel title, then a trail of activity that thins out towards the right edge."""
    rng = random.Random(text)
    delays = Delays()
    cells, width = text_cells(text)
    cols = (WIDTH + H_GAP) // H_PITCH
    W, H = cols * H_PITCH - H_GAP, 7 * H_PITCH - H_GAP
    step = 0.0022
    body = [cell(c * H_PITCH, r * H_PITCH, H_SIZE, f"l4 t {delays(0.15 + (c * 7 + r) * step)}", rx=1.5)
            for c, r in cells]
    start = width + 1                      # one clear column after the last letter
    trail_t = 0.15 + width * 7 * step
    for c in range(start, cols):
        fade = 1 - (c - start) / max(1, cols - start)
        for r in range(7):
            if rng.random() < 0.6 * fade:
                level = rng.choices([1, 2, 3], [5, 3, 2])[0]
                d = delays(trail_t + (c - start) * 0.018 + r * 0.008)
                body.append(cell(c * H_PITCH, r * H_PITCH, H_SIZE, f"l{level} n {d}", rx=1.5))
    return (
        svg_open(W, H, label)
        + style(theme, "", delays)
        + empty_grid(W, H, H_PITCH, H_SIZE, theme["levels"][0], rx=1.5)
        + "".join(body)
        + "</svg>"
    )


# ---------------------------------------------------------------- tech stack board
# Each entry: label, then a simple-icons slug or "=XY" for a two-letter pixel monogram
# (used where simple-icons has no logo).
STACK = [
    [("Languages", [("Python", "python"), ("R", "r"), ("SQL", "mysql"), ("TypeScript", "typescript")]),
     ("Hardware", [("Raspberry Pi", "raspberrypi"), ("NVIDIA", "nvidia")])],
    [("ML & Computer Vision", [("PyTorch", "pytorch"), ("scikit-learn", "scikitlearn"), ("DINOv2", "=DI"),
                               ("Ultralytics YOLO", "ultralytics"), ("OpenCV", "opencv"), ("timm", "=TI")])],
    [("LLM, RAG & Agents", [("LlamaIndex", "=LI"), ("LightRAG", "=LR"), ("Ragas", "=RA"), ("Ollama", "ollama"),
                            ("LangGraph", "langgraph"), ("Chroma", "=CH"), ("FastAPI", "fastapi"),
                            ("Node.js", "nodedotjs")])],
    [("Frontend & Data", [("React", "react"), ("Next.js", "nextdotjs"), ("Vite", "vite"),
                          ("Tailwind", "tailwindcss"), ("GCP BigQuery", "googlebigquery"),
                          ("tidyverse", "tidyverse"), ("Git", "git")])],
]
T_SIZE, T_GAP, CAT_GAP, ROW_H = 112, 10, 52, 174
T_PITCH = T_SIZE + T_GAP

POP_CSS = (
    ".pop{transform-box:fill-box;transform-origin:center;"
    "animation:pop .55s cubic-bezier(.3,1.5,.55,1) both}"
    "@keyframes pop{from{opacity:0;transform:scale(.3)}}"
)


def stack_alt():
    return "Tech stack. " + " ".join(
        f"{cat}: {', '.join(name for name, _ in tiles)}." for row in STACK for cat, tiles in row)


def logo(icon, theme):
    if icon.startswith("="):                       # pixel monogram, centred in the logo box
        cells, width = text_cells(icon[1:])
        p, s = 5, 4
        x0, y0 = 56 - (width * p - 1) / 2, 38 - (7 * p - 1) / 2
        return "".join(f'<rect x="{fmt(x0 + c * p)}" y="{fmt(y0 + r * p)}" width="{s}" height="{s}" rx="1"/>'
                       for c, r in cells)
    return f'<path transform="translate(34 16) scale(1.8333)" d="{ICONS[icon]}"/>'


def build_stack(theme):
    delays = Delays()
    lv, body, W = theme["levels"], [], 0
    for ri, row in enumerate(STACK):
        top, x, col = ri * ROW_H, 0, 0
        for cat, tiles in row:
            body.append(f'<text x="{x}" y="{top + 17}" class="cat tx {delays(0.05 + ri * 0.06)}">{escape(cat)}</text>')
            for name, icon in tiles:
                d = delays(0.2 + col * 0.11 + ri * 0.06)
                words = name.split(" ")
                lines = [name] if len(name) <= 12 or len(words) == 1 else [words[0], " ".join(words[1:])]
                label = "".join(f'<text x="56" y="{y}" class="lb">{escape(t)}</text>'
                                for t, y in zip(lines, [90] if len(lines) == 1 else [84, 102]))
                body.append(
                    f'<g transform="translate({x} {top + 30})"><g class="pop {d}">'
                    f'<rect width="{T_SIZE}" height="{T_SIZE}" rx="12" class="tl {d}"/>'
                    f'<g class="lg">{logo(icon, theme)}</g>{label}</g></g>')
                x += T_PITCH
                col += 1
            W = max(W, x - T_GAP)
            x += CAT_GAP - T_GAP
    H = len(STACK) * ROW_H - (ROW_H - 30 - T_SIZE)   # W: the widest row, so the board fills the column
    extra = (
        f".tx{{font-family:{FONT};animation:on .5s ease-out both}}"
        f".cat{{font-size:17px;font-weight:600;fill:{theme['muted']}}}"
        f".tl{{fill:{lv[0]};stroke:{theme['border']};stroke-width:1;animation:flash 1.2s ease-out both}}"
        f"@keyframes flash{{from{{fill:{lv[3]};stroke:{lv[4]}}}}}"
        f".lg{{fill:{lv[4]}}}"
        f".lb{{font-family:{FONT};font-size:14px;font-weight:600;text-anchor:middle;fill:{theme['fg']}}}"
        + POP_CSS
    )
    return svg_open(W, H, stack_alt()) + style(theme, extra, delays) + "".join(body) + "</svg>"


# ---------------------------------------------------------------- project cards
PROJECTS = [
    dict(key="subspacead", repo="Chinmoy-04/Subspacead", title="SubspaceAD",
         stack=["Python", "PyTorch", "DINOv2", "FastAPI", "Next.js"]),
    dict(key="shopcrew", repo="Chinmoy-04/ShopCrew-PayPal", title="ShopCrew", sub="PayPal AI Hackathon",
         stack=["TypeScript", "Node.js", "Fastify", "React", "AG Grid", "PayPal Agent Toolkit"]),
    dict(key="helixforge", repo="Chinmoy-04/Rag-eval-engine", title="HelixForge", sub="RAG Eval Engine",
         stack=["FastAPI", "LlamaIndex", "Chroma", "Ragas", "React / TypeScript"],
         metrics=[("7", "retrieval pipeline configs")]),
    dict(key="lightrag", repo="Chinmoy-04/lightrag-local", title="LightRAG Local", pill="completed",
         stack=["LightRAG", "Ollama", "FastAPI", "React", "NetworkX"],
         metrics=[("30", "arXiv papers"), ("~6.5k", "nodes"), ("~6.9k", "edges")]),
    dict(key="vibeguide", repo="armitabora/qloo", title="VibeGuide", sub="Qloo Agentic Hackathon",
         stack=["Python", "FastAPI", "React", "Qloo API", "Gemini"]),
    dict(key="air-gesture", repo="Chinmoy-04/air-gesture-controller",
         title="Interactive Air-Gesture Touchless Controller",
         stack=["YOLO11n", "Raspberry Pi 5", "Sony IMX500"],
         metrics=[("95.9%", "precision"), ("96.9%", "recall"), ("98.1%", "mAP50")]),
    dict(key="german-air", repo="Chinmoy-04/German-air", title="Public Health Data Visualization",
         sub="German Air Quality", stack=["R", "tidyverse", "Next.js"],
         metrics=[("5 years × 16", "German states")]),
    dict(key="krones", repo="Chinmoy-04/Industrial-Bottle-Inspection-System-Binary-",
         title="Ensemble Inference Pipeline", sub="Krones Challenge",
         stack=["PyTorch", "ConvNeXt", "EfficientNetV2", "ONNX"],
         metrics=[("18", "experiment generations")]),
]
# GitHub's octicon "repo" (MIT), 16x16.
REPO_ICON = ("M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5"
             "h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1"
             "v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1"
             "-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z")
S_SIZE, S_GAP = 7, 2
S_PITCH = S_SIZE + S_GAP
PAD = 32


def text_w(text, size, k=0.58):
    """Rough width of text in the system font; used only to space chips and labels."""
    return len(text) * size * k


def strip_levels(days):
    """Per-day counts -> 0..4 like GitHub: quartiles of the non-zero days."""
    nz = sorted(d for d in days if d)
    q = [nz[min(len(nz) - 1, int(len(nz) * f))] for f in (0.25, 0.5, 0.75)]
    return [0 if d == 0 else 1 if d <= q[0] else 2 if d <= q[1] else 3 if d <= q[2] else 4 for d in days]


def build_card(theme, p, act):
    delays = Delays()
    lv, body = theme["levels"], []
    has_strip = act is not None
    strip_x = WIDTH - PAD - (52 * S_PITCH - S_GAP)

    # Repo line, title, subtitle.
    body.append(f'<path transform="translate({PAD} 29)" d="{REPO_ICON}" fill="{theme["muted"]}"/>')
    body.append(f'<text x="{PAD + 24}" y="42" class="mono">{escape(p["repo"])}</text>')
    if p.get("pill"):
        px = PAD + 24 + text_w(p["repo"], 15, 0.5) + 12
        pw = text_w(p["pill"], 12, 0.6) + 18
        body.append(f'<rect x="{fmt(px)}" y="26" width="{fmt(pw)}" height="22" rx="11" fill="none" '
                    f'stroke="{theme["border"]}"/><text x="{fmt(px + pw / 2)}" y="41" class="pill">{p["pill"]}</text>')
    body.append(f'<text x="{PAD}" y="92" class="title">{escape(p["title"])}</text>')
    if p.get("sub"):
        body.append(f'<text x="{PAD}" y="124" class="sub">{escape(p["sub"])}</text>')

    # Stack chips, wrapping before the strip.
    top = 160 if p.get("sub") else 124
    x, y, max_x = PAD, top, (strip_x - 28 if has_strip else WIDTH - PAD)
    for i, name in enumerate(p["stack"]):
        w = text_w(name, 14, 0.6) + 28
        if x + w > max_x:
            x, y = PAD, y + 38
        d = delays(0.25 + i * 0.07)
        body.append(f'<g class="pop {d}"><rect x="{fmt(x)}" y="{y}" width="{fmt(w)}" height="28" rx="14" class="chip"/>'
                    f'<text x="{fmt(x + w / 2)}" y="{y + 19}" class="chipt">{escape(name)}</text></g>')
        x += w + 8
    bottom = y + 28

    # Measured results from the README, value then label.
    if p.get("metrics"):
        y, x = bottom + 40, PAD
        parts = []
        for value, label in p["metrics"]:
            parts.append(f'<text x="{fmt(x)}" y="{y}"><tspan class="mv">{escape(value)}</tspan>'
                         f'<tspan class="ml" dx="6">{escape(label)}</tspan></text>')
            x += text_w(value, 22, 0.6) + 6 + text_w(label, 15, 0.56) + 28
        body.append(f'<g class="tx {delays(0.2 + len(p["stack"]) * 0.07)}">' + "".join(parts) + "</g>")
        bottom = y + 6

    # Real commit activity: one column per week, Sunday at the top, like the profile graph.
    if has_strip:
        sy = top + 12
        levels = strip_levels(act["days"])
        week0 = datetime.date.fromtimestamp(act["week0"])
        last_x, months = -99, []
        for w in range(52):
            day = week0 + datetime.timedelta(days=7 * w)
            prev = week0 + datetime.timedelta(days=7 * (w - 1))
            if (w == 0 or day.month != prev.month) and w - last_x >= 3 and w <= 49:
                months.append(f'<text x="{strip_x + w * S_PITCH}" y="{sy - 9}">{day.strftime("%b")}</text>')
                last_x = w
        body.append(f'<g class="axis">{"".join(months)}</g>')
        body.append(f'<defs><pattern id="s" x="{strip_x}" y="{sy}" width="{S_PITCH}" height="{S_PITCH}" '
                    f'patternUnits="userSpaceOnUse"><rect width="{S_SIZE}" height="{S_SIZE}" rx="1.5" '
                    f'fill="{lv[0]}"/></pattern></defs>'
                    f'<rect x="{strip_x}" y="{sy}" width="{52 * S_PITCH - S_GAP}" height="{7 * S_PITCH - S_GAP}" fill="url(#s)"/>')
        for i, level in enumerate(levels[:364]):
            if level:
                w, r = divmod(i, 7)
                d = delays(0.3 + w * 0.022 + r * 0.006)
                body.append(cell(strip_x + w * S_PITCH, sy + r * S_PITCH, S_SIZE, f"l{level} n {d}", rx=1.5))
        total = sum(act["days"])
        body.append(f'<text x="{WIDTH - PAD}" y="{sy + 7 * S_PITCH + 22}" class="axis end tx {delays(1.4)}">'
                    f'{total} commit{"s" if total != 1 else ""} in the last year</text>')
        bottom = max(bottom, sy + 7 * S_PITCH + 22)

    H = bottom + PAD
    frame = (f'<rect x=".5" y=".5" width="{WIDTH - 1}" height="{H - 1}" rx="12" fill="none" '
             f'stroke="{theme["border"]}"/>')
    extra = (
        f"text{{font-family:{FONT}}}"
        f".tx{{animation:on .5s ease-out both}}"
        f".mono{{font-size:15px;fill:{theme['muted']}}}"
        f".pill{{font-size:12px;font-weight:600;text-anchor:middle;fill:{theme['muted']}}}"
        f".title{{font-size:32px;font-weight:700;fill:{theme['fg']}}}"
        f".sub{{font-size:18px;fill:{theme['muted']}}}"
        f".chip{{fill:{lv[1]}}}"
        f".chipt{{font-size:14px;font-weight:600;text-anchor:middle;fill:{lv[4]}}}"
        f".mv{{font-size:22px;font-weight:700;fill:{theme['fg']}}}"
        f".ml{{font-size:15px;fill:{theme['muted']}}}"
        f".axis{{font-size:12px;fill:{theme['muted']}}}.end{{text-anchor:end}}"
        + POP_CSS
    )
    alt = f"{p['title']}{': ' + p['sub'] if p.get('sub') else ''}. Stack: {', '.join(p['stack'])}."
    if p.get("metrics"):
        alt += " " + ", ".join(f"{v} {l}" for v, l in p["metrics"]) + "."
    if has_strip:
        alt += f" {sum(act['days'])} commits in the last year."
    return svg_open(WIDTH, H, alt) + style(theme, extra, delays) + frame + "".join(body) + "</svg>"


# ---------------------------------------------------------------- activity data
def fetch_activity():
    """Per-day commit counts for each project repo over the last 52 weeks, from the GitHub API.

    The stats endpoint answers 202 while GitHub computes the numbers; retry a few times.
    A repo with no commits in the window (or no data) gets no entry, and so no strip.
    """
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-svgs"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    out = {}
    for p in PROJECTS:
        url = f"https://api.github.com/repos/{p['repo']}/stats/commit_activity"
        data = []
        for _ in range(8):
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as r:
                if r.status == 200:
                    data = json.load(r)
                    break
            time.sleep(4)
        days = [d for week in data for d in week["days"]]
        if len(days) == 364 and sum(days):
            out[p["repo"]] = {"week0": data[0]["week"], "days": days}
        print(f"  activity {p['repo']}: {sum(days) if days else 'no data'}")
    ACTIVITY.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")


def main():
    if "--fetch-activity" in sys.argv:
        fetch_activity()
    activity = json.loads(ACTIVITY.read_text(encoding="utf-8")) if ACTIVITY.exists() else {}

    OUT.mkdir(parents=True, exist_ok=True)
    photo = None
    if PHOTO.exists():
        photo = load_photo_levels(PHOTO)
        print("photo portrait")
    else:
        print(f"no photo at {PHOTO.relative_to(ROOT)}: hero is grid only")

    labels = {"about": "About", "stack": "Tech stack", "projects": "Featured projects", "stats": "GitHub stats"}
    for name, theme in THEMES.items():
        files = {f"hero-{name}.svg": build_hero(theme, photo)}
        for key, text in HEADINGS.items():
            files[f"{key}-{name}.svg"] = build_heading(theme, text, labels[key])
        files[f"stack-board-{name}.svg"] = build_stack(theme)
        for p in PROJECTS:
            files[f"project-{p['key']}-{name}.svg"] = build_card(theme, p, activity.get(p["repo"]))
        for fname, svg in files.items():
            (OUT / fname).write_text(svg, encoding="utf-8", newline="\n")
            print(f"  {fname:30} {len(svg.encode()) / 1024:6.1f} KB")


if __name__ == "__main__":
    main()
