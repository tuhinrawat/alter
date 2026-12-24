"""Render one chat reply locally using Quarto's bundled Pandoc and Typst."""

import base64
import binascii
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit


TEMPLATE = Path(__file__).with_name("chapter-template")
MAX_BODY = 16 * 1024**2
MAX_MARKDOWN = 800_000
MAX_FIGURES = 12
MAX_IMAGE = 900_000
FORMATS = {
    "html": "text/html; charset=utf-8",
    "preview": "application/json",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MARKDOWN = ("markdown-yaml_metadata_block-pandoc_title_block-mmd_title_block"
            "-raw_html-raw_tex-raw_attribute-fenced_divs-header_attributes"
            "-link_attributes-inline_code_attributes-table_attributes")
FIGURES = {"mermaid": "Flow diagram", "chart": "Chart", "echarts": "Chart"}
PROCESSES = threading.BoundedSemaphore(2)


class ExportError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def quarto_path():
    override = os.environ.get("ALTER_QUARTO")
    if override:
        return shutil.which(override)
    found = shutil.which("quarto")
    if found or os.name != "nt":
        return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for folder in ("Quarto", "Programs/Quarto"):
                for name in ("quarto.exe", "quarto.cmd"):
                    path = Path(base) / folder / "bin" / name
                    if path.is_file():
                        return str(path)
    return None


def run(quarto, args, work, data=None):
    try:
        proc = subprocess.run(
            [quarto, *args], cwd=work, input=data, capture_output=True, timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ExportError("Chapter rendering timed out. Try a shorter reply.", 504) from None
    except OSError:
        raise ExportError("Alter could not start Quarto. Check the Quarto installation on this PC.", 503) from None
    if proc.returncode:
        # Quarto errors can include text from the chapter or private paths.
        raise ExportError("Quarto could not render this chapter. Check its Markdown and equations, then retry.", 422)
    return proc.stdout


def image_data(encoded):
    if not isinstance(encoded, str) or len(encoded) > (4 * MAX_IMAGE // 3 + 4):
        raise ExportError("A chapter figure is too large.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ExportError("A chapter figure could not be read.") from None
    if len(data) < 33 or len(data) > MAX_IMAGE or data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ExportError("Chapter figures must be PNG images.")
    width, height = struct.unpack_from(">II", data, 16)
    if not (0 < width <= 2400 and 0 < height <= 2400):
        raise ExportError("A chapter figure exceeds the supported dimensions.")
    return data


def inlines(text):
    tokens = []
    for word in text.split():
        if tokens:
            tokens.append({"t": "Space"})
        tokens.append({"t": "Str", "c": word})
    return tokens


def heading_text(nodes):
    return "".join(
        n["c"] if n["t"] == "Str" else " " if n["t"] in {"Space", "SoftBreak"} else
        n["c"][1] if n["t"] == "Code" else
        heading_text(n["c"]) if n["t"] in {"Emph", "Strong"} else ""
        for n in nodes
    )


def prepare_document(doc, title, figures, work, *, print_layout=False):
    """Turn trusted, browser-rendered PNGs into figures and keep the rest as document content."""
    images = {}
    for item in figures:
        if not isinstance(item, dict):
            raise ExportError("Invalid chapter figure.")
        kind, source, caption = item.get("kind"), item.get("source"), item.get("caption")
        if not isinstance(kind, str) or kind not in FIGURES or not isinstance(source, str):
            raise ExportError("Invalid chapter figure.")
        label = caption.strip()[:140] if isinstance(caption, str) and caption.strip() else FIGURES[kind]
        filename = f"figure-{len(images) + 1}.png"
        key = kind, source.strip()
        if key not in images:
            data = image_data(item.get("png"))
            (work / filename).write_bytes(data)
            width, height = struct.unpack_from(">II", data, 16)
            # Keep tall figures inside the print area and preserve their aspect ratio.
            width_mm = min(156, 82 * width / height)
            images[key] = filename, label, f"{width_mm:.2f}mm"

    def visit(value):
        if isinstance(value, list):
            return [visit(v) for v in value]
        if not isinstance(value, dict):
            return value
        kind, body = value.get("t"), value.get("c")
        if kind == "CodeBlock":
            classes, source = body[0][1], body[1]
            asset = images.get(((classes[0].lower() if classes else ""), source.strip()))
            if asset:
                filename, label, width = asset
                caption = [{"t": "Plain", "c": inlines(label)}]
                figure_caption = [None, caption]
                picture = {"t": "Image", "c": [["", [], [["width", width]]], inlines(label), [filename, ""]]}
                return {"t": "Figure", "c": [["", [], []], figure_caption, [{"t": "Plain", "c": [picture]}]]}
        if kind == "Image":
            # Relative and remote images in model text are never fetched by the chapter renderer.
            return {"t": "Span", "c": [["", [], []], visit(body[1])]}
        if kind == "Link":
            target = body[2][0]
            try:
                url = urlsplit(target)
                allowed = target.startswith("#") or (url.scheme in {"http", "https"} and bool(url.netloc))
            except ValueError:
                allowed = False
            if not allowed:
                return {"t": "Span", "c": [["", [], []], visit(body[1])]}
        if print_layout and kind == "Table":
            # Pipe tables with automatic widths otherwise shrink to the width of their contents.
            columns = body[2]
            if columns and all(width["t"] == "ColWidthDefault" for _, width in columns):
                body[2] = [[{"t": "AlignLeft"} if align["t"] == "AlignDefault" else align,
                            {"t": "ColWidth", "c": 1 / len(columns)}] for align, _ in columns]
        if kind == "RawBlock":
            return {"t": "Null"}
        if kind == "RawInline":
            return {"t": "Str", "c": body[1]}
        return {k: visit(v) for k, v in value.items()}

    blocks = doc["blocks"]
    if blocks and blocks[0]["t"] == "Header" and heading_text(blocks[0]["c"][2]).strip() == title:
        blocks = blocks[1:]
    if blocks and blocks[0]["t"] == "Para":
        opening = blocks[0]["c"]
        if opening and opening[0]["t"] == "Strong" and heading_text(opening[0]["c"]).strip().rstrip(".") == title:
            blocks[0]["c"] = opening[2:] if len(opening) > 1 and opening[1]["t"] == "Space" else opening[1:]
    doc["blocks"] = visit(blocks)
    doc["meta"] = {"title": {"t": "MetaString", "c": title}}
    return doc


def export(body):
    if not isinstance(body, dict):
        raise ExportError("Invalid chapter request.")
    kind, markdown = body.get("format"), body.get("markdown")
    if not isinstance(kind, str) or kind not in FORMATS:
        raise ExportError("Choose Preview, PDF, or Word.")
    if not isinstance(markdown, str) or not markdown.strip() or len(markdown) > MAX_MARKDOWN:
        raise ExportError("Choose a finished reply under 800,000 characters.")
    raw_title = body.get("title")
    title = " ".join(raw_title.split())[:140] if isinstance(raw_title, str) else ""
    title = title or "Alter chapter"
    figures = body.get("figures", [])
    if not isinstance(figures, list) or len(figures) > MAX_FIGURES:
        raise ExportError("A chapter supports up to 12 rendered figures.")

    quarto = quarto_path()
    if not quarto:
        raise ExportError("Install Quarto on the PC running Alter, then try again.", 503)
    if not PROCESSES.acquire(blocking=False):
        raise ExportError("Alter is rendering other chapters. Try again in a moment.", 429)
    try:
        with tempfile.TemporaryDirectory(prefix="alter-chapter-") as folder:
            work = Path(folder)
            parsed = run(quarto, ["pandoc", "--sandbox", "--from", MARKDOWN, "--to", "json"],
                         work, markdown.encode("utf-8"))
            doc = prepare_document(json.loads(parsed), title, figures, work, print_layout=kind in {"pdf", "preview"})
            if kind in {"pdf", "preview"}:
                margins = {"x": "20mm", "top": "15mm", "bottom": "17mm"}
                doc["meta"]["margin"] = {"t": "MetaMap", "c": {
                    edge: {"t": "MetaString", "c": size} for edge, size in margins.items()
                }}
            data = json.dumps(doc, ensure_ascii=False).encode("utf-8")
            common = ["pandoc", "--from=json", "--standalone", "--highlight-style=tango"]
            if kind == "html":
                shutil.copyfile(TEMPLATE / "chapter.css", work / "chapter.css")
                return run(quarto, common + ["--to=html", "--mathml", "--embed-resources", "--css=chapter.css"], work, data)
            if kind == "docx":
                shutil.copyfile(TEMPLATE / "reference.docx", work / "reference.docx")
                run(quarto, common + ["--to=docx", "--reference-doc=reference.docx",
                                     "--output=chapter.docx"], work, data)
            else:
                shutil.copyfile(TEMPLATE / "chapter.typ", work / "layout.typ")
                run(quarto, common + ["--to=typst", "--include-in-header=layout.typ",
                                     "--variable=papersize:a4", "--output=chapter.typ"], work, data)
                if kind == "preview":
                    run(quarto, ["typst", "compile", "--root", ".", "--ppi", "112", "--pages", "1-30",
                                 "chapter.typ", "page-{0p}.png"], work)
                    return page_preview(work)
                run(quarto, ["typst", "compile", "--root", ".", "chapter.typ", "chapter.pdf"], work)
            return (work / f"chapter.{kind}").read_bytes()
    finally:
        PROCESSES.release()


def page_preview(work):
    paths = sorted(work.glob("page-*.png"))
    if not paths:
        raise ExportError("Quarto did not produce any preview pages.", 422)
    pages, size = [], 0
    for path in paths:
        size += path.stat().st_size
        if size > 14 * 1024**2 and pages:
            break
        pages.append(base64.b64encode(path.read_bytes()).decode("ascii"))
    return json.dumps({"pages": pages, "limited": len(pages) < len(paths) or len(paths) == 30}).encode()

def filename(title, kind):
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-").lower()[:80].rstrip("-")
    return f"{cleaned or 'alter-chapter'}.{kind}"
