"""Turn files in the chosen folder into text and page images, locally."""
import hashlib, html, os, re, shutil, subprocess, sys, threading, xml.etree.ElementTree as ET, zipfile
from pathlib import Path

WINDOWS = sys.platform == "win32"
IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".heif", ".tif", ".tiff", ".webp"}
TEXT = {".txt", ".csv", ".md", ".eml", ".xml", ".tsv"}
WORD = {".docx", ".rtf", ".odt", ".html", ".htm"}
KNOWN = {".pdf", ".xlsx"} | IMAGES | TEXT | WORD
MAX_BYTES = 60 * 1024 * 1024
MAX_PAGES = 12          # scanned pages sent as images per document


def tool(name):
    """Path of a program. Apps started from the desktop get a short PATH, so the usual places are searched too."""
    home = Path.home()
    dirs = ([home / ".local/bin", Path(os.environ.get("APPDATA", home)) / "npm", Path(os.environ.get("LOCALAPPDATA", home)) / "Programs",
             Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Tesseract-OCR", Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "nodejs"] if WINDOWS else
            [home / ".local/bin", home / ".claude/local", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / ".npm-global/bin", home / ".bun/bin", home / ".volta/bin", Path("/usr/bin"), Path("/bin"), Path("/snap/bin"), *sorted((home / ".nvm/versions/node").glob("*/bin"), reverse=True)])
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(map(str, dirs)))


def run(cmd, timeout=90, **k):
    """Start a helper program without opening a console window on Windows."""
    if WINDOWS:
        k["creationflags"] = subprocess.CREATE_NO_WINDOW
    here = os.path.dirname(str(cmd[0]))                 # a CLI installed with npm needs the node beside it
    env = {**os.environ, "PATH": os.pathsep.join(x for x in (os.environ.get("PATH", ""), here, "/usr/local/bin" if not WINDOWS else "") if x)}
    return subprocess.run(cmd, capture_output=True, timeout=timeout, **{"env": env, **k})


def listing(folder):
    """(readable files, skipped files with the reason). Nothing is skipped silently."""
    root = Path(folder).resolve()
    ok, skipped = [], []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for n in sorted(files):
            if n.startswith(".") or n.startswith("~$"):
                continue
            p = Path(base) / n
            rel = p.relative_to(root).as_posix()     # "/" inside the app on every system
            if p.is_symlink():
                skipped.append({"file": rel, "why": "link to another place"})
            elif p.suffix.lower() not in KNOWN:
                skipped.append({"file": rel, "why": "old Word file: save it as PDF or .docx" if p.suffix.lower() == ".doc" else "unpack it first" if p.suffix.lower() in (".zip", ".rar", ".7z") else f"file type {p.suffix or 'unknown'} is not supported"})
            elif p.stat().st_size > MAX_BYTES:
                skipped.append({"file": rel, "why": "larger than 60 MB"})
            elif p.stat().st_size == 0:
                skipped.append({"file": rel, "why": "empty file"})
            else:
                ok.append(rel)
    return ok, skipped


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def xlsx(path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 300 * 1024 * 1024:
            raise ValueError("spreadsheet is too large when unpacked")
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
            out.append(f"[{n.split('/')[-1]}]")
            for row in ET.fromstring(z.read(n)).iter(ns + "row"):
                cells = []
                for c in row.iter(ns + "c"):
                    v = c.find(ns + "v")
                    t = v.text if v is not None else "".join(x.text or "" for x in c.iter(ns + "t"))
                    cells.append(shared[int(t)] if c.get("t") == "s" and t else t or "")
                out.append(" | ".join(cells))
    return "\n".join(out)


PDF = threading.Lock()                       # the PDF library must not be used by two threads at once


def layout(page):
    """Text of a PDF page with its columns kept, like on paper: forms are unreadable without them."""
    tp = page.get_textpage()
    rows, n = [], tp.count_chars()
    text = tp.get_text_range() if n else ""
    if len(text) != n:                       # characters and positions do not match one to one
        return text
    boxes = []
    for i, ch in enumerate(text):
        if ch.isspace() or ch == "\ufffe":
            continue
        # loose boxes: the full height of the font and the full step to the next character, so that
        # commas sit on the same line as digits and a narrow "1" leaves no gap
        x0, y0, x1, y1 = tp.get_charbox(i, loose=True)
        if x1 > x0 and y1 > y0:
            boxes.append((x0, (y0 + y1) / 2, x1, y1 - y0, ch, i))
    if not boxes:
        return text
    size = sorted(b[3] for b in boxes)[len(boxes) // 2]
    for b in sorted(boxes, key=lambda b: (-b[1], b[0])):
        row = min(rows[-6:], key=lambda r: abs(r[0] - b[1]), default=None)
        if row and abs(row[0] - b[1]) < size * 0.4:
            row[1].append(b)
        else:
            rows.append([b[1], [b]])
    wide = sorted(b[2] - b[0] for b in boxes)[len(boxes) // 2]
    out = []
    for _, cs in rows:
        line, last = "", None
        for c in sorted(cs):
            if last is not None:
                gap = c[0] - last[2]
                spaced = last[5] < c[5] and text[last[5] + 1:c[5]].isspace()
                if gap > wide * 0.45 or (spaced and gap > -wide * 0.3):
                    line += " " * max(1, min(12, round(gap / wide)))
            line += c[4]
            last = c
        out.append(line)
    return "\n".join(out)


def pdf(path, workdir=None, first=MAX_PAGES, dpi=130):
    """-> texts of all pages; with a workdir also pictures of the first pages, when the text is only a scan"""
    import pypdfium2 as pdfium
    with PDF:
        try:
            doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise ValueError("PDF is password-protected. Save a copy without the password." if "assword" in str(e) else "PDF could not be opened")
        try:
            texts = []
            for i in range(len(doc)):
                texts.append(layout(doc[i]))
            imgs = []
            if workdir and len("".join(texts).strip()) < 60 * len(texts):
                for i in range(min(first, len(doc))):
                    name = f"page-{i + 1:02d}.png"
                    im = doc[i].render(scale=dpi / 72).to_pil()
                    im.thumbnail((2400, 2400))
                    im.save(Path(workdir) / name)
                    imgs.append(name)
            return texts, imgs
        finally:
            doc.close()


def picture(path, out, size=2200):
    from PIL import Image, ImageOps
    if Path(path).suffix.lower() in (".heic", ".heif"):
        import pi_heif
        pi_heif.register_heif_opener()
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((size, size))
            im.save(out, quality=88)
    except Exception:
        raise ValueError("Image could not be opened")


def word(path):
    ext = Path(path).suffix.lower()
    if ext in (".docx", ".odt"):
        with zipfile.ZipFile(path) as z:
            name = "word/document.xml" if ext == ".docx" else "content.xml"
            if z.getinfo(name).file_size > 100 * 1024 * 1024:
                raise ValueError("document is too large when unpacked")
            t = z.read(name).decode("utf8", "replace")
        t = re.sub(r"<(w:tab|text:tab)\b[^>]*>|</w:tc>|</table:table-cell>", "\t", t)
        return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(w:p|text:p|text:h)>|<w:br\b[^>]*>", "\n", t)))
    raw = Path(path).read_bytes()
    if ext == ".rtf":
        t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]).decode("cp1252", "replace"), raw.decode("latin-1"))
        t = re.sub(r"\\u(-?\d+) ?\??", lambda m: chr(int(m[1]) % 65536), t)
        t = re.sub(r"\{\\\*?\\?(fonttbl|colortbl|stylesheet|info|pict)[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", t)
        return re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", re.sub(r"\\(par|line|row)\b ?", "\n", re.sub(r"\\(tab|cell)\b ?", "\t", t)))
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", plain(raw))
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", t)))


