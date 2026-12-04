"""Builds highlights.html, the two-page summary of design.pdf, in the website's design (static/css).
Print it to ../highlights.pdf with headless Chrome, like design.html (see README.md here).
Every figure here comes from the repo or design.pdf; update both when a number changes."""
from pathlib import Path

HERE = Path(__file__).parent
REPO = "https://github.com/mesonicDEVAJ18/VendorOnboarding"

MARK = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M7 3.75h8.5L19.25 7.5v12.75H7z"/><path d="M4.75 6.75v15.5h11"/><path d="M10 13.25l2.25 2.25L16.5 11"/></svg>')
# The site's 👾, drawn so it prints without an emoji font.
INV_ROWS = ["00100000100", "00010001000", "00111111100", "01101110110", "11111111111", "10111111101", "10100000101", "00011011000"]
INVADER = ('<svg class="invader" viewBox="0 0 11 8" aria-hidden="true">' + "".join(
    f'<rect x="{x}" y="{y}" width="1.02" height="1.02" fill="#a855f7"/>'
    for y, r in enumerate(INV_ROWS) for x, c in enumerate(r) if c == "1") + "</svg>")


def ul(items, cls=""):
    return f'<ul class="{cls}">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def card(n, tone, title, items, span=1):
    return (f'<div class="card card--{tone}" style="grid-column: span {span}"><span class="label">{n}</span>'
            f'<h3>{title}</h3>{ul(items)}</div>')


CARDS = "".join([
    card("01", "indigo", "Catches fraud quietly", [
        "<b>Duplicate</b> bank accounts, PANs, GSTINs and tax IDs across vendors → rejected, no review needed",
        "<b>Bank swaps</b> hidden in a resubmission, documents <b>reused</b> across vendors, shared contacts and <b>unknown senders</b> → a reviewer",
        "<b>36k OFAC</b> sanctioned names screened in <b>6–9 ms</b> a name, <b>~60× faster</b> than pure Python",
        "Every rejection gives <b>one fixed reason</b>: a fraudster never learns which check caught them",
    ], span=2),
    card("02", "olive", "Nobody chases vendors by hand", [
        "Reminder on <b>day 5</b>, final warning on <b>day 12</b>, auto-close on <b>day 14</b>",
        "Renewal notices <b>30 and 7 days</b> before a document expires; a lapse re-opens the fix loop",
        "One daily job, <b>0 manual follow-ups</b>",
    ]),
    card("03", "blue", "Document verification", [
        "<b>Every</b> attachment read at intake: PDF text layer or <b>Tesseract LSTM</b> OCR",
        "IDs, names, states and expiry dates read <b>vs declared</b>",
        "Files last saved by an <b>image or online PDF editor</b> flagged",
    ]),
    card("04", "cream", "Every decision explainable", [
        "<b>38 checks</b>, each with its rule, inputs, evidence and outcome",
        "Every run a <b>version</b>; reviewers see a <b>side-by-side diff</b>",
        "Exportable <b>audit trail</b> and record pack",
    ]),
    card("05", "pink", "No LLM anywhere", [
        "Deterministic and <b>reproducible</b>: every outcome traces to a named check and the data it read",
        "Documents read <b>locally</b>, never by an API",
    ]),
])

TECH = ["Google Tesseract LSTM OCR", "Google libphonenumber", "Google PDFium", "Jaro–Winkler similarity",
        "ISO 13616 IBAN mod-97", "GSTIN mod-36 check digit", "ABA routing checksum", "SHA-256 file hashes",
        "HMAC-signed links"]

STAGES = [("0", "Intake"), ("1", "Completeness"), ("2", "Format"), ("3", "Cross-field"), ("4", "Documents"), ("5", "Risk")]
PIPE = ('<div class="pipe">' + "".join(f'<div class="pipe__step"><span class="label">Stage {n}</span><b>{t}</b></div><span class="pipe__arrow">→</span>' for n, t in STAGES)
        + '<div class="pipe__step pipe__step--decide"><span class="label">Decide</span><b>Reject › review › fix</b></div></div>')

