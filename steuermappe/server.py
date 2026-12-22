"""Local web server. Listens on this Mac only and needs the key from the start link."""
import argparse, concurrent.futures as cf, datetime as dt, json, secrets, subprocess, threading, uuid, webbrowser
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse
from . import documents, rates, engine, extract, gaps, guide, params, runtimes, store
from .catalog import C, NO_EFFECT

WEB = Path(__file__).resolve().parent.parent / "web"
KEY = secrets.token_urlsafe(24)
JOBS = {}
BLOCK = {"year", "currency", "duplicate", "payslip", "in_total", "changed", "labour"}      # not even in the draft until a person confirms


def usable(facts, confirmed):
    return [f for f in facts if f["cat"] not in NO_EFFECT and (f["status"] == "ok" or (not confirmed and f["status"] == "new" and not BLOCK & set(f["flags"])))]


def day(f):
    try:
        return dt.date.fromisoformat(f["date"])
    except ValueError:
        return None


def same_payment(a, b):
    """The same money in two papers: a copy, or an invoice and the bank line that paid it."""
    if a["doc"] == b["doc"] or a["cat"] != b["cat"] or engine.d(a["amount"]) != engine.d(b["amount"]):
        return False
    x, y = day(a), day(b)
    if not x or not y:
        return True
    bank = [f.get("kind") == "bank_statement" for f in (a, b)]
    return abs((x - y).days) <= (62 if bank[0] != bank[1] else 10)


WAGE = ("wage_", "pension_", "health_ee", "care_ee", "unemp_ee")


def mark_duplicates(facts):
    """Flag money that is probably counted twice. Flagged items need a person's decision."""
    live = [f for f in facts if f["status"] != "no" and f["cat"] not in NO_EFFECT and f["doc"]]
    for f in facts:
        f["flags"] = [x for x in f["flags"] if x not in ("duplicate", "payslip", "in_total", "labour")]
    # keep the accepted one, then the better proof: certificate, invoice, bank line
    rank = lambda f: (f["status"] != "ok", {"bank_statement": 2, "payslip": 2}.get(f.get("kind"), 1), f["doc"], f["date"])
    kept, used = [], set()
    for f in sorted(live, key=rank):
        twin = next((k for k in sorted(kept, key=lambda k: abs(((day(k) or dt.date.min) - (day(f) or dt.date.min)).days)) if (id(k), f["doc"]) not in used and same_payment(k, f)), None)
        if twin:
            used.add((id(twin), f["doc"]))      # one invoice explains one line per paper
            if f["status"] != "ok":
                f["flags"].append("duplicate")
        else:
            kept.append(f)
    annual = {(f["cat"], f["person"]) for f in live if f.get("kind") == "annual_certificate"}
    for f in live:
        if f["status"] == "ok" or "duplicate" in f["flags"]:
            continue
        if f.get("kind") == "payslip" and f["cat"].startswith(WAGE):
            f["flags"].append("payslip")
        elif f.get("kind") == "bank_statement" and f["cat"] in ("craftsman", "energy"):
            f["flags"].append("labour")     # a bank line never shows the labour share
        elif f.get("kind") != "annual_certificate" and (f["cat"], f["person"]) in annual and f["cat"] in ("childcare", "school_fee", "insurance_other", "ruerup", "riester", "health_private", "donation", "union"):
            f["flags"].append("in_total")


def view(c):
    y, pr, facts = c["year"], c["profile"], c["facts"]
    alive = [f for f in facts if f["status"] != "no"]
    res, draft = (engine.assess(y, pr, usable(facts, x)) for x in (True, False))
    why = engine.mandatory(y, pr, draft, alive)
    job = JOBS.get(c["id"]) or {}
    return {"case": c, "result": res, "draft": {k: draft[k] for k in ("refund", "zve")}, "open": sum(f["status"] == "new" for f in facts),
            "missing": gaps.missing(y, pr, alive, bool(c["docs"])), "savings": gaps.savings(y, pr, usable(facts, False), draft),
            "deadline": {**engine.deadline(y, bool(why)), "why": why, "maybe": [] if why else engine.maybe_mandatory(pr)}, "job": {k: job.get(k) for k in ("running", "done", "total", "stop")}}


