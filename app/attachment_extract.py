"""Local, bounded text extraction for a single authorized document snapshot."""
from __future__ import annotations

import csv
from itertools import islice
import json
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree as ET
import zipfile

MAX_TEXT = 12_000
XML_LIMIT = 2_000_000
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".py", ".js", ".ts", ".tsx", ".jsx",
                 ".json", ".jsonl", ".yaml", ".yml", ".html", ".css", ".sql", ".toml", ".rs", ".go"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
SUFFIXES = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", *TEXT_SUFFIXES, *IMAGE_SUFFIXES}



class MissingPDFExtractor(ValueError):
    pass


class NoPDFText(ValueError):
    pass


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def nodes(parent, name):
    return (node for node in parent.iter() if local_name(node.tag) == name)


def xml(archive, path):
    info = archive.getinfo(path)
    if info.file_size > XML_LIMIT:
        raise ValueError("Office XML member exceeds the extraction limit")
    data = archive.read(info)
    if re.search(br"<\s*!\s*(?:doctype|entity)", data, re.I) or b"\x00" in data:
        raise ValueError("Unsupported XML declaration or encoding")
    return ET.fromstring(data)


def presentation_order(archive, names):
    presentation = "ppt/presentation.xml"
    rels = "ppt/_rels/presentation.xml.rels"
    if presentation not in names and rels not in names:
        # Minimal local exports may omit both package parts.
        slides = (name for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name))
        return sorted(slides, key=lambda name: int(re.search(r"\d+", name).group()))

    targets = {}
    for relationship in nodes(xml(archive, rels), "Relationship"):
        if relationship.get("TargetMode", "Internal") != "Internal" or not relationship.get("Type", "").endswith("/slide"):
            continue
        identifier = relationship.get("Id")
        target = relationship.get("Target", "")
        if target.startswith("/ppt/"):
            target = target[1:]
        else:
            target = "ppt/" + target
        if not identifier or identifier in targets or not re.fullmatch(r"ppt/slides/slide\d+\.xml", target):
            raise ValueError("Invalid slide relationship")
        targets[identifier] = target

    ordered = []
    for slide in nodes(xml(archive, presentation), "sldId"):
        identifier = next((value for key, value in slide.attrib.items()
                           if key.startswith("{") and local_name(key) == "id"), None)
        if identifier not in targets or targets[identifier] not in names:
            raise ValueError("Slide order points to a missing internal slide")
        ordered.append(targets[identifier])
    return ordered


MATH_NAMESPACES = {"http://schemas.openxmlformats.org/officeDocument/2006/math",
                   "http://purl.oclc.org/ooxml/officeDocument/math"}


def equation_text(element, depth=0):
    """Keep supported Office Math structure; never silently flatten unknown equations."""
    if depth > 64:
        raise ValueError("Equation nesting exceeds the extraction limit")
    name = local_name(element.tag)
    namespace = element.tag[1:].split("}", 1)[0] if element.tag.startswith("{") else ""
    if namespace in MATH_NAMESPACES:
        def part(key):
            child = next((item for item in element if local_name(item.tag) == key), None)
            return equation_text(child, depth + 1) if child is not None else ""
        if name.endswith("Pr"):
            return ""
        if name == "f":
            return f"({part('num')})/({part('den')})"
        if name == "sSup":
            return f"({part('e')})^({part('sup')})"
        if name == "sSub":
            return f"({part('e')})_({part('sub')})"
        if name == "sSubSup":
            return f"({part('e')})_({part('sub')})^({part('sup')})"
        if name == "rad":
            degree = part("deg")
            return f"root[{degree}]({part('e')})" if degree else f"sqrt({part('e')})"
        if name not in {"oMath", "oMathPara", "r", "t", "e", "num", "den", "sub", "sup", "deg"}:
            return "[equation requires visual review]"
    if name == "t":
        return element.text or ""
    return "".join(equation_text(child, depth + 1) for child in element)


def office_text_parts(element):
    namespace = element.tag[1:].split("}", 1)[0] if element.tag.startswith("{") else ""
    if namespace in MATH_NAMESPACES and local_name(element.tag) in {"oMath", "oMathPara"}:
        yield equation_text(element)
    elif local_name(element.tag) == "t":
        yield element.text or ""
    else:
        for child in element:
            yield from office_text_parts(child)


