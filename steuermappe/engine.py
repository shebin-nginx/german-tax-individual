"""Deterministic income tax estimate. No AI in here: same facts in, same number out."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import datetime as dt
from . import params as P

Z = D(0)


def d(x):
    try:
        return D(str(x if x not in (None, "") else 0))
    except Exception:
        return Z


def i(x):
    return int(d(x))


def floor(x):
    return D(x).to_integral_value(ROUND_FLOOR)


def ceil(x):
    return D(x).to_integral_value(ROUND_CEILING)


def cents(x):
    return D(x).quantize(D("0.01"), ROUND_FLOOR)


def basic_tax(year, zve):
    if year not in P.TARIFF:
        raise ValueError(f"No verified tax amounts for {year}")
    g, e2, e3, e4, a2, a3, c3, c4, c5 = P.TARIFF[year]
    x = floor(max(Z, zve))
    if x <= g:
        t = Z
    elif x <= e2:
        y = (x - g) / 10000
        t = (D(a2) * y + 1400) * y
    elif x <= e3:
        z = (x - e2) / 10000
        t = (D(a3) * z + 2397) * z + D(c3)
    elif x <= e4:
        t = D("0.42") * x - D(c4)
    else:
        t = D("0.45") * x - D(c5)
    return floor(t)


def tariff(year, zve, split, benefits=Z):
    f = (lambda v: 2 * basic_tax(year, v / 2)) if split else (lambda v: basic_tax(year, v))
    zve = floor(max(Z, zve))
    if benefits <= 0:
        return f(zve)
    total = zve + floor(benefits)
    if total <= 0:
        return Z
    rate = (f(total) / total).quantize(D("0.000001"), ROUND_FLOOR)   # § 32b: special rate
    return floor(zve * rate)


def own_burden(gde, split, kids):
    """§ 33(3), applied step by step (BFH VI R 75/14)."""
    row = (1, 1, 2) if kids >= 3 else (2, 3, 4) if kids else (4, 5, 6) if split else (5, 6, 7)
    out, last = Z, Z
    for top, pct in zip((D(15340), D(51130), None), row):
        part = max(Z, (min(gde, top) if top else gde) - last)
        out += part * pct / 100
        last = top or last
    return out


def km_cost(p, km, trips):
    km = floor(d(km))
    return (min(km, D(20)) * p["km_near"] + max(Z, km - 20) * p["km_far"]) * d(trips)


def child_age(child, year):
    try:
        return year - int(str(child.get("birth", ""))[:4])
    except ValueError:
        return None


def married(pr):
    return pr.get("status") == "married"


def child_key(c, n):
    """Children are linked by id, so removing one never moves papers to a sibling."""
    return f"child:{c.get('id') or n}"


def child_months(c):
    return max(0, min(12, i(c.get("months", 12))))


class Calc:
    def __init__(self, year, profile, facts, who, split):
        if year not in P.YEARS:
            raise ValueError(f"No verified tax amounts for {year}")
        self.y, self.p, self.pr, self.who, self.split = year, P.YEARS[year], profile, who, split
        self.couple = married(profile)
        self.facts, self.lines, self.warn = facts, [], []
        self.n = 2 if split else 1

    # share of an amount that belongs to the people being assessed
    def share(self, person):
        if not self.couple:
            return D(1)
        if person in ("A", "B"):
            return D(1) if person in self.who else Z
        return D(len(self.who)) / 2

    def s(self, cat, person=None, ref=None):
        t = Z
        for f in self.facts:
            if f["cat"] != cat or (person and f.get("person") != person):
                continue
            if ref is not None and str(f.get("ref") or "") != str(ref):
                continue
            a = d(f["amount"])
            yrs = max(1, i(f.get("years") or 1))
            if yrs > 1:   # written off over several years, by month
                m = int(f["date"][5:7]) if f.get("date") and f["date"][:4] == str(self.y) else 1
                a = a / yrs * (13 - m) / 12
            t += a * (D(1) if person else self.share(f.get("person", "joint")))
        return t

    def sp(self, cat, who):
        """Amount of one person; jointly-tagged items go half to each spouse."""
        t = self.s(cat, who)
        j = self.s_joint(cat)
        return t + (j / 2 if self.couple else j)

    def s_joint(self, cat):
        return sum((self.s(cat, x) for x in {f.get("person", "joint") for f in self.facts} - {"A", "B"}), Z)

    def line(self, key, label, amount, law="", note=""):
        self.lines.append({"key": key, "label": label, "amount": str(cents(amount)), "law": law, "note": note})
        return amount

    def person(self, w):
        return self.pr.get(w) or {}

    def name(self, w):
        return self.person(w).get("name") or ("You" if w == "A" else "Spouse")

    # ---- income -------------------------------------------------------
    def work_costs(self, w):
        p, q = self.p, self.person(w)
        parts = {}
        commute = Z
        home = Z
        for j in q.get("jobs") or []:
            c = km_cost(p, j.get("km"), j.get("office_days"))
            if not j.get("car"):
                c = max(min(c, D(4500)), d(j.get("ticket")))
            commute += c
            home += d(j.get("home_days")) * p["home_day"]
        parts["Commute"] = max(Z, commute - self.sp("wage_commute_free", w))
        parts["Home office days"] = min(home, p["home_cap"])
        parts["Meal allowance on business trips"] = (d(q.get("trip_days_8h")) + d(q.get("trip_days_travel"))) * 14 + d(q.get("trip_days_24h")) * 28
        dh = q.get("second_home") or {}
        if dh.get("active"):
            parts["Second home: rent"] = min(self.sp("double_rent", w), D(1000) * max(0, min(12, i(dh.get("months")))))
            parts["Second home: trips home"] = km_cost(p, dh.get("km"), min(d(dh.get("trips")), D(52))) + self.sp("double_travel", w)
        for cat, lab in (("work_equipment", "Work equipment"), ("work_phone", "Phone and internet"), ("work_training", "Training"),
                         ("work_travel", "Business travel"), ("work_moving", "Work-related move"),
                         ("work_apply", "Applications"), ("work_other", "Other work costs")):
            parts[lab] = self.sp(cat, w)
        parts["Refunded by employer"] = -self.sp("work_refund", w)
        return {k: v for k, v in parts.items() if v}

    def employment(self, w):
        gross = self.sp("wage_gross", w)
        parts = self.work_costs(w)
        actual = max(Z, sum(parts.values(), Z))
        union = self.sp("union", w)
        lump = min(self.p["employee_lump"], gross)
        if self.y >= 2026:                         # § 9a sentence 3: union fees on top
            used = max(actual, lump) + union
        else:
            used = max(actual + union, lump)
        self.wk = getattr(self, "wk", {})
        self.wk[w] = {"parts": {k: str(cents(v)) for k, v in parts.items()}, "actual": str(cents(actual + union)),
                      "lump": str(lump), "used": str(cents(used)), "gross": str(cents(gross))}
        if gross or used:
            self.line(f"wage_{w}", f"{self.name(w)}: gross wage", gross, "§ 19")
            self.line(f"wk_{w}", f"{self.name(w)}: work costs", -used, "§ 9, § 9a",
                      "lump sum" if used == lump else "actual costs")
        return gross - used

    def rental(self):
        out = Z
        self.props = []
        for n, h in enumerate(self.pr.get("homes") or []):
            if h.get("use") != "let":
                continue
            if (h.get("country") or "DE").upper() != "DE":
                self.warn.append(f"Rental property abroad ({h.get('label') or n + 1}) is not in the estimate. A tax treaty decides whether it is exempt or credited.")
                continue
            ref = h.get("id") or str(n)
            inc = self.raw("rent_income", ref)
            cost = {"Interest": self.raw("rent_interest", ref), "Repairs": self.raw("rent_repair", ref), "Other costs": self.raw("rent_cost", ref)}
            built = i(h.get("built"))
            price, land = d(h.get("price")), d(h.get("land_pct"))
            if price and built:
                rate = D("0.03") if built >= 2023 else D("0.025") if built < 1925 else D("0.02")
                by = str(h.get("bought") or "")
                m = 12
                if by[:4] == str(self.y):
                    m = 13 - (i(by[5:7]) or 1)
                elif by[:4].isdigit() and int(by[:4]) > self.y:
                    m = 0
                cost["Depreciation"] = ceil(price * (100 - land) / 100 * rate * m / 12)
                if by[:4].isdigit() and self.y - int(by[:4]) <= 3 and cost["Repairs"] > price * (100 - land) / 100 * D("0.15") / D("1.19"):
                    self.warn.append(f"{h.get('label') or 'Rental'}: repairs near 15% of the building price within 3 years of purchase must be depreciated instead (§ 6(1) no. 1a).")
                if not land:
                    self.warn.append(f"{h.get('label') or 'Rental'}: land share is 0%, so depreciation is too high. Land is never depreciated.")
            pct = d(h.get("market_pct") or 100)
            if pct < 50:
                cost = {k: v * pct / 100 for k, v in cost.items()}
            elif pct < 66:
                self.warn.append(f"{h.get('label') or 'Rental'}: rent is 50-66% of market level. Full deduction needs a positive long-term forecast (§ 21(2)).")
            net = inc - sum(cost.values(), Z)
            mine = net * self.share(h.get("owner") or "joint")
            self.props.append({"label": h.get("label") or f"Property {n + 1}", "income": str(cents(inc)),
                               "costs": {k: str(cents(v)) for k, v in cost.items() if v}, "net": str(cents(net))})
            self.line(f"rent_{n}", f"Rental result: {h.get('label') or n + 1}", mine, "§ 21")
            out += mine
        return out

    def raw(self, cat, ref):
        return sum((d(f["amount"]) for f in self.facts if f["cat"] == cat and str(f.get("ref") or "") == str(ref)), Z)

    # ---- deductions ---------------------------------------------------
    def provisions(self):
        p = self.p
        er, ee = self.s("pension_er"), self.s("pension_ee") + self.s("ruerup")
        pension = max(Z, min(er + ee, p["pension_cap"] * self.n) * p["pension_pct"] - er)
        health = self.s("health_ee")
        core = max(Z, health * D("0.96") + self.s("care_ee") + self.s("health_private") + self.s("child_health") - self.s("health_refund"))
        extra = health * D("0.04") + self.s("unemp_ee") + self.s("insurance_other")
        other = max(core, min(core + extra, D(1900) * self.n))
        self.insurance_room = other > core
        self.line("pension", "Pension contributions", -pension, "§ 10(3)")
        self.line("health", "Health, care and other insurance", -other, "§ 10(4)")
        return ceil(pension + other)

    def children(self):
        out = []
        for n, c in enumerate(self.pr.get("children") or []):
            m = child_months(c)
            half = d(c.get("share") or (1 if self.couple else "0.5"))
            out.append({**c, "n": n, "key": child_key(c, n), "m": m, "share": half * (D(len(self.who)) / 2 if self.couple else 1),
                        "factor": d(c.get("factor") or 1), "age": child_age(c, self.y)})
        return out

    def special(self, gde):
        p = self.p
        t = max(Z, self.s("wage_church") + self.s("church_paid") - self.s("church_refund"))
        don = min(self.s("donation"), max(Z, gde) * D("0.20"))
        edu = sum((min(self.sp("education_first", w), D(6000)) for w in self.who), Z)
        care = school = Z
        for c in self.kids:
            ref = c["key"]
            half = D(len(self.who)) / 2 if self.couple else D(1)
            cc = self.s("childcare", ref)
            if cc and c["age"] is not None and c["age"] > 14 and not i(c.get("gdb")):
                self.warn.append(f"Childcare for {c.get('name') or 'a child'} is not counted: the limit is the 14th birthday.")
                cc = Z
            care += min(cc * p["childcare_pct"], p["childcare_cap"] * c["factor"]) * half
            school += min(self.s("school_fee", ref) * D("0.30"), D(5000)) * half
        total = t + don + edu + care + school
        lump = D(36) * self.n
        for k, lab, v, law in (("church", "Church tax", t, "§ 10(1) no. 4"), ("donation", "Donations", don, "§ 10b"),
                               ("edu", "Own first education", edu, "§ 10(1) no. 7"), ("care", "Childcare", care, "§ 10(1) no. 5"),
                               ("school", "Private school fees (30%)", school, "§ 10(1) no. 9")):
            if v:
                self.line(k, lab, -v, law)
        if total < lump:
            self.line("sa_lump", "Special expenses lump sum", -(lump - total), "§ 10c")
        return max(total, lump)

    def extraordinary(self, gde):
        p, out = self.p, Z
        counted = [c for c in self.kids if c["m"]]
        med = max(Z, self.s("medical") + self.s("funeral") - self.s("medical_refund"))
        own = own_burden(max(Z, gde), self.split, len(counted))
        self.medical_gap = max(Z, own - med)
        if med > own:
            out += -self.line("medical", "Medical and similar costs above your own share", -(med - own), "§ 33", f"own share {cents(own)}")
        for n, r in enumerate(self.pr.get("support") or []):
            fx = [f for f in self.facts if f["cat"] == "support" and str(f.get("ref") or "") == str(r.get("id") or n)]
            paid = sum((d(f["amount"]) for f in fx), Z)
            if not paid:
                continue
            fac = d(r.get("factor") or 1)
            first = min((int(f["date"][5:7]) for f in fx if (f.get("date") or "")[:4] == str(self.y)), default=1)
            months = min(max(0, min(12, i(r.get("months") or 12))), 13 - first)
            cap = ceil(D(P.TARIFF[self.y][0]) * fac * months / 12)
            cap = max(Z, cap - max(Z, d(r.get("own_income")) - D(624) * fac))
            v = min(paid, cap) * (D(len(self.who)) / 2 if self.couple else 1)
            if v:
                out += -self.line(f"support_{n}", f"Support for {r.get('name') or 'relative'}", -v, "§ 33a(1)", f"maximum {cap}")
            self.warn.append(f"Support for {r.get('name') or 'relative'}: the tax office also applies an income-based limit (Opfergrenze) that this estimate leaves out, and wants proof of need.")
        for c in self.kids:
            if c["age"] is not None and c["age"] >= 18 and c.get("education") and c.get("away") and c["m"]:
                m = min(c["m"], i(c.get("away_months") or 12))
                if c["age"] == 18:
                    m = min(m, 13 - (i(str(c.get("birth"))[5:7]) or 1))
                v = ceil(p["training_allow"] * c["factor"] * m / 12) * c["share"]
                out += -self.line(f"train_{c['n']}", f"{c.get('name') or 'Child'}: studying away from home", -v, "§ 33a(2)")
        people = [(self.name(w), self.person(w), D(1)) for w in self.who] + [(c.get("name") or "Child", c, c["share"]) for c in self.kids if c["m"]]
        for nm, q, sh in people:
            if q.get("helpless"):
                v = D(7400)
            else:
                v = next((D(a) for g, a in P.DISABILITY if i(q.get("gdb")) >= g), Z)
            if v:
                out += -self.line("disab", f"{nm}: disability allowance", -v * sh, "§ 33b")
        for w in self.who:
            v = D(P.CARE.get(i(self.person(w).get("care_level")), 0))
            if v:
                out += -self.line("carelump", f"{self.name(w)}: allowance for caring for a relative", -v, "§ 33b(6)")
        return out

    def capital(self):
        fund = self.s("cap_equity_fund") * D("0.70")
        general = self.s("cap_income") + fund - self.s("cap_loss")
        stock = max(Z, self.s("cap_stock_gain") - self.s("cap_stock_loss"))
        total = max(Z, general + stock)
        return max(Z, total - self.p["saver"] * self.n), total

    # ---- everything together -------------------------------------------
    def run(self):
        p, y = self.p, self.y
        self.kids = self.children()
        emp = {w: self.employment(w) for w in self.who}
        rent = self.rental()
        extra, per = rent, {}
        for w in self.who:
            g = self.sp("private_sale_gain", w) - self.sp("private_sale_loss", w)
            g = Z if g < p["private_sale"] else g
            o = self.sp("other_income", w)
            o = Z if o < 256 else o
            b = self.sp("self_profit", w)
            per[w] = emp[w] + g + o + b + rent / len(self.who)
            for k, lab, v, law in (("ps", "private sales", g, "§ 23"), ("oi", "other income", o, "§ 22 no. 3"), ("se", "self-employment", b, "§§ 15, 18")):
                if v:
                    self.line(f"{k}_{w}", f"{self.name(w)}: {lab}", v, law)
            extra += g + o + b
        gde = sum(emp.values(), Z) + extra
        has_wage = any(self.sp("wage_gross", w) for w in self.who)
        hardship = Z
        if has_wage and 0 < extra <= 820:
            hardship = extra if extra <= 410 else D(820) - extra
        if not self.couple and self.pr.get("single_parent"):
            k = [c for c in self.kids if c["m"]]
            if k:
                v = (p["single_parent"] + 240 * (len(k) - 1)) * max(c["m"] for c in k) / 12
                gde -= v
                self.line("single_parent", "Single-parent relief", -v, "§ 24b")
        self.line("gde", "Total income", gde, "§ 2(3)")
        zve = gde - self.special(gde) - self.provisions() - self.extraordinary(gde)
        if hardship:
            zve -= -self.line("hardship", "Small side income relief", -hardship, "§ 46(3), § 70 EStDV")
        benefits = self.s("benefit")
        cap, cap_total = self.capital()
        flat = self.settle(zve, benefits, cap, Z)
        best = flat
        if cap > 0:
            alt = self.settle(zve + cap, benefits, Z, cap)
            if alt["total"] < flat["total"]:
                best = alt
                best["cap_choice"] = "personal rate (Günstigerprüfung, § 32d(6))"
        paid = {k: self.s(k) for k in ("wage_tax", "wage_soli", "wage_church", "cap_tax", "cap_soli", "cap_church", "prepaid")}
        prepaid = sum(paid.values(), Z)
        self.line("zve", "Taxable income", floor(max(Z, best["zve"])), "§ 2(5)")
        for k, lab, v, law in (("tax", "Income tax by tariff", best["income_tax"], "§ 32a"),
                               ("credit", "Household and energy credits", -best["credit"], "§ 35a, § 35c"),
                               ("kgback", "Child benefit already received", best["kindergeld"], "§ 31"),
                               ("cap", "Flat tax on investments", best["cap_tax"], "§ 32d"),
                               ("soli", "Solidarity surcharge", best["soli"], "SolzG"), ("churchtax", "Church tax", best["church"], ""),
                               ("paid", "Already paid or withheld", -prepaid, "§ 36")):
            if v:
                self.line(k, lab, v, law)
        self.unsupported()
        res = {"year": y, "who": list(self.who), "split": self.split, "zve": str(floor(max(Z, best["zve"]))),
               "total_tax": str(cents(best["total"])), "prepaid": str(cents(prepaid)),
               "refund": str(cents(prepaid - best["total"])), "child_choice": best["child_choice"],
               "cap_choice": best.get("cap_choice", "flat 25%" if cap else ""), "cap_taxable": str(cents(cap)),
               "lines": self.lines, "warnings": self.warn, "work": self.wk, "properties": self.props,
               "medical_gap": str(cents(self.medical_gap)), "insurance_room": self.insurance_room,
               "extra_income": str(cents(extra)), "benefits": str(cents(benefits)), "cap_total": str(cents(cap_total)),
               "saver_unused": str(cents(max(Z, p["saver"] * self.n - cap_total)))}
        return res

    def credits(self):
        c = min(self.s("minijob_home") * D("0.2"), D(510)) + min(self.s("household") * D("0.2"), D(4000)) + min(self.s("craftsman") * D("0.2"), D(1200))
        rate, cap = (D("0.06"), D(12000)) if i(self.pr.get("energy_year") or 1) == 3 else (D("0.07"), D(14000))
        # caps are per household, so half each when a couple files separately
        f = D(len(self.who)) / 2 if self.couple else D(1)
        if f != 1:
            full = Calc(self.y, self.pr, self.facts, ("A", "B"), True)
            return full.credits() * f
        return c + min(self.s("energy") * rate, cap)

    def settle(self, zve, benefits, cap, cap_in_tariff):
        p, y = self.p, self.y
        kids = sorted((c for c in self.kids if c["m"]), key=lambda c: str(c.get("birth") or ""))
        rates = P.KINDERGELD[y]
        cur, kg_total, used = zve, Z, 0
        allow_all = Z
        for k, c in enumerate(kids):
            al = (p["child_allow"] + p["child_bea"]) * c["factor"] * c["share"] * c["m"] / 12
            kg = Z if c.get("no_kindergeld") else (D(rates[min(k, len(rates) - 1)]) * c["m"] + P.KINDERGELD_BONUS.get(y, 0)) * c["share"]
            allow_all += al
            if tariff(y, cur, self.split, benefits) - tariff(y, cur - al, self.split, benefits) > kg:
                cur -= al
                kg_total += kg
                used += 1
        tax = tariff(y, cur, self.split, benefits)
        credit = min(self.credits(), tax)
        # soli and church tax always use the child allowances (§ 3(2) SolzG, § 51a EStG)
        q = self.s("cap_foreign_tax")
        q_tariff = min(q, tax - credit) if cap_in_tariff else Z
        base = max(Z, tariff(y, zve - allow_all, self.split, benefits) - self.credits() - q_tariff)
        members = [w for w in self.who if self.person(w).get("church")]
        rate = D("0.08") if self.pr.get("state") in ("BY", "BW") else D("0.09")
        part = D(len(members)) / len(self.who)
        k = rate * part
        qf = min(q, cap / 4)
        ct = cents(max(Z, (cap - 4 * qf) / (4 + k))) if cap else Z
        free = p["soli_free"] * self.n
        soli = Z if base <= free else cents(min(base * D("0.055"), (base - free) * D("0.119")))
        soli += cents(ct * D("0.055"))
        church = cents(base * k) + cents(ct * k)
        if 0 < part < 1:
            note = "Only one of you pays church tax: the split between you is approximated here."
            if note not in self.warn:
                self.warn.append(note)
        total = tax - credit - q_tariff + kg_total + ct + soli + church
        return {"zve": cur, "income_tax": tax, "credit": credit + q_tariff, "kindergeld": kg_total, "cap_tax": ct, "soli": soli,
                "church": church, "total": total,
                "child_choice": "" if not kids else f"allowance better for {used} of {len(kids)}" if used else "child benefit better"}

    def unsupported(self):
        for cat, msg in (("severance", "Severance pay: the one-fifth rule (§ 34) is not calculated. The amount is left out of this estimate."),
                         ("pension_income", "Pensions: the taxable share is not calculated. The amount is left out."),
                         ("riester", "Riester: the allowance check (§ 10a) is not calculated. File Anlage AV; it can only help you."),
                         ("self_profit", "Self-employment: you also need an EÜR and possibly trade tax and VAT returns, which this app does not prepare.")):
            if self.s(cat):
                self.warn.append(msg)
        for f in self.facts:
            if f["cat"] == "work_equipment" and d(f["amount"]) > 952 and not i(f.get("years")):
                self.warn.append(f"{f.get('vendor') or 'Work equipment'} ({f['amount']} EUR) is above 952 EUR incl. VAT. Unless it is a computer, set the years of use to spread it.")
            if f["cat"].startswith("rent_") and str(f.get("ref") or "") not in {str(h.get("id") or n) for n, h in enumerate(self.pr.get("homes") or []) if h.get("use") == "let"}:
                self.warn.append(f"Rental item {f.get('vendor') or f['cat']} ({f['amount']} EUR) is not linked to a let property, so it is not counted.")
            if f["cat"] in ("childcare", "school_fee") and f.get("person") not in {c["key"] for c in self.kids}:
                self.warn.append(f"{f.get('vendor') or f['cat']} ({f['amount']} EUR) is not linked to a child, so it is not counted.")
            if f["cat"] == "support" and str(f.get("ref") or "") not in {str(r.get("id") or n) for n, r in enumerate(self.pr.get("support") or [])}:
                self.warn.append(f"Transfer of {f['amount']} EUR is not linked to a supported relative, so it is not counted.")


def assess(year, profile, facts):
    """Best filing option for these facts."""
    if not married(profile):
        r = Calc(year, profile, facts, ("A",), False).run()
        r["option"] = "Individual"
        return r
    joint = Calc(year, profile, facts, ("A", "B"), True).run()
    a, b = (Calc(year, profile, facts, (w,), False).run() for w in "AB")
    sep = D(a["refund"]) + D(b["refund"])
    joint["option"] = "Joint (Zusammenveranlagung)"
    joint["separate_refund"] = str(sep)
    joint["better"] = "separate" if sep > D(joint["refund"]) else "joint"
    return joint


def mandatory(year, profile, res, facts):
    """Reasons a return is compulsory (§ 46(2))."""
    why = []
    if d(res["benefits"]) > 410:
        why.append("You received more than 410 EUR of parental, unemployment, sick or similar pay.")
    if d(res["extra_income"]) > 410:
        why.append("You had more than 410 EUR of income without wage tax (rent, self-employment, private sales).")
    cls = [str((profile.get(w) or {}).get("tax_class") or "") for w in "AB"]
    if married(profile) and ({"3", "5"} & set(cls) or "4F" in cls):
        why.append("You used tax classes III/V or IV with factor.")
    for w in "AB":
        if len([j for j in (profile.get(w) or {}).get("jobs") or [] if j.get("parallel")]) > 0:
            why.append("One of you had two jobs at the same time (tax class VI).")
    t = profile.get("topics") or {}
    untaxed = any(f["cat"] in ("cap_income", "cap_stock_gain", "cap_equity_fund") and f.get("de_tax") == "no" for f in facts)
    if untaxed:
        why.append("You had investment income without German tax withheld. It must be declared (§ 32d(3)).")
    if any(f["cat"] == "severance" for f in facts):
        why.append("You received severance pay taxed at the reduced rate.")
    return why


def maybe_mandatory(profile):
    """Answers that could make a return compulsory once the papers are in."""
    t = profile.get("topics") or {}
    return [m for k, m in (("foreign_broker", "Your foreign account: any interest, dividend or gain there must be declared."),
                           ("benefits", "Parental, unemployment, sick or similar pay above 410 EUR."),
                           ("business", "Self-employed income above 410 EUR."), ("side_income", "Other income above 410 EUR."),
                           ("foreign_income", "Income abroad above 410 EUR.")) if t.get(k) == "yes"]


def deadline(year, compulsory, today=None):
    today = today or dt.date.today()
    m, adv, vol = (dt.date.fromisoformat(x) for x in P.DEADLINES[year])
    due = m if compulsory else vol
    return {"compulsory": compulsory, "due": due.isoformat(), "with_adviser": adv.isoformat(), "compulsory_due": m.isoformat(),
            "days_left": (due - today).days, "year_over": today.year > year}
