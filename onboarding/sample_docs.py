"""Sample documents that look like the real thing, for the home page's sample data.

    files = sample_docs.files(values, tag="sample-0412-happy")   # {file name: PDF bytes}

A PAN card, a GST REG-06 registration certificate and a cancelled cheque, drawn with plain
PDF operators (no dependency), filled from a vendor's form values (``samples.india_company``).
Every one is marked SPECIMEN with a "Fictional sample" footer: none of these businesses exist,
and nothing here copies an emblem or a logo.

The text layer reads exactly as ``samples.document_lines`` does (the same identifiers, labelled
fields and type markers), because ``reader.extract.labelled`` reads line by line: each label
and its value sit on one baseline, or the value on the line below, and the content stream is
written in reading order with the decoration last.
"""

import hashlib
import math
import re
import zlib

from . import clock
from .samples import CONSTITUTION, IFSC_BRANCHES

PRODUCER = "Vendor Onboarding sample generator"

INK = (0.09, 0.09, 0.09)
GREY = (0.40, 0.40, 0.40)
FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Times-Bold", "F4": "Courier-Bold"}


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", r"\(").replace(")", r"\)")


def _width(text: str, size: float, font: str) -> float:
    """Roughly how wide ``text`` sets, for centring and right alignment."""
    if font == "F4":
        return len(text) * 0.6 * size
    em = 0.0
    for ch in text:
        if ch == " ":
            em += 0.28
        elif ch.isupper():
            em += 0.70 if font == "F2" else 0.67
        elif ch.isdigit():
            em += 0.556
        elif ch in ".,:;'|/()-":
            em += 0.30
        else:
            em += 0.52
    return em * size


class _Page:
    """One PDF page drawn op by op: rectangles, lines, curves, text."""

    def __init__(self, width: float, height: float):
        self.width, self.height = width, height
        self.ops: list[str] = []

    def rect(self, x, y, w, h, *, fill=None, stroke=None, width=0.6):
        if fill:
            self.ops.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke:
            self.ops.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {width} w")
        op = "B" if fill and stroke else ("f" if fill else "S")
        self.ops.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}")

    def line(self, x1, y1, x2, y2, *, color=INK, width=0.6, dash=None):
        dash_op = f"[{dash} {dash}] 0 d" if dash else "[] 0 d"
        self.ops.append(f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width} w {dash_op} "
                        f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S [] 0 d")

    def polyline(self, points, *, color, width=0.4):
        path = " ".join(f"{x:.2f} {y:.2f} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(points))
        self.ops.append(f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width} w {path} S")

    def text(self, x, y, value, *, font="F1", size=10, color=INK, align="left", angle=0, faint=False):
        if align != "left":
            w = _width(value, size, font)
            x -= w / 2 if align == "center" else w
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        gs = "/GS1 gs " if faint else ""
        self.ops.append(f"q {gs}BT /{font} {size} Tf {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
                        f"{c:.4f} {s:.4f} {-s:.4f} {c:.4f} {x:.2f} {y:.2f} Tm ({_escape(value)}) Tj ET Q")

    def guilloche(self, x, y, w, h, *, color, rows=14, amplitude=4.0, waves=5):
        """Fine interlaced waves, as on security paper."""
        for i in range(rows):
            base = y + (i + 0.5) * h / rows
            for phase in (0.0, math.pi):
                points = [(x + t * w / 120, base + amplitude * math.sin(waves * 2 * math.pi * t / 120 + phase + i * 0.6))
                          for t in range(121)]
                self.polyline(points, color=color, width=0.3)

    def specimen(self, tag: str):
        """The honest marking, drawn last so it is last in the text layer."""
        angle = math.degrees(math.atan2(self.height, self.width)) * 0.8
        size = min(min(self.width, self.height) / 4.2, math.hypot(self.width, self.height) * 0.5 / 5.4)
        a = math.radians(angle)
        half = _width("SPECIMEN", size, "F2") / 2
        # Centre the rotated word on the page: step back half its width along the baseline,
        # and a third of its height across it.
        x = self.width / 2 - half * math.cos(a) + size * 0.33 * math.sin(a)
        y = self.height / 2 - half * math.sin(a) - size * 0.33 * math.cos(a)
        self.text(x, y, "SPECIMEN", font="F2", size=size, color=(0.75, 0.10, 0.10), angle=angle, faint=True)
        self.text(self.width / 2, 7, f"Fictional sample for Vendor Onboarding · ref {tag}", size=6,
                  color=GREY, align="center")

    def pdf(self) -> bytes:
        content = zlib.compress("\n".join(self.ops).encode("latin-1"), 9)
        created = clock.now().strftime("D:%Y%m%d%H%M%S+05'30'")
        fonts = " ".join(f"/{key} {5 + i} 0 R" for i, key in enumerate(FONTS))
        objects = [
            "<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width:.0f} {self.height:.0f}] "
            f"/Resources << /Font << {fonts} >> /ExtGState << /GS1 4 0 R >> >> /Contents {5 + len(FONTS)} 0 R >>",
            "<< /Type /ExtGState /ca 0.16 /CA 0.16 >>",
            *(f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>"
              for name in FONTS.values()),
            None,  # the content stream, compressed, written as bytes below
            f"<< /Producer ({PRODUCER}) /Creator ({PRODUCER}) /CreationDate ({created}) /ModDate ({created}) >>",
        ]
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            if body is None:
                out += f"{number} 0 obj\n<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode()
                out += content + b"\nendstream\nendobj\n"
            else:
                out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
        out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
                f"startxref\n{xref}\n%%EOF\n").encode()
        return bytes(out)


