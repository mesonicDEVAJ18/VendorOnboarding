# design.pdf, highlights.pdf and pitch.pdf source

`build.py` writes `design.html` (diagrams come from `diagrams.py`); `highlights.py` writes `highlights.html`, the two-page summary. `pitch.py` writes `pitch.html`, the five-slide pitch for the project as proposed before the build: it speaks in the future tense and carries no dates and no results. Headless Chrome prints each to `../`.

```sh
cd docs/source
python build.py
python highlights.py
python pitch.py
google-chrome --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=../design.pdf design.html
google-chrome --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=../highlights.pdf highlights.html
google-chrome --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=../pitch.pdf pitch.html
```

Needs Python 3 (standard library only) and Chrome or Chromium. The Geist fonts are read from `static/fonts/`, and all three documents follow the website's design (`static/css/`), itself based on `docs/Zamp_Design_Study.pdf`. `design.html`, `highlights.html` and `pitch.html` are build outputs; don't commit them.

The document describes the system with every open issue done. When a decision changes, edit `build.py`, rebuild, and check that every check in `RULES` also appears in `AUTH` (§7). Every figure in `highlights.py` (tests, commits, lines of code, checks) is hand-counted: update it when the numbers move, and keep `highlights.pdf` at two pages.
