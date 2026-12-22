"""Turn files in the chosen folder into text and page images, locally."""
import hashlib, os, re, shutil, subprocess, xml.etree.ElementTree as ET, zipfile
from pathlib import Path

IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff", ".webp"}
TEXT = {".txt", ".csv", ".md", ".eml", ".xml", ".tsv"}
WORD = {".docx", ".doc", ".rtf", ".odt", ".html", ".htm"}
KNOWN = {".pdf", ".xlsx"} | IMAGES | TEXT | WORD
MAX_BYTES = 60 * 1024 * 1024
MAX_PAGES = 12          # scanned pages sent as images per document


def tool(name):
    return shutil.which(name) or next((p for d in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin") if os.access(p := f"{d}/{name}", os.X_OK)), None)


def run(cmd, timeout=90):
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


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
            rel = str(p.relative_to(root))
            if p.is_symlink():
                skipped.append({"file": rel, "why": "link to another place"})
            elif p.suffix.lower() not in KNOWN:
                skipped.append({"file": rel, "why": f"file type {p.suffix or 'unknown'} is not supported"})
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


def read(path, workdir):
    """-> {"text": str, "images": [file names in workdir], "pages": int, "note": str}"""
    path, workdir = Path(path), Path(workdir)
    ext = path.suffix.lower()
    note = ""
    if ext in TEXT:
        raw = path.read_bytes()
        try:
            t = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = raw.decode("cp1252", "replace")
        return {"text": t, "images": [], "pages": 1, "note": note}
    if ext == ".xlsx":
        return {"text": xlsx(path), "images": [], "pages": 1, "note": note}
    if ext in WORD:
        r = run([tool("textutil"), "-convert", "txt", "-stdout", str(path)])
        return {"text": r.stdout.decode("utf8", "replace"), "images": [], "pages": 1, "note": note}
    if ext == ".pdf":
        r = run([tool("pdftotext"), "-layout", str(path), "-"])
        text = r.stdout.decode("utf8", "replace")
        if r.returncode and b"assword" in r.stderr:
            raise ValueError("PDF is password-protected. Save a copy without the password.")
        pages = text.split("\f")[:-1] or [text]
        if len(text.strip()) >= 60 * len(pages):
            return {"text": "\n".join(f"[page {n}]\n{p}" for n, p in enumerate(pages, 1)), "images": [], "pages": len(pages), "note": note}
        run([tool("pdftoppm"), "-r", "130", "-png", "-l", str(MAX_PAGES), str(path), str(workdir / "page")], 180)
        imgs = sorted(p.name for p in workdir.glob("page*.png"))
        if not imgs:
            raise ValueError("PDF could not be opened")
        if len(pages) > MAX_PAGES:
            note = f"Only the first {MAX_PAGES} of {len(pages)} scanned pages were read. Split the file."
        return {"text": ocr(workdir, imgs), "images": imgs, "pages": len(pages), "note": note}
    run([tool("sips"), "-s", "format", "jpeg", "-Z", "2200", str(path), "--out", str(workdir / "page.jpg")])
    if not (workdir / "page.jpg").exists():
        raise ValueError("Image could not be opened")
    return {"text": ocr(workdir, ["page.jpg"]), "images": ["page.jpg"], "pages": 1, "note": note}


def ocr(workdir, imgs):
    """Rough local OCR: used to double-check amounts, and as the only text for local models."""
    t = tool("tesseract")
    if not t:
        return ""
    langs = run([t, "--list-langs"]).stdout.decode()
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
    # wage statements print euros and cents in separate columns
    for a, b in re.findall(r"(\d{1,3}(?:\.?\d{3})*)\s+(\d{2})(?!\d)", text):
        found.add(int(a.replace(".", "")) * 100 + int(b))
    return found