def plain(raw):
    for enc in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("cp1252", "replace")


def text_of(path):
    """Only the text, without pictures or OCR. Fast; empty for scans."""
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        return "\n".join(pdf(path)[0])
    if ext == ".xlsx":
        return xlsx(path)
    return word(path) if ext in WORD else plain(Path(path).read_bytes()) if ext in TEXT else ""


def read(path, workdir):
    """-> {"text": str, "images": [file names in workdir], "pages": int, "note": str}"""
    path, workdir = Path(path), Path(workdir)
    ext = path.suffix.lower()
    if ext == ".pdf":
        texts, imgs = pdf(path, workdir)
        own = "\n".join(f"[page {n}]\n{p}" for n, p in enumerate(texts, 1) if p.strip() or not imgs)
        if not imgs:
            return {"text": own, "images": [], "pages": len(texts), "note": ""}
        seen, size = ocr(workdir, imgs), lambda t: sum(c.isalnum() for c in t)
        note = f"Only the first {MAX_PAGES} of {len(texts)} scanned pages were read. Split the file." if len(texts) > MAX_PAGES else ""
        return {"text": own if size(own) * 2 >= size(seen) else seen, "images": imgs, "pages": len(texts), "note": note}   # a short PDF is not a scan
    if ext in IMAGES:
        picture(path, workdir / "page.jpg")
        return {"text": ocr(workdir, ["page.jpg"]), "images": ["page.jpg"], "pages": 1, "note": ""}
    return {"text": text_of(path), "images": [], "pages": 1, "note": ""}


def ocr(workdir, imgs):
    """Rough local OCR: used to double-check amounts, and as the only text for local models."""
    t = tool("tesseract")
    if not t:
        return ""
    langs = run([t, "--list-langs"]).stdout.decode("utf8", "replace")
    lang = "deu+eng" if "deu" in langs else "eng"
    out = []
    for n, i in enumerate(imgs, 1):
        try:
            out.append(f"[page {n}]\n" + run([t, str(Path(workdir) / i), "-", "-l", lang], 60).stdout.decode("utf8", "replace"))
        except subprocess.TimeoutExpired:
            pass
    return "\n".join(out)


def amounts(text):
    """All money-like numbers in a text, in cents."""
    found = set()
    for m in re.findall(r"\d[\d.,'\u00a0 ]*\d|\d", text):
        for part in {m, *re.split(r"\s+", m)}:
            s = re.sub(r"[\s\u00a0']", "", part).strip(".,")
            if not s:
                continue
            k = re.match(r"^(.*?)(?:[.,](\d{2}))?$", s)
            whole, dec = k.group(1), k.group(2)
            w = re.sub(r"[.,]", "", whole)
            if w.isdigit() and len(w) < 13:
                found.add(int(w) * 100 + int(dec or 0))
                if re.fullmatch(r"\d{1,3}\.\d{5}", s):      # euros and cents in columns without a gap: 77.09771
                    found.add(int(w))
    # wage statements print euros and cents in separate columns
    for a, b in re.findall(r"(\d{1,3}(?:\.?\d{3})*)\s+(\d{2})(?!\d)", text):
        found.add(int(a.replace(".", "")) * 100 + int(b))
    return found
