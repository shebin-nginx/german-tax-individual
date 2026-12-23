"""Loads the tax rules of one year. No rule file, no calculation: a year is never guessed.

Files that ship with the app are in rules/. Rules found later by the updater are in the user's data folder
and win when they were checked later. Every value carries the sentence and the page it was read from.
"""
import calendar, datetime as dt, hashlib, json, sys, threading
from decimal import Decimal as D
from pathlib import Path
from . import store
from .spec import PROVISIONS, S

BUILTIN = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "rules"
KINDS = ("work", "special", "credit", "exempt")          # the only shapes a new rule can have
FIRST = 2018
FAILED = "The changes of the law could not be read"
_cache, _lock = {}, threading.RLock()


def user_dir():
    return store.ROOT / "rules"


class BadRules(ValueError):
    pass


def num(x):
    if isinstance(x, bool) or x is None:
        raise BadRules(f"not a number: {x}")
    try:
        v = D(str(x))
    except Exception:
        raise BadRules(f"not a number: {x}")
    if not v.is_finite():
        raise BadRules(f"not a number: {x}")
    return v


def tax(t, x):
    """§ 32a(1) for one person. Any number of zones."""
    x = D(x).to_integral_value("ROUND_FLOOR")
    if x <= t["free"]:
        return D(0)
    start = t["free"]
    for z in t["zones"]:
        if z["to"] is None or x <= z["to"]:
            if "rate" in z:
                v = z["rate"] * x - z["minus"]
            else:
                y = (x - start) / 10000
                v = (z["a"] * y + z["b"]) * y + z["c"]
            return max(D(0), v.to_integral_value("ROUND_FLOOR"))
        start = z["to"]
    raise BadRules("the tax table has no last zone")


def tariff(v):
    t = {"free": num(v["free"]), "zones": []}
    last = t["free"]
    for n, z in enumerate(v["zones"]):
        end = z.get("to")
        o = {"to": None if end is None else num(end)}
        if (end is None) != (n == len(v["zones"]) - 1):
            raise BadRules("only the last zone may be open")
        if end is not None and o["to"] <= last:
            raise BadRules("zones are not in order")
        for k in ("rate", "minus") if "rate" in z else ("a", "b", "c"):
            o[k] = num(z[k])
        if "rate" in o and not 0 < o["rate"] <= D("0.6"):
            raise BadRules(f"rate {o['rate']} is not plausible")
        t["zones"].append(o)
        last = o["to"] or last
    if not 5000 <= t["free"] <= 50000 or len(t["zones"]) < 3:
        raise BadRules("the tax table is not plausible")
    for edge in [t["free"]] + [z["to"] for z in t["zones"][:-1]]:        # a typo in any number breaks a join
        step = tax(t, edge + 1) - tax(t, edge)
        if not 0 <= step <= 1:
            raise BadRules(f"the tax jumps by {step} EUR at {edge} EUR")
    prev = D(0)
    for x in range(0, 600001, 1000):
        cur = tax(t, x)
        if not 0 <= cur - prev <= 600:
            raise BadRules(f"the tax is not plausible near {x} EUR")
        prev = cur
    return t


def _between(v, lo, hi, what):
    if not D(str(lo)) <= v <= D(str(hi)):
        raise BadRules(f"{what}: {v} is outside the plausible range {lo} to {hi}")
    return v


