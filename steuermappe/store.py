"""One JSON file per folder and tax year, readable only by this user. Files in the tax folder are only moved when the person asks for it (sorter.py)."""
import hashlib, json, os, re, sys, tempfile, threading, time
from pathlib import Path

def home():
    if os.environ.get("STEUERMAPPE_HOME"):
        return Path(os.environ["STEUERMAPPE_HOME"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Steuermappe"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Steuermappe"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "steuermappe"


ROOT = home()
LOCK = threading.RLock()
FILES = threading.Lock()                                 # held for a moment only: Windows cannot replace a file that is being read


def text(path):
    with FILES:
        return path.read_text(encoding="utf8")


def replace(new, path):
    """Put a finished file in place. On Windows a virus scanner may hold the old one for a moment."""
    for wait in (.05, .1, .2, .4, .8, 0):
        try:
            with FILES:
                return os.replace(new, path)
        except PermissionError:
            if not wait:
                raise
        time.sleep(wait)


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)          # created 0600
    with os.fdopen(fd, "w", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    replace(tmp, path)


def _read(path):
    try:
        return json.loads(text(path))
    except FileNotFoundError:
        return None
    except ValueError:                                   # damaged: put aside, so that one bad file never stops the app
        replace(path, path.with_suffix(".damaged"))
        return None


def case_id(folder, year):
    return hashlib.sha256(f"{Path(folder).resolve()}|{year}".encode()).hexdigest()[:16]


def read_json(kind, name):
    return _read(ROOT / kind / f"{name}.json")


def write_json(kind, name, obj):
    with LOCK:
        _write(ROOT / kind / f"{name}.json", obj)


def forget(kind, name):
    with FILES:
        (ROOT / kind / f"{name}.json").unlink(missing_ok=True)


def cases(folder=None):
    """Every saved tax year, or those of one folder."""
    folder = folder and str(Path(folder).resolve())
    out = [c for c in (_read(p) for p in (ROOT / "cases").glob("*.json")) if c and (not folder or c["folder"] == folder)]
    return sorted(out, key=lambda c: c["year"])


def load(cid):
    if not cid.isalnum():
        raise ValueError("bad case id")
    return _read(ROOT / "cases" / f"{cid}.json")


def save(case):
    with LOCK:
        _write(ROOT / "cases" / f"{case['id']}.json", case)


def open_case(folder, year):
    folder = str(Path(folder).resolve())
    cid = case_id(folder, year)
    with LOCK:
        c = load(cid)
        if not c:
            c = {"id": cid, "folder": folder, "year": year, "runtime": "", "model": "", "profile": {}, "docs": {}, "facts": [], "review": None}
        if not c["profile"].get("status"):
            old = nearest(folder, year)
            if old:
                c["profile"], c["carried"], c["rev"] = {**carry(old["profile"], year), **c["profile"]}, old["year"], c.get("rev", 0) + 1
        save(c)
        return c


def nearest(folder, year):
    """Family answers of the closest other year: from the same folder, or from a folder that differs only in the year (Tax/2024, Tax/2025).
    Never from anybody else's folder."""
    same = lambda f: re.sub(r"20\d\d", "#", f)
    near = [c for c in cases() if c["year"] != year and c["profile"].get("status") and (c["folder"] == folder or ("#" in same(Path(folder).name) and same(c["folder"]) == same(folder)))]
    return min(near, key=lambda c: (abs(c["year"] - year), -c["year"]), default=None)


def carry(p, year):
    """What usually stays the same from year to year. Days, months, amounts and yes/no answers are asked again."""
    p = json.loads(json.dumps(p))
    for k in ("topics", "energy_year", "died_month"):
        p.pop(k, None)
    for s in p.get("support") or []:
        for k in ("months", "own_income", "all_year"):
            s.pop(k, None)
    for w in ("A", "B"):
        for j in (p.get(w) or {}).get("jobs") or []:
            for k in ("office_days", "home_days", "ticket"):
                j.pop(k, None)
        for k in ("trip_days_8h", "trip_days_24h", "trip_days_travel", "trip_km", "wage_pension_months"):
            (p.get(w) or {}).pop(k, None)
        for k in ("months", "trips"):
            ((p.get(w) or {}).get("second_home") or {}).pop(k, None)
    p["children"] = [c for c in p.get("children") or [] if str(c.get("birth") or "")[:4] <= str(year)]
    for c in p["children"]:
        for k in ("childcare", "months", "fees", "away_months"):
            c.pop(k, None)
    return p


def recent():
    """Folders worked on, newest first."""
    out = {}
    for p in (ROOT / "cases").glob("*.json"):
        c = _read(p)
        if c:
            r = out.setdefault(c["folder"], {"folder": c["folder"], "years": [], "t": 0, "there": Path(c["folder"]).is_dir()})
            r["years"] = sorted({*r["years"], c["year"]})
            r["t"] = max(r["t"], p.stat().st_mtime)
    return sorted(out.values(), key=lambda x: -x["t"])[:8]


def cached(k):
    return _read(ROOT / "read" / f"{k}.json")


def cache(k, v):
    _write(ROOT / "read" / f"{k}.json", v)
