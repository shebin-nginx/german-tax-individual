"""Local web server. Listens on this computer only and needs the key from the start link."""
import argparse, concurrent.futures as cf, datetime as dt, json, os, re, secrets, subprocess, sys, threading, time, urllib.error, urllib.request, uuid, webbrowser
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from . import documents, rates, engine, extract, gaps, guide, lang, rulebook, runtimes, sorter, spec, store, update
from .catalog import C, NO_EFFECT, OFFICE, cats

HOME = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
WEB, VERSION = HOME / "web", (HOME / "VERSION").read_text("utf8").strip()
KEY = secrets.token_urlsafe(24)
JOBS = {}                   # folder id -> what is running for it
SERVER = {}
BLOCK = {"year", "currency", "duplicate", "payslip", "in_total", "changed", "labour", "overlap", "which_year", "other_year"}      # not even in the draft until a person confirms
TRANSFER, UNCLEAR = {"support", "transfer_unclear"}, {"transfer_unclear", "flight_unclear"}


def usable(facts, confirmed):
    return [f for f in facts if f["cat"] not in NO_EFFECT and (f["status"] == "ok" or (not confirmed and f["status"] == "new" and not BLOCK & set(f["flags"])))]


def day(f):
    try:
        return dt.date.fromisoformat(f["date"])
    except ValueError:
        return None


def worth(f):
    """The amount now, and as it was read: the person may have entered the work share of a bill."""
    return {engine.d(f["amount"]), engine.d((f.get("orig") or f["amount"]).split()[-1])}


def same_payment(a, b):
    """The same money in two papers: a copy, or an invoice and the bank line that paid it. What is still unclear may be anything."""
    both = {a["cat"], b["cat"]}
    read = [{f["cat"], *(f.get("orig") or "").split()[:1]} for f in (a, b)]
    if a["doc"] == b["doc"] or not read[0] & read[1] and not both & UNCLEAR or not worth(a) & worth(b):
        return False
    if a["person"] != b["person"] and all(f["person"].startswith("child:") for f in (a, b)):
        return False                            # two children cost the same
    if a.get("ref") and b.get("ref") and a["ref"] != b["ref"] or {a["person"], b["person"]} == {"A", "B"} and all(f.get("kind") in ("annual_wage_statement", "annual_certificate") for f in (a, b)):
        return False                            # two relatives, two flats, or two certificates with two names
    x, y = day(a), day(b)
    if not x or not y:
        return True
    bank = [f.get("kind") == "bank_statement" for f in (a, b)]
    return abs((x - y).days) <= (62 if bank[0] != bank[1] else 3 if both <= TRANSFER else 6 if all(bank) else 10)       # money sent on two days was sent twice


WAGE = ("wage_", "pension_", "health_e", "care_e", "unemp_ee", "severance", "benefit")


YEARLY = {"childcare", "school_fee", "insurance_other", "ruerup", "riester", "health_private", "donation", "union", "health_ee", "care_ee", "child_health", "donation_party", "pension_income", "benefit", "rent_interest"}


def contains(k, f):
    """k is the paper for the whole year, f a payment, a month or a quarter of the same thing."""
    if k["cat"] != f["cat"] or k["doc"] == f["doc"] or k["person"] != f["person"] and "joint" not in (k["person"], f["person"]) or f.get("kind") in ("annual_certificate", "annual_wage_statement", "german_bank_tax_certificate"):
        return False
    if k.get("kind") == "annual_wage_statement":
        return f.get("kind") == "payslip"
    if k.get("kind") == "foreign_bank_or_broker_statement":
        return bool(k.get("from") and f.get("from")) and k["from"] <= f["from"] and f["to"] <= k["to"] and (k["from"], k["to"]) != (f["from"], f["to"])
    return k["cat"] in YEARLY if k.get("kind") == "annual_certificate" else k.get("kind") == "german_bank_tax_certificate" and k["cat"].startswith("cap_")


def overlap(live):
    """Two wage certificates of one person for the same weeks: one may be contained in the other (change of payroll system)."""
    slips = {}
    for f in live:
        if f.get("kind") == "annual_wage_statement" and f["cat"] == "wage_gross" and f.get("from") and f.get("to") and "duplicate" not in f["flags"]:
            slips.setdefault(f["person"], []).append(f)
    for fs in slips.values():
        fs.sort(key=lambda f: (f["status"] != "ok", -engine.d(f["amount"])))
        for n, f in enumerate(fs):
            if any(k["doc"] != f["doc"] and k["from"] <= f["to"] and f["from"] <= k["to"] for k in fs[:n]):
                for g in live:
                    if g["doc"] == f["doc"] and g["status"] != "ok" and "duplicate" not in g["flags"]:
                        g["flags"].append("overlap")


def twins(live):
    """[(the one that counts, the same money again)]. The accepted one counts, then the better proof: certificate, invoice, bank line."""
    rank = lambda f: (f["status"] != "ok", f["cat"] in UNCLEAR, {"bank_statement": 2, "payslip": 2}.get(f.get("kind"), 1), f["doc"], f["date"])
    live, equal, out = sorted(live, key=rank), {}, []
    for n, f in enumerate(live):
        for w in worth(f):
            equal.setdefault(w, []).append((n, f))

    def apart(k, f):                            # a bill comes before its payment: one that was written later is less likely
        x, y = day(k), day(f)
        if not x or not y:
            return 10 ** 6
        bank = [g.get("kind") == "bank_statement" for g in (k, f)]
        return abs((x - y).days) * (3 if bank[0] != bank[1] and (x < y) == bank[0] else 1)
    bills = {w: {day(f) for _, f in fs if f.get("kind") != "bank_statement"} for w, fs in equal.items()}

    def same(k, f):                             # two bills a week apart and a third one a week before or after: somebody is paid every week
        if not same_payment(k, f):
            return False
        x, y, week = *sorted(day(g) or dt.date.min for g in (k, f)), dt.timedelta(7)
        return y - x != week or "bank_statement" in (k.get("kind"), f.get("kind")) or not any({x - week, y + week} & bills[w] for w in worth(k) & worth(f))
    group = {n: [(n, f)] for n, f in enumerate(live)}
    for _, n, m in sorted({(apart(k, f), n, m) for fs in equal.values() for n, k in fs for m, f in fs if n < m and same(k, f)}):
        a, b = group[n], group[m]
        if a is not b and all(same(k, f) for _, k in a for _, f in b):       # also: at most one amount per paper
            a += b
            group.update({x: a for x, _ in b})
    for n, f in enumerate(live):
        head = min(group[n], key=lambda t: t[0])
        if head[0] != n:
            out.append((head[1], f))
    return out


