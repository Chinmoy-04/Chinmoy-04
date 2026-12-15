#!/usr/bin/env python3
"""Build the contribution-graph SVGs for the profile README.

Writes profile/svg/{hero,about,stack,projects,stats}-{dark,light}.svg.

Every SVG is static and GitHub-safe: no script, no external fonts or images,
CSS @keyframes only, each animation plays once and holds its last frame, and
prefers-reduced-motion shows the last frame at once. The un-animated style of
every element IS the end state; animations only describe how it gets there.

Standard library only. Pillow is needed only when profile/src/photo.jpg exists.
"""
import base64
import io
import random
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
PHOTO = ROOT / "profile" / "src" / "photo.jpg"
OUT = ROOT / "profile" / "svg"

# GitHub's own contribution colours (Primer --contribution-default-bgColor-0..4),
# read from the live profile page, plus the page background and text colours.
THEMES = {
    "dark": {
        "bg": "#0d1117", "fg": "#f0f6fc", "muted": "#9198a1",
        "levels": ["#151b23", "#033a16", "#196c2e", "#2ea043", "#56d364"],
    },
    "light": {
        "bg": "#ffffff", "fg": "#1f2328", "muted": "#59636e",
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


# ---------------------------------------------------------------- headings
H_SIZE, H_GAP = 5, 2
H_PITCH = H_SIZE + H_GAP


def build_heading(theme, text, label):
    delays = Delays()
    cells, width = text_cells(text)
    W, H = width * H_PITCH - H_GAP, 7 * H_PITCH - H_GAP
    body = [cell(c * H_PITCH, r * H_PITCH, H_SIZE, f"l4 t {delays(0.15 + (c * 7 + r) * 0.0025)}", rx=1)
            for c, r in cells]
    return (
        svg_open(W, H, label)
        + style(theme, "", delays)
        + empty_grid(W, H, H_PITCH, H_SIZE, theme["levels"][0], rx=1)
        + "".join(body)
        + "</svg>"
    )


def main():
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
        for fname, svg in files.items():
            (OUT / fname).write_text(svg, encoding="utf-8", newline="\n")
            print(f"  {fname:22} {len(svg.encode()) / 1024:6.1f} KB")


if __name__ == "__main__":
    main()
