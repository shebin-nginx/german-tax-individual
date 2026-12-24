"""The sheet to type into Mein ELSTER or any tax program: form, field, value, proof."""
import csv, html, io
from collections import defaultdict
from decimal import Decimal as D
from . import engine as E, rulebook
from .catalog import NO_EFFECT, cats


def person_name(pr, key):
    if str(key).startswith("child:"):
        return next((c.get("name") or f"Child {n + 1}" for n, c in enumerate(pr.get("children") or []) if E.child_key(c, n) == key), "Child (removed)")
    return {"A": (pr.get("A") or {}).get("name") or "Person A", "B": (pr.get("B") or {}).get("name") or "Person B"}.get(key, "Both" if E.married(pr) else (pr.get("A") or {}).get("name") or "You")


KAP = {"cap_income", "cap_total", "cap_stock_gain", "cap_stock_loss", "cap_loss"}


def capital(R, pn, facts):
    """Anlage KAP asks for the total INCLUDING share gains, then for the share gains contained in it."""
    for person in sorted({f.get("person", "joint") for f in facts if f["cat"] in KAP}):
        for home in ("yes", "no", ""):
            fs = [f for f in facts if f["cat"] in KAP and f.get("person", "joint") == person and (f.get("de_tax") or "") == home]
            if not fs:
                continue
            t = lambda *c: sum((E.d(f["amount"]) for f in fs if f["cat"] in c), D(0))
            proof = "; ".join(sorted({f["doc"] or "entered by hand" for f in fs}))
            total = t("cap_income", "cap_total", "cap_stock_gain")
            if home == "yes":
                R("Anlage KAP", pn(person), "Investment income with German tax withheld, total (Kapitalerträge)", total, proof, "as printed on the certificate, includes share gains")
            elif home == "":
                R("Anlage KAP", pn(person), "NOT READY: say whether German tax was withheld", total, proof, "answer it under Check the amounts")
            else:
                R("Anlage KAP", pn(person), "Investment income without German tax withheld, total", total - t("cap_loss", "cap_stock_loss"), proof, "gains minus losses; use the line for foreign income if the bank is abroad")
            for c, lab in (("cap_stock_gain", "contained in it: gains from shares"), ("cap_loss", "losses other than shares"), ("cap_stock_loss", "losses from shares")):
                if t(c):
                    R("Anlage KAP", pn(person), "  " + lab, t(c), proof)


def rows(year, pr, facts, res):
    out, C = [], cats(rulebook.get(year))
    R = lambda form, person, field, value, proof="", note="": out.append({"form": form, "person": person, "field": field, "value": str(value), "proof": proof, "note": note})
    pn = lambda k: person_name(pr, k)
    people, facts, p = ("A", "B") if E.married(pr) else ("A",), E.mine(pr, facts), rulebook.get(year)
    R("Hauptvordruck", "", "Family status", pr.get("status", ""))
    if E.married(pr):
        R("Hauptvordruck", "", "Assessment", "Einzelveranlagung" if res.get("better") == "separate" else "Zusammenveranlagung", "", "better option in this estimate")
    for w in people:
        q = pr.get(w) or {}
        work = E.at_work(q)
        for j in work.get("jobs") or []:
            if j.get("mini"):
                continue
            e = j.get("employer") or "Employer"
            R("Anlage N", pn(w), f"{e}: days travelled to work", j.get("office_days") or 0, "", f"{j.get('km') or 0} km one way" + (", by car" if j.get("car") else ""))
            if E.d(j.get("home_days")):
                R("Anlage N", pn(w), f"{e}: home-office days (Tagespauschale)", j["home_days"])
            if E.d(j.get("ticket")):
                R("Anlage N", pn(w), f"{e}: tickets for public transport, whole year", j["ticket"], "tickets or bank statement")
        home = work.get("second_home") or {}
        if home.get("active"):
            R(C["double_rent"][2], pn(w), "Second home: months / km between the homes / trips home", f"{home.get('months') or '?'} / {home.get('km') or '?'} / {home.get('trips') or 0}")
        if E.d(q.get("pension_free")) or q.get("pension_from"):
            R("Anlage R", pn(w), "Pension started in / fixed tax-free amount", f"{q.get('pension_from') or '?'} / {q.get('pension_free') or '?'}")
        if E.d(work.get("trip_km")):
            R("Anlage N", pn(w), "Business trips by own car, km driven", work["trip_km"], "", f"{p['km_trip']} EUR per km")
        if E.i(q.get("gdb")) or E.mark(q):
            R("Anlage Außergewöhnliche Belastungen", pn(w), "Degree of disability / mark", f"{E.i(q.get('gdb')) or '?'} / {E.mark(q) or 'none'}", "disability card or notice")
        if E.i(q.get("care_level")):
            R("Anlage Außergewöhnliche Belastungen", pn(w), "Care grade of the relative you nurse unpaid (Pflege-Pauschbetrag)", q["care_level"], "notice of the care insurance")
        meal = res["work"].get(w, {}).get("parts", {}).get("Meal allowance on business trips")
        if meal:
            R("Anlage N", pn(w), "Meal allowances (Verpflegungspauschalen)", meal, "", "domestic rates; other rates abroad")
    group = defaultdict(list)
    capital(R, pn, facts)
    for f in facts:
        if f["cat"] not in NO_EFFECT and f["cat"] not in KAP:
            linked = f["cat"] == "support" or f["cat"].startswith("rent_")            # on other kinds the link is left over from before the kind was changed
            group[(C[f["cat"]][2], f.get("person", "joint"), f["cat"], linked and f.get("ref") or "")].append(f)
    refs = {str(h.get("id") or n): h.get("label") or f"Property {n + 1}" for n, h in enumerate(pr.get("homes") or [])}
    refs |= {str(r.get("id") or n): r.get("name") or f"Relative {n + 1}" for n, r in enumerate(pr.get("support") or [])}
    for (form, person, cat, ref), fs in sorted(group.items(), key=lambda x: (x[0][0], str(x[0][1]), x[0][2])):
        cut = res["counts"].get(f"{cat} {ref or person}")
        if cut and not E.d(cut):
            continue                                            # the calculation leaves it out and says why
        part = [f"{year} is one part of {f['amount']} EUR ({f.get('vendor') or 'equipment'}, bought {f.get('date') or year}, {f['years']} years of use)" for f in fs if E.counted(f, year) != E.d(f["amount"])]
        if cut:
            part = [f"only what was paid until the {p['childcare_age']}th birthday counts, enter that period"]
        R(form, pn(person), C[cat][0] + (f" ({refs[ref]})" if ref in refs else ""), cut or E.cents(sum((E.counted(f, year) for f in fs), D(0))) if part else sum((E.d(f["amount"]) for f in fs), D(0)),
          "; ".join(sorted({f"{f['doc']} p.{f['page']}" if f.get("doc") else "entered by hand" for f in fs})),
          ". ".join([C[cat][3] + (" EStG" if C[cat][3].startswith("§") and " " not in C[cat][3][-5:] else ""), *part]))
    for n, x in enumerate(res["properties"]):
        if x["costs"].get("Depreciation"):
            R("Anlage V", "", f"Depreciation (AfA) {x['label']}", x["costs"]["Depreciation"], "purchase contract")
    for n, c in enumerate(pr.get("children") or []):
        R("Anlage Kind", pn(E.child_key(c, n)), "Born / months entitled to child benefit", f"{c.get('birth', '')} / {E.child_months(c, year)}")
        if E.studying(c):
            R("Anlage Kind", pn(E.child_key(c, n)), "In education at", c.get("study_place") or "?", "", "lives away from home" if c.get("away") else "lives at home")
        if (E.i(c.get("gdb")) or E.mark(c)) and E.child_months(c, year):
            R("Anlage Kind", pn(E.child_key(c, n)), "Degree of disability / mark, transferred to you", f"{E.i(c.get('gdb')) or '?'} / {E.mark(c) or 'none'}", "disability card or notice")
    for x in res["lines"]:
        if x["key"] == "single_parent":
            R("Anlage Kind", pn("A"), "Single-parent relief (Entlastungsbetrag für Alleinerziehende)", x["amount"].lstrip("-"), "child registered at your home", x["note"] or "no other adult in the home")
    return out