def alive(facts, skip=NO_EFFECT):
    return [f for f in facts if f["status"] != "no" and f["cat"] not in skip and f["doc"]]


def across(live, theirs):
    """An invoice of December and the payment of January: one of the two years only. The day of payment decides, so the bank line counts, or else the later paper."""
    bank = lambda f: f.get("kind") == "bank_statement"

    def free(fs):                               # without what its own year explains: a copy, and an invoice together with the bank line that paid it
        off = {id(x) for k, f in twins(fs) for x in ((k, f) if bank(k) != bank(f) else (f,))}
        return [f for f in fs if id(f) not in off]

    def turn(k, f):                             # one of them has no day: then the other one must be from around New Year
        x, y = day(k), day(f)
        return bool(x and y) or bool(x or y) and (x or y).month in (1, 2, 11, 12)
    line = lambda f: (f["doc"], f["cat"], f["amount"], f["date"])                    # one line of a paper can be accepted in both years
    again, rest = [line(k) for k in theirs if k["status"] == "ok"], []
    for f in live:                              # accepted in the other year: here it does not explain a bill any more, that bill was paid there
        if f["status"] != "ok" and line(f) in again:
            again.remove(line(f))
            f["flags"].append("other_year")
        else:
            rest.append(f)
    others, taken = {}, set()
    for k in free(theirs):
        for w in worth(k):
            others.setdefault(w, []).append(k)
    for f in free(rest):
        k = next((k for w in worth(f) for k in others.get(w, []) if id(k) not in taken and (same_payment(k, f) and turn(k, f) or line(k) == line(f))), None)
        if k:
            taken.add(id(k))
            if f["status"] != "ok" and (k["status"] == "ok" or (bank(k), day(k) or dt.date.min) > (bank(f), day(f) or dt.date.min)):
                f["flags"].append("other_year")


def mark(c, cs=None):
    """Flag what is dated in another year, and what is probably counted twice, also in the year before or after."""
    for f in c["facts"]:                        # a day can be corrected, and a paper can be put into another year
        if f["doc"] and f["cat"] not in OFFICE:
            other = f["date"][:4] not in ("", str(c["year"]))
            f["flags"] = [x for x in f["flags"] if x not in ("year", "which_year") or (other if x == "year" else not f["date"])] + ["year"] * (other and "year" not in f["flags"])
    mark_duplicates(c["facts"], [o["facts"] for o in cs or store.cases(c["folder"]) if abs(o["year"] - c["year"]) == 1])


def mark_duplicates(facts, near=()):
    """Flag money that is probably counted twice. Flagged items need a person's decision. near: the amounts of the years next to this one."""
    live = alive(facts)
    for f in facts:
        f["flags"] = [x for x in f["flags"] if x not in ("duplicate", "payslip", "in_total", "labour", "overlap", "other_year")]
    for _, f in twins(alive(facts, NO_EFFECT - UNCLEAR)):
        if f["status"] != "ok":
            f["flags"].append("duplicate")
    for fs in near:
        across(live, alive(fs))
    overlap(live)
    whole = [f for f in live if f.get("kind") in ("annual_certificate", "annual_wage_statement", "german_bank_tax_certificate", "foreign_bank_or_broker_statement")]
    for f in live:
        if f["status"] == "ok" or "duplicate" in f["flags"]:
            continue
        if f.get("kind") == "payslip" and f["cat"].startswith(WAGE):
            f["flags"].append("payslip")
        elif f.get("kind") == "bank_statement" and f["cat"] in ("craftsman", "energy"):
            f["flags"].append("labour")     # a bank line never shows the labour share
        elif any(contains(k, f) for k in whole) or f in whole and any(k["status"] == "ok" and contains(f, k) for k in live):
            f["flags"].append("in_total")


def refresh(c):
    """Things that depend on the rules of the year: a category that no longer exists must not stop the page."""
    mine = cats(rulebook.get(c["year"]))
    return [f for f in c["facts"] if f["cat"] in mine]


def view(c):
    y, pr, facts = c["year"], c["profile"], refresh(c)
    alive = [f for f in facts if f["status"] != "no"]
    res, draft = (engine.assess(y, pr, usable(facts, x)) for x in (True, False))
    why = engine.mandatory(y, pr, draft, alive)
    r = rulebook.get(y)
    f = sorter.load(sorter.fid(c["folder"])) or {"files": {}}
    lost = [k for k, v in f["files"].items() if not v["years"] and v["group"] != "none" and not v.get("copy_of")]
    near = store.cases(c["folder"])
    spread = [k for o in near if o["year"] < y for k in o["facts"] if k["status"] == "ok" and k["cat"] == "work_equipment" and engine.i(k.get("years")) > 1 and k["date"]]
    miss = gaps.missing(y, pr, alive, bool(c["docs"]), spread)
    if lost:
        miss.append(gaps.item("must", "no_year", f"{len(lost)} {'paper in your folder has' if len(lost) == 1 else 'papers in your folder have'} no tax year yet", ", ".join(lost[:4]) + ("..." if len(lost) > 4 else "") + ". Choose the year on the page Folder and years.", "folder"))
    return {"case": {**c, "rev": c.get("rev", 0), "facts": facts}, "result": res, "draft": {k: draft[k] for k in ("refund", "zve")}, "open": sum(f["status"] == "new" for f in facts),
            "missing": miss, "savings": gaps.savings(y, pr, usable(facts, False), draft), "office": office(facts, res),
            "deadline": {**engine.deadline(y, bool(why)), "why": why, "maybe": [] if why else engine.maybe_mandatory(y, pr)}, "job": job_view(sorter.fid(c["folder"])),
            "folder": sorter.fid(c["folder"]), "years": [{"year": x["year"], "id": x["id"]} for x in near],
            "rules": {"checked": r.checked, "final": r.final, "early": r.early, "pending": len(r.pending), "basis": guide.basis(y)}}