def scan(c, folder, runtime, model):
    cid, year = c["id"], c["year"]
    job = JOBS[cid]
    try:
        files, skipped = documents.listing(folder)
        job.update(total=len(files))
        with store.LOCK:
            cur = store.load(cid)
            cur["skipped"] = skipped
            fresh = {documents.sha(Path(folder) / f): f for f in files if f not in cur["docs"]}
            for gone in set(cur["docs"]) - set(files):
                d = cur["docs"].pop(gone)
                moved = fresh.get(d.get("sha"))
                if moved:
                    cur["docs"][moved] = d
                    for f in cur["facts"]:
                        f["doc"] = moved if f["doc"] == gone else f["doc"]
                else:       # accepted items stay, but must be looked at again
                    cur["facts"] = [f for f in cur["facts"] if f["doc"] != gone or f["status"] == "ok"]
                    for f in cur["facts"]:
                        if f["doc"] == gone:
                            f.update(status="new", flags=sorted({*f["flags"], "changed"}))
            store.save(cur)
        first, lock = {}, threading.Lock()

        def one(rel):
            if job.get("stop"):
                return
            p, d, res = Path(folder) / rel, {}, None
            try:
                h = documents.sha(p)
                with lock:
                    twin = first.setdefault(h, rel)
                d["sha"] = h
                old = store.load(cid)["docs"].get(rel) or {}
                if twin != rel:
                    d.update(state="copy", summary=f"Same file as {twin}")
                elif old.get("sha") == h and old.get("state") == "read" and old.get("by") == f"{runtime} {model}":
                    return          # keep the person's decisions
                else:
                    k = extract.key(h, runtime, model)
                    res = store.cached(k)
                    if not res:
                        res = extract.document(p, rel, year, runtime, model)
                        store.cache(k, res)
                    d.update(state="read", by=f"{runtime} {model}", doc_type=res["doc_type"], summary=res["summary"], pages=res["pages"], note=res["note"], scan=res["scan"])
            except Exception as e:
                d.update(state="failed", summary=str(e)[:300] or type(e).__name__)
            finally:
                with lock:
                    job["done"] += 1
            with store.LOCK:
                cur = store.load(cid)
                cur["docs"][rel] = d
                if d["state"] != "failed":
                    mine = [f for f in cur["facts"] if f["doc"] == rel]
                    cur["facts"] = [f for f in cur["facts"] if f["doc"] != rel]
                    was = (store.load(cid)["docs"].get(rel) or {}).get("sha")
                    if res:
                        cur["facts"] += extract.keep_decisions(mine, extract.to_facts(res, rel, d["sha"], year, cur["profile"]), was != d["sha"])
                    mark_duplicates(cur["facts"])
                store.save(cur)

        with cf.ThreadPoolExecutor(1 if runtime == "ollama" else 3) as ex:
            list(ex.map(one, files))
    finally:
        job["running"] = False


# ---- actions ---------------------------------------------------------------
def need(b):
    c = store.load(str(b.get("id", "")))
    if not c:
        raise ValueError("Case not found")
    return c


def a_start(b):
    return {"runtimes": runtimes.available(), "years": sorted(params.YEARS, reverse=True), "recent": store.recent(),
            "deadlines": params.DEADLINES, "today": dt.date.today().isoformat(), "checked": params.CHECKED}


def a_pick(b):
    r = subprocess.run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Choose the folder with your tax documents")'], capture_output=True, text=True)
    return {"folder": r.stdout.strip()}


def a_open(b):
    f, y = Path(str(b["folder"])).expanduser(), int(b["year"])
    if not f.is_dir():
        raise ValueError("This folder does not exist")
    if y not in params.YEARS:
        raise ValueError(f"No verified tax amounts for {y}")
    c = store.open_case(f, y)
    ok, sk = documents.listing(f)
    return {**view(c), "files": len(ok), "skipped": sk}


def a_view(b):
    return view(need(b))


def a_profile(b):
    with store.LOCK:
        c = need(b)
        c["profile"] = b["profile"]
        extract.rematch(c["facts"], c["profile"])
        store.save(c)
    return view(c)


