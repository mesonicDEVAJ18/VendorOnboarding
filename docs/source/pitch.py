"""Builds pitch.html, the five-slide pitch for the project as proposed before the build, in the website's design (static/css).
Print it to ../pitch.pdf with headless Chrome, like design.html (see README.md here).
It pitches the plan, so it speaks in the future tense and quotes no results: keep it free of dates and of anything only the build proved."""
from pathlib import Path

HERE = Path(__file__).parent

MARK = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M7 3.75h8.5L19.25 7.5v12.75H7z"/><path d="M4.75 6.75v15.5h11"/><path d="M10 13.25l2.25 2.25L16.5 11"/></svg>')
TOTAL = 5


def ul(items, cls=""):
    return f'<ul class="{cls}">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def slide(n, eyebrow, body, cls=""):
    return (f'<section class="slide {cls}"><header class="top"><span class="mark">{MARK}<span>Vendor Onboarding</span></span>'
            f'<span class="label">{eyebrow}</span></header><div class="body">{body}</div>'
            f'<footer class="foot"><span class="label">Vendor Onboarding · Pitch</span>'
            f'<span class="label count">{n:02d} / {TOTAL:02d}</span></footer></section>')


# 01 · Title -------------------------------------------------------------------------------------
S1 = slide(1, "The pitch", f'''
<div class="hero">
  <div class="hero__copy">
    <span class="pill pill-blue">Proposal</span>
    <h1>Vendor onboarding that decides by rules you can read.</h1>
    <p class="lede">Today a new vendor means email threads, retyped bank details, manual chasing and an approval nobody can explain
    later. We propose one system that takes a vendor from invite to <b>approved, needs a fix, in review or rejected</b>, with every
    reason visible, and with nothing for the vendor to learn but their own inbox.</p>
    <div class="ctas"><span class="btn">Approve the build</span><span class="btn btn--ghost">Read the plan</span></div>
  </div>
  <div class="art">
    <div class="float">
      <span class="label">What we will build</span>
      <div class="kpis">
        <div class="kpi kpi--blue"><span class="label">Pipeline</span><span class="num">6</span><span class="sub">stages, every check named</span></div>
        <div class="kpi kpi--olive"><span class="label">Outcomes</span><span class="num">4</span><span class="sub">approved · fix · review · reject</span></div>
        <div class="kpi"><span class="label">Vendor accounts</span><span class="num">0</span><span class="sub">signed links by email only</span></div>
        <div class="kpi kpi--ink"><span class="label">LLMs</span><span class="num">0</span><span class="sub">deterministic and reproducible</span></div>
      </div>
    </div>
  </div>
</div>''', "slide--hero")

# 02 · Problem -----------------------------------------------------------------------------------
PROBLEMS = [
    ("01", "red", "Fraud hides in plain paperwork", [
        "A <b>bank account swapped</b> in a routine correction pays the wrong party",
        "The <b>same PAN, GSTIN or account</b> turns up under a second vendor name",
        "Documents arrive from an <b>address nobody invited</b>",
    ]),
    ("02", "cream", "People chase people", [
        "Someone has to <b>remember to follow up</b> with every silent vendor",
        "Expiring certificates are noticed <b>after</b> they lapse",
        "Status lives in <b>inboxes and spreadsheets</b>",
    ]),
    ("03", "blue", "Data is retyped, then mistrusted", [
        "Vendors retype what their <b>documents already say</b>",
        "Typos in IDs and bank codes surface <b>at payment time</b>",
        "Nobody checks the file is <b>what it claims to be</b>",
    ]),
    ("04", "n50", "No one can say why", [
        "Approvals rest on <b>someone's judgement</b>, unrecorded",
        "A rejected vendor gets a vague answer, or <b>too precise</b> a one",
        "Auditors get a <b>folder</b>, not a trail",
    ]),
]
S2 = slide(2, "The problem", '''
<div class="head"><h2>Onboarding a vendor is slow, manual and hard to defend.</h2>
<p class="lede">Every company that pays suppliers repeats the same loop by hand. The risk sits exactly where the work is most tedious.</p></div>
<div class="grid4">''' + "".join(
    f'<div class="card card--{t}"><span class="label">{n}</span><h3>{h}</h3>{ul(i)}</div>' for n, t, h, i in PROBLEMS) + '''</div>
<div class="who">
  <span class="label">Who feels it</span>
  <span class="chip">Finance and accounts payable teams</span><span class="chip">Reviewers who sign off on risk</span>
  <span class="chip">Vendors, many in their second language</span><span class="chip">Auditors after the fact</span>
</div>''')