def office(facts, res):
    """The tax office's own figures next to this calculation."""
    mine = {"zve": res["zve"], **{l["key"]: l["amount"] for l in res["lines"]}}
    out = []
    for k, line in OFFICE.items():
        fs = [f for f in facts if f["cat"] == k and f["status"] != "no"]
        if fs:
            theirs = engine.d(fs[-1]["amount"])
            here = engine.d(mine.get(line) or 0)
            out.append({"label": C[k][0].removeprefix("Tax assessment: ").capitalize(), "office": str(theirs), "app": str(here), "diff": str(here - theirs)})
    return out


def job_view(fid):
    j = JOBS.get(fid) or {}
    return {k: j.get(k) for k in ("kind", "running", "done", "total", "stop", "text", "error")}


def folder_view(fid):
    job = job_view(fid)                         # first: once it says finished, everything read below is complete
    x = sorter.load(fid)
    if not x:
        raise ValueError("Folder not found. Choose it again.")
    have = {c["year"]: c if c["profile"].get("status") else store.open_case(x["folder"], c["year"]) for c in store.cases(x["folder"])}
    for c in have.values():
        extract.rematch(c["facts"], c["profile"])
    count = {}
    for f in x["files"].values():
        for y in f["years"]:
            if not f.get("copy_of") and f["group"] != "none":
                count[y] = count.get(y, 0) + 1
    ok, ys = set(rulebook.years()), []
    for y in sorted({*count, *have}, reverse=True):
        d = {"year": y, "files": count.get(y, 0), "rules": "ready" if y in ok else "look up" if update.possible(y) else "none"}
        if y in have and y in ok:
            c = have[y]
            mark(c, list(have.values()))        # what is left out or accepted in one year changes the next one
            facts = refresh(c)
            d.update(case=c["id"], read=sum(v["state"] == "read" and all((x["files"].get(k) or {}).get(a) == v.get(a) for a in ("sha", "years")) for k, v in c["docs"].items()), open=sum(f["status"] == "new" for f in facts),
                     refund=engine.assess(y, c["profile"], usable(facts, False))["refund"] if facts else None)
        ys.append(d)
    plan = sorter.plan(x)
    return {"id": fid, "folder": x["folder"], "looked": x.get("looked"), "files": [{"file": k, **{a: v.get(a) for a in ("years", "group", "why", "sure", "by", "copy_of")}} for k, v in x["files"].items()],
            "skipped": x.get("skipped") or [], "years": ys, "plan": [{"from": a, "to": b} for a, b in plan], "undo": len(x["moves"][-1]["pairs"]) if x["moves"] else 0,
            "job": job, "groups": {k: v[0] for k, v in sorter.GROUPS.items()}, "all_years": sorted(ok, reverse=True), "runtime": x.get("runtime") or "", "model": x.get("model") or ""}


def work(fid, kind, fn):
    """Run one long task per folder in the background."""
    with store.LOCK:
        if (JOBS.get(fid) or {}).get("running"):
            raise ValueError("Still busy with this folder. Wait, or press Stop.")
        job = JOBS[fid] = {"kind": kind, "running": True, "done": 0, "total": 0, "stop": False, "text": "", "error": ""}

    def go():
        try:
            fn(job)
        except Exception as e:
            job["error"] = str(e)[:500] or type(e).__name__
        finally:
            job["running"] = False
    threading.Thread(target=go, daemon=True).start()


def look(fid, folder):
    def go(job):
        newer = sorter.scan(folder, lambda d, t: job.update(done=d, total=t), lambda: job["stop"])["newer"]
        with store.LOCK:
            sync(sorter.load(fid), newer)
    work(fid, "look", go)


def belongs(f, year):
    return not f.get("copy_of") and f["group"] != "none" and year in f["years"]


def aside(cs, c, sha):
    """What the person decided about this paper while it was in this year before. From another year only as a proposal to check."""
    mine = c.get("aside", {}).pop(sha, None)
    if mine is None:
        mine = [extract.proposal(f) for o in cs if o is not c for f in o.get("aside", {}).get(sha, [])]
    return mine


def put_aside(cs, c, sha, mine):
    """Keep what the person decided about a paper that leaves this tax year, in case it comes back. The years it was in before learn what is new, as a proposal."""
    c.setdefault("aside", {})[sha] = mine
    same = lambda a, b: b["status"] in ("new", a["status"]) and all(a.get(k) == b.get(k) for k in ("cat", "amount", "person", "date", "vendor", "ref", "years"))
    for old in (o["aside"][sha] for o in cs if o is not c and sha in o.get("aside", {})):
        for f in mine:
            n = next((n for n, k in enumerate(old) if (k["id"], k.get("orig")) == (f["id"], f.get("orig"))), len(old))
            if n == len(old) or not same(old[n], f):
                old[n:n + 1] = [extract.proposal(f)]


def put(cs, c, rel, sha, res, by, years):
    """Take over the amounts of one paper into one tax year. What the person decided stays. cs: every tax year of the folder."""
    was = c["docs"].get(rel) or {}
    if was.get("sha") == sha and was.get("by") == by and was.get("state") == "read" and was.get("years") == years and was.get("reading") == extract.VERSION:
        return
    c["docs"][rel] = {"sha": sha, "state": "read", "by": by, "reading": extract.VERSION, "years": years, **{k: res.get(k) for k in ("doc_type", "summary", "pages", "note", "scan", "kind")}}
    here, own = [f for f in c["facts"] if f["doc"] == rel], lambda f: f["id"].startswith(sha[:12])
    mine = here if "years" in was else [f for f in c["facts"] if own(f)]                 # "years": it was read before, even if the last try failed
    if was.get("years") != years:
        known = {f["id"] for f in mine if extract.decided(f)}
        mine = mine + [f for f in aside(cs, c, sha) if f["id"] not in known]
    for o in cs:
        if o is not c and o["year"] in years:       # another AI may name a day in the next year: what was decided there is asked here
            theirs = [f for f in o["facts"] if own(f) and extract.decided(f) and extract.day(f)[:4] == str(o["year"])]
            named = {id(k) for k, _ in extract.pairs(theirs, extract.to_facts(res, rel, sha, o["year"], o["profile"], years))} if theirs else ()
            mine = mine + [extract.proposal(f) for f in theirs if id(f) not in named]
    for f in mine:
        if f.get("was") and own(f) and was.get("years") != years:            # it was gone for a while, or in another year, and is back as it was
            f["status"], f["flags"] = f.pop("was")
    taken = {id(f) for f in mine}
    gone = [{**f, "doc": f"{rel} (removed)"} for f in here if id(f) not in taken and extract.decided(f)]       # of another paper that had this name
    c["facts"] = [f for f in c["facts"] if f["doc"] != rel and id(f) not in taken] + gone
    rows = extract.keep_decisions(mine, extract.to_facts(res, rel, sha, c["year"], c["profile"], years), "years" in was and was["sha"] != sha)
    if was.get("years") != years:
        for f in rows:                          # its day belongs to another year of this paper now, and it is listed there
            if f["date"][:4] not in ("", str(c["year"])) and int(f["date"][:4]) in years:
                extract.ask_again(f)
    c["facts"] += rows


