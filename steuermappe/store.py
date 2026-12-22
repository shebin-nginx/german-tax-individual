"""One JSON file per folder and tax year, readable only by this user. The tax folder itself is never changed."""
import hashlib, json, os, tempfile, threading
from pathlib import Path

ROOT = Path(os.environ.get("STEUERMAPPE_HOME") or Path.home() / "Library/Application Support/Steuermappe")
LOCK = threading.RLock()


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)          # created 0600
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


def case_id(folder, year):
    return hashlib.sha256(f"{Path(folder).resolve()}|{year}".encode()).hexdigest()[:16]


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
            # family data carries over from another year of any folder
            old = sorted((x for x in recent() if x["year"] != year), key=lambda x: -x["year"])
            prof = load(old[0]["id"])["profile"] if old and old[0]["folder"].rsplit("/", 1)[0] == folder.rsplit("/", 1)[0] else {}
            c = {"id": cid, "folder": folder, "year": year, "runtime": "", "model": "", "profile": carry(prof), "docs": {}, "facts": [], "review": None}
            save(c)
        return c


def carry(p):
    p = json.loads(json.dumps(p))
    p.pop("topics", None)
    p.pop("support", None)
    for w in ("A", "B"):
        for j in (p.get(w) or {}).get("jobs") or []:
            for k in ("office_days", "home_days"):
                j.pop(k, None)
        for k in ("trip_days_8h", "trip_days_24h", "trip_days_travel"):
            (p.get(w) or {}).pop(k, None)
    for c in p.get("children") or []:
        c.pop("childcare", None)
    return p


def recent():
    out = []
    for p in (ROOT / "cases").glob("*.json"):
        c = _read(p)
        if c:
            out.append({"id": c["id"], "folder": c["folder"], "year": c["year"], "t": p.stat().st_mtime})
    return sorted(out, key=lambda x: -x["t"])[:8]


def cached(k):
    return _read(ROOT / "read" / f"{k}.json")


def cache(k, v):
    _write(ROOT / "read" / f"{k}.json", v)
