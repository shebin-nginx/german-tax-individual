"""Reads German law from the official site of the Ministry of Justice (gesetze-im-internet.de). No other source is used.

The site only shows the law in force today. So the text that belongs to a year is kept next to its rules
(law/<year>.json.gz) and the next year is compared with it. Every rule file names the text its amounts were read from.
Only public files are read, slowly, and kept for some hours. Nothing about the user is sent.
"""
import datetime as dt, gzip, hashlib, html, io, json, re, ssl, sys, threading, time, urllib.request, zipfile, zlib
from pathlib import Path
from . import store

SITE = "https://www.gesetze-im-internet.de"
LAWS = {"EStG": "estg", "SolzG": "solzg_1995", "InvStG": "invstg_2018", "EStDV": "estdv_1955", "BRKG": "brkg_2005"}
KEEP = {"SolzG": ("3", "4"), "InvStG": ("20",), "EStDV": ("70",), "BRKG": ("5",)}      # of the other laws only these paragraphs matter
_last, _lock = {}, threading.Lock()


class NoText(Exception):
    pass


def _context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def whole(raw):
    return zipfile.is_zipfile(io.BytesIO(raw))


def fetch(url, hours=12):
    """Bytes of a public zip file. At most one request per second, kept for some hours."""
    f = store.ROOT / "law" / "cache" / hashlib.sha256(url.encode()).hexdigest()[:24]
    try:
        if time.time() - f.stat().st_mtime < hours * 3600 and whole(f.read_bytes()):
            return f.read_bytes()
    except OSError:
        pass
    host = url.split("/")[2]
    with _lock:
        time.sleep(max(0, _last.get(host, 0) + 1.1 - time.time()))
        _last[host] = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Steuermappe/1 (tax rule check)"}), timeout=30, context=_context()) as r:
            raw = r.read(20_000_000)
    except OSError as e:                          # URLError is an OSError
        raise NoText(f"{host} did not answer ({getattr(e, 'code', '') or getattr(e, 'reason', e)})")
    if not whole(raw):
        raise NoText("the download is not a law file or was cut off")
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    f.write_bytes(raw)
    return raw


def plain(t):
    t = re.sub(r'(?s)<SUP class="Rec">.*?</SUP>', " ", t)                   # sentence numbers
    t = re.sub(r"(?i)</entry>", " | ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|la|dd|row|title)>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ").replace("\u202f", " ")
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\r\f]+", " ", t)).strip()