def basis(year):
    r = rulebook.get(year)
    return f"Tax rules for {year}, checked on {r.checked}." + (f" They can still change: {r.open}" if r.open else "")


def to_csv(rs):
    b = io.StringIO()
    w = csv.writer(b, delimiter=";")
    w.writerow(["Form", "Person", "Field", "Value", "Proof", "Note"])
    safe = lambda v: "'" + v if v[:1] in tuple("=+-@\t") and not v.replace("-", "", 1).replace(".", "", 1).isdigit() else v
    for r in rs:
        w.writerow([safe(str(r[k])) for k in ("form", "person", "field", "value", "proof", "note")])
    return "\ufeff" + b.getvalue()


def to_html(year, rs, res, open_items):
    e = html.escape
    t = "".join(f"<tr><td>{e(r['form'])}</td><td>{e(r['person'])}</td><td>{e(r['field'])}</td><td class=n>{e(r['value'])}</td><td>{e(r['proof'])}</td><td>{e(r['note'])}</td></tr>" for r in rs)
    c = "".join(f"<tr><td>{e(l['label'])}</td><td class=n>{e(l['amount'])}</td><td>{e(l['law'])}</td><td>{e(l['note'])}</td></tr>" for l in res["lines"])
    w = "".join(f"<li>{e(x)}</li>" for x in res["warnings"])
    money = lambda v: f"{'refund' if E.d(v) >= 0 else 'payment due'} of {abs(E.d(v))} EUR"
    apart = res.get("better") == "separate"
    return f"""<!doctype html><meta charset=utf-8><title>Tax return {year}: entry sheet</title>
<style>body{{font:13px/1.45 -apple-system,sans-serif;margin:32px;color:#1c2523}}table{{border-collapse:collapse;width:100%;margin:12px 0 28px}}td,th{{border-bottom:1px solid #d5dbd8;padding:5px 8px;text-align:left;vertical-align:top}}.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}</style>
<h1>Tax return {year}: entry sheet</h1><p>Confirmed items only. {open_items} open {"item is" if open_items == 1 else "items are"} not in here. Estimate, not a tax bill and not tax advice.</p>
<p>{e(basis(year))}</p>
<h2>What to enter</h2><table><tr><th>Form<th>Person<th>Field<th>Value (EUR)<th>Proof<th>Note</tr>{t}</table>
{f'<p><b>Two separate returns are better in this estimate: {money(res["separate_refund"])} in total. Filing together gives a {money(res["refund"])}.</b></p>' if apart else ''}
<h2>Calculation{' if you file together' if apart else ''}</h2><table>{c}<tr><th>Estimated {'refund' if E.d(res['refund']) >= 0 else 'payment due'}<th class=n>{abs(E.d(res['refund']))}<th><th></tr></table>
{'<h2>Not covered or to check</h2><ul>' + w + '</ul>' if w else ''}"""
