"""Turn files in the chosen folder into text and page images, locally."""
import base64, datetime as dt, email, email.policy, hashlib, html, html.parser, math, os, re, shutil, subprocess, sys, threading, xml.etree.ElementTree as ET, zipfile
from collections import Counter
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
    closed = lambda e: skipped.append({"file": Path(e.filename).relative_to(root).as_posix(), "why": "this folder could not be opened"})
    for base, dirs, files in os.walk(root, onerror=closed, followlinks=False):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for n in sorted(files):
            if n.startswith(".") or n.startswith("~$"):
                continue
            p = Path(base) / n
            rel = p.relative_to(root).as_posix()     # "/" inside the app on every system
            if any("\ud800" <= ch <= "\udfff" for ch in rel):
                skipped.append({"file": rel.encode("utf8", "replace").decode(), "why": "the name has characters this system cannot read. Rename the file"})
            elif p.is_symlink():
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


def cell(t, day, start):
    """A number the way Excel shows it. A date is stored as a count of days, 49.90 as 49.9."""
    try:
        v = float(t)
        return (start + dt.timedelta(days=int(v))).isoformat() if day else f"{v:.2f}" if "." in t and abs(v - round(v, 2)) < 1e-7 else t
    except (ValueError, OverflowError):
        return t


def day_styles(z, ns):
    """The cell styles that show a date."""
    if "xl/styles.xml" not in z.namelist():
        return set()
    s = ET.fromstring(z.read("xl/styles.xml"))
    ids = {*map(str, (*range(14, 18), 22, *range(27, 37), *range(50, 59)))}
    ids |= {f.get("numFmtId") for f in s.iter(ns + "numFmt") if re.search("[dy]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode") or "").lower())}
    return {str(n) for xfs in s.iter(ns + "cellXfs") for n, x in enumerate(xfs) if x.get("numFmtId") in ids}