RUN_STAGES = [
    ("0", "Intake", ["Sender is the invited address", "Real PDF, JPEG or PNG, by its bytes", "One known type per file"]),
    ("1", "Completeness", ["Every field the country's rule pack needs", "Every required document"]),
    ("2", "Format", ["PAN pattern, GSTIN mod-36", "IFSC on the RBI list; SWIFT, ABA, IBAN mod-97", "Email and E.164 phone"]),
    ("3", "Cross-field", ["PAN inside the GSTIN", "GSTIN state = address state", "PAN letters fit entity and name", "Holder = company name"]),
    ("4", "Documents", ["In date", "File is the type it claims", "IDs, names, expiry read = declared", "No image-editor metadata"]),
    ("5", "Risk", ["Duplicate bank account or tax ID", "Files or IDs reused elsewhere", "Shared contacts, OFAC", "Silent payee change"]),
]
RUNGRID = '<div class="rungrid">' + "".join(
    f'<div class="st{" st--risk" if n == "5" else ""}"><span class="label">Stage {n}</span><b>{name}</b>'
    + "".join(f"<span class=\"it\">{i}</span>" for i in items) + "</div>" for n, name, items in RUN_STAGES) + (
    '<div class="st st--decide"><span class="label">Decide</span><b>Reject › review › fix › approved</b>'
    '<span class="it">The checks that set the status are recorded</span><span class="it">Each run a new version</span></div></div>')
VSTATS = '<div class="vstats">' + "".join(f'<div class="vs vs--{c}"><span class="big">{n}</span><span>{d}</span></div>' for c, n, d in [
    ("indigo", "38", "named checks, each mapped to its authority: Income Tax Dept, GSTN, RBI, SWIFT, US Treasury"),
    ("blue", "5", "kinds of proof: structure, reference list, document, own records, policy"),
    ("cream", "6", "outcomes per check: pass, n/a, warn, fix, review, reject; n/a is never a silent pass"),
    ("olive", "3", "reference lists (OFAC, RBI IFSC, GST registry) refreshed daily; every result reproducible"),
    ("pink", "4/50", "false sanctions flags, down from ~1 in 9 by matching word by word, every attack still caught"),
]) + "</div>"

VENDORS = [
    "<b>No accounts, no new platform</b> to learn: one signed link, valid 5 days",
    "Form <b>pre-filled from the vendor's documents</b>, each field showing where its value came from",
    "Live <b>status page</b>; a fix list says exactly what to change and why",
    "Corrections unlock <b>only the flagged fields</b>; resubmissions auto-granted and logged",
    "<b>4 languages</b> (English, Hindi, Tamil, German); each new one is a translation file, so <b>100+</b> is a few clicks away",
]
VERIFY = [
    "<b>38 checks</b> across <b>6 stages</b> and <b>5 kinds</b> (structure, list, document, own records, policy)",
    "Each check mapped to its <b>authority</b>: Income Tax Department, GSTN, RBI, SWIFT, US Treasury",
    "<b>3 reference lists</b> (OFAC, RBI IFSC, GST registry) refreshed daily; every result reproducible from the exact list it read",
    "Word-by-word sanctions matching cut false flags from <b>~1 in 9</b> company names to <b>4 in 50</b>, still catching every attack tried",
    "Countries plug in as <b>rule packs</b>, with no schema change: India first, a generic pack for the rest",
]