def renames(x, c, where):
    """{old name: new name} of the papers of one tax year that were moved or renamed outside the app. Several can swap names."""
    out = {}
    for rel, d in c["docs"].items():
        to = where.get(d.get("sha"), rel)
        if to != rel and to not in out.values() and (c["docs"].get(to) or {}).get("sha") != d["sha"]:
            out[rel] = to
    return {**{rel: f"{rel} (removed)" for rel in out.values() if rel in c["docs"] and rel not in out}, **out}       # its name now belongs to another paper


def sync(x, newer={}):
    """Make every tax year of the folder fit the current list of files: moved, renamed, deleted, or put into another year. newer: {a file that was saved again: its new content}."""
    where = {f["sha"]: rel for rel, f in sorted(x["files"].items()) if f["sha"] and not f.get("copy_of")}
    cs = store.cases(x["folder"])
    readers = {}                                # {paper: who has read it so far}
    for d in (d for c in cs for d in c["docs"].values() if d.get("by")):
        readers.setdefault(d["sha"], []).append(d["by"])
    for before, sha in newer.items():              # saved again: what was decided in a year it is not in now goes along as a question
        for c in cs:
            if before in c.get("aside", {}):
                c["aside"].setdefault(sha, [extract.proposal(f) for f in c["aside"][before]])
    for c in cs:
        new = renames(x, c, where)
        c["docs"] = {new.get(rel, rel): d for rel, d in c["docs"].items()}
        for k in c["facts"]:
            k["doc"] = new.get(k["doc"], k["doc"])
        for rel in list(c["docs"]):
            d, f = c["docs"][rel], x["files"].get(rel)
            other = f and f["sha"] and f["sha"] != d.get("sha")
            if not f or f.get("copy_of") or other and not belongs(f, c["year"]):     # gone, or replaced: what was decided stays, but must be looked at again
                c["docs"].pop(rel)
                asked = [k for k in c["facts"] if k["doc"] == rel and k.get("proposal")]
                if asked:
                    c.setdefault("aside", {})[d["sha"]] = asked
                mine = [extract.proposal(k) for k in c["facts"] if k["doc"] == rel and extract.decided(k)]
                if other and mine:              # its new year asks about it
                    c.setdefault("aside", {})[f["sha"]] = mine
                c["facts"] = [k for k in c["facts"] if k["doc"] != rel or extract.decided(k)]
                for k in c["facts"]:
                    if k["doc"] == rel:
                        extract.ask_again(k)
            elif not belongs(f, c["year"]):     # put into another year: what the person decided is kept, in case it comes back
                c["docs"].pop(rel)
                mine = [k for k in c["facts"] if k["doc"] == rel and extract.decided(k)]
                if mine:
                    put_aside(cs, c, d["sha"], mine)
                c["facts"] = [k for k in c["facts"] if k["doc"] != rel]
    for c in cs:
        if c["runtime"]:                        # papers that were read before and belong here now
            for rel, f in x["files"].items():
                if belongs(f, c["year"]) and f["sha"]:
                    moved = (c["docs"].get(rel) or {}).get("years") != f["years"]
                    for by in (f"{c['runtime']} {c['model']}", *(readers.get(f["sha"], []) if moved else [])):      # the AI chosen last may have failed on it: then what another one read
                        res = store.cached(extract.key(f["sha"], *by.split(" ", 1)))
                        if res:
                            put(cs, c, rel, f["sha"], res, by, f["years"])
                            break
    for c in cs:
        mark(c, cs)
        store.save(c)


def read(fid, years, runtime, model):
    """Read every paper of the chosen years once, and papers without a year; then hand the amounts to their year."""
    def go(job):
        for y in sorted(years):
            old = y in rulebook.years()
            if not old or rulebook.get(y).early:
                job["text"] = f"Looking up the tax rules for {y}"
                u = update.run(y, runtime, model)
                if u["error"] and not old:
                    raise ValueError(u["error"])
        x = sorter.load(fid)
        with store.LOCK:
            for y in years:
                store.open_case(x["folder"], y)
            for c in store.cases(x["folder"]):      # also the other years: a paper of two years needs one reading, not two that disagree about a day
                c["runtime"], c["model"] = runtime, model
                store.save(c)
            sync(x)
        by = f"{runtime} {model}"
        todo = [(rel, f) for rel, f in x["files"].items() if not f.get("copy_of") and f["group"] != "none" and (set(f["years"]) & set(years) or not f["years"])]
        todo.sort(key=lambda t: bool(t[1]["years"]))        # papers without a year first
        job.update(total=len(todo), text="Reading the papers")

        def one(it):
            rel, f = it
            if job["stop"]:
                return
            res, err = None, ""
            try:
                p = Path(x["folder"]) / rel
                h = documents.sha(p)
                k = extract.key(h, runtime, model)
                res = store.cached(k)
                if not res:
                    res = extract.document(p, rel, runtime, model)
                    store.cache(k, res)
            except Exception as e:
                h, err = f["sha"], str(e)[:300] or type(e).__name__
            with store.LOCK:
                now = sorter.load(fid)
                g = now["files"].get(rel)
                if g and res:
                    seen, g["sha"] = res.get("years") or [], h
                    if (g["by"] == "look" or g["by"] == "ai" and (g["why"] == sorter.CHANGED or not g["years"])) and seen and (not g["sure"] or not g["years"]):
                        g.update(years=seen, by="ai", sure=True, why="The AI read it", group=res["group"] if res.get("group") in sorter.GROUPS else g["group"])
                    elif g["by"] == "look" and seen and not set(seen) & set(g["years"]):
                        g.update(sure=False, by="ai", why=f"{g['why']}, but the AI says {', '.join(map(str, seen))}. Please check")
                    elif g["by"] != "you":              # a paper of one year that also names payments of another one
                        more = {int(k["date"][:4]) for k in res["facts"] if k["date"]} & set(seen) - set(g["years"])
                        if more:
                            g.update(years=sorted({*g["years"], *more}), by="ai", why=f"{g['why']}. The AI also found amounts of {', '.join(map(str, sorted(more)))}")
                    sorter.save(now)
                cs = store.cases(x["folder"])
                for c in cs:
                    if c["year"] not in years or not g:
                        continue
                    if err and (belongs(g, c["year"]) or not g["years"]):
                        c["docs"][rel] = {**(c["docs"].get(rel) or {"sha": h}), "state": "failed", "summary": err}
                    elif res and belongs(g, c["year"]):
                        put(cs, c, rel, h, res, by, g["years"])
                        mark(c, cs)
                    store.save(c)
                job["done"] += 1
        with cf.ThreadPoolExecutor(1 if runtime == "ollama" else 4) as ex:
            list(ex.map(one, todo))
        with store.LOCK:                        # the AI may have put a paper into another year
            sync(sorter.load(fid))
    work(fid, "read", go)