def _tax(values, kind) -> str:
    return next((t["value"] for t in values.get("tax_ids", []) if t.get("type") == kind), "")


def _seed(*parts) -> bytes:
    return hashlib.sha256("|".join(parts).encode()).digest()


def _code_grid(page: _Page, x, y, size, seed: bytes, cells=25):
    """A QR-like square: three finder patterns and seeded modules. Decorative; encodes nothing."""
    unit = size / cells
    page.rect(x - 3, y - 3, size + 6, size + 6, fill=(1, 1, 1))
    bits = "".join(f"{b:08b}" for b in (seed * 3))
    finders = [(0, 0), (cells - 7, 0), (0, cells - 7)]

    def in_finder(cx, cy):
        return any(fx <= cx < fx + 7 and fy <= cy < fy + 7 for fx, fy in finders)

    k = 0
    for cy in range(cells):
        for cx in range(cells):
            if in_finder(cx, cy):
                continue
            if bits[k % len(bits)] == "1":
                page.rect(x + cx * unit, y + size - (cy + 1) * unit, unit, unit, fill=INK)
            k += 1
    for fx, fy in finders:
        ox, oy = x + fx * unit, y + size - (fy + 7) * unit
        page.rect(ox, oy, 7 * unit, 7 * unit, fill=INK)
        page.rect(ox + unit, oy + unit, 5 * unit, 5 * unit, fill=(1, 1, 1))
        page.rect(ox + 2 * unit, oy + 2 * unit, 3 * unit, 3 * unit, fill=INK)


# --- PAN card -------------------------------------------------------------------------------

def pan_card(values: dict, tag: str) -> bytes:
    """A company PAN card, at twice the card's size (86 × 54 mm)."""
    page = _Page(488, 306)
    tint, wave = (0.86, 0.91, 0.95), (0.70, 0.80, 0.90)
    page.rect(0, 0, 488, 306, fill=(1, 1, 1))
    page.rect(6, 6, 476, 294, fill=tint, stroke=(0.55, 0.65, 0.78), width=0.8)
    page.guilloche(6, 60, 476, 190, color=wave, rows=16, amplitude=5, waves=4)
    page.rect(6, 258, 476, 42, fill=(0.15, 0.30, 0.55))
    page.rect(6, 254, 476, 4, fill=(0.90, 0.55, 0.20))

    page.text(18, 274, "INCOME TAX DEPARTMENT", font="F2", size=15, color=(1, 1, 1))
    page.text(470, 274, "GOVT. OF INDIA", font="F2", size=15, color=(1, 1, 1), align="right")
    page.text(18, 232, "Permanent Account Number Card", font="F2", size=10, color=(0.15, 0.30, 0.55))
    page.text(18, 206, _tax(values, "PAN"), font="F4", size=22, color=INK)
    page.text(18, 178, "Name", size=8, color=GREY)
    page.text(18, 164, values.get("legal_name", "").upper(), font="F2", size=12)
    page.text(18, 138, "Date of Incorporation/Formation", size=8, color=GREY)
    page.text(18, 124, "15/06/2015", font="F2", size=12)

    _code_grid(page, 372, 118, 92, _seed("PAN", _tax(values, "PAN")))
    # A hologram patch.
    for i, colour in enumerate(((0.80, 0.85, 0.92), (0.85, 0.80, 0.90), (0.80, 0.90, 0.86))):
        page.rect(372 + i * 10, 62 + i * 6, 92 - i * 20, 38 - i * 12, fill=colour, stroke=(0.6, 0.65, 0.75), width=0.3)
    page.line(18, 74, 180, 74, color=GREY, width=0.4, dash=2)
    page.text(18, 64, "Issuing authority", size=7, color=GREY)
    page.specimen(tag)
    return page.pdf()


