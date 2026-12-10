"""Conference images: 20 degraded business cards and poster title panels (SYNTHETIC, Pillow only).

`build_conference` writes `out_dir/images/*.png` and returns the conference fixture block plus truth.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .vocab import FIRST_NAMES, LAST_NAMES

T3_STAGES = {"Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Old clients"}
EXISTING_ARCHETYPES = ("cold", "hot", "light_reply")
PALETTES = [  # (background, ink, accent)
    ((250, 248, 240), (30, 34, 48), (24, 92, 140)),
    ((236, 244, 250), (16, 40, 70), (200, 80, 40)),
    ((30, 36, 52), (240, 240, 236), (240, 180, 60)),
    ((244, 238, 250), (50, 30, 80), (120, 60, 170)),
    ((232, 246, 238), (20, 60, 44), (30, 130, 90)),
    ((255, 255, 255), (20, 20, 20), (180, 30, 50)),
]
DESKS = [(92, 84, 76), (60, 70, 82), (120, 110, 96), (40, 44, 40), (150, 140, 130)]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size)


def _text(d: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, size: int, fill, bold: bool = False) -> int:
    d.text(xy, text, font=_font(size), fill=fill, stroke_width=1 if bold else 0, stroke_fill=fill)
    return xy[1] + int(size * 1.35)


def _wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return [*lines, cur] if cur else lines


def _full_name(p: dict) -> str:
    return f"{p['first']} {p['last']}"


def render_card(rng: random.Random, p: dict, org: dict) -> Image.Image:
    bg, ink, accent = rng.choice(PALETTES)
    w, h = 1000, 600
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    layout = rng.randrange(3)
    if layout == 0:  # left accent bar
        d.rectangle([0, 0, 40, h], fill=accent)
        x = 90
        y = _text(d, (x, 60), org["name"], 34, accent, True)
        y = _text(d, (x, y + 40), _full_name(p), 66, ink, True)
        y = _text(d, (x, y + 4), p["title"], 36, ink)
        y = _text(d, (x, y + 30), p["focus"].capitalize(), 30, accent)
        _text(d, (x, h - 110), p["email"], 34, ink, True)
    elif layout == 1:  # top banner
        d.rectangle([0, 0, w, 150], fill=accent)
        _text(d, (50, 50), org["name"], 42, bg, True)
        y = _text(d, (50, 200), _full_name(p), 62, ink, True)
        y = _text(d, (50, y), p["title"], 34, ink)
        y = _text(d, (50, y + 20), f"Research: {p['focus']}", 30, ink)
        _text(d, (50, h - 90), f"E-mail  {p['email']}", 32, ink)
    else:  # centred, thin frame
        d.rectangle([20, 20, w - 20, h - 20], outline=accent, width=5)
        for i, (txt, size, bold, col) in enumerate([
            (_full_name(p), 64, True, ink), (p["title"], 34, False, ink), (org["name"], 38, True, accent),
            (p["focus"].capitalize(), 30, False, ink), (p["email"], 34, True, ink),
        ]):
            f = _font(size)
            tw = d.textlength(txt, font=f)
            _text(d, (int((w - tw) / 2), 70 + i * 100), txt, size, col, bold)
    return img


def render_poster(rng: random.Random, p: dict, org: dict, coauthors: list[tuple[str, dict]]) -> Image.Image:
    bg, ink, accent = rng.choice(PALETTES)
    w, h = 1500, 850
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 210], fill=accent)
    title = f"{p['focus'].capitalize()} with MICRO-TAG(R) technology" if rng.random() < 0.5 else (
        f"Mapping {p['focus']} using OTI"
    )
    lines = _wrap(title, 44)
    y = 30
    for line in lines[:2]:
        y = _text(d, (60, y), line, 66, bg, True)
    authors = [(_full_name(p) + "*", org["name"])] + [(n, o["name"]) for n, o in coauthors]
    affs: list[str] = []
    parts = []
    for name, aff in authors:
        if aff not in affs:
            affs.append(aff)
        parts.append(f"{name}{affs.index(aff) + 1}")
    y = _text(d, (60, 260), ", ".join(parts), 40, ink, True)
    for i, aff in enumerate(affs):
        y = _text(d, (60, y + 6), f"{i + 1} {aff}", 32, ink)
    d.rectangle([60, y + 30, w - 60, y + 36], fill=accent)
    _text(d, (60, y + 70), f"*Corresponding author: {p['email']}", 36, ink, True)
    _text(d, (60, h - 90), "Molecular Screening Summit - Poster session (SYNTHETIC)", 28, accent)
    return img


# ---- degradation -----------------------------------------------------------------------------------

def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c], strict=True)]
    return [m[i][n] / m[i][i] for i in range(n)]


def _perspective_coeffs(dst: list[tuple[float, float]], src: list[tuple[float, float]]) -> list[float]:
    rows, rhs = [], []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.append(v)
    return _solve(rows, rhs)


def degrade(rng: random.Random, img: Image.Image, level: int) -> Image.Image:
    """level 0 mild, 1 medium, 2 hard."""
    s = (0.5, 1.0, 1.6)[level]
    w, h = img.size
    # cropped edges
    cx, cy = int(w * rng.uniform(0, 0.025 * s)), int(h * rng.uniform(0, 0.03 * s))
    img = img.crop((cx, cy, w - int(w * rng.uniform(0, 0.03 * s)), h - int(h * rng.uniform(0, 0.03 * s))))
    # place on a desk, rotate
    desk = rng.choice(DESKS)
    pad = int(0.12 * max(img.size))
    canvas = Image.new("RGB", (img.width + 2 * pad, img.height + 2 * pad), desk)
    canvas.paste(img, (pad, pad))
    canvas = canvas.rotate(rng.uniform(-9, 9) * s, resample=Image.BICUBIC, fillcolor=desk)
    # perspective warp
    cw, ch = canvas.size
    j = 0.045 * s
    def jit() -> tuple[float, float]:
        return rng.uniform(0, j) * cw, rng.uniform(0, j) * ch

    (a, b), (c, d_), (e, f), (g, k) = jit(), jit(), jit(), jit()
    src = [(a, b), (cw - c, d_), (cw - e, ch - f), (g, ch - k)]
    dst = [(0, 0), (cw, 0), (cw, ch), (0, ch)]
    canvas = canvas.transform(
        canvas.size, Image.PERSPECTIVE, _perspective_coeffs(dst, src), Image.BICUBIC, fillcolor=desk
    )
    # shrink to a phone-photo size
    canvas.thumbnail((1100, 1100))
    # blur
    canvas = canvas.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 0.7) * s))
    # glare
    if rng.random() < (0.35, 0.6, 0.9)[level]:
        glare = Image.radial_gradient("L").resize(canvas.size)
        glare = glare.point(lambda v: max(0, 255 - v * 2) if v < 128 else 0)
        glare = ImageChops.offset(glare, rng.randint(-canvas.width // 3, canvas.width // 3),
                                  rng.randint(-canvas.height // 3, canvas.height // 3))
        glare = glare.point(lambda v: int(v * min(0.8, 0.35 * s)))
        canvas = Image.composite(Image.new("RGB", canvas.size, (255, 255, 255)), canvas, glare)
    # noise
    noise = Image.frombytes("L", canvas.size, rng.randbytes(canvas.width * canvas.height))
    noise = Image.merge("RGB", (noise, noise, noise))
    return Image.blend(canvas, noise, min(0.22, 0.05 * s + 0.02))


# ---- selection and truth -----------------------------------------------------------------------------

def _pick(rng: random.Random, people: list[dict], suppressed: set[str]) -> tuple[list[dict], list[dict]]:
    ok = [p for p in people if p["pid"] not in suppressed]
    existing = [p for p in ok if p["archetype"] in EXISTING_ARCHETYPES]
    deals = [p for p in ok if p["archetype"] == "deal" and p["stage"] in T3_STAGES]
    matched = rng.sample(existing, 5) + rng.sample(deals, 3)
    new = [p for p in people if p["archetype"] == "conference_new"]
    return matched, new


def _coauthor(rng: random.Random, orgs: list[dict], home: dict) -> tuple[str, dict]:
    other = rng.choice(orgs) if rng.random() < 0.5 else home
    return f"{rng.choice(FIRST_NAMES)[0]}. {rng.choice(LAST_NAMES)}", other


def build_conference(
    rng: random.Random, people: list[dict], orgs: list[dict], as_of: date | str, out_dir: Path,
    suppressed_pids: list[str],
) -> dict:
    as_of_d = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    org_by_id = {o["id"]: o for o in orgs}
    by_pid = {p["pid"]: p for p in people}
    suppressed = set(suppressed_pids)
    matched, new = _pick(rng, people, suppressed)
    subjects = [(p, True) for p in matched] + [(p, False) for p in new]
    rng.shuffle(subjects)
    img_dir = Path(out_dir) / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    images, rows, truth_images, truth_rows = [], [], {}, {}
    for i, (p, is_matched) in enumerate(subjects, start=1):
        org = org_by_id[p["org_id"]]
        kind = "card" if rng.random() < 0.6 else "poster"
        if kind == "card":
            raw = render_card(rng, p, org)
        else:
            raw = render_poster(rng, p, org, [_coauthor(rng, orgs, org) for _ in range(rng.randint(1, 3))])
        level = (0, 1, 1, 2)[i % 4] if i % 5 else 2
        out = degrade(rng, raw, level)
        rel = f"images/card_{i:02d}.png"
        out.save(Path(out_dir) / rel)
        images.append({"file": rel, "kind": kind})
        pid = p["pid"] if is_matched else None
        truth_images[rel] = {
            "name": _full_name(p), "affiliation": org["name"], "email": p["email"],
            "research_topic": p["focus"], "matched_true_person_id": pid,
        }
        row_id = f"csv_{len(rows) + 1:03d}"
        rows.append({"row_id": row_id, "name": _full_name(p), "email": p["email"], "affiliation": org["name"],
                     "research_topic": p["focus"], "kind": kind})
        truth_rows[row_id] = {"matched_true_person_id": pid, "suppressed": False}
    for pid in suppressed_pids[:5]:
        p = by_pid[pid]
        row_id = f"csv_{len(rows) + 1:03d}"
        aff = org_by_id[p["org_id"]]["name"]
        rows.append({"row_id": row_id, "name": _full_name(p), "email": p["email"], "affiliation": aff,
                     "research_topic": p["focus"], "kind": "list"})
        truth_rows[row_id] = {"matched_true_person_id": pid, "suppressed": True}

    event = {"id": "conf_1", "name": "Molecular Screening Summit (SYNTHETIC)",
             "date": (as_of_d - timedelta(days=math.floor(20 + rng.random() * 10))).isoformat(),
             "campaign_id": "conf_1"}
    return {
        "event": event, "csv_rows": rows, "images": images,
        "truth": {"images": truth_images, "csv_rows": truth_rows},
        "matched_pids": [p["pid"] for p in matched], "new_pids": [p["pid"] for p in new],
    }