# 03 · Solution ----------------------------------------------------------------------------------
FLOW = [
    ("Team", "Invite", "One reference per vendor; HMAC-signed links, 5-day expiry."),
    ("Vendor", "Reply by email", "Attachments pulled by the Gmail API, matched by reference + sender."),
    ("System", "Read every file", "Type by magic bytes, SHA-256 hash, pypdf text layer or Tesseract OCR."),
    ("Vendor", "Confirm a pre-filled form", "Each field says which document it came from."),
    ("System", "Run 6 stages", "Intake, completeness, format, cross-field, documents, risk."),
]
CHECKS = ["PAN pattern", "GSTIN mod-36 check digit", "PAN inside GSTIN", "GSTIN state = address", "IFSC on the RBI list",
          "IBAN mod-97", "SWIFT and ABA checksums", "E.164 phones", "Read vs declared IDs", "OFAC near match", "Duplicate tax ID or account"]
OUTCOMES = [
    ("pill-pass", "Approved", "Every check passes. Approval email, record archived, renewals watched."),
    ("pill-fix", "Action needed", "Only fixable issues. A fix list; the vendor edits just those fields."),
    ("pill-review", "Under review", "Judgement needed. Reviewers alerted, see a side-by-side diff, decide with a note."),
    ("pill-reject", "Rejected", "A hard fraud signal. One fixed, generic reason; nothing for a fraudster to learn."),
]
S3 = slide(3, "The solution", '''
<div class="head"><h2>One email-first pipeline, from invite to a decision you can replay.</h2>
<p class="lede">Vendors never get an account or a portal: they get a signed link and keep up with their email. Everything else happens in the system.</p></div>
<div class="flow">''' + "".join(
    f'<div class="step step--{w.lower()}"><span class="label">{w}</span><b>{h}</b><span class="it">{d}</span></div>'
    + ('<span class="arrow">→</span>' if k < len(FLOW) - 1 else "") for k, (w, h, d) in enumerate(FLOW)) + '''</div>
<div class="who"><span class="label">Checks we will implement</span>''' + "".join(f'<span class="chip">{c}</span>' for c in CHECKS) + '''</div>
<div class="decide"><span class="label decide__label">Decide · strictest outcome wins</span><div class="outcomes">''' + "".join(
    f'<div class="out"><span class="pill {c}">{t}</span><span>{d}</span></div>' for c, t, d in OUTCOMES) + '''</div></div>''', "slide--s3")