def value(key, v):
    """Check one value and turn it into exact numbers. Raises BadRules."""
    _, kind, lo, hi, what, _ = S[key]
    try:
        if kind == "bool":
            if not isinstance(v, bool):
                raise BadRules(f"{key}: must be true or false")
            return v
        if kind in ("eur", "pct", "int"):
            x = _between(num(v), lo, hi, key)
            if kind == "int" and x != int(x):
                raise BadRules(f"{key}: must be a whole number")
            return x
        if kind == "tariff":
            return tariff(v)
        if kind == "kindergeld":
            months = v if v and isinstance(v[0], list) else [v] * 12
            if len(months) != 12:
                raise BadRules("kindergeld: need one list, or 12")
            if not all(months):
                raise BadRules("kindergeld: an empty month")
            return [[_between(num(a), lo, hi, key) for a in m] for m in months]
        if kind == "burden":
            o = {k: [num(a) for a in v[k]] for k in ("steps", "single", "couple", "kids", "many")}
            if len(o["steps"]) != 2 or not o["steps"][0] < o["steps"][1] or any(len(o[k]) != 3 or not all(0 <= a <= D("0.2") for a in o[k]) for k in ("single", "couple", "kids", "many")):
                raise BadRules("burden: not plausible")
            return o
        if kind == "afa":
            o = sorted(({"from": int(z["from"]), "rate": _between(num(z["rate"]), 0.005, 0.2, key)} for z in v), key=lambda z: z["from"])
            if not o or o[0]["from"] != 0:
                raise BadRules("afa: the first entry must start at 0")
            return o
        if kind in ("degrees", "levels"):
            o = {int(k): _between(num(a), 0, 20000, key) for k, a in v.items()}
            if not o or list(o[k] for k in sorted(o)) != sorted(o.values()):
                raise BadRules(f"{key}: amounts must rise with the degree")
            return o
        if kind.startswith("cohort"):
            n = int(kind[-1])
            o = {}
            for k, a in v.items():
                a = a if isinstance(a, list) else [a]
                if len(a) != n or not 1990 < int(k) < 2100:
                    raise BadRules(f"{key}: wrong entry for {k}")
                o[int(k)] = [_between(num(a[0]), 0, 1, key)] + [_between(num(b), 0, 10000, key) for b in a[1:]]
            if len(o) < 15:
                raise BadRules(f"{key}: table is too short")
            return o
    except BadRules:
        raise
    except Exception as e:
        raise BadRules(f"{key}: wrong shape ({type(e).__name__})")
    raise BadRules(f"{key}: unknown kind")


def extra(r):
    """A rule the app did not know when it was written. Data only: one of four fixed shapes, never code."""
    if r.get("kind") not in KINDS or r.get("per") not in ("person", "household", "child"):
        raise BadRules(f"new rule {r.get('id')}: unknown shape")
    if not str(r.get("id", "")).replace("_", "").isalnum() or not r.get("label"):
        raise BadRules("new rule without a proper name")
    return {**r, "pct": _between(num(r.get("pct", 1)), 0, 1, r["id"]), "cap": None if r.get("cap") is None else _between(num(r["cap"]), 0, 100000, r["id"])}


# ---- dates -----------------------------------------------------------------
def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d_, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d_ - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mo, da = divmod(h + m - 7 * n + 114, 31)
    return dt.date(y, mo, da + 1)


def workday(d):
    """§ 108(3) AO: a period ending on a weekend or national holiday ends on the next working day."""
    while True:
        e = easter(d.year)
        off = {dt.date(d.year, 1, 1), dt.date(d.year, 5, 1), dt.date(d.year, 10, 3), dt.date(d.year, 12, 25), dt.date(d.year, 12, 26)}
        off |= {e + dt.timedelta(n) for n in (-2, 1, 39, 50)}
        if d.weekday() < 5 and d not in off:
            return d
        d += dt.timedelta(1)


def normal_dates(year):
    """§ 149(2), (3) and §§ 169, 170 AO, without the one-off extensions of the years 2019 to 2024."""
    y = year + 2
    return {"due": workday(dt.date(year + 1, 7, 31)).isoformat(), "adviser": workday(dt.date(y, 2, calendar.monthrange(y, 2)[1])).isoformat(),
            "voluntary": workday(dt.date(year + 4, 12, 31)).isoformat()}


# ---- rule files ------------------------------------------------------------
def files(year):
    return [p for p in (BUILTIN / f"{year}.json", user_dir() / f"{year}.json") if p.is_file()]


def raw(year):
    """The rule file in use: the one checked last. A file that fails its checks is never used."""
    best, errors = None, []
    for p in files(year):
        try:
            r = json.loads(store.text(p))
            check(r)
            r["_mine"] = p.parent == user_dir()
            if not best or (r["checked"], r["_mine"]) >= (best["checked"], best["_mine"]):
                best = r
        except (ValueError, KeyError, TypeError) as e:
            errors.append(f"{p.name}: {e}")
    if not best:
        raise ValueError(f"No checked tax rules for {year}. " + (errors[0] if errors else "Open 'Tax rules' and let the app look them up."))
    return best