def a_scan(b):
    with store.LOCK:
        c = need(b)
        if (JOBS.get(c["id"]) or {}).get("running"):
            return view(c)
        rt = next((r for r in runtimes.available() if r["id"] == b["runtime"]), None)
        if not rt or not rt["ready"]:
            raise ValueError(f"{b['runtime']} is not ready: {rt['note'] if rt else 'unknown'}")
        if b.get("model") not in rt["models"]:
            raise ValueError("Unknown model")
        c["runtime"], c["model"] = b["runtime"], b["model"]
        store.save(c)
        JOBS[c["id"]] = {"running": True, "done": 0, "total": 0}
    threading.Thread(target=scan, args=(c, c["folder"], b["runtime"], b["model"]), daemon=True).start()
    return view(c)


def a_stop(b):
    (JOBS.get(b.get("id")) or {})["stop"] = True
    return view(need(b))


def clean(f, b):
    for k in ("cat", "amount", "person", "date", "vendor", "note", "ref", "years", "status", "currency", "de_tax"):
        if k in b:
            f[k] = b[k]
    if f["cat"] not in C:
        raise ValueError("Unknown category")
    if f["status"] == "ok" and f["cat"].endswith("_unclear"):
        raise ValueError("First choose what this payment was for")
    if f["status"] not in ("new", "ok", "no"):
        raise ValueError("Unknown status")
    a = engine.d(str(f["amount"]).replace(",", ".") if str(f["amount"]).count(",") == 1 and "." not in str(f["amount"]) else f["amount"])
    if not a.is_finite() or not 0 < a < 10 ** 9:
        raise ValueError("Enter a positive amount, like 1234.56")
    f["amount"] = str(a.quantize(D("0.01")))
    if f["date"]:
        dt.date.fromisoformat(f["date"])
    if f["status"] == "ok" and (f.get("currency") or "EUR").upper() not in ("EUR", "€", "EURO"):
        raise ValueError(f"This amount is in {f['currency']}. Convert it to EUR first, then set the currency to EUR.")
    return f


def a_fact(b):
    with store.LOCK:
        c = need(b)
        new = b["fact"]
        f = next((x for x in c["facts"] if x["id"] == new.get("id")), None)
        if f:
            f.update({k + "_set": True for k in ("person", "ref") if k in new})
            clean(f, new)
            extract.rematch([f], c["profile"])
            if "amount" in new:
                f["flags"] = [x for x in f["flags"] if x not in ("amount", "unsure")]
        else:
            f = clean({"id": uuid.uuid4().hex[:12], "cat": "private", "amount": "0", "currency": "EUR", "person": "A", "date": "", "vendor": "", "note": "",
                       "doc": "", "page": 0, "quote": "", "flags": [], "status": "ok", "ref": "", "de_tax": ""}, new)
            c["facts"].append(f)
        if new.get("status") == "ok":
            f["flags"] = [x for x in f["flags"] if x != "changed"]
        if f["currency"] == "EUR":
            f["flags"] = [x for x in f["flags"] if x != "currency"]
        mark_duplicates(c["facts"])
        store.save(c)
    return view(c)


def a_convert(b):
    """Convert to EUR at European Central Bank rates. Only the currency and dates leave this Mac."""
    c = need(b)
    f = next(x for x in c["facts"] if x["id"] == b["fact"])
    eur, note = rates.convert(f["currency"], engine.d(f["amount"]), f["date"], c["year"], f["cat"], f.get("kind"))
    return a_fact({"id": c["id"], "fact": {"id": f["id"], "amount": str(eur), "currency": "EUR", "note": f"{note} {f['note']}".strip()}})


def a_confirm_clean(b):
    """Confirm everything that has no warning flag."""
    with store.LOCK:
        c = need(b)
        for f in c["facts"]:
            if f["status"] == "new" and not f["flags"] and f["cat"] not in ("transfer_unclear", "flight_unclear"):
                f["status"] = "ok"
        store.save(c)
    return view(c)


def a_show(b):
    c = need(b)
    if b["file"] not in documents.listing(c["folder"])[0]:
        raise ValueError("File not found in the folder")
    subprocess.run(["open", str(Path(c["folder"]) / b["file"])])
    return {}


