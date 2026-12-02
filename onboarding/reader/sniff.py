"""The file format from its first bytes (issue 11.1): PDF, JPEG or PNG, else unrecognised.

The file name and the email's MIME type say what the sender claims; the signature says
what the file is (PDF: ISO 32000 ``%PDF-``; JPEG: ``FF D8 FF``; PNG: the 8-byte signature).
"""

PDF, JPEG, PNG = "pdf", "jpeg", "png"
FORMATS = (PDF, JPEG, PNG)

SIGNATURES = (
    (b"%PDF-", PDF),
    (b"\xff\xd8\xff", JPEG),
    (b"\x89PNG\r\n\x1a\n", PNG),
)


def file_format(data: bytes) -> str:
    """"pdf", "jpeg" or "png" from the signature, else "" (empty or anything else)."""
    head = (data or b"")[:1024]
    # Some PDF writers put a few bytes (a BOM, whitespace) before the header; ISO 32000
    # readers accept it anywhere in the first 1024 bytes.
    if b"%PDF-" in head:
        return PDF
    for signature, name in SIGNATURES[1:]:
        if head.startswith(signature):
            return name
    return ""
