# UI/UX

Moved from [AGENTS.md](../AGENTS.md), which is the entry point. If this file and the PDFs disagree, the PDFs win.

## UI/UX: follow `docs/Zamp_Design_Study.pdf`

Every screen should feel native to the design study. This section is the full UI spec, taken from the study; page numbers refer to the PDF.

### The six rules (p.02)

1. **Monochrome first, colour as a signal.** Ink on white, with greys doing the hierarchy. Saturated colour appears only to point at something.
2. **Geist, tight and medium.** Every heading is Geist at weight 500, tracked −3% to −3.5%. Labels, axes, buttons and footers are Geist Mono, uppercase and slightly tracked.
3. **Pills and soft cards.** Buttons and chips are full pills (999px). Containers are 16px cards with a 0.8px border at 10% black. Never use drop shadows.
4. **Hairlines as structure.** Lists, accordions and footer links are separated by thin rules, not boxes. Leave plenty of white space between sections.
5. **Scroll is the storyteller** on the marketing site. In product UI, keep only the calm parts (see [Motion](#motion)).
6. **Prove it with numbers.** Copy is short and declarative, and claims are numbers.
   - **In this app, numbers must be real data** (KPIs, counts, stage counters, expiry dates). **No taglines, mission lines or filler stats** about what the product does ("6 stages · 5 outcomes · 100% audited", "Team · 2 roles"), in the header, footer, page labels or anywhere else. Chrome shows marks, links and facts only.

### Colour tokens (p.04)

| Token | Value | Use |
|---|---|---|
| Ink | `#171717` | H1, nav |
| Graphite | `#2D2D2D` | H2–H4 |
| Body | `#3A3A3A` | Body text |
| Mid grey | `#858585` | Secondary text |
| Muted | `#B8B8B8` | Inactive rows (how inactive content recedes) |
| Neutral 50 | `#F5F5F5` / `#F2F2F2` | Chips |
| Cream | `#F3F2EF` | Warm surface |
| Accent blue | `#005EFF` | Accent |
| Indigo | ≈`#155DFC` | Accent card |
| Sky | `#0190FF` | Active chip |
| Signal red | `#EF4A4A` | Alert accent |
| Pink | `#FF98D9` | Accent card |
| Olive | `#5C6A4A` | Accent card, approved |

- **Tints and alpha:**
  - Red tint chip: background `rgba(239,74,74,.10)`, text `#A32D2D`.
  - Pale blue panel: `#EDF2FF`.
  - Nav links: `rgba(0,0,0,.7)`.
  - Secondary graphite: 62%, 72% or 82% alpha.
  - Card border: `rgba(0,0,0,.10)` at 0.8px.
  - Browser theme colour: `#F4F4F4`.
- **Gradient atmosphere:** a soft sky-to-coral wash. Use it only as a backdrop, and never behind body text without a white card.
- **Accents are used only to point at something, with at most one per component.**
- **In this app (#98)**, colour carries meaning wherever a state is shown: olive passed / approved, accent blue the vendor's turn (a fix), red a person's turn (review), ink rejected, with toned KPI cells and status-coloured bars (see **UI building blocks**).

### Typography (p.05)

| Role | Size / line height | Weight | Tracking |
|---|---|---|---|
| Display H1 | clamp, ~180px on the marketing site | 500 | −3.5% |
| Section H2 | 40/39px | 500 | −1.4px |
| Section H2 (alt) | 32/33px | 500 | −0.96px |
| Step H4 | 38/40px | 500 | −1.14px |
| Card H3 | 22/26px | 500 | −0.22px |
| Industry label | 20/23px | 400 | −1px |
| Body | 16/24px | 400 | normal |
| Nav link | 15px | 500 | −0.3px |
| Chip (small) | 13px | 400 | normal |
| Button | Mono 15px | 500 | −2% |
| Mono label | Mono ~16px | 400 | +0.06em, uppercase |

The fonts are **Geist** and **Geist Mono**: variable (100–900) and free; the `geist` npm package ships them. **Headings are never bold, and 500 is the ceiling.**

### Components (p.06)

- **Nav bar:** fixed, white, no border. The mark is on the left, text links are centred, and one black pill sits on the right.
- **Buttons:** the primary button is a black pill in Geist Mono 15/500, with 24px side padding and a 40px height. The secondary is an underlined text link with a trailing arrow (→).
- **Chips:** pills. Inactive chips are grey on grey, and the active one fills with colour. Alerts use the red tint chip.
- **Lists and tables:** rows are separated by hairlines. Inactive rows recede to `#B8B8B8`.
- **Step accordion:** a sticky title on the left, large step names in the middle (inactive ones muted), and an artwork card on the right that swaps per step.
- **Bento cards:** either a white card (16px radius, hairline border) or a solid accent fill (pink, olive or indigo), with one accent per card.

### Layout and spacing (p.07)

- Desktop reference width is 1440px. The side inset is `calc(18px + clamp(20px, (100vw - 36px) * .0375, 52px) + 9px)`, about 79px at 1440. Content is about 1280px wide.
- Two-column splits are **25/75** (sticky label | content) or **50/50** (art | copy).
- Leave big vertical space between sections.
- **Radius scale:** 999px (pills), 16px (cards), 12px, 10px (base `--radius`), 8px, 5px.
- **Padding:** cards 24–32px; chips 5×11px (small) or 8×12px (large).
- **No shadows on UI.** Depth comes from imagery and colour fields.

### Imagery (p.07)

- Blurred warm or cool colour fields (oxblood, lilac, moss) with white dot-matrix or line overlays. Product UI can float on this art as a white card.
- Icons are isometric line drawings with a black 1.5px stroke and no fill.
- Never use stock 3D renders.

### Motion

The product UI (all of this app) keeps only the calm parts: **150–250ms fades, no scroll-jacking**. Honour `prefers-reduced-motion` and show the final state. The one exception is the footer cat easter egg, which slides in (250ms) and just appears under reduced motion. The marketing patterns (typed headlines, pinned scroll scenes, scroll-driven tickers) are not for product screens.

### Voice (p.08)

- Use short, declarative sentences. **Reasons are plain sentences**, for example "Bank account changed on resubmission".
- Outcomes are written as verb + who + before → after.
- Call agents "digital employees", never "bot".
- Trust is concrete: audit trails and named checks, not adjectives.

### Product surface: the reviewer view (p.11)

Use this as the reference layout for the team dashboard.

- **Nav:** Tracker · Review queue · Analytics · Audit trail, with a black **Invite vendor** pill on the right.
- **KPI strip:** In pipeline · Auto-approved (%) · Needs judgement (in red ink) · Median time to decision. The labels are in Geist Mono caps.
- **Table columns:** Vendor · Stage (mono, e.g. `6/6 RISK`, `3/6 FORMAT`) · Status pill · Reason (a sentence) · Last action.
- **Use mono for machine facts** (stage counters, timestamps, KPI labels). Vendor names and reasons stay in Geist.
- **Status pills, one accent each:**

| Status | Pill |
|---|---|
| Approved | Olive fill `#5C6A4A`, white text |
| Under review | Red tint: background `rgba(239,74,74,.10)`, text `#A32D2D` |
| Pending / action needed | Grey: Neutral 50 background, grey text |
| Rejected | Ink fill `#171717`, white text |

The study has no separate auto-closed pill; its mock-up shows an auto-closed vendor with the Rejected pill and the reason "Silent for 14 days; auto-closed".

### Drop-in tokens (p.08, verbatim)

```css
:root{ --font-sans:"Geist",system-ui,sans-serif; --font-mono:"Geist Mono",ui-monospace,monospace;
  --ink:#171717; --graphite:#2d2d2d; --muted:#b8b8b8; --mid:#858585; --surface:#fff; --n50:#f5f5f5; --cream:#f3f2ef;
  --line:rgba(0,0,0,.10); --accent-blue:#005eff; --signal-red:#ef4a4a; --red-ink:#a32d2d; --pink:#ff98d9; --olive:#5c6a4a;
  --radius-pill:999px; --radius-card:16px; --radius:10px; --track-display:-0.035em; --track-mono:0.06em; }
h1,h2,h3,h4{font-family:var(--font-sans);font-weight:500;letter-spacing:var(--track-display);color:var(--graphite)}
.label{font-family:var(--font-mono);text-transform:uppercase;letter-spacing:var(--track-mono);color:rgb(45 45 45/.62)}
.btn{border-radius:var(--radius-pill);background:#000;color:#f5f5f5;font:500 15px/1 var(--font-mono);padding:0 24px;height:40px}
.card{border:.8px solid var(--line);border-radius:var(--radius-card);padding:24px 32px;background:#fff}
```

### Brief for coding agents (p.12, verbatim)

```
You are building UI that must feel native to the design study.
TYPE   Geist (sans) + Geist Mono. Headings weight 500, letter-spacing -0.03 to -0.035em, colour #2D2D2D (H1 #171717).
       Body 16/24 #3a3a3a. Metadata, axes, buttons, footers: Geist Mono, uppercase, +0.06em, rgb(45 45 45 / .62).
COLOUR White page. Neutrals do hierarchy: #171717, #2D2D2D, #858585, #B8B8B8, #F5F5F5, cream #F3F2EF.
       Accents ONLY to point at something: #005EFF blue, #EF4A4A red (tint rgba(239,74,74,.1) + text #A32D2D),
       #FF98D9 pink, #5C6A4A olive, #155DFC indigo. Max one accent per component.
SHAPE  Pills (999px) for buttons and chips. Cards 16px radius, 0.8px border rgba(0,0,0,.1), no shadows.
       Lists and accordions separated by hairlines, not boxes.
LAYOUT 1440 reference, ~80px side inset, ~1280 content. Splits 25/75 (sticky label | content) or 50/50 (art | copy).
       Big vertical space between sections.
MOTION Marketing: pinned scroll scenes, typed headline with caret, rows that activate one at a time.
       Product UI: 150-250ms fades only. Honour prefers-reduced-motion.
IMAGES Blurred warm/cool colour fields with white dot-matrix or line overlays; isometric line icons (black stroke,
       no fill); greyscale people on pastel gradients. Never stock 3D renders.
COPY   Short, declarative. Outcomes as verb + who + before -> after. Call agents "digital employees".
       Trust = named certifications and audit trails.
CTA    Black pill, Geist Mono 15/500, text "Book Demo"; secondary = underlined link + arrow.
```

In this app, the primary CTA text names the action, as in the reviewer view ("Invite vendor"), not "Book Demo".

### Do / don't (p.08)

| Do | Don't |
|---|---|
| White pages, ink text, grey hierarchy | Bold (700) headings |
| One accent per view, used to point | Drop shadows, glassy UI chrome |
| Pills for actions and tags | Rainbow status colours everywhere |
| Mono caps for metadata | Icon-heavy feature grids |
| Hairline-separated lists | Square buttons |
| Metrics in every headline area | Vague claims without a number |

### Check before shipping any UI (p.12)

- [ ] Is any heading weight above 500? Remove it.
- [ ] Is there more than one accent colour in a card? Drop to one.
- [ ] Is there any `box-shadow`? Replace it with a hairline border.
- [ ] Does each data section state a real number? (Never invent a stat or tagline to fill space.)

### Brand assets

The logos, photos and customer marks in the study belong to their owners; the study shows them for reference only. **Don't copy them into the app.** Use the tokens and the idiom with this project's own name and mark.


## UI building blocks (detail)

Continues the UI building blocks rules in AGENTS.md.

  - **One global header and footer** (`components/site_header.html`, `site_footer.html`) on every page, the Django admin included; pages pick `audience="team"` or `"vendor"`, never their own chrome. Vendors never see team links. The footer credit is its own row, **"Built by Devaj Rathore 👾"** in Geist 22px with GitHub ↗ and LinkedIn ↗ as hairline pills (#98; vendor pages translate "Built by %(name)s"); keep it. The name is a button (easter egg): a click plays `static/audio/meow.mp3` and a cat peeks in from a random screen edge (`static/js/cat.js`, `.peek-cat` in `chrome.css`). Team pages and the admin only; vendor pages keep the plain name and no script. It shows no clock (#58): only the year and the product name. The footer's "Records" column (admin changelists) shows to admins only; its "System" column (Style guide, Health check) shows on every team-side page, signed in or not (never on vendor pages). The footer is kept compact (tight padding, one row of columns). The header's mark links to the home page; signed out, the header shows the mark and "Log in". The current nav link has a 2px accent-blue rule. The header shows the member's **full email** over their role, never truncated or upper-cased; `{{ user.email|meta_size }}` steps the font from 12 to 11 to 10px as the address grows (#59), and the end column is never narrower than its content.
  - The team nav (`TEAM_NAV` in `onboarding/templatetags/ui.py`) resolves by URL name, else shows "soon". Tracker (`/tracker/`) and Audit trail (`/audit/`) are real pages since 2.11, Review queue (`/review/`) since 4.3, Analytics (`/analytics/`) since 4.6, Checks (`/checks/`, the check catalogue, both roles; every check by stage with its rule, authority, kind, outcomes and packs, anchored `#CODE`; the step-through and review page show each check's rule and link its code there) since 8.2, so nothing shows "soon" now. **Team** (`/team/`, 7.5) and **Admin** (`/admin/`, #98) are admin-only items: an entry's third element `"admin"` hides it from reviewers (header, footer and home page). Register these names: `tracker`, `review_queue`, `analytics`, `check_catalogue`, `audit_trail`, `team`, `invite_vendor`, `logout`. "Invite vendor" shows only to `user.is_admin_role` and opens `/invite/`.
  - **Vendors are created only by the invite** (`onboarding.invites.invite`, issue 2.2): the admin's Vendor add form is off, and an address that is already onboarding can't be invited again. The invite email carries a single-use form link and a reusable status link (the status page is live from the invite). Resend (invite page or admin action) issues new links and works only while the status is `invited`. `settings.LANGUAGES` lists the invite languages (English, Hindi, Tamil, German; 6.1).
  - The admin index shows its app modules side by side in a grid (vendor onboarding first), with recent actions on the right.
  - **Colour as a signal** (#98, decided with the user: more colour, still the study's palette, one accent per component). Outcomes are tinted mono chips (`.outcome--pass` olive tint, `--fix` pale blue + accent blue, `--review` red tint, `--reject` ink, `--warn` cream, `--na` grey; a count row is `.outcomes`), the same colours as the rail nodes. KPI strips are `kpis kpis--toned` with `tone=` per cell on `components/kpi.html` (tracker: In pipeline blue · Auto-approved olive · Needs judgement red tint (alert) · Median indigo; analytics: approval olive, first-time-right blue, median indigo, fraud signals pink, speed cream). Bars fill indigo; status bars take their pill's colour (`.bar--<status>`); `.bar--alert` stays red for fraud signals. The tracker's Stage cell is an outcome chip in the worst check's colour (`tracker.Row.outcome`; the review queue's in red); audit actors are `.actor` tags (vendor blue, team member indigo, system grey); Waiting chips are `.chip--blue`, document matches `.chip--pass`; a changed value (`.diff__after` after a before) sits on pale blue; finished rows grey their chips; analytics sections carry a `.mark-dot` in their KPI tone. The vendor status page's headline sits in a block tinted by status (`.result--<status>`) and "What we're waiting for" is a `card--blue-panel`. Login and password pages float their form card on the atmosphere art (`.auth-art`). Tints live in `tokens.css`'s second `:root` (`--olive-tint`, `--indigo-tint`, `--pink-tint`); the study's verbatim `:root` line stays untouched.