TEAM = [
    "<b>Tracker</b> with live stage counters, <b>step-through</b> of every run, <b>review queue</b>",
    "Every reviewer decision needs a <b>note</b>; approving past risk flags is marked an <b>override</b>",
    "<b>Check catalogue</b> of all 38 checks; admin and reviewer <b>roles</b>",
]
ANALYTICS = [
    "<b>Time per run and per stage</b>, from every check's recorded duration",
    "Median time <b>invite → decision</b>, vendor and reviewer <b>response times</b>",
    "Approval and <b>first-time-right</b> rates; most common failure reasons",
    "<b>Fraud signals caught</b>, emails sent vs failed, documents read vs not read",
]
HEALTH = [
    "<b>/health/</b> runs <b>18 live checks</b>, one per dependency",
    "Postgres size vs <b>1 GB</b>, memory vs <b>512 MB</b>, Render's own platform status",
    "Gmail API, OCR, translations, list sources and the <b>daily job's last run</b>",
]
CASES = [
    ("PAN and GSTIN each valid, but contradict each other", "review"),
    ("Bank holder “ACME TECHNOLOGIES PRIVATE LIMITED” vs “Acme Technologies Pvt Ltd”", "pass"),
    ("Bank account held by an individual, not the company", "review"),
    ("A fix used to cover a quiet bank-account swap", "review"),
    ("Documents sent from an address nobody invited", "held"),
    ("Same account quoted with another branch's IFSC", "reject"),
    ("Wrong document under the right file name", "fix"),
    ("Files nobody asked for, mid-fix", "stored"),
]
PILL = {"review": "pill-review", "pass": "pill-pass", "reject": "pill-reject", "fix": "pill-fix", "held": "pill-warn", "stored": "pill-warn"}
RECORDS = [
    "<b>0 file bytes stored</b>: SHA-256 hashes plus an archive summary; files stay in Gmail",
    "Append-only versions, check results, decisions and audit events",
    "Record pack rebuilt <b>on demand</b>, every file hash-checked",
    "<b>One controllable clock</b>, so days 5, 12 and 14 are tested, not hoped for",
]
PROOF = [("750+", "tests"), ("70", "test files"), ("11", "fixture vendors"), ("109", "commits in 9 days"), ("15k", "lines of Python"), ("12", "email types")]
LIMITS = [
    "No live government registry: PAN and CIN aren't confirmed as issued; GSTINs use a simulated registry",
    "Files live only in Gmail; OCR can misread poor scans (then “not read”, never a silent pass)",
    "Render free tier: wakes in about a minute; free Postgres recreated monthly",
]

