"""SVG diagram helpers for design.pdf (build with build.py), in the website's idiom (static/css):
the vendor in Zamp blue, the team in pink, the system white on a hairline, decisions in ink;
Geist for titles, Geist Mono caps for labels."""
from html import escape

ACTORS = {
    # name, fill, stroke, title colour, subtitle colour
    "V": ("Vendor", "#EDF2FF", "#EDF2FF", "#005EFF", "#5A7FC4"),
    "S": ("System", "#FFFFFF", "#DADADA", "#2D2D2D", "#858585"),
    "T": ("Procurement team", "#FFEAF6", "#FFEAF6", "#171717", "#8A6A7E"),
    "A": ("Decision point", "#171717", "#171717", "#FFFFFF", "#B8B8B8"),
}

W = 720
BOX_W = 156
BOX_H = 56
GAP = 24
X0 = 12
FONT = "Geist, Inter, sans-serif"
MONO = "'Geist Mono', monospace"
LINE = "#B8B8B8"

DEFS = ('<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M2 1L8 5L2 9" fill="none" stroke="{LINE}" stroke-width="1.6" '
        'stroke-linecap="round" stroke-linejoin="round"/></marker></defs>')


def box(x, y, actor, title, sub, w=BOX_W, h=BOX_H):
    _, fill, stroke, tcol, scol = ACTORS[actor]
    cx = x + w / 2
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="0.8"/>']
    if sub:
        out.append(f'<text x="{cx}" y="{y + h/2 - 8}" text-anchor="middle" dominant-baseline="central" '
                   f'font-family="{FONT}" font-size="12.5" font-weight="500" letter-spacing="-0.2" fill="{tcol}">{escape(title)}</text>')
        out.append(f'<text x="{cx}" y="{y + h/2 + 10}" text-anchor="middle" dominant-baseline="central" '
                   f'font-family="{FONT}" font-size="10.5" fill="{scol}">{escape(sub)}</text>')
    else:
        out.append(f'<text x="{cx}" y="{y + h/2}" text-anchor="middle" dominant-baseline="central" '
                   f'font-family="{FONT}" font-size="12.5" font-weight="500" fill="{tcol}">{escape(title)}</text>')
    return "".join(out)


def arrow_line(x1, y1, x2, y2, dashed=False):
    d = ' stroke-dasharray="4 3"' if dashed else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{LINE}" stroke-width="1"{d} '
            f'marker-end="url(#ah)"/>')


def arrow_path(d, dashed=False):
    da = ' stroke-dasharray="4 3"' if dashed else ""
    return f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1"{da} marker-end="url(#ah)"/>'


def label(x, y, text, anchor="start"):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" dominant-baseline="central" font-family="{MONO}" '
            f'font-size="9" letter-spacing="0.6" fill="#8C8C8C">{escape(text.upper())}</text>')


def legend(y, actors):
    out, x = [], X0
    for a in actors:
        name, fill, stroke, *_ = ACTORS[a]
        out.append(f'<rect x="{x}" y="{y}" width="12" height="12" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="0.8"/>')
        out.append(label(x + 18, y + 6, name))
        x += 18 + len(name) * 6.6 + 24
    return "".join(out)


def flow(rows, connect=False, title=""):
    """rows: list of dicts {caption: str|None, steps: [(actor, title, sub), ...]}"""
    parts, y, used = [], 8, []
    prev_last = None
    for i, row in enumerate(rows):
        if connect and prev_last is not None:
            px, pby = prev_last
            mid = pby + 20
            first_cx = X0 + BOX_W / 2
            y = pby + 40
            parts.append(arrow_path(f"M{px} {pby} L{px} {mid} L{first_cx} {mid} L{first_cx} {y - 2}"))
        elif i > 0:
            y += 22
        if row.get("caption"):
            parts.append(label(X0, y + 6, row["caption"]))
            y += 20
        for j, (actor, t, s) in enumerate(row["steps"]):
            if actor not in used:
                used.append(actor)
            x = X0 + j * (BOX_W + GAP)
            parts.append(box(x, y, actor, t, s))
            if j > 0 and row.get("arrows", True):
                parts.append(arrow_line(x - GAP + 2, y + BOX_H / 2, x - 3, y + BOX_H / 2))
        last_x = X0 + (len(row["steps"]) - 1) * (BOX_W + GAP) + BOX_W / 2
        prev_last = (last_x, y + BOX_H)
        y += BOX_H
    y += 18
    order = [a for a in "VSTA" if a in used]
    parts.append(legend(y, order))
    h = y + 22
    return (f'<svg viewBox="0 0 {W} {h}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img">'
            f'<title>{escape(title)}</title>{DEFS}{"".join(parts)}</svg>')


def architecture():
    o = 34
    p = [DEFS]
    p.append(box(12, 40 + o, "V", "Vendor", "Browser + email", w=150))
    p.append(box(12, 196 + o, "T", "Procurement team", "Browser", w=150))
    p.append(f'<rect x="200" y="{10 + o}" width="300" height="272" rx="16" fill="none" stroke="none" '
             f'stroke-width="0"/>')
    p.append(label(350, 30 + o, "Django app on Render (Docker)", anchor="middle"))
    inner = [("Web UI + forms", "Vendor pages, team UI, admin"), ("Rules engine", "Stages 0-5, reference lists"),
             ("Document reader", "Text layer + Tesseract OCR"), ("Gmail service", "Send, read inbox, attachments"),
             ("Daily job", "Follow-up, renewals, lists")]
    for k, (t, s) in enumerate(inner):
        p.append(box(220, 48 + o + k * 46, "S", t, s, w=260, h=40))
    p.append(box(552, 58 + o, "S", "Gmail API", "HTTPS, your Gmail", w=156))
    p.append(box(552, 196 + o, "S", "Postgres", "Data, audit, lists", w=156))
    p.append(box(552, 290 + o, "S", "GitHub Actions", "Cron, 09:00 IST", w=156, h=46))
    p.append(arrow_line(164, 68 + o, 198, 68 + o))
    p.append(arrow_line(164, 224 + o, 198, 224 + o))
    p.append(arrow_path(f"M482 {206 + o} L516 {206 + o} L516 {86 + o} L550 {86 + o}"))
    p.append(arrow_line(500, 224 + o, 550, 224 + o))
    p.append(arrow_path(f"M550 {313 + o} L440 {313 + o} L440 {274 + o}"))
    p.append(arrow_path(f"M87 {38 + o} L87 {24} L630 {24} L630 {56 + o}", dashed=True))
    p.append(label(358, 10, "Vendor emails documents as attachments", anchor="middle"))
    h = 350 + o
    return (f'<svg viewBox="0 0 {W} {h}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img">'
            f'<title>Architecture</title>{"".join(p)}</svg>')
