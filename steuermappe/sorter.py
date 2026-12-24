"""Which tax year and which group does every file of a folder belong to? And, if wanted, move them into year folders.

The first look needs no AI and nothing leaves the computer: the period printed on the paper counts most, then the folder a
person put it in, then the dates in the text, then the file name. What stays unclear is asked, never guessed silently.
"""
import concurrent.futures as cf, datetime as dt, os, re, tempfile
from collections import Counter
from pathlib import Path
from . import documents, store

GROUPS = {  # id: (label, folder name, words that point to it)
    "office": ("Letters from the tax office", "11_tax-office", r"bescheid für 20\d\d|einkommensteuerbescheid|steuerbescheid|vorauszahlungsbescheid|einkommensteuererklärung|hauptvordruck|elster.?übertragungsprotokoll"),
    "wages": ("Wages", "1_wages", r"lohnsteuerbescheinigung|lstb|entgeltabrechnung|gehaltsabrechnung|lohnabrechnung|verdienstabrechnung|payslip|salary slip|wage.?(certificate|statement)|arbeitslosengeld|elterngeld|krankengeld|kurzarbeit|abfindung|rentenbezugsmitteilung|leistungsnachweis"),
    "insurance": ("Insurance and pension", "2_insurance-and-pension", r"beitragsbescheinigung|beitragsrechnung|versicherungs(schein|nummer|beitrag)|haftpflicht|krankenkasse|krankenversicherung|rentenversicherung|riester|rürup|basisrente|altersvorsorge|unfallversicherung|berufsunfähigkeit|insurance (policy|premium|certificate)"),
    "family": ("Children and family", "3_children-and-family", r"kindergeld|familienkasse|\bkita\b|kindergarten|kindertages|\bhort\b|schulgeld|betreuungskosten|birth certificate|geburtsurkunde|marriage certificate|heiratsurkunde|eheurkunde|unterhaltserklärung|maint[ae]?n[ae]?nce|unterhalt\b|household certificate"),
    "travel": ("Travel", "4_travel", r"boarding pass|bordkarte|e-?ticket|flight|flug\b|flugbuchung|airlines?\b|emirates|lufthansa|itinerary|\bpnr\b|deutsche bahn|fahrkarte|sitzplatz|reiseverbindung|bvg|jobticket|deutschlandticket|monatskarte|hotel|booking\.com|umzug|spedition"),
    "transfers": ("Money transfers", "5_money-transfers", r"transfer confirmation|\bwise\b|transferwise|western union|remitly|moneygram|überweisung(?:en\b|sbeleg|sbestätigung)|swift|remittance|converted and sent|kontoauszug|umsatzübersicht|account statement|bank statement|transfer"),
    "home": ("Home and property", "6_home", r"nebenkosten|betriebskosten|hausgeld|handwerker|schornsteinfeger|mietvertrag|miete\b|grundsteuer|eigentümer|darlehen|schuldzinsen|gebäudeversicherung|heizung|sanitär|elektriker|maler\b|kaufvertrag|notar|hausverwaltung|schuttverpackung|gartenpflege|haushaltshilfe|minijob-zentrale"),
    "invest": ("Investments", "7_investments", r"jahressteuerbescheinigung|steuerbescheinigung|kapitalertr|dividende|wertpapier|depot|broker|freistellungsauftrag|erträgnisaufstellung|activity statement|realized|trade confirmation|krypto|bitcoin|coinbase"),
    "health": ("Medical and care", "9_medical-and-care", r"arztrechnung|zahnarzt|zahnersatz|apotheke|rezept|krankenhaus|klinik|brille|optiker|physiotherap|pflegegrad|pflegekasse|schwerbehindert|hörgerät|liquidation|patient"),
    "donations": ("Donations and memberships", "10_donations", r"zuwendungsbestätigung|spende|donation|gewerkschaft|mitgliedsbeitrag|verdi|ig metall"),
    "work": ("Work and study", "8_work-and-study", r"fortbildung|weiterbildung|kursgebühr|semesterbeitrag|studien(gebühr|bescheinigung)|immatrikulation|universit|tuition|college|laptop|notebook|monitor|bürostuhl|schreibtisch|arbeitsmittel|fachliteratur|bewerbung|steuerberat|dienstreise|reisekosten|arbeitszimmer"),
    "other": ("Other", "12_other", r"(?!)"),
}
SEVERAL, COPIES, NOTTAX = "several-years", "duplicates", "not-for-taxes"
YEAR = r"(20[0-4]\d)"
PERIOD = [re.compile(p, re.I) for p in (
    r"(?:bescheinigung|abrechnung|aufstellung|übersicht|bestätigung|statement|certificate|nachweis|bescheid|erklärung|summary|report)\w{0,30}\s+(?:für|for|über|of)?\s*(?:das\s+|the\s+)?(?:kalender|steuer|abrechnungs|beitrags|tax|calendar|financial)?\s?(?:jahr|year)?\s*" + YEAR + r"(?!\d|[.\-/]\d)",
    r"(?:kalenderjahr|steuerjahr|veranlagungszeitraum|abrechnungsjahr|beitragsjahr|versicherungsjahr|tax year|calendar year|financial year)e?s?\s*:?\s*" + YEAR + r"(?!\d)",
    r"(?:im|für das|in dem|during the|for the)\s+(?:jahre?|year)\s+" + YEAR + r"(?!\d)",
    r"0?1\.0?1\.(?:" + YEAR + r")?\s*(?:-|–|bis|to)\s*31\.12\.\s?" + YEAR,
    r"(?:tag|datum) der (?:geld)?(?:zuwendung|spende)\b[\s\S]{0,120}?\d{1,2}\.\s?\d{1,2}\.\s?" + YEAR)]
