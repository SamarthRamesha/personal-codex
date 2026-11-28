#!/usr/bin/env python3
"""Check packaged PDFKit through the same local attachment sandbox used by chat."""
from pathlib import Path
import os
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import attachments


def pdf_bytes(content):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def main():
    os.environ["PERSONAL_CODEX_PDF_HELPER"] = str(Path(sys.argv[1]).resolve(strict=True))
    with tempfile.TemporaryDirectory(prefix="personal-codex-pdf-") as directory:
        root = Path(directory).resolve()
        data = root / "private"
        data.mkdir()
        document = root / "networks.pdf"
        document.write_bytes(pdf_bytes(b"BT /F1 18 Tf 72 700 Td (Propagation delay: distance divided by speed.) Tj ET"))
        info = document.stat()
        _, _, excerpt = attachments.import_selected(
            {"path": str(document), "device": info.st_dev, "inode": info.st_ino}, data)
        assert "[Page 1]" in excerpt and "distance divided by speed" in excerpt
        document.write_bytes(pdf_bytes(b"72 700 20 20 re S"))
        info = document.stat()
        try:
            attachments.import_selected({"path": str(document), "device": info.st_dev, "inode": info.st_ino}, data)
        except ValueError as error:
            assert "No text was found" in str(error), str(error)
        else:
            raise AssertionError("A textless PDF was accepted as readable")
    print("Packaged sandboxed PDF text extraction and textless-PDF refusal passed.")


if __name__ == "__main__":
    main()