def xml(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            return z.read(next(i for i in z.infolist() if i.filename.endswith(".xml") and i.file_size < 60_000_000)).decode("utf8")
    except (zipfile.BadZipFile, zlib.error, StopIteration, UnicodeDecodeError):
        raise NoText("the download is not a law file")


def parse(raw):
    """{"pars": {"32a": text}, "state": …, "coming": [{"date", "what"}]} from the official XML download"""
    s, pars = xml(raw), {}
    for n in re.findall(r"(?s)<norm .*?</norm>", s):
        e, t = re.search(r"<enbez>§ (\w+)</enbez>", n), re.search(r"(?s)<text .*?</text>", n)
        if e and t:
            pars[e[1]] = plain(t[0])
    notes = [plain(x).replace("\n", " ") for x in re.findall(r"(?s)<standangabe.*?</standangabe>", s)]
    coming = []
    for x in notes:                               # "Änderung durch Art. 5 G v. … mWv 1.1.2025 noch nicht berücksichtigt"
        if "noch nicht berücksichtigt" in x:
            m = re.search(r"mWv (\d+)\.(\d+)\.(\d{4})", x)
            coming.append({"date": dt.date(int(m[3]), int(m[2]), int(m[1])).isoformat() if m else "", "what": x.replace("Hinweis ", "", 1)})
    return {"pars": pars, "state": next((x.replace("Stand ", "", 1) for x in notes if x.startswith("Stand")), ""), "coming": coming, "signed": signed(" ".join(notes))}


def signed(t):
    """The date of the newest law named in a note like "zuletzt geändert durch Art. 3 G v. 8.12.2026 I Nr. 371"."""
    return max((f"{y}-{int(m):02}-{int(d):02}" for d, m, y in re.findall(r"\bv\. ?(\d{1,2})\.(\d{1,2})\.(\d{4})", t)), default="")


def today():
    """All laws the calculation needs, as in force today."""
    out = {"read": dt.date.today().isoformat(), "laws": {}}
    for law, name in LAWS.items():
        x = parse(fetch(f"{SITE}/{name}/xml.zip"))
        if law in KEEP:
            x["pars"] = {k: v for k, v in x["pars"].items() if k in KEEP[law]}
        out["laws"][law] = x
    if len(out["laws"]["EStG"]["pars"]) < 150:
        raise NoText("the income tax act could not be read completely")
    return out


def everything(book):
    return "\n".join(t for x in book["laws"].values() for t in x["pars"].values())


def url(law, par):
    return f"{SITE}/{LAWS[law]}/__{par}.html"


def table_year(book):
    """The first tax year the printed tax table is for."""
    m = re.search(r"Veranlagungszeitraum (\d{4})", book["laws"]["EStG"]["pars"].get("32a", "")[:600])
    if not m:
        raise NoText("§ 32a does not say which year its table is for")
    return int(m[1])


# ---- the text that belongs to a year ----------------------------------------
def dirs():
    return [Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "rules" / "law", store.ROOT / "law"]


def load(f):
    """-> (the own name of a kept text, the text)"""
    try:
        data = gzip.decompress(f.read_bytes())
        return "text_" + hashlib.sha256(data).hexdigest()[:16], json.loads(data)
    except (OSError, EOFError, ValueError, zlib.error):
        return "", None


def kept(year):
    """The newest text that was kept for a year."""
    found = [b for d in reversed(dirs()) for b in [load(d / f"{int(year)}.json.gz")[1]] if b]
    return max(found, key=lambda b: b["read"], default=None)


def text(name):
    """The text with this name, kept here or shipped with the app."""
    places = [dirs()[1] / f"{name}.json.gz", *sorted(dirs()[0].glob("20[0-9][0-9].json.gz"))]
    return next((b for f in places for n, b in [load(f)] if n == name), None)


def keep(year, book):
    """Keep the text of a year, and once under its own name: rules must always find the text they were read from. -> that name"""
    data = json.dumps(book, ensure_ascii=False, sort_keys=True).encode()
    name = "text_" + hashlib.sha256(data).hexdigest()[:16]
    for n in (name, int(year)):
        f = dirs()[1] / f"{n}.json.gz"
        f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        f.with_suffix(".tmp").write_bytes(gzip.compress(data, mtime=0))
        store.replace(f.with_suffix(".tmp"), f)
    return name


def before(year):
    """Newest kept text of an earlier year."""
    ys = sorted({int(p.name[:4]) for d in dirs() if d.is_dir() for p in d.glob("20[0-9][0-9].json.gz")}, reverse=True)
    y = next((y for y in ys if y < year), None)
    return (y, kept(y)) if y else (None, None)


# ---- values that code can read by itself -------------------------------------
def table(text, kind):
    """Tables by year of start (§ 19, § 22, § 24a): {year: [percent, amounts…]}"""
    n, out = int(kind[-1]), {}
    for line in text.replace("| \n", "|\n").split("\n"):
        cells = [c.strip() for c in line.strip(" |").split("|")]
        i = 0
        while i + n < len(cells) + 0:
            y = re.fullmatch(r"(?:bis |ab )?(\d{4})", cells[i])
            nums = [c.replace(" ", "").replace(".", "").replace(",", ".") for c in cells[i + 1:i + 1 + n]]
            if not y or not all(re.fullmatch(r"\d+(\.\d+)?", c) for c in nums):
                i += 1
                continue
            out[y[1]] = [round(float(nums[0]) / 100, 6)] + [float(c) for c in nums[1:]]
            i += n + 1
    return out


def pension_cap(year):
    """§ 10(3) sentence 1: contribution ceiling of the miners' pension insurance x its rate, rounded up."""
    from decimal import Decimal as D
    u1 = f"{SITE}/svbezgrv_{year}/xml.zip"
    try:
        a = re.search(r"knappschaftlichen Rentenversicherung (?:auf|jährlich) (\d[\d ]*) Euro", " ".join(_all(u1).split()))
    except NoText:
        a = None
    if not a:
        raise NoText(f"the contribution ceilings of {year} are not published yet")
    rate = None
    for name in ("rvbeitrsbek", "bsv"):               # a notice if the rate stays, an ordinance if it changes
        try:
            b = re.search(r"knappschaftlichen Rentenversicherung (?:beträgt )?(\d+,\d+) (?:Prozent|%|vom Hundert)", " ".join(_all(f"{SITE}/{name}_{year}/xml.zip").split()))
        except NoText:
            continue
        if b:
            rate = D(b[1].replace(",", "."))
            break
    if rate is None:
        raise NoText(f"the contribution rate of {year} was not found")
    top = D(a[1].replace(" ", ""))
    return {"v": int((top * rate / 100).to_integral_value("ROUND_CEILING")), "q": f"{a[0]}; {b[0]}", "u": u1.replace("xml.zip", "index.html"), "s": "computed"}


def _all(u):
    return plain(xml(fetch(u, 24 * 30)))


# ---- is a quote, and a number, really in the text? -------------------------
_same = {ord(c): "*" for c in "·•⋅"} | {ord(c): "-" for c in "–−"} | {ord(c): None for c in "\"'„“”’‚‘.|" + "".join(filter(str.isspace, map(chr, range(0x3001))))}


def squash(t):
    """Without spaces, quotation marks and dots, so that two prints of one sentence are equal."""
    return t.lower().translate(_same)


def has_quote(quote, t):
    q = squash(quote)
    return len(q) >= 8 and q in squash(t)


WORDS = {"zwei drittel": 2 / 3, "ein drittel": 1 / 3, "hälfte": .5, "ein fünftel": .2, "ein viertel": .25, "drei viertel": .75, "fünffache": 5, "fünftel": 5}


def numbers(t):
    out = set()
    for m in re.findall(r"\d+(?:[. ]\d{3})*(?:,\d+)?", t):
        for p in {m, *m.split(" "), m.replace(" ", "")}:
            p = p.replace(" ", "").replace(".", "").replace(",", ".")
            if p.strip("."):
                out.add(round(float(p), 6))
    low = t.lower()
    return out | {v for w, v in WORDS.items() if w in low}


def has_number(v, t):
    """v as the law prints it: 0.2 may be written as 20 percent or as a word."""
    v, n = float(v), numbers(t)
    return any(abs(a - b) < 1e-4 for a in (v, v * 100) for b in n)
