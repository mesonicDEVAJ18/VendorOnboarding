# design.pdf source

`build.py` writes `design.html` (diagrams come from `diagrams.py`); headless Chrome prints it to `../design.pdf`.

```sh
cd docs/source
python build.py
google-chrome --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
  --print-to-pdf=../design.pdf design.html
```

Needs Python 3 (standard library only) and Chrome or Chromium. The Geist fonts are read from `static/fonts/`, and the theme follows `docs/Zamp_Design_Study.pdf`. `design.html` is a build output; don't commit it.

The document describes the system with every open issue done. When a decision changes, edit `build.py`, rebuild, and check that every check in `RULES` also appears in `AUTH` (§7).