# --- GST REG-06 -----------------------------------------------------------------------------

def gst_certificate(values: dict, tag: str) -> bytes:
    """Form GST REG-06, the registration certificate, on A4."""
    page = _Page(595, 842)
    left, right = 56, 539
    page.rect(28, 28, 539, 786, stroke=(0.2, 0.2, 0.2), width=0.8)
    page.rect(32, 32, 531, 778, stroke=(0.2, 0.2, 0.2), width=0.3)
    page.text(297, 776, "Government of India", font="F3", size=16, align="center")
    page.text(297, 756, "Form GST REG-06", font="F2", size=12, align="center")
    page.text(297, 741, "[See Rule 10(1)]", size=9, color=GREY, align="center")
    page.line(left, 728, right, 728, width=0.8)
    page.line(left, 725, right, 725, width=0.3)
    page.text(297, 702, "Registration Certificate", font="F3", size=18, align="center")

    gstin = _tax(values, "GSTIN")
    page.rect(left, 656, right - left, 30, fill=(0.95, 0.95, 0.93), stroke=(0.3, 0.3, 0.3), width=0.5)
    page.text(left + 12, 666, f"Registration Number: {gstin}", font="F2", size=12)

    state = values.get("state_region", "")
    address = f"{values.get('address', '')}, {state}, {values.get('postal_code', '')}"
    rows = [
        ("1.", "Legal Name", values.get("legal_name", "")),
        ("2.", "Trade Name, if any", values.get("trade_name", "")),
        ("3.", "Constitution of Business", CONSTITUTION.get(values.get("entity_type", ""), "Others")),
        ("4.", "Address of Principal Place of Business", address),
        ("5.", "Date of Liability", "01/07/2017"),
        ("6.", "Period of Validity", "From 01/07/2017   To   Not Applicable"),
        ("7.", "Type of Registration", "Regular"),
        ("8.", "Particulars of Approving Authority", "Superintendent, Range-IV, Division-II (specimen)"),
    ]
    top, row_h = 632, 40
    page.rect(left, top - row_h * len(rows), right - left, row_h * len(rows), stroke=(0.3, 0.3, 0.3), width=0.5)
    for i, (number, label, value) in enumerate(rows):
        y = top - i * row_h
        if i:
            page.line(left, y, right, y, color=(0.3, 0.3, 0.3), width=0.4)
        # "1. Legal Name" on one baseline, the value on the line below: the reader takes the next line.
        page.text(left + 8, y - 15, f"{number} {label}", font="F2", size=9.5, color=(0.2, 0.2, 0.2))
        page.text(left + 24, y - 31, value, size=10.5)

    y = top - row_h * len(rows) - 30
    page.text(left, y, f"Date of issue of Certificate: {clock.now():%d/%m/%Y}", size=9.5)
    page.rect(right - 190, y - 70, 190, 64, stroke=(0.35, 0.55, 0.35), width=0.6)
    page.text(right - 180, y - 24, "Signature valid (specimen)", font="F2", size=8.5, color=(0.25, 0.45, 0.25))
    page.text(right - 180, y - 38, "Digitally signed by the approving", size=8, color=GREY)
    page.text(right - 180, y - 50, f"authority on {clock.now():%d/%m/%Y}", size=8, color=GREY)
    page.text(left, y - 100, "Annexure A: Details of Additional Places of Business: Nil", size=9, color=GREY)
    page.text(left, y - 116, "This certificate is system generated and requires no physical signature.",
              size=8, color=GREY)
    page.specimen(tag)
    return page.pdf()


# --- Cancelled cheque -----------------------------------------------------------------------