def check(r):
    missing = [k for k in S if k not in r["values"]]
    if missing:
        raise BadRules("values missing: " + ", ".join(missing[:6]))
    for k in S:
        value(k, r["values"][k]["v"])
    ids = [extra(x)["id"] for x in r.get("extra") or []]
    if len(set(ids)) < len(ids):
        raise BadRules("a new rule is listed twice")
    for k in ("due", "adviser", "voluntary"):
        dt.date.fromisoformat(r["dates"][k])
    dt.date.fromisoformat(r["checked"][:10])
    return r


def failed(r):
    return any(x.get("title") == FAILED for x in r.get("not_covered") or [])


class Rules:
    """r["saver"] -> exact number. r.year, r.dates, r.extra, r.state, r.id"""

    def __init__(self, r):
        self.raw, self.year, self.dates = r, r["year"], r["dates"]
        self.v = {k: value(k, r["values"][k]["v"]) for k in S}
        self.extra = [extra(x) for x in r.get("extra") or [] if x.get("on", True)]
        self.checked = r["checked"][:10]
        self.not_covered = r.get("not_covered") or []
        self.pending = r.get("pending") or []
        # until the year is over parliament can still change its rules, also backwards: only a text read later proves them
        self.open = ("a law that was passed is not in the official text yet." if any(x.get("status") == "law" for x in self.pending) else
                     f"the law text was read before {self.year} was over." if (r.get("text_read") or self.checked) <= f"{self.year}-12-31" else
                     "some amounts could not be proven." if any(e["s"] == "unproven" for e in r["values"].values()) else
                     "the changes of the law could not be read." if failed(r) else "")
        self.final = not self.open
        # checked before the year began, or before it was over, or without the changes of the law: time to look again
        today = dt.date.today().isoformat()
        self.early = failed(r) and self.checked < today or any(self.checked < f"{y}-01-01" <= today for y in (self.year, self.year + 1))
        self.id = hashlib.sha256(json.dumps([r["values"], r.get("extra"), r["dates"]], sort_keys=True).encode()).hexdigest()[:12]

    def __getitem__(self, k):
        return self.v[k]


def get(year):
    year = int(year)
    stamp = tuple((str(p), p.stat().st_mtime_ns) for p in files(year))
    with _lock:
        if year not in _cache or _cache[year][0] != stamp:
            _cache[year] = (stamp, Rules(raw(year)))
        return _cache[year][1]


def years():
    found = {int(p.stem) for d in (BUILTIN, user_dir()) if d.is_dir() for p in d.glob("20[0-9][0-9].json")}
    ok = []
    for y in sorted(found, reverse=True):
        try:
            get(y)
            ok.append(y)
        except ValueError:
            pass
    return ok


def save(r):
    """Store rules found by the updater. The file used before stays as a backup, so it can be undone."""
    check(r)
    p = user_dir() / f"{r['year']}.json"
    with _lock:
        if p.exists():
            store._write(user_dir() / "old" / f"{r['year']}.{dt.datetime.now():%Y%m%d%H%M%S}.json", json.loads(store.text(p)))
        store._write(p, {k: v for k, v in r.items() if not k.startswith("_")})


def changed(year):
    """Were the rules of this year looked up or changed on this computer?"""
    return (user_dir() / f"{int(year)}.json").exists()


def undo(year):
    """Back to the rules before the last update; without a backup, back to the rules that came with the app."""
    p = user_dir() / f"{int(year)}.json"
    with _lock:
        if not p.exists():
            raise ValueError("These rules came with the app; there is nothing to undo")
        old = sorted((user_dir() / "old").glob(f"{int(year)}.*.json")) if (user_dir() / "old").is_dir() else []
        store.replace(p, user_dir() / f"{int(year)}.json.off")
        if old:
            store.replace(old[-1], p)


def undone(year):
    """The reliefs of the rules that were undone last: accepted papers still point to them."""
    return (store._read(user_dir() / f"{int(year)}.json.off") or {}).get("extra") or []