# ---- actions ---------------------------------------------------------------
def need(b):
    c = store.load(str(b.get("id", "")))
    if not c:
        raise ValueError("Case not found")
    return c


def reader(b):
    rt = next((r for r in runtimes.available() if r["id"] == b.get("runtime")), None)
    if not rt or not rt["ready"]:
        raise ValueError(f"{b.get('runtime')} is not ready: {rt['note'] if rt else 'unknown'}")
    if b.get("model") not in rt["models"]:
        raise ValueError("Unknown model")
    return b["runtime"], b["model"]


def a_start(b):
    if not lang.now() and b.get("lang") in ("en", "de"):        # the first time: the language of the browser
        lang.choose(b["lang"])
    ys = rulebook.years()
    return {"lang": lang.now() or "en", "runtimes": runtimes.available(), "years": ys, "recent": store.recent(), "today": dt.date.today().isoformat(),
            "deadlines": {y: rulebook.get(y).dates for y in ys}, "place": {"darwin": "Mac", "win32": "PC"}.get(sys.platform, "computer"), "app": SERVER.get("app", False)}


def a_language(b):
    lang.choose(b.get("lang"))
    return {}


def a_ping(b):
    return {"steuermappe": VERSION}


def a_quit(b):
    if any(j.get("running") for j in [*JOBS.values(), *update.JOBS.values()]):
        raise ValueError("The app is still working. Stop it first.")
    threading.Timer(0.3, SERVER["server"].shutdown).start()
    return {}


def a_pick(b):
    """The system's own window to choose a folder. If there is none, the person types the path."""
    title = lang.tr("Choose the folder with your tax documents")
    try:
        if sys.platform == "darwin":
            r = documents.run(["osascript", "-e", "activate", "-e", f'POSIX path of (choose folder with prompt "{title}")'], 600)
        elif sys.platform == "win32":
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Windows.Forms;$o=New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
                  f"$d=New-Object System.Windows.Forms.FolderBrowserDialog;$d.Description='{title}';if($d.ShowDialog($o) -eq 'OK'){{$d.SelectedPath}}")
            r = documents.run(["powershell", "-NoProfile", "-STA", "-Command", ps], 600)
        else:
            z, k = documents.tool("zenity"), documents.tool("kdialog")
            if not z and not k:
                return {"folder": "", "manual": True}
            r = documents.run([z, "--file-selection", "--directory", f"--title={title}"] if z else [k, "--getexistingdirectory", str(Path.home())], 600)
        return {"folder": r.stdout.decode("utf8", "replace").strip(), "manual": False}
    except (OSError, subprocess.TimeoutExpired):
        return {"folder": "", "manual": True}


def chosen(folder):
    raw = str(folder).strip().strip('"')
    f = Path(raw).expanduser()
    if not raw or not f.is_dir():
        raise ValueError("This folder does not exist")
    f = f.resolve()
    if f in (Path.home().resolve(), Path(f.anchor)):
        raise ValueError("Choose the folder with your tax papers, not the whole disk or home folder")
    return f


def a_open(b):
    """Choose a folder: look through it (no AI) and suggest a year and a group for every file."""
    f = chosen(b["folder"])
    fid = sorter.fid(f)
    if not sorter.load(fid):
        sorter.save({"id": fid, "folder": str(f), "files": {}, "moves": [], "skipped": []})
    if not (JOBS.get(fid) or {}).get("running"):
        look(fid, str(f))
    return folder_view(fid)


def touched(c):
    """Did a person enter anything into this tax year? Answers that were only copied from another year do not count."""
    return any(extract.decided(f) and f["cat"] not in OFFICE for f in c["facts"]) or bool(c["profile"]) and c.get("rev", 9) > bool(c.get("carried"))


def a_moved(b):
    """The folder was moved or renamed: its answers and amounts go with it."""
    old, new = str(b["old"]), chosen(b["folder"])
    with store.LOCK:
        if Path(old).is_dir():
            raise ValueError("The folder is still at its old place")
        there = store.cases(new)
        if any(map(touched, there)):
            raise ValueError("There are already answers for this folder")
        papers = (sorter.load(sorter.fid(old)) or {}).get("files") or {}
        known = {f["sha"] for f in papers.values()}
        if papers and 2 * sum((new / rel).is_file() for rel in papers) < len(papers) and not any(documents.sha(new / rel) in known for rel in documents.listing(new)[0]):
            raise ValueError("None of your papers is in this folder. Choose the folder that was moved")
        for c in there:
            store.forget("cases", c["id"])
        for c in store.cases(old):
            gone = c["id"]
            c.update(folder=str(new), id=store.case_id(new, c["year"]))
            store.save(c)
            store.forget("cases", gone)
        x = sorter.load(sorter.fid(old))
        if x:
            gone = x["id"]
            x.update(folder=str(new), id=sorter.fid(new))
            sorter.save(x)
            store.forget("folders", gone)
    return a_open({"folder": str(new)})