def cancelled_cheque(values: dict, tag: str) -> bytes:
    """A cheque leaf (203 × 93 mm, CTS-2010 size), crossed through and marked CANCELLED."""
    page = _Page(720, 330)
    ifsc = values.get("bank_id_value", "")
    bank, branch, city, state, micr = IFSC_BRANCHES.get(ifsc, ("Bank", "Branch", "", "", "000000000"))
    account = values.get("account_number", "")
    holder = values.get("account_holder_name", "")
    seed = _seed("CHEQUE", account, tag)
    cheque_no = f"{int.from_bytes(seed[:3], 'big') % 1000000:06d}"

    page.rect(0, 0, 720, 330, fill=(1, 1, 1))
    page.rect(8, 8, 704, 314, fill=(0.93, 0.96, 0.93), stroke=(0.55, 0.65, 0.55), width=0.6)
    page.guilloche(8, 70, 704, 250, color=(0.82, 0.90, 0.82), rows=18, amplitude=6, waves=7)
    page.rect(8, 8, 704, 58, fill=(1, 1, 1))

    page.text(24, 296, bank, font="F2", size=17, color=(0.10, 0.25, 0.45))
    page.text(24, 282, f"Branch: {branch}", size=8.5, color=GREY)
    page.text(24, 270, f"{city.title()}, {state.title()}", size=8.5, color=GREY)
    page.text(24, 256, f"IFSC: {ifsc}", font="F2", size=9)
    page.text(24, 244, f"MICR: {micr}", size=8.5, color=GREY)

    page.text(696, 296, "Valid for three months from the date of issue", size=7, color=GREY, align="right")
    for i, ch in enumerate("DDMMYYYY"):
        page.rect(536 + i * 20, 262, 18, 22, fill=(1, 1, 1), stroke=(0.4, 0.4, 0.4), width=0.5)
        page.text(545 + i * 20, 255, ch, size=6, color=GREY, align="center")

    page.text(24, 216, "Pay", font="F2", size=10)
    page.line(52, 214, 640, 214, color=(0.4, 0.4, 0.4), width=0.5)
    page.text(642, 216, "or Bearer", size=8, color=GREY)
    page.text(24, 186, "Rupees", font="F2", size=10)
    page.line(72, 184, 520, 184, color=(0.4, 0.4, 0.4), width=0.5)
    page.line(24, 160, 520, 160, color=(0.4, 0.4, 0.4), width=0.5)
    page.rect(540, 156, 156, 34, fill=(1, 1, 1), stroke=(0.4, 0.4, 0.4), width=0.6)
    page.text(548, 168, "Rs.", font="F2", size=11)

    page.text(24, 130, f"A/C No: {account}", font="F4", size=12)
    page.text(24, 112, f"Account Holder: {holder}", font="F2", size=9.5)
    page.text(24, 98, "Savings / Current    Payable at par at all branches", size=7.5, color=GREY)
    page.line(470, 100, 696, 100, color=(0.4, 0.4, 0.4), width=0.5)
    page.text(583, 88, "Please sign above", size=7, color=GREY, align="center")
    page.text(583, 78, "Authorised Signatories", size=7, color=GREY, align="center")

    # The MICR band: cheque number, sort code (the MICR), the account's last 6 digits, transaction code.
    band = f'"{cheque_no}"   {micr}:   {account[-6:]}"   29'
    page.text(360, 28, band, font="F4", size=15, align="center")

    # Crossed through.
    page.line(200, 76, 530, 272, color=(0.10, 0.10, 0.10), width=2.2)
    page.line(244, 76, 574, 272, color=(0.10, 0.10, 0.10), width=2.2)
    page.text(332, 131, "CANCELLED", font="F2", size=24, color=(0.10, 0.10, 0.10), angle=30.7)
    page.specimen(tag)
    return page.pdf()


# --- The pack's files -----------------------------------------------------------------------

BUILDERS = {"PAN": ("PAN_card", pan_card), "GST": ("GST_certificate", gst_certificate),
            "BANK": ("BANK_cancelled_cheque", cancelled_cheque)}


def file_names(values: dict) -> dict[str, str]:
    """{type: file name} as a vendor might name them: PAN_card_KestrelSupplies.pdf."""
    who = re.sub(r"[^A-Za-z0-9]", "", (values.get("trade_name") or values.get("legal_name", "")).title()) or "Vendor"
    return {doc_type: f"{prefix}_{who}.pdf" for doc_type, (prefix, _build) in BUILDERS.items()}


def files(values: dict, *, tag: str) -> dict[str, bytes]:
    """{file name: PDF bytes}: the PAN card, the GST certificate and the cancelled cheque."""
    names = file_names(values)
    return {names[doc_type]: build(values, tag) for doc_type, (_prefix, build) in BUILDERS.items()}