def xlsx(path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 300 * 1024 * 1024:
            raise ValueError("spreadsheet is too large when unpacked")
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        days, book = day_styles(z, ns), z.read("xl/workbook.xml") if "xl/workbook.xml" in z.namelist() else b""
        start = dt.date(1904, 1, 1) if re.search(rb'date1904="(1|true)"', book) else dt.date(1899, 12, 30)
        for n in sorted(x for x in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", x)):
            out.append(f"[{n.split('/')[-1]}]")
            for row in ET.fromstring(z.read(n)).iter(ns + "row"):
                cells = []
                for c in row.iter(ns + "c"):
                    v = c.find(ns + "v")
                    t = v.text if v is not None else "".join(x.text or "" for x in c.iter(ns + "t"))
                    cells.append(shared[int(t)] if c.get("t") == "s" and t else cell(t, c.get("s") in days, start) if t and c.get("t", "n") == "n" else t or "")
                out.append(" | ".join(cells))
    return "\n".join(out)


PDF = threading.Lock()                       # the PDF library must not be used by two threads at once


def layout(page):
    """Text of a PDF page with its columns kept, like on paper: forms are unreadable without them."""
    import pypdfium2.raw as c
    tp = page.get_textpage()
    n = tp.count_chars()
    text = tp.get_text_range() if n else ""
    if len(text) != n:                       # characters and positions do not match one to one
        return text
    # a sheet can lie on its side, and along its edge something can be printed the other way: letters that stand the same way are read together
    ways = {}
    for i, ch in enumerate(text):
        if not ch.isspace() and ch != "\ufffe":
            ways.setdefault((round(c.FPDFText_GetCharAngle(tp, i) / (math.pi / 2)) + 2 * (c.FPDFText_GetFontSize(tp, i) < 0)) % 4, []).append(i)
    return "\n".join(lines(page, tp, text, *w) for w in sorted(ways.items(), key=lambda w: -len(w[1]))) or text


def lines(page, tp, text, way, letters):
    import pypdfium2.raw as c
    turn = {1: lambda a, b, c, d: (-d, a, -b, c), 2: lambda a, b, c, d: (-c, -d, -a, -b), 3: lambda a, b, c, d: (b, -c, d, -a)}.get(way, lambda *b: b)
    boxes, rows = [], []
    for i in letters:
        ch = text[i]
        # loose boxes: the full height of the font and the full step to the next character, so that
        # commas sit on the same line as digits and a narrow "1" leaves no gap
        x0, y0, x1, y1 = turn(*tp.get_charbox(i, loose=True))
        if x1 > x0 and y1 > y0:
            boxes.append((x0, (y0 + y1) / 2, x1, y1 - y0, ch, i))
    if not boxes:
        return "".join(text[i] for i in letters)
    if any(o.type == c.FPDF_PAGEOBJ_IMAGE for o in page.get_objects(max_depth=2)):        # a scan can lie a little askew: take the slope at which its letters fall into the fewest rows
        high = sorted(b[3] for b in boxes)[len(boxes) // 2] or 1
        neat = {t: sum(v * v for v in Counter(round((b[1] - t / 400 * b[0]) / high * 2) for b in boxes).values()) for t in range(-24, 25)}
        best = max(neat, key=lambda t: (neat[t], -abs(t)))
        if neat[best] > neat[0] * 1.2:
            boxes = [(x0, y - best / 400 * x0, *b) for x0, y, *b in boxes]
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


def bare(page, text):
    """A page whose content is a picture: scanned, or text that cannot be copied out. Not a page that is empty or just short."""
    import pypdfium2.raw as c
    if len(text.strip()) >= 60:
        return False
    kinds = [o.type for o in page.get_objects(max_depth=2)]
    return any(k != c.FPDF_PAGEOBJ_TEXT for k in kinds) or bool(kinds) and not text.strip()


def pdf(path, workdir=None, dpi=130):
    """-> (text of every page, names of the pictures, number of scanned pages). With a workdir, scanned pages are drawn as pictures."""
    import pypdfium2 as pdfium, pypdfium2.raw as c
    with PDF:
        try:
            doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise ValueError("PDF is password-protected. Save a copy without the password." if "assword" in str(e) else "PDF could not be opened")
        try:
            doc.init_forms()
            for i in range(len(doc)):            # what was typed into a form or put on top of the page is part of it. Only in memory, the file stays as it is
                page = doc[i]
                if c.FPDFPage_GetAnnotCount(page):
                    c.FPDFPage_Flatten(page, c.FLAT_NORMALDISPLAY)
            texts = [layout(doc[i]) for i in range(len(doc))]
            scans, imgs = [i for i, t in enumerate(texts) if bare(doc[i], t)] if workdir else [], []
            for i in scans[:MAX_PAGES]:
                im = doc[i].render(scale=dpi / 72).to_pil()
                im.thumbnail((2400, 2400))
                imgs.append(f"page-{i + 1:02d}.png")
                im.save(Path(workdir) / imgs[-1])
            return texts, imgs, len(scans)
        finally:
            doc.close()


def flat(im):
    """An ordinary picture on white. A 16-bit scan would turn all white, a see-through one all black."""
    from PIL import Image
    if im.mode.startswith(("I", "F")):
        im = im.convert("F")
        top = max(im.getextrema()[1], 1)
        im = im.point(lambda v: v * (255 / top)).convert("L")
    if "A" in im.getbands() or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    return im.convert("RGB")


def picture(path, workdir, size=2200):
    """-> (names of the pictures, number of pages): one for a photo, one for every page of a TIFF"""
    from PIL import Image, ImageOps
    ext, out = Path(path).suffix.lower(), []
    if ext in (".heic", ".heif"):
        import pi_heif
        pi_heif.register_heif_opener()
    try:
        with Image.open(path) as im:
            n = getattr(im, "n_frames", 1) if ext in (".tif", ".tiff") else 1
            for k in range(min(n, MAX_PAGES)):
                if n > 1:
                    im.seek(k)
                p = flat(ImageOps.exif_transpose(im))
                p.thumbnail((size, size))
                out.append(f"page-{k + 1:02d}.jpg")
                p.save(Path(workdir) / out[-1], quality=88)
            return out, n
    except Exception:
        raise ValueError("Image could not be opened")


class HTML(html.parser.HTMLParser):
    """The text of a web page or mail, without scripts."""
    def __init__(self):
        super().__init__()
        self.out, self.off = [], 0

    def handle_starttag(self, tag, attrs):
        self.off += tag in ("script", "style")
        self.out.append("\n" if tag == "br" else " ")

    def handle_endtag(self, tag):
        self.off = max(0, self.off - (tag in ("script", "style")))
        self.out.append("\n" if re.fullmatch(r"p|div|tr|li|h\d", tag) else " ")

    def handle_data(self, data):
        if not self.off:
            self.out.append(data)


def word(path):
    ext = Path(path).suffix.lower()
    if ext in (".docx", ".odt"):
        with zipfile.ZipFile(path) as z:
            name = "word/document.xml" if ext == ".docx" else "content.xml"
            if z.getinfo(name).file_size > 100 * 1024 * 1024:
                raise ValueError("document is too large when unpacked")
            t = z.read(name).decode("utf8", "replace")
        t = re.sub(r"<(w:tab|text:tab)\b[^<>]*>|</w:tc>|</table:table-cell>", "\t", t)
        return html.unescape(re.sub(r"<[^<>]+>", "", re.sub(r"</(w:p|text:p|text:h)>|<w:br\b[^<>]*>", "\n", t)))
    raw = Path(path).read_bytes()
    if ext == ".rtf":
        t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]).decode("cp1252", "replace"), raw.decode("latin-1"))
        t = re.sub(r"\\u(-?\d+) ?\??", lambda m: chr(int(m[1]) % 65536), t)
        t = re.sub(r"\{\\\*?\\?(fonttbl|colortbl|stylesheet|info|pict)[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", t)
        return re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", re.sub(r"\\(par|line|row)\b ?", "\n", re.sub(r"\\(tab|cell)\b ?", "\t", t)))
    return web(plain(raw))