CSS = r'''
@font-face { font-family: "Geist"; src: url("../../static/fonts/Geist-Variable.woff2") format("woff2"); font-weight: 100 900; }
@font-face { font-family: "Geist Mono"; src: url("../../static/fonts/GeistMono-Variable.woff2") format("woff2"); font-weight: 100 900; }
:root { --ink:#171717; --graphite:#2d2d2d; --body:#3a3a3a; --muted:#b8b8b8; --mid:#858585; --n50:#f5f5f5; --cream:#f3f2ef;
  --hair:.8px solid rgba(0,0,0,.10); --blue:#005eff; --blue-panel:#edf2ff; --indigo:#155dfc; --olive:#5c6a4a;
  --olive-tint:rgb(92 106 74 / .12); --pink:#ff98d9; --red-ink:#a32d2d; --red-tint:rgba(239,74,74,.10); --label:rgb(45 45 45 / .62);
  --mono:"Geist Mono", ui-monospace, monospace;
  --atmosphere: radial-gradient(70% 90% at 15% 20%, #cfe0ff 0%, transparent 70%), radial-gradient(60% 80% at 85% 85%, #ffd3c4 0%, transparent 70%), linear-gradient(120deg, #e4eeff 0%, #fbe7df 100%); }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
@page { size: A4; margin: 11mm 12mm 11mm 12mm; }
html, body { margin: 0; }
body { font-family: "Geist", system-ui, sans-serif; font-size: 7.9pt; line-height: 1.42; color: var(--body); -webkit-font-smoothing: antialiased; }
b { font-weight: 500; color: var(--ink); }
a { color: inherit; }
.page { height: 274mm; display: flex; flex-direction: column; overflow: hidden; }
.page + .page { break-before: page; }
.label { font: 400 6.2pt/1.3 var(--mono); text-transform: uppercase; letter-spacing: .06em; color: var(--label); }
h1 { font-weight: 500; font-size: 22pt; line-height: 1; letter-spacing: -.035em; color: var(--ink); margin: 6pt 0 8pt; }
h2 { font-weight: 500; font-size: 13pt; line-height: 1.1; letter-spacing: -.03em; color: var(--graphite); margin: 3pt 0 5pt; }
h3 { font-weight: 500; font-size: 11.5pt; line-height: 1.1; letter-spacing: -.03em; color: var(--graphite); margin: 3pt 0 5pt; }
ul { margin: 0; padding: 0; list-style: none; border-top: var(--hair); }
li { position: relative; padding: 2.8pt 0 2.8pt 10pt; border-bottom: var(--hair); }
li::before { content: ""; position: absolute; left: 1pt; top: 6.8pt; width: 3.4pt; height: 3.4pt; border-radius: 50%; background: var(--muted); }

.top { display: flex; justify-content: space-between; align-items: center; height: 22pt; }
.mark { display: inline-flex; align-items: center; gap: 6pt; color: var(--ink); text-decoration: none; }
.mark svg { width: 14pt; height: 14pt; }
.mark span { font-weight: 500; font-size: 10pt; letter-spacing: -.03em; }
.top-end { display: flex; gap: 10pt; align-items: center; }
.btn { display: inline-flex; align-items: center; height: 17pt; padding: 0 10pt; border-radius: 999px; background: #000; color: #f5f5f5;
  font: 500 6.6pt/1 var(--mono); text-transform: uppercase; text-decoration: none; letter-spacing: .01em; }
.btn--ghost { background: transparent; color: var(--ink); border: var(--hair); }

.hero { display: grid; grid-template-columns: 1.3fr 1fr; gap: 12pt; margin: 4pt 0 8pt; }
.lede { font-size: 8.6pt; line-height: 1.45; color: rgb(45 45 45 / .82); margin: 0; }
.art { border-radius: 11pt; padding: 6pt; gap: 4pt !important; display: grid; grid-template-columns: 1fr 1fr; gap: 6pt;
  background: radial-gradient(circle, rgb(255 255 255 / .6) .7pt, transparent 1.1pt) 0 0 / 9pt 9pt, var(--atmosphere); }
.kpi { background: #fff; border: var(--hair); border-radius: 8pt; padding: 4pt 7pt; }
.kpi .num { display: block; margin-top: 1pt; font-size: 15pt; line-height: 1; font-weight: 500; letter-spacing: -.035em; color: var(--ink); }

.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6pt; }
.card { border-radius: 11pt; padding: 6pt 10pt 4pt; background: var(--n50); }
.card ul { border-top: 0; }
.card li { border-bottom: 0; padding: 1.2pt 0 1.2pt 10pt; }
.card li::before { top: 6pt; }
.card--indigo { background: var(--indigo); color: rgb(255 255 255 / .86); }
.card--indigo h3, .card--indigo b { color: #fff; } .card--indigo .label { color: rgb(255 255 255 / .72); } .card--indigo li::before { background: rgb(255 255 255 / .6); }
.card--indigo h3 { font-size: 13.5pt; }
.card--olive { background: var(--olive); color: rgb(255 255 255 / .86); }
.card--olive h3, .card--olive b { color: #fff; } .card--olive .label { color: rgb(255 255 255 / .72); } .card--olive li::before { background: rgb(255 255 255 / .6); }
.card--blue { background: var(--blue-panel); } .card--blue h3 { color: var(--blue); } .card--blue li::before { background: var(--blue); }
.card--cream { background: var(--cream); }
.card--pink { background: rgb(255 152 217 / .22); }

.tech { display: flex; flex-wrap: wrap; gap: 3pt; align-items: center; margin: 7pt 0 0; }
.tech .label { margin-right: 4pt; }
.chip { display: inline-block; padding: 1.6pt 7pt; border-radius: 999px; border: var(--hair); background: #fff; color: var(--ink); font-size: 7.2pt; font-weight: 500; letter-spacing: -.01em; }
.chip--g { background: var(--blue-panel); border-color: transparent; color: var(--blue); }

.sec { margin-top: 8pt; }
.sec-head { display: flex; align-items: baseline; gap: 7pt; padding-top: 6pt; border-top: var(--hair); margin-bottom: 4pt; }
.sec-head .num { display: inline-flex; align-items: center; height: 11pt; padding: 0 5pt; border-radius: 999px; background: var(--ink); color: #fff; font: 400 6pt/1 var(--mono); letter-spacing: .05em; text-transform: uppercase; }
.sec-head h2 { margin: 0; }
.pipe { display: flex; align-items: stretch; gap: 3pt; margin: 2pt 0 0; }
.pipe__step { flex: 1; border: var(--hair); border-radius: 8pt; padding: 4pt 6pt; display: grid; gap: 1pt; background: #fff; }
.pipe__step b { font-size: 8pt; }
.pipe__step--decide { background: var(--ink); border-color: var(--ink); flex: 1.3; } .pipe__step--decide b { color: #fff; } .pipe__step--decide .label { color: var(--muted); }
.pipe__arrow { align-self: center; color: var(--muted); }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 14pt; }
.note { margin-top: 4pt; color: var(--mid); font-size: 7.4pt; }

table { width: 100%; border-collapse: collapse; }
td { padding: 3.2pt 6pt 3.2pt 0; border-bottom: var(--hair); vertical-align: top; }
tr:first-child td { border-top: var(--hair); }
td:last-child { text-align: right; padding-right: 0; white-space: nowrap; }
.pill { display: inline-block; font: 400 5.9pt/1.5 var(--mono); letter-spacing: .06em; text-transform: uppercase; border-radius: 999px; padding: .5pt 6pt; }
.pill-pass { background: var(--olive-tint); color: var(--olive); } .pill-fix { background: var(--blue-panel); color: var(--blue); }
.pill-review { background: var(--red-tint); color: var(--red-ink); } .pill-reject { background: var(--ink); color: #fff; }
.pill-warn { background: var(--cream); color: var(--graphite); }
.proof { display: grid; grid-template-columns: repeat(6, 1fr); gap: 6pt; }
.proof div { border-radius: 9pt; padding: 5pt 8pt; background: var(--n50); }
.proof div:nth-child(1) { background: var(--olive); } .proof div:nth-child(1) .num { color: #fff; } .proof div:nth-child(1) .label { color: rgb(255 255 255 / .72); }
.proof .num { display: block; font-size: 15pt; font-weight: 500; letter-spacing: -.035em; color: var(--ink); line-height: 1; margin-bottom: 3pt; }

.grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 7pt; margin-top: 6pt; }
.grid2 { display: grid; grid-template-columns: 1.05fr 1fr; gap: 6pt; margin-top: 6pt; }
.grid3b { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6pt; margin-top: 6pt; }
.box { border-radius: 11pt; padding: 7pt 10pt; background: var(--n50); }
.box p { margin: 0 0 4pt; } .box h3 { margin-bottom: 6pt; }
.box--pink { background: rgb(255 152 217 / .22); }
.box--blue { background: var(--blue-panel); } .box--blue h3 { color: var(--blue); }
.box--cream { background: var(--cream); }
.box--white { background: #fff; border: var(--hair); }
.box--olive { background: var(--olive); color: rgb(255 255 255 / .86); } .box--olive h3, .box--olive b { color: #fff; } .box--olive .label { color: rgb(255 255 255 / .72); }
.box--ink { background: var(--ink); color: rgb(255 255 255 / .78); } .box--ink h3, .box--ink b { color: #fff; } .box--ink .label { color: var(--muted); }
.metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 5pt; }
.metrics div { background: #fff; border-radius: 8pt; padding: 5pt 7pt; display: grid; gap: 1pt; }
.metrics b { color: var(--blue); font-size: 8.4pt; } .metrics span { color: var(--mid); font-size: 7pt; line-height: 1.3; }
.facts { display: grid; gap: 4pt; margin-bottom: 5pt; }
.facts div { display: grid; grid-template-columns: 22pt 1fr; align-items: center; gap: 6pt; background: #fff; border-radius: 8pt; padding: 4pt 7pt; }
.facts .big { font-size: 19pt; font-weight: 500; letter-spacing: -.035em; color: var(--olive); line-height: 1; }
.facts span:last-child { font-size: 7.2pt; line-height: 1.3; }
.hchips { display: flex; flex-wrap: wrap; gap: 3pt; margin-top: 4pt; }
.hchip { display: inline-flex; align-items: center; gap: 4pt; padding: 2pt 7pt; border-radius: 999px; background: rgb(255 255 255 / .14); color: #fff; font: 400 6.4pt/1.4 var(--mono); letter-spacing: .03em; text-transform: uppercase; }
.hchip i { width: 4pt; height: 4pt; border-radius: 50%; background: #c9e29a; display: inline-block; }
.stack { display: flex; flex-wrap: wrap; gap: 3.5pt; margin-bottom: 6pt; }
.stack span { padding: 2pt 7pt; border-radius: 999px; background: rgb(255 255 255 / .12); color: #fff; font-size: 7.2pt; font-weight: 500; }
.art2 { padding: 9pt; display: flex; align-items: center; background: radial-gradient(circle, rgb(255 255 255 / .6) .7pt, transparent 1.1pt) 0 0 / 9pt 9pt, var(--atmosphere); }
.float2 { background: #fff; border-radius: 9pt; padding: 8pt 9pt; border: var(--hair); }
.float2 p { margin: 0; }

.rungrid { display: grid; grid-template-columns: repeat(6, 1fr) 1.1fr; gap: 4pt; }
.st { background: #fff; border: var(--hair); border-radius: 8pt; padding: 5pt 6pt; display: flex; flex-direction: column; gap: 2pt; }
.st b { font-size: 8.4pt; margin-bottom: 2pt; }
.st .it { font-size: 6.5pt; line-height: 1.25; color: var(--body); padding-top: 1.5pt; border-top: var(--hair); }
.st--risk { background: var(--red-tint); border-color: transparent; } .st--risk b { color: var(--red-ink); } .st--risk .it { border-color: rgb(163 45 45 / .15); }
.st--decide { background: var(--ink); border-color: var(--ink); } .st--decide b { color: #fff; } .st--decide .label { color: var(--muted); }
.st--decide .it { color: rgb(255 255 255 / .75); border-color: rgb(255 255 255 / .15); }
.vstats { display: grid; grid-template-columns: repeat(5, 1fr); gap: 5pt; margin-top: 7pt; }
.vs { border-radius: 9pt; padding: 6pt 8pt; display: grid; gap: 2pt; background: var(--n50); font-size: 6.8pt; line-height: 1.3; }
.vs .big { font-size: 17pt; font-weight: 500; letter-spacing: -.035em; line-height: 1; color: var(--ink); }
.vs--indigo { background: var(--indigo); color: rgb(255 255 255 / .85); } .vs--indigo .big { color: #fff; }
.vs--blue { background: var(--blue-panel); } .vs--blue .big { color: var(--blue); }
.vs--cream { background: var(--cream); }
.vs--olive { background: var(--olive); color: rgb(255 255 255 / .85); } .vs--olive .big { color: #fff; }
.vs--pink { background: rgb(255 152 217 / .22); }

.vrow { display: grid; grid-template-columns: 30mm 1fr; gap: 8pt; align-items: center; margin-top: 7pt; padding: 6pt 9pt; border-radius: 10pt; background: var(--blue-panel); }
.vrow--grow { background: var(--cream); margin-top: 5pt; }
.vrow--p2 { margin-top: 6pt; background: rgb(255 152 217 / .22); }
.vrow__head { display: grid; gap: 1pt; } .vrow__head b { font-size: 9pt; }
.vrow__items { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4pt; }
.vrow__items span { background: #fff; border-radius: 7pt; padding: 4pt 6pt; font-size: 6.9pt; line-height: 1.3; }

.foot { margin-top: auto; border-top: var(--hair); }
.foot__row { display: flex; justify-content: space-between; align-items: center; padding: 5pt 0; }
.foot__row + .foot__row { border-top: var(--hair); }
.foot__row.credits { display: block; }
.built { font-weight: 500; font-size: 12.5pt; letter-spacing: -.02em; color: var(--graphite); display: inline-flex; align-items: center; gap: 5pt; }
.invader { width: 12pt; height: 9pt; display: inline-block; }
.links { display: flex; gap: 5pt; }
.links a { display: inline-flex; align-items: center; height: 17pt; padding: 0 9pt; border: var(--hair); border-radius: 999px; color: var(--ink);
  font: 500 6.4pt/1 var(--mono); letter-spacing: .06em; text-transform: uppercase; text-decoration: none; }
.credits { color: var(--mid); font-size: 7pt; }
.credits a { color: var(--graphite); }
'''