MONTHS = "jan feb mar mär mrz apr may mai jun jul aug sep oct okt nov dec dez".split()
DATE = re.compile(r"(?<!\d)(?:\d{1,2}[./]\s?\d{1,2}[./]\s?" + YEAR + r"|" + YEAR + r"-\d\d-\d\d|(?:\d{1,2}\.?\s+)?(?:" + "|".join(MONTHS) + r")[a-zä]{0,7}\.?,?\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?" + YEAR + r")(?!\d)", re.I)
SHORT = [(re.compile(r"(?<!\d)(\d{1,2})([ /-]?)(" + "|".join(MONTHS) + r")\2'?(?:20)?(\d\d)(?![\w:]|[.,]\d)(?! ?(?:€|%|(?:kg|h|am|pm|eur|euro|hours|min|std|stunden|uhr|x|pieces|stück|nights)\b))", re.I), r"\1 \3 20\4"),      # 15AUG24 on a ticket
         (re.compile(r"(?<![\d./])(0?[1-9]|[12]\d|3[01])([./])(0?[1-9]|1[0-2])\2(\d\d)(?![\w./])"), r"\1.\3.20\4")]                                                      # 03.11.25 on a receipt
PRINTED = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{2,4},\s+\d{1,2}:\d\d")          # header a browser prints: the day it was printed
BORN = re.compile(r"(?:geb(?:oren|urtsdatum|\.)?|date of birth|born|dob)\W{0,12}(?:am\s+)?[\d./ -]{6,12}", re.I)
_DAY, _YEARS = r"\d{1,2}\.\s?(?:\d{1,2}\.|[a-zä]+)\s?20\d\d", r"20\d\d(?:\s*(?:bis|und|-|–|,)\s*20\d\d)*"
CHARITY = re.compile(rf"(?:freistellungs|körperschaftsteuer)bescheid(?:.{{0,200}}?vom\s+{_DAY}(?:.{{0,60}}?für.{{0,60}}?{_YEARS})?|.{{0,60}}?für.{{0,60}}?{_YEARS})|bescheid\s+vom\s+{_DAY}(?=.{{0,80}}§\s*60\s?a)", re.I | re.S)  # a donation receipt names the charity's own tax notice
TABLES = {".csv", ".xlsx"}


def evidence(text, ext=""):
    """What the text itself says. Holds no personal data, so it can be kept."""
    text = re.sub(r"\S{120,}", " ", text)                 # code or pictures inside a mail: nothing to read, and slow to search
    t = re.sub(r"[ \t\u00a0]+", " ", CHARITY.sub(" ", BORN.sub(" ", PRINTED.sub(" ", text))))
    for rx, full in SHORT:
        t = rx.sub(full, t)
    top = dt.date.today().year + 1
    ok = lambda y: 2000 <= int(y) <= top
    period = Counter(y for rx in PERIOD for m in rx.finditer(t) for y in {g for g in m.groups() if g and ok(g)})
    dates = Counter(y for m in DATE.finditer(t) for y in m.groups() if y and ok(y))
    low = t.lower()
    title = low.strip()[:220]                            # what a paper is stands at its top; a wage statement also names health insurance
    if ext in TABLES and re.search(r"verwendungszweck|buchungstag|buchungstext|valuta|empfänger|auftraggeber", title):
        title += " kontoauszug"
    groups = {g: len({m.group(0) for m in re.finditer(v[2], low[:20000])}) + (3 if g != "transfers" or ext not in TABLES else 6) * bool(re.search(v[2], title)) for g, v in GROUPS.items()}
    return {"period": dict(period), "dates": dict(dates), "groups": {k: n for k, n in groups.items() if n}, "text": len(text.strip()) >= 40, "table": ext in TABLES}