def web(code):
    t = HTML()
    t.feed(code)
    t.close()
    return "".join(t.out)


def shown(part):
    """Is this part of a mail text that the mail program shows, and not a file?"""
    return part.get_content_type() in ("text/plain", "text/html") and not part.is_attachment()


def said(m):
    """The text of a mail as a person sees it, also of a mail that was forwarded with it. Of several versions of one text
    the one with the most amounts is taken: the other one is often empty or only a hint."""
    head = "".join(f"{k}: {m[k]}\n" for k in ("Subject", "From", "Date") if m[k])
    if m.is_multipart():
        texts = [said(x) for x in m.iter_parts()]
        if m.get_content_subtype() == "alternative":
            texts = [max(reversed(texts), key=lambda t: (len(re.findall(r"\d[.,]\d\d(?!\d)|€|\bEUR\b", t)), len(t.split())), default="")]
        return "\n".join([head, *texts])
    if not shown(m):
        return head
    data = m.get_payload(decode=True)
    try:
        t = data.decode(m.get_content_charset() or "utf8")
    except (LookupError, UnicodeDecodeError):
        t = plain(data)
    return "\n".join([head, re.sub(" +", " ", web(t)) if m.get_content_subtype() == "html" else t])


def mail(path):
    """-> (what a saved mail says, names of its attachments)"""
    raw = Path(path).read_bytes()
    try:
        m = email.message_from_bytes(raw, policy=email.policy.default)
        for a in m.walk():                       # an attached mail that was packed like a file: the parser leaves it packed
            if a.get_content_type() == "message/rfc822" and str(a["Content-Transfer-Encoding"] or "").strip().lower() == "base64":
                a.set_payload([email.message_from_bytes(base64.b64decode(a.get_payload(0).get_payload()), policy=email.policy.default)])
        names, out = [a.get_filename() or a.get_content_type() for a in m.walk() if not a.is_multipart() and not shown(a) and (a.get_filename() or a.get_content_maintype() != "text")], said(m)
        return (out if out.strip() or names else plain(raw)), names
    except Exception:                            # not a proper mail: show it as it is
        return plain(raw), []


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
    if ext == ".eml":
        return mail(path)[0]
    return word(path) if ext in WORD else plain(Path(path).read_bytes()) if ext in TEXT else ""


def read(path, workdir):
    """-> {"text": all that is known of the text, "typed": without the scanned pages, "images": [file names in workdir], "pages": int, "note": str}"""
    path, workdir = Path(path), Path(workdir)
    ext = path.suffix.lower()
    if ext == ".pdf":
        texts, imgs, scans = pdf(path, workdir)
        pages, typed = len(texts), "\n".join(f"[page {n}]\n{p}" for n, p in enumerate(texts, 1) if p.strip() or not imgs)
    elif ext in IMAGES:
        imgs, pages = picture(path, workdir)
        scans, typed = pages, ""
    else:
        imgs, pages, scans, typed = [], 1, 0, text_of(path)
    note = f"Only the first {MAX_PAGES} of {scans} scanned pages were read. Split the file." if scans > MAX_PAGES else ""
    names = mail(path)[1] if ext == ".eml" else []
    if names:
        note = f"Not read: the attachment {names[0]}. Save it as a file in the folder." if len(names) == 1 else f"Not read: the attachments {', '.join(names)}. Save them as files in the folder."
    return {"text": "\n".join(t for t in (typed, ocr(workdir, imgs) if imgs else "") if t), "typed": typed, "images": imgs, "pages": pages, "note": note}


def ocr(workdir, imgs):
    """Rough local OCR: used to double-check amounts, and as the only text for local models."""
    t = tool("tesseract")
    if not t:
        return ""
    langs = run([t, "--list-langs"]).stdout.decode("utf8", "replace")
    lang = "deu+eng" if "deu" in langs else "eng"
    out = []
    for i in imgs:
        try:
            out.append(f"[page {int(re.search(r'[0-9]+', i)[0])}]\n" + run([t, str(Path(workdir) / i), "-", "-l", lang], 60).stdout.decode("utf8", "replace"))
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
                if re.fullmatch(r"\d{1,3}\.\d{5}", s):      # euros and cents in columns without a gap: 41.23456
                    found.add(int(w))
    # wage statements print euros and cents in separate columns
    for a, b in re.findall(r"(\d{1,3}(?:\.?\d{3})*)\s+(\d{2})(?!\d)", text):
        found.add(int(a.replace(".", "")) * 100 + int(b))
    if re.search("lohnsteuer|bruttoarbeitslohn", text, re.I) and re.search(r"(?<![\d.,])\d{1,3}\.\d{5}(?![\d.,])", text):          # no gap between them on this paper: 12300 is 123.00
        found |= {int(n) for n in re.findall(r"(?<![\d.,])\d{3,5}(?![\d.,])", text)}
    return found