# 04 · What we will build ------------------------------------------------------------------------
BUILD = [
    ("01", "indigo", "Catch fraud quietly", [
        "<b>Duplicate</b> bank accounts, PANs and GSTINs across vendors → rejected without review, via indexed lookups on normalised values",
        "<b>Bank swaps</b> across submission versions, <b>reused files</b> by SHA-256, unknown senders → a reviewer",
        "Names screened against the <b>OFAC SDN</b> list with a word-by-word <b>Jaro–Winkler</b> near match (rapidfuzz)",
    ], 2),
    ("02", "olive", "Nobody chases by hand", [
        "Reminder, final warning, then <b>auto-close</b> for silent vendors",
        "Renewal notices <b>before</b> a document expires",
        "One idempotent <b>daily job</b>, triggered by a GitHub Actions schedule",
    ], 1),
    ("03", "blue", "Verify the documents", [
        "Type checked by <b>magic bytes</b>, not the file name",
        "<b>pypdf</b> text layer, else <b>Tesseract</b> OCR via PDFium",
        "IDs, names, expiry read <b>vs declared</b>; editor metadata flagged",
    ], 1),
    ("04", "cream", "Explain every decision", [
        "Each check stores its <b>rule, inputs, evidence, outcome, duration</b>",
        "Every run a <b>version</b>; replay it, export it as <b>JSON</b>",
        "Append-only <b>audit events</b>, before and after",
    ], 1),
    ("05", "pink", "Respect the vendor", [
        "<b>No accounts</b>: hashed, purpose-scoped tokens",
        "<b>Pre-filled</b> form; fixes unlock only flagged fields",
        "<b>Django i18n</b>: English, Hindi, Tamil, German to start",
    ], 1),
]
TEAM_TOOLS = ["Tracker", "Review queue", "Step-through", "Check catalogue", "Analytics", "Audit trail", "Health check", "Admin and reviewer roles"]
S4 = slide(4, "What we will build", '''
<div class="head"><h2>Five promises, in order of what matters most.</h2></div>
<div class="cards">''' + "".join(
    f'<div class="card card--{t}" style="grid-column: span {s}"><span class="label">{n}</span><h3>{h}</h3>{ul(i)}</div>' for n, t, h, i, s in BUILD) + '''</div>
<div class="who"><span class="label">For the team</span>''' + "".join(f'<span class="chip chip--g">{t}</span>' for t in TEAM_TOOLS) + "</div>")

