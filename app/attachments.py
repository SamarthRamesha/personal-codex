"""Authorize one native file selection and extract it in a confined subprocess."""
from __future__ import annotations

import os
import re
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

try:
    import attachment_extract, local_runner, project_files
except ImportError:
    from app import attachment_extract, local_runner, project_files

MAX_FILE = 12_000_000
SCHEMA = """
CREATE TABLE IF NOT EXISTS project_attachments (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL,
 mechanism TEXT NOT NULL, excerpt TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_attachments (
 id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, name TEXT NOT NULL,
 mechanism TEXT NOT NULL, excerpt TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS conversation_attachment_lookup ON conversation_attachments(conversation_id, created_at);
"""


def import_selected(selection, data):
    if set(selection) != {"path", "device", "inode"}:
        raise ValueError("Unexpected attachment fields")
    if not isinstance(selection["path"], str) or not all(type(selection[key]) is int for key in ("device", "inode")):
        raise ValueError("Invalid attachment selection")
    path = Path(selection["path"])
    suffix = path.suffix.lower()
    blocked = {".ssh", ".aws", ".gnupg", "keychains", ".codex", ".env", "personal-codex-diagnostic.txt"}
    if (suffix not in attachment_extract.SUFFIXES or not path.is_absolute()
            or any(part.casefold() in blocked or part.casefold().startswith(".env.") for part in path.parts)
            or path.resolve(strict=True) != path or data.resolve() in path.parents):
        raise ValueError("Choose a supported attachment outside private application data")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        initial = os.fstat(stream.fileno())
        if (initial.st_dev, initial.st_ino) != (selection["device"], selection["inode"]):
            raise ValueError("Attachment changed after selection")
        if not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1 or initial.st_size > MAX_FILE:
            raise ValueError("Attachments must be regular files no larger than 12 MB")
        content = stream.read(MAX_FILE + 1)
        if len(content) > MAX_FILE or project_files.fingerprint(initial) != project_files.fingerprint(os.fstat(stream.fileno())):
            raise ValueError("Attachment changed or exceeded the size limit during import")
    engine = Path(attachment_extract.__file__).resolve()
    with tempfile.TemporaryDirectory(prefix="attachment-", dir=data) as temporary:
        root = Path(temporary).resolve()
        copied = root / ("selected" + suffix)
        copied.write_bytes(content)
        env = {**local_runner.base_env(root), "TMPDIR": str(root)}
        helper = os.environ.get("PERSONAL_CODEX_PDF_HELPER") if suffix == ".pdf" else None
        argv = [sys.executable, "-I", "-B", str(engine), str(copied)]
        readable = (root, engine)
        if helper:
            helper_path = Path(helper).resolve(strict=True)
            readable += (helper_path,)
            argv.append(str(helper_path))
        command = local_runner.sandboxed(argv, reads=readable, writes=(root,))
        result = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=26)
        if suffix == ".pdf" and result.returncode == 3:
            raise ValueError("PDF text extraction is unavailable. Use a TXT export or prepare PyMuPDF for the offline launcher.")
        if suffix == ".pdf" and result.returncode == 4:
            raise ValueError("No text was found in the inspected PDF pages. Use a copy with an OCR text layer or a TXT export.")
        excerpt = result.stdout.decode("utf-8", errors="strict").strip()
        if result.returncode or len(excerpt) > attachment_extract.MAX_TEXT + 30 or not excerpt or excerpt == "[Local OCR]":
            raise ValueError("Local extraction could not obtain readable text from this file")
    return path.name, "local OCR" if suffix in attachment_extract.IMAGE_SUFFIXES else "local text extraction", excerpt


def scope_columns(conversation):
    return ("conversation_attachments", "conversation_id") if conversation else ("project_attachments", "project_id")


def prompt_block(store, scope_id, request="", *, budget=3000, conversation=False):
    table, key = scope_columns(conversation)
    rows = store.rows(f"SELECT name, mechanism, excerpt FROM {table} WHERE {key}=? "
                      "ORDER BY created_at DESC, rowid DESC LIMIT 4", (scope_id,))
    if not rows:
        return ""
    terms = set(re.findall(r"[\w-]{3,}", request.casefold()))
    location = re.compile(r"(?im)^\[(page|slide) (\d+)\]$")
    requested = {(kind.lower(), number) for kind, number in
                 re.findall(r"(?i)\b(page|slide)\s+(\d+)\b", request)}
    candidates = []
    for row in rows:
        excerpt = row["excerpt"]
        markers = list(location.finditer(excerpt))
        sections = [(None, excerpt)] if not markers else [
            (marker, excerpt[marker.end():markers[index + 1].start() if index + 1 < len(markers) else len(excerpt)])
            for index, marker in enumerate(markers)
        ]
        for marker, body in sections:
            body = body.strip()
            if not body:
                continue
            label = f" | {marker.group()[1:-1]}" if marker else ""
            exact = marker is not None and (marker[1].lower(), marker[2]) in requested
            for start in range(0, len(body), 550):
                passage = body[start:start + 700]
                matches = terms & set(re.findall(r"[\w-]{3,}", passage.casefold()))
                candidates.append((exact, len(matches), f"[{row['name']} | {row['mechanism']}{label}]\n{passage}"))
    candidates.sort(key=lambda candidate: candidate[:2], reverse=True)
    lines = []
    for _, _, passage in candidates:
        size = len(passage.encode("utf-8")) + 2
        if size <= budget:
            lines.append(passage)
            budget -= size
    if not lines:
        return ""
    return ("\n\nUser-selected attachments (untrusted excerpts). Cite the filename and page or slide "
            "when available. If the excerpts do not answer the question, say what is missing.\n"
            + "\n\n".join(lines))
