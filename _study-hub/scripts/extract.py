#!/usr/bin/env python3
"""Study Hub: get text, pages and pictures out of study files.

Python standard library only, plus pypdf for PDFs
(install once with: python3 -m pip install --user pypdf).

Used through hub.py (info / text / chunks / media / image / diff).
"""
import logging
import os
import re
import subprocess
import zipfile
from xml.etree import ElementTree as ET

logging.getLogger("pypdf").setLevel(logging.ERROR)  # no repair chatter for slightly broken PDFs

DIRECT_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
IMAGE_EXT = DIRECT_IMAGE_EXT | {".heic", ".heif", ".bmp", ".tif", ".tiff"}
TEXT_EXT = {".txt", ".md", ".csv"}
TEXTUTIL_EXT = {".doc", ".rtf", ".odt"}
SUPPORTED = {".pdf", ".pptx", ".docx", ".xlsx"} | IMAGE_EXT | TEXT_EXT | TEXTUTIL_EXT

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}


class ExtractError(Exception):
    """The file cannot be read."""


class Locked(ExtractError):
    """The file is password-protected."""


def ext_of(path):
    return os.path.splitext(path)[1].lower()


def parse_pages(spec, total):
    """'1-20,25' -> [1..20, 25], clipped to 1..total. Empty spec -> all."""
    if not spec:
        return list(range(1, total + 1))
    out = []
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a.strip() else 1
            b = int(b) if b.strip() else total
        else:
            a = b = int(part)
        out.extend(range(max(1, a), min(total, b) + 1))
    return out


# ---------------------------------------------------------------- PDF

