"""Reading documents (epic #84, design.pdf §6 "Reading documents").

Every attachment is inspected at intake, while it is downloaded to hash it: its format
from the bytes (``sniff``), then what it says. Only what was read is stored, never the
file, the image or the full text. No API and no LLM: the PDF text layer or a pinned
local Tesseract, so a result is reproducible.
"""