def a_folder(b):
    return folder_view(str(b["id"]))


def change(b, fn):
    """Change the folder record while nothing else works on it."""
    fid = str(b["id"])
    if (JOBS.get(fid) or {}).get("running"):
        raise ValueError("Still busy with this folder. Wait, or press Stop.")
    with store.LOCK:
        x = sorter.load(fid)
        if not x:
            raise ValueError("Folder not found")
        out = fn(x) or {}
        sorter.save(x)
        sync(x)
    return {**folder_view(fid), **out}


def a_assign(b):
    """The person says which year(s) and group a file belongs to."""
    def go(x):
        for rel in b["files"]:
            if rel not in x["files"]:
                raise ValueError("File not found in the folder")
            f = x["files"][rel]
            sorter.assign(x, rel, b.get("years", f["years"]), b.get("group") or f["group"], "You chose this", "you")
    return change(b, go)


def a_sort(b):
    """Move the files into their year folders. Only after the person has seen the list."""
    return change(b, lambda x: {"sorted": sorter.apply(x)})


def a_unsort(b):
    return change(b, lambda x: {"sorted": sorter.undo(x)})


def a_ask(b):
    """Let the AI look at the files whose year is not certain."""
    fid, (rt, model) = str(b["id"]), reader(b)

    def go(job):
        x = sorter.load(fid)
        todo = [r for r, f in x["files"].items() if not f["sure"] and not f.get("copy_of") and (f["by"] == "look" or f["by"] == "ai" and f["why"] == sorter.CHANGED)]
        job.update(total=len(todo), text="Asking the AI for the year")

        def one(rel):
            if job["stop"]:
                return
            try:
                a = extract.sort_one(Path(x["folder"]) / rel, rel, rt, model)
            except Exception as e:
                a = {"error": str(e)[:200]}
            with store.LOCK:
                now = sorter.load(fid)
                if rel in now["files"]:
                    f = now["files"][rel]
                    if a.get("error"):
                        f["why"] = a["error"]
                    else:
                        top = dt.date.today().year + 1
                        sorter.assign(now, rel, [y for y in a["years"] if 2000 <= y <= top] or f["years"], a["group"], a["why"] or "The AI read it", "ai")
                        f["sure"] = bool(a["years"]) or a["group"] == "none"
                    sorter.save(now)
                job["done"] += 1
        with cf.ThreadPoolExecutor(1 if rt == "ollama" else 4) as ex:
            list(ex.map(one, todo))
        with store.LOCK:
            now = sorter.load(fid)
            now.update(runtime=rt, model=model)
            sorter.save(now)
            sync(now)
    work(fid, "ask", go)
    return folder_view(fid)


def a_read(b):
    """Read the papers of the ticked years."""
    fid, (rt, model) = str(b["id"]), reader(b)
    years = sorted({int(y) for y in b["years"]})
    if not years:
        raise ValueError("Tick at least one year")
    no = [y for y in years if y not in rulebook.years() and not update.possible(y)]
    if no:
        raise ValueError(f"No tax rules for {', '.join(map(str, no))}. Rules exist from {min(rulebook.years())} to {max(rulebook.years())}.")
    with store.LOCK:
        x = sorter.load(fid)
        x.update(runtime=rt, model=model)
        sorter.save(x)
    read(fid, years, rt, model)
    return folder_view(fid)


def a_case(b):
    """Open one tax year of a folder, also without reading papers."""
    x, y = sorter.load(str(b["id"])), int(b["year"])
    if not x:
        raise ValueError("Folder not found")
    if y not in rulebook.years():
        raise ValueError(f"There are no tax rules for {y} yet. Look them up on the page Tax rules.")
    with store.LOCK:
        c = store.open_case(x["folder"], y)
        if not c["runtime"] and x.get("runtime"):
            c["runtime"], c["model"] = x["runtime"], x["model"]
            store.save(c)
            sync(x)
            c = store.load(c["id"])
        extract.rematch(c["facts"], c["profile"])       # the answers may have been copied from another year just now
        mark(c)                                 # something may have been accepted in the year next to it
        store.save(c)
    return view(store.load(c["id"]))


def a_view(b):
    return view(need(b))


def a_profile(b):
    with store.LOCK:
        c = need(b)
        if b.get("rev", c.get("rev", 0)) != c.get("rev", 0):         # another window saved in the meantime: its answers must not be lost
            return {**view(c), "newer": True}
        c["profile"], c["rev"] = b["profile"], c.get("rev", 0) + 1
        if c["profile"].pop("seen", None):
            c.pop("carried", None)
        extract.rematch(c["facts"], c["profile"])
        mark(c)
        v = view(c)                             # first: an answer the calculation cannot take must not be kept, or the year never opens again
        store.save(c)
    return v


def a_stop(b):
    (JOBS.get(str(b.get("id"))) or {})["stop"] = True
    return folder_view(str(b["id"]))


# ---- tax rules ---------------------------------------------------------------
def a_rules(b):
    y = int(b["year"])
    j = update.JOBS.get(y) or {}
    out = {"year": y, "years": rulebook.years(), "possible": update.possible(y), "job": {k: j.get(k) for k in ("running", "error", "diff", "open")} | {"log": (j.get("log") or [])[-12:]}, "ready": False}
    if y in rulebook.years():
        r, raw = rulebook.get(y), rulebook.raw(y)
        out.update(ready=True, checked=r.checked, final=r.final, early=r.early, by=raw.get("by") or "app", text=raw.get("text") or "", dates=r.dates, extra=raw.get("extra") or [], changes=raw.get("changes") or [],
                   not_covered=raw.get("not_covered") or [], pending=raw.get("pending") or [], can_undo=rulebook.changed(y),
                   moved=update.differences(rulebook.raw(y - 1), raw) if y - 1 in rulebook.years() else [],
                   values=[{"key": k, "law": f"§ {spec.PROVISIONS[s[0]][1]} {spec.PROVISIONS[s[0]][0]}", "title": spec.PROVISIONS[s[0]][2], "label": spec.NAME[k], "kind": s[1], **{a: raw["values"][k].get(a) for a in ("v", "q", "u", "s", "n")}} for k, s in spec.S.items()])
    return out