# 05 · How we will build it, and the ask ---------------------------------------------------------
ARCH = [
    ("Vendor", "Inbox + signed links", "No account, any device"),
    ("Edge", "Gmail API", "OAuth; sends and reads mail"),
    ("App", "Django 5.2 · Python 3.12", "Intake · rules engine · team UI"),
    ("Data", "Postgres", "Append-only versions + audit"),
]
STACK = [
    ("Rules engine", "Pure Python, one function per named check, grouped into 6 stages and per-country rule packs", "No LLM: same input, same outcome"),
    ("Documents", "Magic-byte sniffing, SHA-256, pypdf, PDFium + Tesseract OCR", "Read locally; no API sees a file"),
    ("Reference data", "OFAC SDN, RBI IFSC, GST registry, imported and versioned", "Every result names the list it read"),
    ("Security", "HMAC-signed links, stored hashed, purpose-scoped, 5-day expiry; Django auth with admin and reviewer roles", "Vendors never hold a password"),
    ("Hosting", "Docker on Render (for Tesseract); Gmail API, since Render blocks SMTP; GitHub Actions for the daily job", "Free tier to start"),
    ("Quality", "pytest, a fixture vendor per edge case, one controllable clock, a /health/ endpoint per dependency", "Day 5, 12 and 14 are tested"),
]
MEASURES = [
    ("Auto-approval rate", "decided with no person"),
    ("First-time-right", "approved on first submission"),
    ("Time to decision", "median, invite to final status"),
    ("Fraud caught", "stopped before payment"),
]
LIMITS = [
    "No live government registry: IDs checked by structure and cross-reference, not confirmed as issued",
    "OCR can misread poor scans: then “not read”, never a silent pass",
]
S5 = slide(5, "The plan and the ask", '''
<div class="grid5">
  <div class="col">
    <div class="head"><h2>How we will build it.</h2></div>
    <div class="arch">''' + "".join(
    f'<div class="node"><span class="label">{k}</span><b>{t}</b><span class="it">{d}</span></div>'
    + ('<span class="arrow">↔</span>' if n < len(ARCH) - 1 else "") for n, (k, t, d) in enumerate(ARCH)) + '''</div>
    <table class="stack">''' + "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in STACK) + '''</table>
  </div>
  <div class="col col--right">
    <div class="box box--blue"><span class="label">How we will know it works</span>
      <div class="metrics">''' + "".join(f"<div><b>{m}</b><span>{d}</span></div>" for m, d in MEASURES) + '''</div></div>
    <div class="box box--cream"><span class="label">What it will not do</span>''' + ul(LIMITS) + '''</div>
    <div class="box box--ink ask"><span class="label">The ask</span>
      <h3>Approve the build: a working system, live, with a demo of one clean vendor and one fraud attempt end to end.</h3></div>
  </div>
</div>''', "slide--s5")

CSS = r'''
@font-face { font-family: "Geist"; src: url("../../static/fonts/Geist-Variable.woff2") format("woff2"); font-weight: 100 900; }
@font-face { font-family: "Geist Mono"; src: url("../../static/fonts/GeistMono-Variable.woff2") format("woff2"); font-weight: 100 900; }
:root { --ink:#171717; --graphite:#2d2d2d; --body:#3a3a3a; --muted:#b8b8b8; --mid:#858585; --n50:#f5f5f5; --cream:#f3f2ef;
  --hair:.8px solid rgba(0,0,0,.10); --blue:#005eff; --blue-panel:#edf2ff; --indigo:#155dfc; --olive:#5c6a4a;
  --olive-tint:rgb(92 106 74 / .12); --pink:#ff98d9; --red-ink:#a32d2d; --red-tint:rgba(239,74,74,.10); --label:rgb(45 45 45 / .62);
  --mono:"Geist Mono", ui-monospace, monospace;
  --atmosphere: radial-gradient(70% 90% at 15% 20%, #cfe0ff 0%, transparent 70%), radial-gradient(60% 80% at 85% 85%, #ffd3c4 0%, transparent 70%), linear-gradient(120deg, #e4eeff 0%, #fbe7df 100%); }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
@page { size: 960pt 540pt; margin: 0; }
html, body { margin: 0; }
body { font-family: "Geist", system-ui, sans-serif; font-size: 11pt; line-height: 1.42; color: var(--body); -webkit-font-smoothing: antialiased; }
b { font-weight: 500; color: var(--ink); }
.slide { width: 960pt; height: 540pt; padding: 26pt 44pt 22pt; display: flex; flex-direction: column; overflow: hidden; break-after: page; }
.slide:last-child { break-after: auto; }
.body { flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 16pt; }
.label { font: 400 8pt/1.3 var(--mono); text-transform: uppercase; letter-spacing: .06em; color: var(--label); }
.top { display: flex; justify-content: space-between; align-items: center; padding-bottom: 12pt; border-bottom: var(--hair); }
.mark { display: inline-flex; align-items: center; gap: 7pt; color: var(--ink); }
.mark svg { width: 17pt; height: 17pt; }
.mark span { font-weight: 500; font-size: 12.5pt; letter-spacing: -.03em; }
.foot { display: flex; justify-content: space-between; padding-top: 10pt; border-top: var(--hair); }
.count { color: var(--ink); }

h1 { font-weight: 500; font-size: 44pt; line-height: 1; letter-spacing: -.035em; color: var(--ink); margin: 14pt 0 16pt; }
h2 { font-weight: 500; font-size: 27pt; line-height: 1.04; letter-spacing: -.035em; color: var(--graphite); margin: 0 0 8pt; max-width: 760pt; }
h3 { font-weight: 500; font-size: 15pt; line-height: 1.12; letter-spacing: -.03em; color: var(--graphite); margin: 5pt 0 8pt; }
.lede { font-size: 12.5pt; line-height: 1.5; color: rgb(45 45 45 / .82); margin: 0; max-width: 720pt; }
.head .lede { font-size: 12pt; }

ul { margin: 0; padding: 0; list-style: none; }
li { position: relative; padding: 2.6pt 0 2.6pt 12pt; font-size: 10.2pt; line-height: 1.38; }
li::before { content: ""; position: absolute; left: 1pt; top: 9pt; width: 4pt; height: 4pt; border-radius: 50%; background: var(--muted); }
ul.plain { border-top: var(--hair); }
ul.plain li { padding: 6pt 0 6pt 12pt; border-bottom: var(--hair); font-size: 10.6pt; }
ul.plain li::before { top: 12.5pt; }

.pill { display: inline-block; font: 400 7.6pt/1.5 var(--mono); letter-spacing: .06em; text-transform: uppercase; border-radius: 999px; padding: 1.5pt 9pt; white-space: nowrap; }
.pill-blue { background: var(--blue-panel); color: var(--blue); }
.pill-pass { background: var(--olive-tint); color: var(--olive); } .pill-fix { background: var(--blue-panel); color: var(--blue); }
.pill-review { background: var(--red-tint); color: var(--red-ink); } .pill-reject { background: var(--ink); color: #fff; }
.btn { display: inline-flex; align-items: center; height: 26pt; padding: 0 15pt; border-radius: 999px; background: #000; color: #f5f5f5;
  font: 500 8.6pt/1 var(--mono); text-transform: uppercase; letter-spacing: .01em; }
.btn--ghost { background: transparent; color: var(--ink); border: var(--hair); }
.ctas { display: flex; gap: 8pt; margin-top: 22pt; }
.chip { display: inline-block; padding: 3pt 10pt; border-radius: 999px; border: var(--hair); background: #fff; color: var(--ink); font-size: 9.4pt; font-weight: 500; letter-spacing: -.01em; }
.chip--g { background: var(--blue-panel); border-color: transparent; color: var(--blue); }
.who { display: flex; flex-wrap: wrap; align-items: center; gap: 5pt; }
.who .label { margin-right: 6pt; }
.who--tight { margin-top: 12pt; }

/* 01 hero */
.hero { display: grid; grid-template-columns: 1.25fr 1fr; gap: 30pt; align-items: stretch; }
.hero__copy { display: flex; flex-direction: column; justify-content: center; align-items: flex-start; }
.art { border-radius: 16pt; padding: 22pt; display: flex; align-items: center;
  background: radial-gradient(circle, rgb(255 255 255 / .6) .9pt, transparent 1.4pt) 0 0 / 12pt 12pt, var(--atmosphere); }
.float { background: #fff; border-radius: 14pt; padding: 14pt; width: 100%; border: var(--hair); }
.kpis { display: grid; grid-template-columns: 1fr 1fr; gap: 8pt; margin-top: 10pt; }
.kpi { border-radius: 11pt; padding: 10pt 12pt; background: var(--n50); display: flex; flex-direction: column; gap: 3pt; }
.kpi .num { font-size: 38pt; line-height: 1; font-weight: 500; letter-spacing: -.035em; color: var(--ink); }
.kpi .sub { font-size: 9pt; line-height: 1.3; color: var(--mid); }
.kpi--blue { background: var(--blue-panel); } .kpi--blue .num { color: var(--blue); }
.kpi--olive { background: var(--olive); } .kpi--olive .num, .kpi--olive .sub { color: #fff; } .kpi--olive .label { color: rgb(255 255 255 / .72); }
.kpi--ink { background: var(--ink); } .kpi--ink .num { color: #fff; } .kpi--ink .sub { color: rgb(255 255 255 / .7); } .kpi--ink .label { color: var(--muted); }

/* cards */
.grid4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10pt; }
.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10pt; }
.card { border-radius: 14pt; padding: 12pt 15pt 10pt; background: var(--n50); }
.card--red { background: var(--red-tint); } .card--red h3 { color: var(--red-ink); } .card--red li::before { background: var(--red-ink); }
.card--cream { background: var(--cream); }
.card--blue { background: var(--blue-panel); } .card--blue h3 { color: var(--blue); } .card--blue li::before { background: var(--blue); }
.card--pink { background: rgb(255 152 217 / .22); }
.card--indigo { background: var(--indigo); color: rgb(255 255 255 / .86); }
.card--indigo h3, .card--indigo b { color: #fff; } .card--indigo .label { color: rgb(255 255 255 / .72); } .card--indigo li::before { background: rgb(255 255 255 / .6); }
.card--indigo h3 { font-size: 19pt; }
.card--olive { background: var(--olive); color: rgb(255 255 255 / .86); }
.card--olive h3, .card--olive b { color: #fff; } .card--olive .label { color: rgb(255 255 255 / .72); } .card--olive li::before { background: rgb(255 255 255 / .6); }

/* 03 flow */
.flow { display: flex; align-items: stretch; gap: 6pt; }
.step { flex: 1; border: var(--hair); border-radius: 12pt; padding: 10pt 11pt; display: flex; flex-direction: column; gap: 3pt; background: #fff; }
.step b { font-size: 12pt; letter-spacing: -.02em; }
.step .it { font-size: 9.2pt; line-height: 1.35; color: var(--body); padding-top: 4pt; margin-top: 2pt; border-top: var(--hair); }
.step--vendor { background: rgb(255 152 217 / .16); border-color: transparent; }
.step--team { background: var(--cream); border-color: transparent; }
.arrow { align-self: center; color: var(--muted); font-size: 13pt; }
.decide { background: var(--ink); border-radius: 14pt; padding: 12pt 15pt; }
.slide--s3 .body { gap: 12pt; } .slide--s3 .chip { font-size: 8.8pt; padding: 2.5pt 9pt; }
.decide__label { color: var(--muted); }
.outcomes { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin-top: 9pt; }
.out { background: rgb(255 255 255 / .06); border-radius: 10pt; padding: 9pt 10pt; display: flex; flex-direction: column; gap: 6pt; align-items: flex-start;
  color: rgb(255 255 255 / .8); font-size: 9.6pt; line-height: 1.38; }
.out .pill-reject { background: #fff; color: var(--ink); }
.out .pill-pass { background: rgb(201 226 154 / .2); color: #c9e29a; }
.out .pill-fix { background: rgb(0 94 255 / .25); color: #9fc0ff; }
.out .pill-review { background: rgb(239 74 74 / .22); color: #ffb3b3; }

/* 05 plan */
.grid5 { display: grid; grid-template-columns: 1.55fr 1fr; gap: 22pt; align-items: start; }
.slide--s5 h2 { margin-bottom: 10pt; }
.arch { display: flex; align-items: stretch; gap: 4pt; margin-bottom: 10pt; }
.node { flex: 1; border: var(--hair); border-radius: 10pt; padding: 7pt 8pt; display: flex; flex-direction: column; gap: 2pt; background: #fff; }
.node:first-child { background: rgb(255 152 217 / .16); border-color: transparent; }
.node:nth-child(5) { background: var(--ink); border-color: var(--ink); } .node:nth-child(5) b { color: #fff; } .node:nth-child(5) .label { color: var(--muted); } .node:nth-child(5) .it { color: rgb(255 255 255 / .7); }
.node b { font-size: 10.4pt; letter-spacing: -.02em; } .node .it { font-size: 8.4pt; color: var(--mid); line-height: 1.3; }
table.stack { width: 100%; border-collapse: collapse; font-size: 8.9pt; line-height: 1.35; }
table.stack td { padding: 4.6pt 8pt 4.6pt 0; border-bottom: var(--hair); vertical-align: top; }
table.stack tr:first-child td { border-top: var(--hair); }
table.stack td:first-child { font: 400 7.4pt/1.6 var(--mono); text-transform: uppercase; letter-spacing: .06em; color: var(--label); white-space: nowrap; }
table.stack td:last-child { color: var(--mid); padding-right: 0; width: 26%; }
.slide--s5 .box { padding: 10pt 13pt; } .slide--s5 .box--ink h3 { font-size: 13.5pt; }
.col--right { display: flex; flex-direction: column; gap: 9pt; }
.box { border-radius: 14pt; padding: 11pt 14pt; background: var(--n50); }
.box--blue { background: var(--blue-panel); }
.box--cream { background: var(--cream); }
.box--cream ul { margin-top: 5pt; }
.box--cream li { font-size: 9.6pt; }
.box--ink { background: var(--ink); } .box--ink .label { color: var(--muted); } .box--ink h3 { color: #fff; margin: 5pt 0 2pt; font-size: 14.5pt; }
.metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 6pt; margin-top: 7pt; }
.metrics div { background: #fff; border-radius: 10pt; padding: 7pt 9pt; display: grid; gap: 2pt; }
.metrics b { color: var(--blue); font-size: 10.4pt; } .metrics span { color: var(--mid); font-size: 8.8pt; line-height: 1.3; }
'''

HTML = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Vendor Onboarding · Pitch</title><style>{CSS}</style></head>
<body>{S1}{S2}{S3}{S4}{S5}</body></html>'''

if __name__ == "__main__":
    (HERE / "pitch.html").write_text(HTML, encoding="utf-8")
    print("wrote", HERE / "pitch.html")