TOP = f'''<header class="top"><a class="mark" href="{REPO}">{MARK}<span>Vendor Onboarding</span></a>
<div class="top-end"><span class="label">Highlights · Zamp take-home · PS-2 Operations</span>
<a class="btn" href="{REPO}/blob/main/docs/design.pdf">Full design ↗</a></div></header>'''


def sec(n, title, body, extra=""):
    return f'<div class="sec"><div class="sec-head"><span class="num">{n}</span><h2>{title}</h2></div>{body}{extra}</div>'


cases = "<table>" + "".join(f'<tr><td>{c}</td><td><span class="pill {PILL[o]}">{o}</span></td></tr>' for c, o in CASES) + "</table>"
proof = '<div class="proof">' + "".join(f'<div><span class="num">{n}</span><span class="label">{l}</span></div>' for n, l in PROOF) + "</div>"

HEALTH_CHECKS = ["Postgres", "Migrations", "Cache", "Settings", "Static files", "Translations", "PDF reader", "Gmail errors 24 h",
                 "Inbox backlog", "Reference lists", "Daily job", "Team accounts", "Gmail API", "Tesseract OCR", "OFAC source",
                 "RBI IFSC source", "Render platform", "Render service"]
health_chips = "".join(f'<span class="hchip"><i></i>{h}</span>' for h in HEALTH_CHECKS)