def a_rules_update(b):
    y = int(b["year"])
    update.start(y, *reader(b))
    return a_rules(b)


def a_rules_stop(b):
    (update.JOBS.get(int(b["year"])) or {})["stop"] = True
    return a_rules(b)


def a_rules_undo(b):
    y = int(b["year"])
    if (update.JOBS.get(y) or {}).get("running"):
        raise ValueError("Stop the look-up of these rules first")
    rulebook.undo(y)
    update.JOBS.pop(y, None)
    return a_rules(b)


def a_rule_switch(b):
    """Switch a rule that was found later on or off."""
    with store.LOCK:
        raw = rulebook.raw(int(b["year"]))
        for x in raw.get("extra") or []:
            if x["id"] == b["rule"]:
                x["on"] = bool(b["on"])
        rulebook.save(raw)
    return a_rules(b)


def number(v):
    """An amount as people write it: 12.000 or 1.234,56 or 1,234.56 or 1 234,56 €"""
    s = re.sub(r"[\s€]|EUR", "", str(v))
    return engine.d((s if re.match(r"0[.,]", s) else re.sub(r"[.,'’](?=\d{3}(\D|$))", "", s)).replace(",", "."))


def clean(f, b, known):
    for k in ("cat", "amount", "person", "date", "vendor", "note", "ref", "years", "status", "currency", "de_tax"):
        if k in b:
            f[k] = b[k]
    if f["cat"] not in known:
        raise ValueError("Unknown category")
    if f["status"] == "ok" and f["cat"].endswith("_unclear"):
        raise ValueError("First choose what this payment was for")
    if f["status"] not in ("new", "ok", "no"):
        raise ValueError("Unknown status")
    a = number(f["amount"])
    if not a.is_finite() or not 0 < a < 10 ** 9:
        raise ValueError("Enter a positive amount, like 1234.56")
    f["amount"] = str(a.quantize(D("0.01")))
    if f["date"] and dt.date.fromisoformat(f["date"]).year < 1900:
        raise ValueError("Enter the whole date")
    if f["status"] == "ok" and (f.get("currency") or "EUR").upper() not in ("EUR", "€", "EURO"):
        raise ValueError(f"This amount is in {f['currency']}. Convert it to EUR first, then set the currency to EUR.")
    return f


def a_fact(b):
    with store.LOCK:
        c = need(b)
        new, known = b["fact"], cats(rulebook.get(c["year"]))
        f = next((x for x in c["facts"] if x["id"] == new.get("id")), None)
        if f:
            f.update({k + "_set": True for k in ("person", "ref") if k in new})
            if set(new) - {"id", "status"}:
                f["edited"] = True
            clean(f, new, known)
            extract.rematch([f], c["profile"])
            if "amount" in new:
                f["flags"] = [x for x in f["flags"] if x not in ("amount", "unsure")]
        else:
            f = clean({"id": uuid.uuid4().hex[:12], "cat": "private", "amount": "0", "currency": "EUR", "person": "A", "date": "", "vendor": "", "note": "",
                       "doc": "", "page": 0, "quote": "", "flags": [], "status": "ok", "ref": "", "de_tax": ""}, new, known)
            c["facts"].append(f)
        for k in ("was", "proposal"):
            f.pop(k, None)
        if new.get("status") == "ok":
            f["flags"] = [x for x in f["flags"] if x != "changed"]
        if f["currency"] == "EUR":
            f["flags"] = [x for x in f["flags"] if x != "currency"]
        mark(c)
        store.save(c)
    return view(c)


def a_convert(b):
    """Convert to EUR at European Central Bank rates. Only the currency and dates leave this computer."""
    c = need(b)
    f = next(x for x in c["facts"] if x["id"] == b["fact"])
    eur, note = rates.convert(f["currency"], engine.d(f["amount"]), f["date"], c["year"], f["cat"], f.get("kind"))
    paid = [k for k in c["facts"] if k.get("kind") == "bank_statement" and k["currency"] == "EUR" and k["status"] != "no" and abs(engine.d(k["amount"]) - eur) <= eur / 20 and same_payment({**f, "amount": k["amount"], "orig": ""}, k)]
    if paid:                                    # the bank line of this bill says what it cost
        k = min(paid, key=lambda k: abs(engine.d(k["amount"]) - eur))
        eur, note = engine.d(k["amount"]), f"{f['amount']} {f['currency']}, as the bank took it: {k['doc']}."
    return a_fact({"id": c["id"], "fact": {"id": f["id"], "amount": str(eur), "currency": "EUR", "note": f"{note} {f['note']}".strip()}})


def a_confirm_clean(b):
    """Confirm everything that has no warning flag."""
    with store.LOCK:
        c = need(b)
        mark(c)
        for f in c["facts"]:
            if f["status"] == "new" and not f["flags"] and f["cat"] not in ("transfer_unclear", "flight_unclear"):
                f["status"] = "ok"
        store.save(c)
    return view(c)