def office(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) > 2000 or len(names) != len(set(names)):
            raise ValueError("Office archive has too many or duplicate entries")
        if path.suffix.lower() == ".docx":
            doc = xml(archive, "word/document.xml")
            paragraphs = ("".join(office_text_parts(p)) for p in nodes(doc, "p"))
            return "\n".join(line for line in paragraphs if line)[:MAX_TEXT]
        if path.suffix.lower() == ".pptx":
            slides = presentation_order(archive, set(names))
            return labeled_excerpt(
                ((f"Slide {number}", "\n".join(office_text_parts(xml(archive, name))))
                 for number, name in enumerate(slides[:48], 1)),
                omitted=len(slides) > 48,
            )
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(t.text or "" for t in nodes(si, "t")) for si in nodes(xml(archive, "xl/sharedStrings.xml"), "si")]
        rows = []
        sheets = sorted(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
        for name in sheets[:6]:
            rows.append(f"[{name}]")
            for row in islice(nodes(xml(archive, name), "row"), 30):
                cells = []
                for cell in islice(nodes(row, "c"), 20):
                    value = next(nodes(cell, "v"), None)
                    text = value.text or "" if value is not None else "".join(t.text or "" for t in nodes(cell, "t"))
                    if cell.get("t") == "s" and text:
                        position = int(text)
                        if not 0 <= position < len(shared):
                            raise ValueError("Invalid spreadsheet string reference")
                        text = shared[position]
                    cells.append(f"{cell.get('r', '')}={text[:250]}")
                rows.append(" | ".join(cells))
        return "\n".join(rows)[:MAX_TEXT]


def labeled_excerpt(sections, *, omitted):
    notice = "[Extraction limit reached. Later material may be unavailable.]"
    parts = []
    remaining = MAX_TEXT - len(notice) - 2
    for label, body in sections:
        if remaining <= len(label) + 3:
            omitted = True
            break
        body = body.strip()
        if not body:
            continue
        section = f"[{label}]\n{body}"
        parts.append(section[:remaining])
        remaining -= len(section) + 2
        if remaining <= 0:
            omitted = True
            break
    if parts and omitted:
        parts.append(notice)
    return "\n\n".join(parts)


def extract(path, *, pdf_helper=None):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if pdf_helper:
            response = subprocess.run([pdf_helper, "--extract-pdf", str(path)], capture_output=True,
                                      timeout=20, check=True)
            data = json.loads(response.stdout)
            pages = ((f"Page {index}", body) for index, body in enumerate(data["pages"], 1))
            result = labeled_excerpt(pages, omitted=data["omitted"])
        else:
            try:
                import pymupdf
            except ImportError:
                raise MissingPDFExtractor from None
            with pymupdf.open(str(path)) as pdf:
                if pdf.needs_pass:
                    raise ValueError("Password-protected PDF requires an unlocked local copy")
                pages = ((f"Page {index + 1}", pdf[index].get_text(sort=True))
                         for index in range(min(len(pdf), 48)))
                result = labeled_excerpt(pages, omitted=len(pdf) > 48)
        if not result:
            raise NoPDFText
        return result
    if suffix in IMAGE_SUFFIXES:
        from PIL import Image
        with Image.open(path) as image:
            if image.width * image.height > 20_000_000:
                raise ValueError("Image pixel budget exceeded")
        result = subprocess.run(["tesseract", str(path), "stdout", "-l", "eng", "--psm", "6"],
                                capture_output=True, timeout=20, check=True)
        return "[Local OCR]\n" + result.stdout.decode("utf-8", errors="replace")[:MAX_TEXT]
    if suffix in {".docx", ".pptx", ".xlsx"}:
        return office(path)
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as source:
            return "\n".join(" | ".join(item[:300] for item in row[:30])
                             for row in islice(csv.reader(source), 35))[:MAX_TEXT]
    if suffix in TEXT_SUFFIXES:
        with path.open(encoding="utf-8-sig") as source:
            return source.read(MAX_TEXT)
    raise ValueError("Unsupported attachment format")


if __name__ == "__main__":
    try:
        print(extract(Path(sys.argv[1]), pdf_helper=sys.argv[2] if len(sys.argv) == 3 else None))
    except MissingPDFExtractor:
        sys.exit(3)
    except NoPDFText:
        sys.exit(4)
    except (OSError, ValueError, RuntimeError, ET.ParseError, zipfile.BadZipFile, KeyError, subprocess.SubprocessError):
        sys.exit("Local extraction failed. Check the file format, readability and available extractors.")