def look(path, h):
    """Evidence of one file, kept by content (h) so that a second look is free."""
    e = store.cached(f"look7-{h}")
    if e is None:
        ext, scan = Path(path).suffix.lower(), False
        text = documents.text_of(path)
        if len(text.strip()) < 40 and ext in documents.IMAGES | {".pdf"} and documents.tool("tesseract"):
            with tempfile.TemporaryDirectory(prefix="steuermappe-") as w:
                text, scan = documents.read(path, w)["text"], True
        e = {**evidence(text, ext), "scan": scan}
        store.cache(f"look7-{h}", e)
    return e


def years_in(name):
    return {int(y) for y in re.findall(r"(?<!\d)(20[0-4]\d)(?!\d)", name)}


def words(name):
    """A file name as text, also with ue, oe and ae read as umlauts."""
    n = re.sub(r"[_\-.]+", " ", name.lower())
    return n + "\n" + n.replace("ue", "ü").replace("oe", "ö").replace("ae", "ä")


def decide(rel, e):
    """-> {"years", "group", "why", "sure"}"""
    p = Path(rel)
    inside = next((next(iter(ys)) for ys in (years_in(d) for d in reversed(p.parts[:-1])) if len(ys) == 1), None)
    named = years_in(p.stem)
    named = next(iter(named)) if len(named) == 1 else None
    stamp = re.search(r"(?<!\d)(20[0-4]\d)(?:0[1-9]|1[0-2])(?:[0-2]\d|3[01])(?!\d)", p.stem)
    scores = Counter(e["groups"])
    for g, v in GROUPS.items():
        if re.search(v[2], words(p.stem)):
            scores[g] += 3
        if re.search(v[2], words(" ".join(p.parts[:-1]))):
            scores[g] += 1
    group = max(scores, key=lambda g: (scores[g], -list(GROUPS).index(g))) if scores else "other"
    if e["groups"].get("office", 0) and scores["office"] >= 1 and any(k in e["period"] for k in e["period"]):
        group = "office" if scores["office"] >= max(scores.values()) - 2 else group
    out = lambda years, why, sure: {"years": sorted(years), "group": group, "why": why, "sure": sure}
    period = Counter({int(k): n for k, n in e["period"].items()})
    dates = Counter({int(k): n for k, n in e["dates"].items()})
    src = " (scan, read on this computer)" if e.get("scan") else ""
    if e["table"] and len(dates) > 1:
        return out(dates, "A list with dates from several years. Every line goes to its own year", True)
    if period:
        ranked = period.most_common()
        y = ranked[0][0]
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            odd = f", although it lies in the {inside} folder" if inside and inside != y else ""
            return out([y], f"The paper is for {y}{odd}{src}", not e.get("scan") or y in (inside, named))
        if inside in period:
            return out([inside], f"The paper names {inside}, and it lies in that folder", True)
        return out([], "The paper names several years: " + ", ".join(map(str, sorted(period))), False)
    if dates:
        total, (y, n) = sum(dates.values()), dates.most_common(1)[0]
        hint = inside or named
        if group == "transfers" and len(dates) > 1 and n < 0.8 * total and total >= 8:
            return out(dates, "Payments from several years. Every payment goes to its own year", True)
        if n >= 0.8 * total or hint == y:
            if hint and hint != y:
                return out([hint], f"The dates say {y}, the {'folder' if inside else 'file name'} says {hint}{src}", False)
            return out([y], f"The dates are in {y}{src}", not e.get("scan") or hint == y)
        if hint in dates:
            return out([hint], f"Dates from several years; the {'folder' if inside else 'file name'} says {hint}", bool(inside))
        return out([y], "Dates from several years, most of them in " + str(y), False)
    if inside:
        return out([inside], f"It lies in the {inside} folder", True)
    if named:
        return out([named], f"The file name says {named}", True)
    if stamp:
        return out([int(stamp[1])], "Only the date in the file name", False)
    return out([], "Scan without readable text" if not e["text"] else "No year found in the paper", False)