def a_review(b):
    c = need(b)
    if not c["runtime"]:
        raise ValueError("Read the folder first, so a runtime is chosen")
    pr = json.loads(json.dumps(c["profile"]))
    for q in [pr.get("A") or {}, pr.get("B") or {}, *(pr.get("children") or []), *(pr.get("support") or [])]:
        q.pop("name", None)           # names are not needed for this
    tot = {}
    for f in c["facts"]:
        if f["status"] != "no":
            k = (f["cat"], f["person"])
            tot[k] = tot.get(k, D(0)) + engine.d(f["amount"])
    v = view(c)
    out = extract.review(c["runtime"], c["model"], {"tax_year": c["year"], "answers": pr, "already_asked": [m["title"] for m in v["missing"]],
                         "totals": [{"category": C[k][0], "person": p, "eur": str(a)} for (k, p), a in tot.items()]})
    with store.LOCK:
        c = need(b)
        c["review"] = out
        store.save(c)
    return view(c)


def a_guide(b):
    c = need(b)
    fx = usable(c["facts"], True)
    return {"rows": guide.rows(c["year"], c["profile"], fx, engine.assess(c["year"], c["profile"], fx))}


def a_catalog(b):
    return {"cats": {k: {"label": v[0], "group": v[1], "form": v[2], "law": v[3], "hint": v[4]} for k, v in C.items()},
            "topics": [{"id": t[0], "q": t[1], "look": t[3]} for t in gaps.TOPICS]}


ACTIONS = {k[2:]: v for k, v in globals().items() if k.startswith("a_") and callable(v)}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "Steuermappe", ""

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=()):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype + "; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != host or self.headers.get("Origin", f"http://{host}") != f"http://{host}":
            return False
        ck = dict(x.strip().split("=", 1) for x in (self.headers.get("Cookie") or "").split(";") if "=" in x)
        return secrets.compare_digest(ck.get(f"sm{self.server.server_port}", ""), KEY)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/" and secrets.compare_digest(q.get("key", ""), KEY) and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}":
            return self.send(303, "", extra=[("Set-Cookie", f"sm{self.server.server_port}={KEY}; HttpOnly; SameSite=Strict; Path=/"), ("Location", "/")])
        if not self.allowed():
            return self.send(403, "Open the app with the link shown in the Terminal window.", "text/plain")
        if u.path in ("/export.html", "/export.csv"):
            try:
                c = need(q)
                fx = usable(c["facts"], True)
                res = engine.assess(c["year"], c["profile"], fx)
                rs = guide.rows(c["year"], c["profile"], fx, res)
                if u.path.endswith("csv"):
                    return self.send(200, guide.to_csv(rs), "text/csv", [("Content-Disposition", f"attachment; filename=tax-{c['year']}.csv")])
                return self.send(200, guide.to_html(c["year"], rs, res, sum(f["status"] == "new" for f in c["facts"])), "text/html")
            except ValueError as e:
                return self.send(400, str(e), "text/plain")
        p = WEB / {"/": "index.html"}.get(u.path, u.path[1:])
        if p.parent != WEB or not p.is_file():
            return self.send(404, "Not found", "text/plain")
        self.send(200, p.read_bytes(), TYPES.get(p.suffix, "text/plain"))

    def do_POST(self):
        fn = ACTIONS.get(self.path.removeprefix("/api/"))
        if not self.allowed() or "application/json" not in self.headers.get("Content-Type", ""):
            return self.send(403, '{"error":"Not allowed"}')
        if not fn:
            return self.send(404, '{"error":"Unknown action"}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                raise ValueError("Request too large")
            self.send(200, json.dumps(fn(json.loads(self.rfile.read(n) or b"{}")), ensure_ascii=False))
        except (ValueError, KeyError, runtimes.RuntimeFailed) as e:
            self.send(400, json.dumps({"error": str(e) or type(e).__name__}))
        except Exception as e:
            self.send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))


def main():
    a = argparse.ArgumentParser(description="Steuermappe: German tax return helper")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--no-browser", action="store_true")
    o = a.parse_args()
    try:
        s = ThreadingHTTPServer(("127.0.0.1", o.port), Handler)
    except OSError:
        s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    link = f"http://127.0.0.1:{s.server_port}/?key={KEY}"
    print(f"Steuermappe is running. Open:\n{link}\nPress Ctrl+C to stop.", flush=True)
    if not o.no_browser:
        webbrowser.open(link)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