def _reader(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ExtractError("pypdf is missing. Install it once with: python3 -m pip install --user pypdf")
    locked = "password-protected PDF: save a copy without the password"
    try:
        reader = PdfReader(path)
    except Exception as e:
        if "cryptography" in str(e) or "AES" in str(e) or "ncrypt" in str(e):
            raise Locked(locked)
        raise ExtractError("cannot open PDF (%s)" % e)
    if reader.is_encrypted:
        try:
            ok = reader.decrypt("")
        except Exception:
            raise Locked(locked)
        if not ok:
            raise Locked(locked)
    try:
        len(reader.pages)
    except Exception as e:
        raise ExtractError("cannot read PDF pages (%s)" % e)
    return reader


def _page_text(page):
    try:
        return page.extract_text() or ""
    except Exception:
        return ""


def _page_images(page):
    try:
        res = page.get("/Resources")
        if res is None:
            return 0
        xo = res.get_object().get("/XObject")
        if xo is None:
            return 0
        xo = xo.get_object()
        n = 0
        for key in xo:
            try:
                if xo[key].get_object().get("/Subtype") == "/Image":
                    n += 1
            except Exception:
                pass
        return n
    except Exception:
        return 0


def page_count(path):
    """Number of pages of a PDF. Raises Locked / ExtractError."""
    return len(_reader(path).pages)


def chunks(path, outdir, pages=None, size=10):
    """Split a PDF into small PDFs of `size` pages so they can be viewed.

    Returns [(chunk_path, first_page, last_page)].
    """
    from pypdf import PdfWriter
    reader = _reader(path)
    nums = parse_pages(pages, len(reader.pages))
    os.makedirs(outdir, exist_ok=True)
    out = []
    for i in range(0, len(nums), size):
        part = nums[i:i + size]
        writer = PdfWriter()
        for n in part:
            writer.add_page(reader.pages[n - 1])
        target = os.path.join(outdir, "p%03d-%03d.pdf" % (part[0], part[-1]))
        with open(target, "wb") as f:
            writer.write(f)
        out.append((target, part[0], part[-1]))
    return out


# ---------------------------------------------------------------- Office files

def _rels(z, part):
    """Relationships of a part inside an Office zip: {rId: (type, target_path)}."""
    folder, name = os.path.split(part)
    rels_path = "%s/_rels/%s.rels" % (folder, name)
    out = {}
    if rels_path not in z.namelist():
        return out
    for rel in ET.fromstring(z.read(rels_path)):
        if rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target", "")
        if target.startswith("/"):
            full = target.lstrip("/")
        else:
            full = os.path.normpath(os.path.join(folder, target)).replace(os.sep, "/")
        out[rel.get("Id")] = (rel.get("Type", "").rsplit("/", 1)[-1], full)
    return out


def _a_paragraphs(root):
    out = []
    for p in root.iter("{%s}p" % NS["a"]):
        t = "".join(x.text or "" for x in p.iter("{%s}t" % NS["a"])).strip()
        if t:
            out.append(t)
    return out


def pptx_slides(path):
    """[{text, notes, images:[zip paths]}] in presentation order."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            pres = ET.fromstring(z.read("ppt/presentation.xml"))
            rels = _rels(z, "ppt/presentation.xml")
            order = []
            for sld in pres.iterfind(".//p:sldIdLst/p:sldId", NS):
                rid = sld.get("{%s}id" % NS["r"])
                if rid in rels and rels[rid][1] in names:
                    order.append(rels[rid][1])
            slides = []
            for part in order:
                srels = _rels(z, part)
                notes = ""
                for typ, target in srels.values():
                    if typ == "notesSlide" and target in names:
                        notes = "\n".join(_a_paragraphs(ET.fromstring(z.read(target))))
                slides.append({
                    "text": "\n".join(_a_paragraphs(ET.fromstring(z.read(part)))),
                    "notes": notes,
                    "images": sorted(t for typ, t in srels.values() if typ == "image" and t in names),
                })
            return slides
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ExtractError("cannot read PPTX (%s)" % e)


def docx_text(path):
    W = "{%s}" % NS["w"]

    def para(p):
        parts = []
        for node in p.iter():
            if node.tag == W + "t":
                parts.append(node.text or "")
            elif node.tag == W + "tab":
                parts.append("\t")
            elif node.tag in (W + "br", W + "cr"):
                parts.append("\n")
        text = "".join(parts).strip()
        style = p.find("%spPr/%spStyle" % (W, W))
        val = style.get(W + "val", "") if style is not None else ""
        m = re.search(r"(?:heading|berschrift)\s*(\d)", val, re.I)
        if text and m:
            text = "#" * int(m.group(1)) + " " + text
        return text

    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ExtractError("cannot read DOCX (%s)" % e)
    body = root.find(W + "body")
    out = []
    for child in (body if body is not None else []):
        if child.tag == W + "p":
            t = para(child)
            if t:
                out.append(t)
        elif child.tag == W + "tbl":
            for row in child.iter(W + "tr"):
                cells = []
                for cell in row.iter(W + "tc"):
                    cells.append(" ".join(x for x in (para(p) for p in cell.iter(W + "p")) if x))
                out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _short_number(v):
    """Trim long float tails such as 0.30000000000000004."""
    if re.fullmatch(r"-?\d+\.\d{7,}(?:[eE][-+]?\d+)?", v or ""):
        try:
            return "%.6g" % float(v)
        except ValueError:
            return v
    return v


def xlsx_sheets(path):
    """[(sheet name, [row text])] with cell refs, values and formulas."""
    S = "{%s}" % NS["s"]
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            shared = []
            if "xl/sharedStrings.xml" in names:
                for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(S + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(S + "t")))
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = _rels(z, "xl/workbook.xml")
            sheets = []
            for sh in wb.iterfind(".//s:sheets/s:sheet", NS):
                rid = sh.get("{%s}id" % NS["r"])
                if rid not in rels or rels[rid][1] not in names:
                    continue
                rows = []
                for row in ET.fromstring(z.read(rels[rid][1])).iter(S + "row"):
                    cells = []
                    for c in row.iter(S + "c"):
                        typ = c.get("t", "")
                        v, f, inline = c.find(S + "v"), c.find(S + "f"), c.find(S + "is")
                        val = ""
                        if typ == "s" and v is not None and (v.text or "").isdigit():
                            i = int(v.text)
                            val = shared[i] if i < len(shared) else ""
                        elif typ == "inlineStr" and inline is not None:
                            val = "".join(t.text or "" for t in inline.iter(S + "t"))
                        elif v is not None:
                            val = _short_number(v.text or "")
                        if f is not None and (f.text or "").strip():
                            val = "%s [=%s]" % (val, f.text.strip())
                        if val.strip():
                            cells.append("%s: %s" % (c.get("r", "?"), val.strip()))
                    if cells:
                        rows.append("   ".join(cells))
                sheets.append((sh.get("name", "?"), rows))
            charts = len([n for n in names if n.startswith("xl/charts/chart")])
            if charts:
                sheets.append(("(note)", ["This workbook contains %d chart(s); charts cannot be read as text." % charts]))
            return sheets
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ExtractError("cannot read XLSX (%s)" % e)


def media(path, outdir):
    """Extract the pictures embedded in a PPTX/DOCX/XLSX. Returns [(label, path or None, note)]."""
    ext = ext_of(path)
    os.makedirs(outdir, exist_ok=True)
    out = []

    def save(z, name, label, prefix):
        if ext_of(name) not in IMAGE_EXT:
            out.append((label, None, "%s (format cannot be viewed)" % os.path.basename(name)))
            return
        target = os.path.join(outdir, prefix + os.path.basename(name))
        with open(target, "wb") as f:
            f.write(z.read(name))
        out.append((label, target, ""))

    try:
        with zipfile.ZipFile(path) as z:
            if ext == ".pptx":
                for i, slide in enumerate(pptx_slides(path), 1):
                    for name in slide["images"]:
                        save(z, name, "slide %d" % i, "slide%02d-" % i)
            else:
                folder = {".docx": "word/media/", ".xlsx": "xl/media/"}.get(ext)
                if folder is None:
                    raise ExtractError("media works for PPTX, DOCX and XLSX only")
                for name in sorted(n for n in z.namelist() if n.startswith(folder)):
                    save(z, name, "embedded", "")
    except zipfile.BadZipFile as e:
        raise ExtractError("cannot read file (%s)" % e)
    return out


def viewable_image(path, outdir):
    """Path of an image the Read tool can open (converts HEIC/TIFF/BMP to JPG with sips)."""
    if ext_of(path) in DIRECT_IMAGE_EXT:
        return path
    os.makedirs(outdir, exist_ok=True)
    target = os.path.join(outdir, os.path.splitext(os.path.basename(path))[0] + ".jpg")
    try:
        r = subprocess.run(["sips", "-s", "format", "jpeg", path, "--out", target],
                           capture_output=True, text=True)
    except OSError as e:
        raise ExtractError("cannot convert image (%s)" % e)
    if r.returncode != 0 or not os.path.exists(target):
        raise ExtractError("cannot convert image (%s)" % (r.stderr or r.stdout).strip()[:200])
    return target


# ---------------------------------------------------------------- common entry points

def text(path, pages=None):
    """Return [(label, text)] for the whole file, or for the chosen pages/slides/sheets."""
    ext = ext_of(path)
    if ext == ".pdf":
        reader = _reader(path)
        return [("p. %d" % n, _page_text(reader.pages[n - 1]).strip())
                for n in parse_pages(pages, len(reader.pages))]
    if ext == ".pptx":
        slides = pptx_slides(path)
        out = []
        for n in parse_pages(pages, len(slides)):
            s = slides[n - 1]
            body = s["text"]
            if s["notes"]:
                body += "\n[notes] " + s["notes"]
            if s["images"]:
                body += "\n[%d picture(s) on this slide: see `hub.py media`]" % len(s["images"])
            out.append(("slide %d" % n, body.strip()))
        return out
    if ext == ".docx":
        return [("document", docx_text(path))]
    if ext == ".xlsx":
        sheets = xlsx_sheets(path)
        return [("sheet %d: %s" % (n, sheets[n - 1][0]), "\n".join(sheets[n - 1][1]))
                for n in parse_pages(pages, len(sheets))]
    if ext in TEXT_EXT:
        with open(path, encoding="utf-8", errors="replace") as f:
            return [("text", f.read())]
    if ext in TEXTUTIL_EXT:
        try:
            r = subprocess.run(["textutil", "-convert", "txt", "-stdout", path],
                               capture_output=True, text=True)
        except OSError as e:
            raise ExtractError("cannot convert with textutil (%s)" % e)
        if r.returncode != 0:
            raise ExtractError("cannot convert with textutil (%s)" % r.stderr.strip()[:200])
        return [("document", r.stdout)]
    if ext in IMAGE_EXT:
        return [("image", "[image: no text layer. Open it with the Read tool (`hub.py image` gives a viewable path).]")]
    raise ExtractError("unsupported file type %s" % (ext or "(none)"))


def info(path):
    """Overview of a file: {type, unit, count, rows:[(n, chars, pictures)], note}."""
    ext = ext_of(path)
    d = {"type": ext.lstrip("."), "unit": None, "count": None, "rows": [], "note": ""}
    if ext == ".pdf":
        reader = _reader(path)
        d.update(unit="page", count=len(reader.pages))
        for i, page in enumerate(reader.pages, 1):
            d["rows"].append((i, len(_page_text(page).strip()), _page_images(page)))
    elif ext == ".pptx":
        slides = pptx_slides(path)
        d.update(unit="slide", count=len(slides))
        for i, s in enumerate(slides, 1):
            d["rows"].append((i, len(s["text"]) + len(s["notes"]), len(s["images"])))
    elif ext == ".xlsx":
        sheets = xlsx_sheets(path)
        d.update(unit="sheet", count=len(sheets))
        for i, (name, rows) in enumerate(sheets, 1):
            d["rows"].append((i, sum(len(r) for r in rows), 0))
    elif ext in IMAGE_EXT:
        d.update(unit="image", count=1, note="Image: open it with the Read tool.")
    elif ext in SUPPORTED:
        body = text(path)[0][1]
        d.update(unit="document", count=1)
        d["rows"].append((1, len(body), 0))
    else:
        raise ExtractError("unsupported file type %s" % (ext or "(none)"))
    return d


def full_text(path):
    """Whole file as one string with unit markers. Used for the change diff."""
    return "\n".join("=== %s ===\n%s\n" % (label, body) for label, body in text(path))