CHANGED = "The file was changed. Is this still right?"


# ---- the folder record -------------------------------------------------------
def fid(folder):
    return store.case_id(folder, "folder")


def load(f):
    if not f.isalnum():
        raise ValueError("bad folder id")
    return store.read_json("folders", f)


def save(x):
    store.write_json("folders", x["id"], x)


def scan(folder, tick=lambda done, total: None, stop=lambda: False):
    """Look through a folder. What a person or the AI decided earlier stays: also when a file was moved or renamed, cannot be
    opened this time, or was not reached because the person pressed Stop."""
    folder = str(Path(folder).resolve())
    files, skipped = documents.listing(folder)
    old = load(fid(folder)) or {"id": fid(folder), "folder": folder, "files": {}, "moves": []}
    known = dict(old.get("chosen") or {})            # also of papers that are missing for a while
    for x in sorted(old["files"].values(), key=lambda x: not x.get("copy_of")):      # the paper itself last: its choice is newer than that of its copies
        if x.get("by") in ("you", "ai") and x["sha"]:
            known[x["sha"]] = {k: x[k] for k in ("years", "group", "why", "sure", "by") if k in x}
    done, out = [0], {}

    def one(rel):
        if stop():
            return
        path, was, h, bad = Path(folder) / rel, old["files"].get(rel) or {}, "", ""
        try:
            h = documents.sha(path)
            e = look(path, h)
        except Exception as err:
            e, bad = evidence(""), str(err)[:200] or type(err).__name__
        x = {**decide(rel, e), "by": "look", "sha": h, "scan": not bad and bool(e.get("scan") or not e["text"])}
        if bad:
            x.update(sure=False, why=bad)
            if was and h in ("", was["sha"]) and not (was.get("bad") and was["by"] == "look"):
                x = was
        if h in known:
            x.update(known[h])
        out[rel] = {**{k: v for k, v in x.items() if k != "copy_of"}, "bad": bad}
        done[0] += 1
        tick(done[0], len(files))
    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(one, files))
    closed, left = tuple(s["file"] + "/" for s in skipped), [r for r in files if r not in out]
    if left:
        skipped.append({"file": "", "why": f"{len(left)} more files were not looked at, because you pressed Stop. Open the folder again to go on"})
    for rel, x in old["files"].items():
        if rel not in out and (rel in left or rel.startswith(closed)):
            out[rel] = {k: v for k, v in x.items() if k != "copy_of"}
    here, newer = {x["sha"] for x in out.values()}, {}
    for rel, x in out.items():                       # the same file with new content: the choice goes along, but is asked again
        was = old["files"].get(rel) or {}
        if x["sha"] and was.get("sha") and was["sha"] not in here:
            newer[was["sha"]] = x["sha"]
            if x["by"] == "look" and was["by"] in ("you", "ai"):
                x.update({k: was[k] for k in ("years", "group", "by")}, sure=False, why=CHANGED)
    seen = {}
    tidy_first = lambda r: (not place_ok(r, out[r]), not any(years_in(d) == set(out[r]["years"]) for d in Path(r).parts[:-1]), len(r), r)
    for rel in sorted(out, key=tidy_first):          # keep the copy that already lies in the right place
        h = out[rel]["sha"]
        if h and h in seen:
            out[rel]["copy_of"] = seen[h]
        elif h:
            seen[h] = rel
    with store.LOCK:
        now = load(old["id"]) or old
        now.update(chosen=known, files={r: out[r] for r in sorted(out)}, skipped=skipped, looked=dt.datetime.now().isoformat(timespec="seconds"))
        save(now)
    return {**now, "newer": newer}


def assign(x, rel, years, group, why, by):
    f = x["files"][rel]
    ys = sorted({int(y) for y in years})
    if any(not 2000 <= y <= dt.date.today().year + 1 for y in ys) or group not in {*GROUPS, "none"}:
        raise ValueError("Unknown year or group")
    for g in [f, *(g for g in x["files"].values() if f["sha"] and g["sha"] == f["sha"])]:         # a copy is the same paper
        g.update(years=ys, group=group, why=why, by=by, sure=bool(ys) or group == "none")
    return f