PAGE2 = f'''<section class="page">
{TOP}
<div class="grid3">
<div class="box box--pink"><span class="label">For the reviewer</span><h3>Every check, one click away</h3>
<p>A <b>tracker</b> with live stage counters, a <b>step-through</b> of every run and a <b>review queue</b> that puts the flagged checks first, with what was read and declared <b>side by side</b>.</p>
<p>No decision without a <b>note</b>; approving past a risk flag is marked an <b>override</b>. Admins and reviewers get their own roles.</p></div>
<div class="box box--blue"><span class="label">Analytics</span><h3>Numbers from the records</h3>
<div class="metrics">
<div><b>Time per run</b><span>and per stage, from each check's duration</span></div>
<div><b>Invite → decision</b><span>median, plus vendor and reviewer response</span></div>
<div><b>First-time-right</b><span>approval rate and top failure reasons</span></div>
<div><b>Fraud caught</b><span>duplicates, bank swaps, unknown senders</span></div>
</div></div>
<div class="box box--cream"><span class="label">Records</span><h3>An audit trail that holds up</h3>
<div class="facts">
<div><span class="big">0</span><span>file bytes stored: SHA-256 hashes plus an archive summary</span></div>
<div><span class="big">1</span><span>controllable clock, so days 5, 12 and 14 are tested</span></div>
</div>
<p>Append-only versions and audit events; the record pack is rebuilt on demand, every file hash-checked.</p></div>
</div>

<div class="grid2">
<div class="box box--olive"><span class="label">Health monitoring</span><h3><b>/health/</b> watches 18 dependencies, live</h3>
<p>From Postgres size against its <b>1 GB</b> limit and memory against <b>512 MB</b> to Render's own platform status and the daily job's last run.</p>
<div class="hchips">{health_chips}</div></div>
<div class="box box--white"><span class="label">Hard cases, handled</span><h3>Where the happy path breaks</h3>{cases}</div>
</div>

<div class="grid3b">
<div class="box box--ink"><span class="label">Runs on</span><h3>Free tier, fully automated</h3>
<div class="stack"><span>Django + Postgres</span><span>Docker on Render</span><span>Gmail API</span><span>GitHub Actions cron</span></div>
<p>Seeded on every deploy; <b>12 email types</b>, all translated; the daily job runs at 09:00 IST.</p></div>
<div class="box box--white"><span class="label">Honest limits</span><h3>What it can't prove</h3>
<p>No live government registry, so a PAN or CIN isn't confirmed as issued and GSTINs use a simulated registry. Files live only in Gmail. A poor scan is marked <b>not read</b>, never a silent pass. Render's free tier takes about a minute to wake.</p></div>
<div class="box art2"><div class="float2"><span class="label">Design</span><h3>From a study of Zamp</h3>
<p>The UI follows a page-by-page <a href="{REPO}/blob/main/docs/Zamp_Design_Study.pdf"><b>study of zamp.ai</b></a>: Geist type, hairlines, colour only as a signal, on every page, email and document.</p></div></div>
</div>

<div class="vrow vrow--grow vrow--p2">
<div class="vrow__head"><span class="label">Built to grow</span><b>Languages and countries</b></div>
<div class="vrow__items"><span><b>4 languages</b> (English, Hindi, Tamil, German)</span><span>Each new language is a translation file: <b>100+</b> is a few clicks away</span><span>Countries plug in as <b>rule packs</b>, no schema change</span><span>India first; a <b>generic pack</b> for the rest</span></div>
</div>
<div class="sec"><div class="sec-head"><span class="num">Proof</span><h2>Built and proven</h2></div>{proof}</div>

<footer class="foot">
<div class="foot__row"><span class="built">Built by Devaj Rathore with {INVADER}</span>
<span class="links"><a href="https://github.com/mesonicDEVAJ18">GitHub ↗</a><a href="https://www.linkedin.com/in/devajrathore">LinkedIn ↗</a></span></div>
<div class="foot__row credits">Built on open data and software: <a href="https://sanctionslist.ofac.treas.gov/">OFAC SDN</a>, <a href="https://github.com/razorpay/ifsc">Razorpay IFSC</a>, <a href="https://github.com/tesseract-ocr/tesseract">Tesseract</a>, <a href="https://github.com/py-pdf/pypdf">pypdf</a>, <a href="https://cldr.unicode.org/">Unicode CLDR</a>, <a href="https://vercel.com/font">Geist</a>. Zamp's name, logo and marks belong to Zamp.</div>
</footer>
</section>'''

html = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Vendor onboarding: highlights</title><style>{CSS}</style></head><body>

<section class="page">
{TOP}
<div class="hero">
<div><span class="label">Highlights</span>
<h1>Vendor onboarding, from submission to approval.</h1>
<p class="lede">Invite a vendor, and the system reads their documents, runs <b>38 named checks</b>, decides a status and follows up on its own. Every onboarding ends <b>approved, action needed, under review or rejected</b>, with every reason visible.</p></div>
<div class="art">
<div class="kpi"><span class="label">Named checks</span><span class="num">38</span></div>
<div class="kpi"><span class="label">Pipeline stages</span><span class="num">6</span></div>
<div class="kpi"><span class="label">Tests</span><span class="num">750+</span></div>
<div class="kpi"><span class="label">Languages</span><span class="num">4</span></div>
</div></div>

<div class="cards">{CARDS}</div>

<div class="tech"><span class="label">Under the hood</span>{"".join(f'<span class="chip{" chip--g" if t.startswith("Google") else ""}">{t}</span>' for t in TECH)}</div>

{sec("Run", "Inside a verification run", RUNGRID, '<p class="note">A run starts only once everything asked for is in, re-checks every field and document on the complete submission, and only stage 5 reads the database.</p>')}
{VSTATS}

<div class="vrow">
<div class="vrow__head"><span class="label">For the vendor</span><b>Nothing new to learn</b></div>
<div class="vrow__items"><span><b>No accounts</b>, no new platform: one signed link, valid 5 days</span><span>Form <b>pre-filled</b> from their documents, each field showing its source</span><span>Live <b>status page</b>; a fix list says exactly what and why</span><span>Corrections unlock <b>only flagged fields</b>; resubmissions auto-granted</span></div>
</div>
</section>

{PAGE2}
</body></html>'''

(HERE / "highlights.html").write_text(html, encoding="utf-8")
print("ok", len(html))