def a_show(b):
    c = need(b) if not b.get("folder") else {"folder": (sorter.load(str(b["folder"])) or {}).get("folder", "")}
    if b["file"] not in documents.listing(c["folder"])[0]:
        raise ValueError("File not found in the folder")
    p = str(Path(c["folder"]) / b["file"])
    if sys.platform == "win32":
        os.startfile(p)
    elif sys.platform == "darwin":
        documents.run(["open", p], 20)
    else:                                       # on Linux this can be the viewer itself: do not wait for it
        subprocess.Popen(["xdg-open", p], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {}


def a_review(b):
    c = need(b)
    if not c["runtime"]:
        raise ValueError("Read the folder first, so a runtime is chosen")
    pr = json.loads(json.dumps(c["profile"]))
    people = [pr.get("A") or {}, pr.get("B") or {}, *(pr.get("children") or []), *(pr.get("support") or [])]
    for q in [*people, *(pr.get("homes") or []), *(j for p in people for j in p.get("jobs") or [])]:
        for k in ("name", "label", "employer", "study_place"):         # not needed for this
            q.pop(k, None)
    tot, C = {}, cats(rulebook.get(c["year"]))
    for f in refresh(c):
        if f["status"] != "no":
            k = (f["cat"], f["person"])
            tot[k] = tot.get(k, D(0)) + engine.d(f["amount"])
    asked = gaps.missing(c["year"], pr, [f for f in refresh(c) if f["status"] != "no"], bool(c["docs"]))
    out = extract.review(c["runtime"], c["model"], {"tax_year": c["year"], "answers": pr, "already_asked": [m["title"] for m in asked if not m["id"].startswith("name_")],
                         "totals": [{"category": C[k][0], "person": p, "eur": str(a)} for (k, p), a in tot.items()]})
    with store.LOCK:
        c = need(b)
        c["review"] = out
        store.save(c)
    return view(c)


def a_guide(b):
    c = need(b)
    fx = usable(refresh(c), True)
    return {"rows": guide.shown(guide.rows(c["year"], c["profile"], fx, engine.assess(c["year"], c["profile"], fx)))}


def a_catalog(b):
    R = rulebook.get(int(b["year"]))
    return {"cats": {k: {"label": v[0], "group": lang.tr(v[1]), "form": v[2], "law": v[3], "hint": v[4]} for k, v in cats(R).items()},
            "topics": [{"id": t[0], "q": t[1], "look": t[3]} for t in gaps.topics(R)]}


ACTIONS = {k[2:]: v for k, v in globals().items() if k.startswith("a_") and callable(v)}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml"}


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

    def allowed(self, key=None):
        """key: None = the program's own files, which are no secret. No cookie: a browser would send it to every program on this computer."""
        host = f"127.0.0.1:{self.server.server_port}"
        here = self.headers.get("Host") == host and self.headers.get("Origin", f"http://{host}") == f"http://{host}"
        return here and (key is None or secrets.compare_digest(key.encode(), KEY.encode()))

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        export = u.path in ("/export.html", "/export.csv")
        if not self.allowed(q.get("key", "") if export else None):
            return self.send(403, lang.tr("Start Steuermappe again to get a new link."), "text/plain")
        if export:
            try:
                c = need(q)
                fx = usable(refresh(c), True)
                res = engine.assess(c["year"], c["profile"], fx)
                rs = guide.rows(c["year"], c["profile"], fx, res)
                if u.path.endswith("csv"):
                    return self.send(200, guide.to_csv(rs), "text/csv", [("Content-Disposition", f"attachment; filename=tax-{c['year']}.csv")])
                return self.send(200, guide.to_html(c["year"], rs, res, sum(f["status"] == "new" for f in c["facts"])), "text/html")
            except ValueError as e:
                return self.send(400, lang.tr(str(e)), "text/plain")
        p = WEB / {"/": "index.html"}.get(u.path, u.path[1:])
        if p.parent != WEB or not p.is_file():
            return self.send(404, "Not found", "text/plain")
        self.send(200, p.read_bytes(), TYPES.get(p.suffix, "text/plain"))

    def do_POST(self):
        fn = ACTIONS.get(self.path.removeprefix("/api/"))
        SERVER["last"] = time.monotonic()
        if not self.allowed(self.headers.get("X-Key") or "") or "application/json" not in self.headers.get("Content-Type", ""):
            return self.send(403, '{"error":"Not allowed"}')
        if not fn:
            return self.send(404, '{"error":"Unknown action"}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                raise ValueError("Request too large")
            self.send(200, json.dumps(lang.say(fn(json.loads(self.rfile.read(n) or b"{}"))), ensure_ascii=False))
        except KeyError as e:
            self.send(400, json.dumps(lang.say({"error": f"Missing: {e}"})))
        except (ValueError, runtimes.RuntimeFailed) as e:
            self.send(400, json.dumps(lang.say({"error": str(e) or type(e).__name__})))
        except Exception as e:
            self.send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))


def already():
    """Link of a copy of the app that is running already. After an update the old copy is closed first, unless it is still working."""
    try:
        r = store.read_json(".", "running")
        base = f"http://127.0.0.1:{int(r['port'])}"

        def call(name):
            q = urllib.request.Request(f"{base}/api/{name}", b"{}", {"Content-Type": "application/json", "X-Key": r["key"], "Cookie": f"sm{r['port']}={r['key']}"})      # version 1.0.0 looks at the cookie
            with runtimes.LOCAL.open(q, timeout=2) as a:
                return json.load(a)
        was = call("ping")["steuermappe"]
        if was != VERSION:
            try:
                call("quit")
                for _ in range(40):
                    time.sleep(0.25)
                    call("ping")
            except urllib.error.HTTPError as e:
                e.close()                   # it is reading papers: open it as it is
        return f"{base}/{'?key=' if was is True else '#'}{r['key']}"      # True: version 1.0.0
    except Exception:
        return None


def idle(server, minutes):
    """An installed app has no window of its own: leave when no page has been open for a while.
    It counts its own half minutes, so a night with the computer asleep is not taken for a night without a page."""
    last, quiet = None, 0
    while quiet < 2 * minutes:
        time.sleep(30)
        quiet = 0 if SERVER["last"] != last or any(j.get("running") for j in [*JOBS.values(), *update.JOBS.values()]) else quiet + 1
        last = SERVER["last"]
    server.shutdown()


def main(app=False):
    a = argparse.ArgumentParser(description="Steuermappe: German tax return helper")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--app", action="store_true", help="leave by itself when no page is open")
    o = a.parse_args()
    app = app or o.app
    link = already() if app else None
    if link:
        if not o.no_browser:
            webbrowser.open(link)
        return
    try:
        s = ThreadingHTTPServer(("127.0.0.1", o.port), Handler)
    except OSError:
        s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    SERVER.update(server=s, last=time.monotonic(), app=app)
    store.write_json(".", "running", {"port": s.server_port, "key": KEY})
    link = f"http://127.0.0.1:{s.server_port}/#{KEY}"
    if sys.stdout:
        print(f"Steuermappe is running. Open:\n{link}\nPress Ctrl+C to stop.", flush=True)
    if not o.no_browser:
        webbrowser.open(link)
    if app:
        threading.Thread(target=idle, args=(s, 30), daemon=True).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    for j in [*JOBS.values(), *update.JOBS.values()]:
        j["stop"] = True                    # what is being read now is finished, nothing new is started
    s.server_close()
    if (store.read_json(".", "running") or {}).get("key") == KEY:
        (store.ROOT / "running.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