# ---- moving --------------------------------------------------------------------
def home(rel, x):
    """The sub-folder a file belongs in; None = leave it where it is."""
    if x.get("copy_of"):
        return COPIES
    if x["group"] == "none":
        return NOTTAX
    if not x["years"] or not x["sure"]:
        return None
    if len(x["years"]) > 1:
        return f"{SEVERAL}/{GROUPS[x['group']][1]}"
    return f"{x['years'][0]}/{GROUPS[x['group']][1]}"


def place_ok(rel, x):
    """Already sorted by a person: inside the folder of its year and in a sub-folder there."""
    parts = Path(rel).parts
    if not x["years"] or len(parts) < 2:
        return False
    if len(x["years"]) == 1:
        return len(parts) >= 3 and any(years_in(d) == {x["years"][0]} for d in parts[:-2])
    return parts[0] == SEVERAL


def plan(x):
    """[(from, to)] without touching anything. Never two files at one place, never over an existing file."""
    root, taken, out = Path(x["folder"]), set(), []
    for rel, f in x["files"].items():
        to = home(rel, f)
        if not to or (to not in (COPIES, NOTTAX) and place_ok(rel, f)) or str(Path(rel).parent) == str(Path(to)):
            continue
        stem, ext, n = Path(rel).stem, Path(rel).suffix, 1
        while True:
            t = (Path(to) / (f"{stem}{ext}" if n == 1 else f"{stem} ({n}){ext}")).as_posix()
            if t.lower() not in taken and not (root / t).exists():
                break
            n += 1
        taken.add(t.lower())
        out.append((rel, t))
    return out


def move(root, a, b):
    """Move one file inside the folder. Refuses to leave the folder or to overwrite."""
    src, dst = root / a, root / b
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink() or root not in src.resolve().parents or root not in dst.parent.resolve().parents and dst.parent.resolve() != root:
        raise ValueError("outside the folder")
    if dst.exists():
        raise ValueError("a file with this name is already there")
    os.rename(src, dst)


def tidy(root, rel):
    """Remove folders that became empty by moving."""
    d = (root / rel).parent
    while d != root and root in d.parents:
        try:
            left = [n for n in os.listdir(d) if n not in (".DS_Store", "Thumbs.db", "desktop.ini")]
            if left:
                return
            for n in os.listdir(d):
                (d / n).unlink()
            d.rmdir()
        except OSError:
            return
        d = d.parent


def renamed(x, pairs):
    """Tell every tax year of this folder where its papers are now."""
    new = dict(pairs)
    x["files"] = {new.get(r, r): f for r, f in x["files"].items()}
    for f in x["files"].values():
        if f.get("copy_of"):
            f["copy_of"] = new.get(f["copy_of"], f["copy_of"])
    for c in store.cases(x["folder"]):
        c["docs"] = {new.get(r, r): d for r, d in c["docs"].items()}
        for f in c["facts"]:
            f["doc"] = new.get(f["doc"], f["doc"])
        store.save(c)


def apply(x):
    root, failed, batch = Path(x["folder"]), [], []
    x["moves"].append({"when": dt.datetime.now().isoformat(timespec="seconds"), "pairs": batch})
    for a, b in plan(x):
        try:
            if x["files"][a]["sha"] and documents.sha(root / a) != x["files"][a]["sha"]:
                raise ValueError("the file changed in the meantime")
            batch.append([a, b])
            save(x)                         # written down before the move, so that undo always knows it
            move(root, a, b)
            tidy(root, a)
        except (OSError, ValueError) as e:
            batch.remove([a, b]) if [a, b] in batch else None
            failed.append({"file": a, "why": str(e)})
    if not batch:
        x["moves"].pop()
    renamed(x, batch)
    save(x)
    return {"moved": len(batch), "failed": failed}


def undo(x):
    if not x["moves"]:
        raise ValueError("Nothing to undo")
    root, last, failed, back, again = Path(x["folder"]), x["moves"][-1], [], [], []
    for a, b in reversed(last["pairs"]):
        try:
            if (root / b).exists():
                move(root, b, a)
                tidy(root, b)
                back.append((b, a))
            elif not (root / a).exists():
                failed.append({"file": b, "why": "the file is no longer there"})
        except (OSError, ValueError) as e:
            failed.append({"file": b, "why": str(e)})
            again.insert(0, [a, b])
    last["pairs"] = again                        # what could not be put back can be tried again
    if not again:
        x["moves"].pop()
    renamed(x, back)
    save(x)
    return {"moved": len(back), "failed": failed}
