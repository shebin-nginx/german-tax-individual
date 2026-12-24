"""Deterministic income tax estimate. No AI in here: same facts and same rule file in, same number out.

Every amount and percentage that a law can change comes from the rule file of the year (rulebook.py).
"""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
import datetime as dt
from . import rulebook as R
from .catalog import C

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
    return R.tax(R.get(year)["tariff"], max(Z, zve))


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


def own_burden(b, gde, split, kids):
    """§ 33(3), applied step by step (BFH VI R 75/14). b: the table of the year."""
    row = b["many"] if kids >= 3 else b["kids"] if kids else b["couple"] if split else b["single"]
    out, last = Z, Z
    for top, pct in zip((*b["steps"], None), row):
        part = max(Z, (min(gde, top) if top else gde) - last)
        out += part * pct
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
    """Assessed together. A spouse who lives outside the EU/EEA cannot be (§ 1a, § 26): status "abroad"."""
    return pr.get("status") == "married"


EEA = set("DE AT BE BG HR CY CZ DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO CH".split())


def no_benefit(c):
    """Children living outside the EU/EEA give no German child benefit (§ 63(1) sentence 6), so the allowance applies in full."""
    if c.get("benefit") in ("yes", "no"):
        return c["benefit"] == "no"
    return bool(c.get("no_kindergeld")) or (c.get("country") or "DE").strip().upper() not in EEA


def child_key(c, n):
    """Children are linked by id, so removing one never moves papers to a sibling."""
    return f"child:{c.get('id') or n}"


def studying(c):
    return c.get("education") in (True, "yes")


def child_until(c):
    """Months of the year of a birthday in which the child is still younger. Somebody born on the 1st completes the year on the day before."""
    b = str(c.get("birth") or "")
    return max(0, i(b[5:7]) - (b[8:10] == "01"))


def child_months(c, year):
    """Months that count for child benefit and allowance: as entered, otherwise from the date of birth (§ 32(3) to (5))."""
    if c.get("months") not in (None, ""):
        return max(0, min(12, i(c["months"])))
    b, age = str(c.get("birth") or ""), child_age(c, year)
    if age is None or len(b) < 10:
        return 12
    month, until = i(b[5:7]), child_until(c)
    if age <= 0:
        return 13 - month if age == 0 else 0
    if age < 18 or studying(c) and age < 25:
        return 12
    return until if age == (25 if studying(c) else 18) else 0


def mine(pr, facts):
    """Papers of a spouse who is not part of this return never count in it."""
    return facts if married(pr) else [f for f in facts if f.get("person") != "B"]


def split_table(pr, year):
    """The table for couples also applies to a widowed person in the year after the spouse died (§ 32a(6) no. 1)."""
    return pr.get("status") == "widowed" and i(pr.get("spouse_died")) == year - 1


def mark(q):
    """Mark in the disability card. Care grade 4 or 5 counts as H."""
    return "H" if q.get("helpless") else str(q.get("mark") or "")


def households(people):
    """Supported people who live together share what is sent to any of them. -> {person: first person of the household}"""
    out = {}
    for n, r in enumerate(people):
        k = str(r.get("id") or n)
        out[k] = out.get(str(r.get("with") or ""), k)
    return out


def months_off(bought, total, year):
    """How many months of this year something is still written off. total: its whole life in months."""
    before = 12 * (year - i(bought[:4])) - (i(bought[5:7]) or 1) + 1
    return max(0, min(total, before + 12) - max(0, before))


def counted(f, year):
    """What an amount counts for in this year. Work equipment can be spread over its years of use, by month."""
    a, n = d(f["amount"]), 12 * i(f.get("years")) if f["cat"] == "work_equipment" else 0
    return a * months_off(f.get("date") or str(year), n, year) / n if n > 12 else a


def at_work(q):
    """What a person answered about work. Whatever was entered before "No work" was chosen is hidden on the page, so it does not count."""
    return {} if q.get("work") == "none" else q


def abroad(c):
    return (c.get("country") or "DE").strip().upper() != "DE"


def trips_lump(p, q):
    """§ 33(2a): a lump sum for trips because of a disability. Counts like medical costs, so only above the own share."""
    g, m = i(q.get("gdb")), mark(q)
    return p["travel_high"] if m in ("aG", "H") else p["travel_low"] if g >= 80 or g >= 70 and m == "G" else Z


class Calc:
    def __init__(self, year, profile, facts, who, split, personal=False):
        """personal: investment income is taxed at the personal rate and not at the flat one."""
        self.y, self.p, self.pr, self.who, self.split, self.personal = year, R.get(year), profile, who, split, personal
        self.couple = married(profile)
        self.facts, self.lines, self.warn = facts, [], []
        self.counts = {}                                  # what is left of money that does not count in full, for the entry sheet
        self.n = len(who)                                 # maximums count per person
        self.sev = self.surplus = Z
        self.wk, self.active_wage, self.costs = {}, {}, {}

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
            t += counted(f, self.y) * (D(1) if person else self.share(f.get("person", "joint")))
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
        p, q = self.p, at_work(self.person(w))
        parts = {}
        commute = Z
        home = Z
        real = i(q.get("gdb")) >= 70 or i(q.get("gdb")) >= 50 and mark(q) in ("G", "aG")      # § 9(2) sentence 3: real cost, both ways
        for j in q.get("jobs") or []:
            if j.get("mini"):                               # taxed at a flat rate by the employer: neither pay nor costs count (§ 40a(5), § 40(3))
                continue
            c = km_cost(p, j.get("km"), j.get("office_days"))
            if not j.get("car"):
                c = max(min(c, p["km_cap"]), d(j.get("ticket")))
            elif real:
                c = max(c, 2 * floor(d(j.get("km"))) * d(j.get("office_days")) * p["km_trip"])
            commute += ceil(c)
            home += d(j.get("home_days")) * p["home_day"]
        parts["Commute"] = max(Z, commute - self.sp("wage_commute_free", w))
        parts["Home office days"] = min(home, p["home_cap"])
        parts["Meal allowance on business trips"] = (d(q.get("trip_days_8h")) + d(q.get("trip_days_travel"))) * p["meal_short"] + d(q.get("trip_days_24h")) * p["meal_full"]
        parts["Business trips by own car"] = d(q.get("trip_km")) * p["km_trip"]
        dh = q.get("second_home") or {}
        if dh.get("active"):
            parts["Second home: rent"] = min(self.sp("double_rent", w), p["second_home_cap"] * max(0, min(12, i(dh.get("months")))))
            parts["Second home: trips home"] = km_cost(p, dh.get("km"), min(d(dh.get("trips")), D(52))) + self.sp("double_travel", w)
        elif self.s("double_rent", w) or self.s("double_travel", w):
            self.counts.update({f"double_rent {w}": Z, f"double_travel {w}": Z})
            self.warn.append(f"{self.name(w)}: rent and trips home of a second home are not counted, because no second home is ticked under Jobs and commute.")
        for cat, lab in (("work_equipment", "Work equipment"), ("work_phone", "Phone and internet"), ("work_training", "Training"),
                         ("work_travel", "Business travel"), ("work_moving", "Work-related move"),
                         ("work_apply", "Applications"), ("work_other", "Other work costs")):
            parts[lab] = self.sp(cat, w)
        for x in self.new_rules("work", "person"):
            parts[x["label"]] = self.capped(x, w)
        parts["Refunded by employer"] = -self.sp("work_refund", w)
        return {k: ceil(v) if v > 0 else -floor(-v) for k, v in parts.items() if v}

    def new_rules(self, kind, per=None):
        return [x for x in self.p.extra if x["kind"] == kind and per in (None, x["per"])]

    def capped(self, x, w):
        """A new rule from the rule file: share of the cost, up to a maximum."""
        v = self.sp("x_" + x["id"], w) * x["pct"]
        return v if x["cap"] is None else min(v, x["cap"])

    def employment(self, w):
        p, q = self.p, self.person(w)
        gross = floor(self.sp("wage_gross", w))
        old = min(gross, self.sp("wage_pension", w))              # employer pension contained in the gross wage
        free = Z
        if old:
            pct, top, add = self.cohort("civil_pension", q.get("wage_pension_from") or self.y)
            m = max(1, min(12, i(q.get("wage_pension_months") or 12)))             # worked out for a whole year, then only the months paid
            free = min(old, ceil((min(ceil(old * 12 / m * pct), top) + add) * m / 12))
            self.line(f"cpen_{w}", f"{self.name(w)}: tax-free part of the employer pension", -free, "§ 19(2)", f"for {m} of 12 months" if m < 12 else "")
        inside, sev = self.sp("severance_in", w), self.sp("severance", w)          # field 19 is inside the wage, field 10 comes on top of it
        parts = self.work_costs(w)
        actual = max(Z, sum(parts.values(), Z))
        union = self.sp("union", w)
        lump = min(p["employee_lump"], gross - old + sev)
        old_lump = min(p["pension_lump"], old - free)
        if p["union_on_top"]:                                   # § 9a: union fees in addition to the lump sum
            used = max(actual, lump) + union
        else:
            used = max(actual + union, lump)
        self.costs[w] = max(actual, lump)
        self.sev += max(Z, inside + sev - max(Z, used - (gross - old - inside)))        # costs come off the normal wage first
        self.wk[w] = {"parts": {k: str(cents(v)) for k, v in parts.items()}, "actual": str(cents(actual + union)),
                      "lump": str(lump), "used": str(cents(used)), "gross": str(cents(gross))}
        if gross or used:
            self.line(f"wage_{w}", f"{self.name(w)}: gross wage", gross, "§ 19")
            if sev:
                self.line(f"sev_{w}", f"{self.name(w)}: severance pay on top of it", sev, "§ 34")
            self.line(f"wk_{w}", f"{self.name(w)}: work costs", -used - old_lump, "§ 9, § 9a",
                      "lump sum" if used == lump else "actual costs")
        self.active_wage[w] = gross - old + sev
        return gross + sev - free - used - old_lump

    def cohort(self, key, year):
        """Tables by starting year: the entry of that year, or the nearest one."""
        t = self.p[key]
        y = max(min(t), min(max(t), i(year) or self.y))
        return t[max(k for k in t if k <= y)]

    def pension(self, w):
        """Statutory pension (§ 22 no. 1 a aa). The tax-free part is fixed in euro from the second full year on."""
        got = self.sp("pension_income", w)
        if not got:
            return Z
        q = self.person(w)
        start = i(q.get("pension_from"))
        share = self.cohort("pension_share", start or self.y)[0]
        if d(q.get("pension_free")):
            taxed = max(Z, got - d(q["pension_free"]))
        else:
            taxed = got * share
            if not start:
                self.warn.append(f"{self.name(w)}: enter the year the pension started. Until then the share of {self.y} is used.")
            elif start < self.y - 1:
                self.warn.append(f"{self.name(w)}: enter the fixed tax-free amount of the pension (Rentenfreibetrag) from the last tax bill. Later pension rises are fully taxed, so this estimate is slightly low.")
        net = max(Z, taxed - self.p["pension_lump"])
        self.line(f"pen_{w}", f"{self.name(w)}: pension, taxable part", net, "§ 22 no. 1", f"{share * 100:.1f}% of {cents(got)}, less {self.p['pension_lump']} lump sum" if not d(q.get("pension_free")) else "after the fixed tax-free amount and the lump sum")
        return net

    def age_relief(self, w, other):
        """§ 24a: for people who were 64 before the year began. Pensions do not count towards it."""
        born = i(self.person(w).get("birth_year"))
        if not born or born + 65 > self.y:
            return Z
        base = max(Z, self.active_wage.get(w, Z)) + max(Z, other)
        pct, top = self.cohort("age_relief", born + 65)
        return min(ceil(base * pct), top)

    def rental(self):
        out = Z
        self.props = []
        for n, h in enumerate(self.pr.get("homes") or []):
            if h.get("use") != "let":
                continue
            if (h.get("country") or "DE").upper() != "DE":
                self.warn.append(f"Rental property abroad ({h.get('label') or n + 1}) is not in the estimate. A tax treaty decides whether it is exempt or credited.")
                self.counts.update({f"{f['cat']} {f['ref']}": Z for f in self.facts if f["cat"].startswith("rent_") and f.get("ref") == (h.get("id") or str(n))})
                continue
            ref = h.get("id") or str(n)
            inc = self.raw("rent_income", ref)
            cost = {"Interest": self.raw("rent_interest", ref), "Repairs": self.raw("rent_repair", ref), "Other costs": self.raw("rent_cost", ref)}
            built = i(h.get("built"))
            price, land = d(h.get("price")), d(h.get("land_pct"))
            if price and built:
                rate = next(z["rate"] for z in reversed(self.p["afa"]) if built >= z["from"])
                by = str(h.get("bought") or "")
                m = months_off(by, int(12 / rate), self.y) if by[:4].isdigit() else 12           # § 7(4): until it is fully written off
                cost["Depreciation"] = ceil(price * (100 - land) / 100 * rate * m / 12)
                if by[:4].isdigit() and self.y - int(by[:4]) <= 3 and cost["Repairs"] > price * (100 - land) / 100 * D("0.15") / D("1.19"):
                    self.warn.append(f"{h.get('label') or 'Rental'}: repairs near 15% of the building price within 3 years of purchase must be depreciated instead (§ 6(1) no. 1a).")
                if not land:
                    self.warn.append(f"{h.get('label') or 'Rental'}: land share is 0%, so depreciation is too high. Land is never depreciated.")
            pct = d(h.get("market_pct") or 100)
            if pct < self.p["rent_min_pct"] * 100:
                cost = {k: v * pct / 100 for k, v in cost.items()}
            elif pct < self.p["rent_full_pct"] * 100:
                self.warn.append(f"{h.get('label') or 'Rental'}: rent is below {int(self.p['rent_full_pct'] * 100)}% of market level. Full deduction needs a positive long-term forecast (§ 21(2)).")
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
        pension = max(Z, ceil(ceil(min(er + ee, p["pension_cap"] * self.n)) * p["pension_pct"]) - floor(er))
        # voluntary members: field 25 holds the full contribution, and the employer's share in 24 comes off again
        health, sub = self.s("health_ee"), self.s("health_er")
        # only people with a wage can get sick pay from it: not pensioners, students or the self-employed
        cut = sum((floor(max(Z, self.sp("health_ee", w) - self.sp("health_er", w)) * p["sick_pay_cut"]) for w in self.who if self.active_wage[w]), Z)
        core = ceil(health) - cut + ceil(self.s("care_ee")) + ceil(self.s("health_private")) + ceil(self.s("child_health"))
        core, back = max(Z, core - floor(sub + self.s("care_er"))), floor(self.s("health_refund"))
        self.surplus += max(Z, back - core)
        core = max(Z, core - back)
        extra = cut + ceil(self.s("unemp_ee")) + ceil(self.s("insurance_other"))
        other = max(core, min(core + extra, sum((self.ins_cap(w) for w in self.who), Z)))
        self.insurance_room = other > core
        self.line("pension", "Pension contributions", -pension, "§ 10(3)")
        self.line("health", "Health, care and other insurance", -other, "§ 10(4)")
        return ceil(pension + other)

    def ins_cap(self, w):
        """§ 10(4): the higher maximum is for people who pay their health insurance without help from an employer."""
        return self.p["other_ins_cap_self" if self.person(w).get("work") == "self" and not self.sp("wage_gross", w) else "other_ins_cap"]

    def children(self):
        out = []
        for n, c in enumerate(self.pr.get("children") or []):
            m = child_months(c, self.y)
            half = d(c.get("share") or (1 if self.couple or self.pr.get("status") in ("abroad", "widowed") else "0.5"))
            out.append({**c, "n": n, "key": child_key(c, n), "m": m, "share": half * (D(len(self.who)) / 2 if self.couple else 1),
                        "factor": d(c.get("factor") or 1) if abroad(c) else D(1), "age": child_age(c, self.y)})
        return out

    def special(self, gde):
        p = self.p
        t = ceil(self.s("wage_church") + self.s("church_paid")) - floor(self.s("church_refund"))
        self.surplus += max(Z, -t)
        t = max(Z, t)
        don = min(ceil(self.s("donation")), max(Z, gde) * p["donation_pct"])
        edu = sum((min(self.sp("education_first", w), p["edu_cap"]) for w in self.who), Z)
        care = school = Z
        for c in self.kids:
            ref = c["key"]
            half = D(len(self.who)) / 2 if self.couple else D(1)
            cc = self.s("childcare", ref)
            if cc and c["age"] is not None and c["age"] > p["childcare_age"] and not i(c.get("gdb")):
                self.warn.append(f"Childcare for {c.get('name') or 'a child'} is not counted: the limit is the {p['childcare_age']}th birthday.")
                self.counts[f"childcare {ref}"] = cc = Z
            elif cc and c["age"] == p["childcare_age"] and not i(c.get("gdb")):
                self.counts[f"childcare {ref}"] = cc = self.care_before_birthday(c)
            care += min((cc * p["childcare_pct"]).quantize(D("0.01")), p["childcare_cap"] * c["factor"]) * half
            school += min(self.s("school_fee", ref) * p["school_pct"], p["school_cap"]) * half
        party = max(Z, self.s("donation_party") - self.party_base())
        party = min(party, p["party_deduct_cap"] * self.n)
        total = t + don + edu + care + school + party
        for x in self.new_rules("special"):
            v = self.per(x)
            if v:
                total += v
                self.line("x_" + x["id"], x["label"], -v, x.get("law", ""), "new rule, found by the AI")
        lump = p["lump_special"] * self.n
        for k, lab, v, law in (("church", "Church tax", t, "§ 10(1) no. 4"), ("donation", "Donations", don, "§ 10b"),
                               ("edu", "Own first education", edu, "§ 10(1) no. 7"), ("care", "Childcare", care, "§ 10(1) no. 5"),
                               ("school", f"Private school fees ({int(p['school_pct'] * 100)}%)", school, "§ 10(1) no. 9"), ("party", "Party donations above the credit", party, "§ 10b(2)")):
            if v:
                self.line(k, lab, -v, law)
        if total < lump:
            self.line("sa_lump", "Special expenses lump sum", -(lump - total), "§ 10c")
        return max(total, lump)

    def care_before_birthday(self, c):
        """§ 10(1) no. 5: in the year of the birthday only care before it counts. A total for the year is split by month."""
        born, t = str(c.get("birth") or ""), Z
        day, months = f"{self.y}{born[4:10]}", child_until(c)
        for f in self.facts:
            if f["cat"] == "childcare" and f.get("person") == c["key"]:
                whole = not f.get("date") or f.get("kind") == "annual_certificate"
                first, last = (i(str(f.get(k))[5:7]) if str(f.get(k))[:4] == str(self.y) else m for k, m in (("from", 1), ("to", 12)))      # the months the certificate is for
                t += d(f["amount"]) * max(0, min(months, last) - first + 1) / max(1, last - first + 1) if whole else d(f["amount"]) if f["date"] < day else Z
        self.warn.append(f"Childcare for {c.get('name') or 'a child'} counts only until the {self.p['childcare_age']}th birthday. The app counted what was paid before {day}, and of totals for a longer time the share of the months before it. Compare this with the invoices.")
        return t

    def per(self, x):
        """Amount of a new rule for the people assessed: its maximum counts per person, child or household."""
        lim = lambda v, n=1: v if x["cap"] is None else min(v, x["cap"] * n)
        cat = "x_" + x["id"]
        if x["per"] == "person":
            return sum((lim(self.sp(cat, w) * x["pct"]) for w in self.who), Z)
        if x["per"] == "child":
            half = D(len(self.who)) / 2 if self.couple else D(1)
            return sum((lim(self.s(cat, c["key"]) * x["pct"]) for c in self.kids), Z) * half
        half = D(len(self.who)) / 2 if self.couple else D(1)
        return lim(sum((d(f["amount"]) for f in self.facts if f["cat"] == cat), Z) * x["pct"]) * half

    def party_base(self):
        """Party donations that go into the tax credit (§ 34g) and not into the deduction."""
        return min(self.s("donation_party"), self.p["party_credit_cap"] / self.p["party_credit_pct"] * self.n)

    def extraordinary(self, gde):
        p, out = self.p, Z
        counted = [c for c in self.kids if c["m"]]
        people = [(self.name(w), self.person(w), D(1)) for w in self.who] + [(c.get("name") or "Child", c, c["share"]) for c in counted]
        travel = sum((trips_lump(p, q) * sh for _, q, sh in people), Z)
        med = max(Z, self.s("medical") + self.s("funeral") - self.s("medical_refund")) + travel
        own = own_burden(p["burden"], max(Z, gde), self.split, len(counted))
        self.medical_gap = max(Z, own - med)
        if med > own:
            out += -self.line("medical", "Medical and similar costs above your own share", -(med - own), "§ 33", f"own share {cents(own)}" + (f", with {cents(travel)} for trips because of a disability" if travel else ""))
        sup = self.pr.get("support") or []
        homes = households(sup)
        never = lambda r: r.get("relation") == "other" or r.get("relation") == "spouse" and self.couple
        used = set()                                        # households in which somebody counts
        for n, r in enumerate(sup):
            home, nm = homes[str(r.get("id") or n)], r.get("name") or "relative"
            fx = [f for f in self.facts if f["cat"] == "support" and homes.get(str(f.get("ref") or "")) == home]
            paid = sum((d(f["amount"]) for f in fx), Z)
            if not paid:
                continue
            spouse = r.get("relation") == "spouse"
            fac = D(1) if str(r.get("country") or "").strip().upper() == "DE" else d(r.get("factor") or 1)        # the page hides the group of Germany. No country yet: the group counts
            if never(r):
                if all(never(x) for m, x in enumerate(sup) if homes[str(x.get("id") or m)] == home):
                    self.counts[f"support {r.get('id') or n}"] = Z
                self.warn.append(f"Support for {nm} is not counted: " + ("a couple that can file together cannot deduct money for each other (§ 26b)." if spouse else
                                 "only people you must support by law count, such as a spouse, parents or adult children (§ 33a(1))."))
                continue
            first = min((int(f["date"][5:7]) for f in fx if (f.get("date") or "")[:4] == str(self.y)), default=1)
            months = max(0, min(12, i(r.get("months") or 12)))
            if months > 13 - first and not spouse:              # money for a spouse always counts for the whole year (Finance Ministry, 15 Oct 2025, no. 28)
                if r.get("all_year"):
                    self.warn.append(f"Support for {nm}: the first payment was in month {first}, but you count {months} months. The tax office wants proof that it repaid debts for living costs from the months before.")
                else:
                    months = 13 - first
            own = max(Z, d(r.get("own_income")) - p["support_income_free"] * fac)
            cap = max(Z, ceil((p["tariff"]["free"] * fac - own) * months / 12))
            if months and not cap:
                self.warn.append(f"Support for {nm} is not counted: the person's own income uses up the maximum (§ 33a(1) sentence 5).")
                continue
            used.add(home)
            head = next(x for m, x in enumerate(sup) if str(x.get("id") or m) == home)
            heads = max(1, i(head.get("heads") or 1), sum(h == home for h in homes.values()))      # money sent to one household counts for everybody living there
            v = min(ceil(paid / heads), cap) * (D(len(self.who)) / 2 if self.couple else 1)
            if v:
                out += -self.line(f"support_{n}", f"Support for {nm}", -v, "§ 33a(1)", f"maximum {cap}" + (f" for {months} of 12 months" if months < 12 else "") + (f", one of {heads} people in the household" if heads > 1 else ""))
            if own and months < 12:
                self.warn.append(f"Support for {nm}: the app spread this person's income evenly over the year. Only income from the {months} months with support counts.")
            self.warn.append(f"Support for {nm}: the tax office wants proof of need" + ("." if spouse else ", and applies an income-based limit (Opfergrenze) that this estimate leaves out."))
        self.counts.update({f"support {r.get('id') or n}": Z for n, r in enumerate(sup) if homes[str(r.get("id") or n)] not in used})
        for c in self.kids:
            if c["age"] is not None and c["age"] >= 18 and studying(c) and c.get("away") and c["m"]:
                m = min(c["m"], i(c.get("away_months") or 12))
                if c["age"] == 18:
                    m = min(m, 13 - (i(str(c.get("birth"))[5:7]) or 1))
                v = ceil(p["training_allow"] * c["factor"] * m / 12) * c["share"]
                out += -self.line(f"train_{c['n']}", f"{c.get('name') or 'Child'}: studying away from home", -v, "§ 33a(2)")
        for nm, q, sh in people:
            if mark(q) == "H":
                v = p["helpless"]
            else:
                v = next((a for g, a in sorted(p["disability"].items(), reverse=True) if i(q.get("gdb")) >= g), Z)
            if v:
                out += -self.line("disab", f"{nm}: disability allowance", -v * sh, "§ 33b")
        for w in self.who:
            v = p["care"].get(i(self.person(w).get("care_level")), Z)
            if v:
                out += -self.line("carelump", f"{self.name(w)}: allowance for caring for a relative", -v, "§ 33b(6)")
        return out

    def capital(self):
        fund = self.s("cap_equity_fund") * (1 - self.p["fund_free"])
        general = self.s("cap_income") + fund - self.s("cap_loss")
        stock = max(Z, self.s("cap_stock_gain") - self.s("cap_stock_loss"))
        total = max(Z, general + stock)
        own = {w: max(Z, sum((self.sp(c, w) for c in ("cap_income", "cap_equity_fund", "cap_stock_gain")), Z) - self.sp("cap_loss", w) - self.sp("cap_stock_loss", w)) for w in self.who}
        whole = sum(own.values(), Z)
        self.cap_part = {w: own[w] / whole if whole else D(1) / len(self.who) for w in self.who}
        return max(Z, total - self.p["saver"] * self.n), total

    # ---- everything together -------------------------------------------
    def run(self):
        p, y = self.p, self.y
        self.kids = self.children()
        for x in self.p.pending:                                    # passed, but not in force: say so, do not calculate with it
            if x.get("for") == "child_eea" and any(c["m"] and c["factor"] < 1 and (c.get("country") or "DE").strip().upper() in EEA - {"DE", "CH"} for c in self.kids):
                self.warn.append(f"{x['title']}: {x['what']} The estimate does not count this yet.")
        cap, cap_total = self.capital()
        emp = {w: self.employment(w) for w in self.who}
        rent = self.rental()
        extra, more = rent, Z
        for w in self.who:
            g = self.sp("private_sale_gain", w) - self.sp("private_sale_loss", w)
            g = Z if g < p["private_sale"] else g
            o = self.sp("other_income", w)
            o = Z if o < p["other_income_limit"] else o
            b = self.sp("self_profit", w)
            v = max(Z, self.sp("trainer_income", w) - p["trainer_free"]) + max(Z, self.sp("volunteer_income", w) - p["volunteer_free"])
            for x in self.new_rules("exempt"):
                got = self.sp("x_" + x["id"], w)
                v += max(Z, got - (got * x["pct"] if x["cap"] is None else min(got * x["pct"], x["cap"])))
            pen = self.pension(w)
            other = g + o + b + v + rent / len(self.who)
            relief = self.age_relief(w, other)
            if self.personal:
                more += self.age_relief(w, other + cap * self.cap_part[w]) - relief
                relief = self.age_relief(w, other + cap * self.cap_part[w])
            if relief:
                self.line(f"age_{w}", f"{self.name(w)}: old-age relief", -relief, "§ 24a")
            emp[w] -= relief
            extra += pen + v
            for k, lab, v, law in (("vol", "volunteer pay above the tax-free amount", v, "§ 3 no. 26, 26a"), ("ps", "private sales", g, "§ 23"), ("oi", "other income", o, "§ 22 no. 3"), ("se", "self-employment", b, "§§ 15, 18")):
                if v:
                    self.line(f"{k}_{w}", f"{self.name(w)}: {lab}", v, law)
            extra += g + o + b
        gde = sum(emp.values(), Z) + extra
        has_wage = any(self.sp("wage_gross", w) or self.sp("severance", w) for w in self.who)
        hardship = Z
        if has_wage and 0 < extra <= p["side_ease_top"]:
            hardship = extra if extra <= p["side_limit"] else p["side_ease_top"] - extra
        died = max(0, min(12, i(self.pr.get("died_month")))) if self.couple and "A" in self.who else 0      # § 24b(3): from the month in which the spouse died
        if self.pr.get("single_parent") and (died or not self.couple):
            # the months in which the child counts and the parent is alone: those of a newborn are the last ones of the year, others the first ones
            alone = lambda c: c["m"] if not died else min(c["m"], 13 - died) if c["age"] == 0 else max(0, c["m"] - died + 1)
            k = [c for c in self.kids if alone(c)]
            if k:
                # every month in which one of the children counts. Typed months can be any of the year, so they stay on their own
                when = lambda c: {x for x in (range(13 - c["m"], 13) if c["age"] == 0 else range(1, c["m"] + 1)) if x >= died}
                m = max(len(set().union(*(when(c) for c in k if c["age"] == 0 or c.get("months") in (None, "")))), *map(alone, k))
                v = (p["single_parent"] * m + p["single_parent_more"] * (sum(map(alone, k)) - m)) / 12      # the increase only for months with a further child
                gde -= v
                self.line("single_parent", "Single-parent relief", -v, "§ 24b", f"for {m} of 12 months" if m < 12 else "")
            if (died or len(self.kids) > 1) and (m if k else 0) < 13 - (died or 1) and any(c["age"] and c["m"] < 12 and c.get("months") not in (None, "") for c in self.kids):
                self.warn.append(f"Single-parent relief: the app takes the months you entered for a child as the first ones of {y}. If they were other months, the relief can be higher.")
        own_gde = gde + more                                        # without the investment income: what decides whether a return is compulsory
        if self.personal:
            gde += self.line("cap_own", "Investment income at your personal rate", cap, "§ 32d(6)", "after the saver's allowance")
        self.line("gde", "Total income", gde, "§ 2(3)")
        back = min(self.s("loss_forward"), max(Z, gde))
        if back:
            self.line("lossfw", "Loss carried forward from earlier years", -back, "§ 10d")
        zve = gde - back - self.special(gde) - self.provisions() - self.extraordinary(gde)
        if self.surplus:
            zve += self.line("surplus", "Church tax or health insurance: more refunded than paid", self.surplus, "§ 10(4b)")
        self.sev = min(self.sev, max(Z, zve))
        if hardship:
            zve -= -self.line("hardship", "Small side income relief", -hardship, "§ 46(3), § 70 EStDV")
        raised, benefits = self.s("benefit"), Z
        for w in self.who:                                          # § 32b(2) no. 1: less the lump sum for work costs, as far as the wage did not use it
            benefits += max(Z, self.sp("benefit", w) - max(Z, p["employee_lump"] - self.costs[w]))
        best = self.settle(zve, benefits, Z, cap - more) if self.personal else self.settle(zve, benefits, cap, Z)
        paid = {k: self.s(k) for k in ("wage_tax", "wage_soli", "wage_church", "cap_tax", "cap_soli", "cap_church", "prepaid")}
        paid.update({k: ceil(paid[k]) for k in ("wage_tax", "cap_tax")})                  # § 36(3)
        prepaid = sum(paid.values(), Z)
        if best["kid_allowance"]:
            self.line("kidallow", "Child allowances", -best["kid_allowance"], "§ 32(6)", best["child_choice"])
        self.line("zve", "Taxable income", floor(max(Z, best["zve"])), "§ 2(5)")
        for k, lab, v, law in (("tax", "Income tax by tariff", best["income_tax"], "§ 32a"),
                               ("credit", "Household and energy credits", -best["credit"], "§ 35a, § 35c"),
                               ("kgback", "Child benefit already received", best["kindergeld"], "§ 31"),
                               ("cap", "Flat tax on investments", best["cap_tax"], "§ 32d"),
                               ("soli", "Solidarity surcharge", best["soli"], "SolzG"), ("churchtax", "Church tax", best["church"], ""),
                               ("paid", "Already paid or withheld", -prepaid, "§ 36")):
            if v:
                self.line(k, lab, v, law, f"at a higher rate because of {cents(benefits)} parental, unemployment or similar pay (§ 32b)" if k == "tax" and benefits else "")
        self.unsupported()
        res = {"year": y, "who": list(self.who), "split": self.split, "zve": str(floor(max(Z, best["zve"]))),
               "total_tax": str(cents(best["total"])), "prepaid": str(cents(prepaid)),
               "refund": str(cents(prepaid - best["total"])), "child_choice": best["child_choice"],
               "cap_choice": "" if not cap else "personal rate (Günstigerprüfung, § 32d(6))" if self.personal else "flat 25%", "cap_taxable": str(cents(cap)),
               "lines": self.lines, "warnings": self.warn, "work": self.wk, "properties": self.props,
               "medical_gap": str(cents(self.medical_gap)), "insurance_room": self.insurance_room,
               "extra_income": str(cents(extra)), "counts": {k: str(cents(v)) for k, v in self.counts.items()}, "gde": str(cents(own_gde)), "has_wage": has_wage,
               "rules": {"id": p.id, "checked": p.checked, "final": p.final}, "benefits": str(cents(raised)), "cap_total": str(cents(cap_total)),
               "saver_unused": str(cents(max(Z, p["saver"] * self.n - cap_total)))}
        return res

    def credits(self):
        p = self.p
        c = sum((min(self.s(cat) * p[k + "_pct"], p[k + "_cap"]) for cat, k in (("minijob_home", "minijob"), ("household", "household"), ("craftsman", "craft"))), Z)
        rate, cap = (p["energy_pct3"], p["energy_cap3"]) if i(self.pr.get("energy_year") or 1) == 3 else (p["energy_pct"], p["energy_cap"])
        # caps are per household, so half each when a couple files separately
        f = D(len(self.who)) / 2 if self.couple else D(1)
        if f != 1:
            full = Calc(self.y, self.pr, self.facts, ("A", "B"), True)
            return full.credits() * f
        return c + min(self.s("energy") * rate, cap)

    def all_credits(self):
        party = min(self.s("donation_party") * self.p["party_credit_pct"], self.p["party_credit_cap"] * self.n)
        return self.credits() + party + sum((self.per(x) for x in self.new_rules("credit")), Z)

    def table(self, zve, benefits):
        """Tax by the table, with the one-fifth rule for severance (§ 34(1))."""
        sev = min(self.sev, max(Z, zve))
        if sev <= 0:
            return tariff(self.y, zve, self.split, benefits)
        n, rest = self.p["severance_parts"], zve - sev
        if rest <= 0:
            return n * tariff(self.y, zve / n, self.split, benefits)
        low = tariff(self.y, rest, self.split, benefits)
        return low + n * (tariff(self.y, rest + sev / n, self.split, benefits) - low)

    def settle(self, zve, benefits, cap, cap_in_tariff):
        p, y = self.p, self.y
        kids = sorted((c for c in self.kids if c["m"]), key=lambda c: str(c.get("birth") or ""))
        months = p["kindergeld"]
        cur, kg_total, used = zve, Z, 0
        allow_all = Z
        for k, c in enumerate(kids):
            part_ = c["factor"] * c["share"] * c["m"] / 12
            al = floor(2 * p["child_allow"] * part_) + floor(2 * p["child_bea"] * part_)
            kg = Z if no_benefit(c) else (sum((m[min(k, len(m) - 1)] for m in self.kg_months(c, months)), Z) + p["kindergeld_bonus"]) * c["share"]
            allow_all += al
            if self.table(cur, benefits) - self.table(cur - al, benefits) > kg:
                cur -= al
                kg_total += kg
                used += 1
        tax = self.table(cur, benefits)
        credit = min(self.all_credits(), tax)
        # soli and church tax always use the child allowances (§ 3(2) SolzG, § 51a EStG)
        q = self.s("cap_foreign_tax")
        q_tariff = min(q, tax - credit, max(Z, tax - self.table(cur - cap_in_tariff, benefits))) if cap_in_tariff else Z      # § 32d(6): only against the tax on this income
        base = max(Z, self.table(zve - allow_all, benefits) - self.all_credits() - q_tariff)
        members = [w for w in self.who if self.person(w).get("church")]
        rate = D("0.08") if self.pr.get("state") in ("BY", "BW") else D("0.09")
        part = D(len(members)) / len(self.who)
        k = rate * part
        v = 1 / p["cap_rate"]                                    # § 32d(1): (e - v*q) / (v + church rate)
        qf = min(q, cap / v)
        ct = cents(max(Z, (cap - v * qf) / (v + k))) if cap else Z
        free = p["soli_free"] * (2 if self.split else 1)
        soli = Z if base <= free else cents(min(base * p["soli_rate"], (base - free) * p["soli_ease"]))
        soli += cents(ct * p["soli_rate"])
        church = cents(base * k) + cents(ct * k)
        if 0 < part < 1:
            note = "Only one of you pays church tax: the split between you is approximated here."
            if note not in self.warn:
                self.warn.append(note)
        total = tax - credit - q_tariff + kg_total + ct + soli + church
        return {"kid_allowance": zve - cur, "zve": cur, "income_tax": tax, "credit": credit + q_tariff, "kindergeld": kg_total, "cap_tax": ct, "soli": soli,
                "church": church, "total": total,
                "child_choice": "" if not kids else f"allowance better for {used} of {len(kids)}" if used else "child benefit better"}

    def kg_months(self, c, months):
        """The months with child benefit. Only matters in a year in which the amount changed."""
        return months[12 - c["m"]:] if c["age"] == 0 else months[:c["m"]]

    def unsupported(self):
        for x in self.p.not_covered:
            if not x.get("cat") or self.s(x["cat"]):
                self.warn.append(f"Rule change not calculated here: {x['title']}. {x.get('what', '')}".strip())
        gwg = (self.p["gwg_net"] * D("1.19")).to_integral_value()
        for cat, msg in (("severance", "Severance pay: calculated with the one-fifth rule (§ 34). It only applies if the pay was concentrated in one year."),
                         ("severance_in", "Severance pay: calculated with the one-fifth rule (§ 34). It only applies if the pay was concentrated in one year."),
                         ("riester", "Riester: the allowance check (§ 10a) is not calculated. File Anlage AV; it can only help you."),
                         ("self_profit", "Self-employment: you also need an EÜR and possibly trade tax and VAT returns, which this app does not prepare.")):
            if self.s(cat):
                self.warn.append(msg)
        for f in self.facts:
            left = f"{f['cat']} {f['cat'] not in ('childcare', 'school_fee') and f.get('ref') or f.get('person', 'joint')}"            # its row on the entry sheet
            if f["cat"] == "work_equipment" and d(f["amount"]) > gwg and not i(f.get("years")):
                self.warn.append(f"{f.get('vendor') or 'Work equipment'} ({f['amount']} EUR) is above {gwg} EUR incl. VAT. Unless it is a computer, set the years of use to spread it.")
            if f["cat"].startswith("rent_") and str(f.get("ref") or "") not in {str(h.get("id") or n) for n, h in enumerate(self.pr.get("homes") or []) if h.get("use") == "let"}:
                self.warn.append(f"Rental item {f.get('vendor') or C[f['cat']][0]} ({f['amount']} EUR) is not linked to a let property, so it is not counted.")
                self.counts[left] = Z
            if f["cat"] in ("childcare", "school_fee") and f.get("person") not in {c["key"] for c in self.kids}:
                self.warn.append(f"{f.get('vendor') or C[f['cat']][0]} ({f['amount']} EUR) is not linked to a child, so it is not counted.")
                self.counts[left] = Z
            if f["cat"] == "support" and str(f.get("ref") or "") not in {str(r.get("id") or n) for n, r in enumerate(self.pr.get("support") or [])}:
                self.warn.append(f"Transfer of {f['amount']} EUR is not linked to a supported relative, so it is not counted.")
                self.counts[left] = Z


def cheaper(*case):
    """Investment income at the flat rate or at the personal rate, whichever costs less (§ 32d(6))."""
    flat = Calc(*case).run()
    return min(flat, Calc(*case, personal=True).run(), key=lambda r: d(r["total_tax"])) if d(flat["cap_taxable"]) else flat


def assess(year, profile, facts):
    """Best filing option for these facts."""
    facts = mine(profile, facts)
    if not married(profile):
        r = cheaper(year, profile, facts, ("A",), split_table(profile, year))
        r["option"] = "Individual"
        return r
    joint = cheaper(year, profile, facts, ("A", "B"), True)
    a, b = (cheaper(year, profile, facts, (w,), False) for w in "AB")
    sep = D(a["refund"]) + D(b["refund"])
    joint["option"] = "Joint (Zusammenveranlagung)"
    joint["separate_refund"] = str(sep)
    joint["better"] = "separate" if sep > D(joint["refund"]) else "joint"
    return joint


def mandatory(year, profile, res, facts):
    """Reasons a return is compulsory (§ 46(2) EStG, § 56 EStDV)."""
    p, facts = R.get(year), mine(profile, facts)
    lim, why = p["side_limit"], []
    couple = married(profile)
    if not res["has_wage"]:
        free = p["tariff"]["free"] * (2 if couple else 1)
        if d(res["gde"]) > free:
            why.append(f"You had no wage, and income above the basic allowance of {free} EUR.")
    elif d(res["extra_income"]) > lim:
        why.append(f"You had more than {lim} EUR of income without wage tax (rent, pension, self-employment, private sales).")
    if d(res["benefits"]) > lim:
        why.append(f"You received more than {lim} EUR of parental, unemployment, sick or similar pay.")
    cls = [str((profile.get(w) or {}).get("tax_class") or "") for w in "AB"]
    if couple and ({"3", "5"} & set(cls) or "4F" in cls):
        why.append("You used tax classes III/V or IV with factor.")
    for w in "AB" if couple else "A":
        jobs = at_work(profile.get(w) or {}).get("jobs") or []
        real = [j for j in jobs if not j.get("mini")]                # a mini-job is taxed by the employer and needs no tax class
        if any(j.get("parallel") for j in real) and (len(real) > 1 or len(real) == len(jobs)):
            why.append("One of you had two jobs at the same time (tax class VI).")
    if (profile.get("topics") or {}).get("wage_allowance") == "yes":
        why.append("A tax allowance was entered for your wage tax (Lohnsteuer-Ermäßigung).")
    if any(f["cat"] in ("cap_income", "cap_stock_gain", "cap_equity_fund") and f.get("de_tax") == "no" for f in facts):
        why.append("You had investment income without German tax withheld. It must be declared (§ 32d(3)).")
    if year < 2025 and any(f["cat"] == "severance" for f in facts):        # field 10. Since 2025 employers no longer use the reduced rate, and field 19 never had it
        why.append("Your employer taxed severance pay at the reduced rate.")
    n = 2 if couple else 1
    if year >= 2026 and sum((d(f["amount"]) for f in facts if f["cat"] == "health_refund"), Z) > lim \
            and sum((d(k["gross"]) for k in res["work"].values()), Z) > n * p["tariff"]["free"] + p["employee_lump"] + n * p["lump_special"]:
        why.append(f"Your health insurance paid back more than {lim} EUR (§ 46(2) no. 3).")
    if any(f["cat"] == "loss_forward" for f in facts):
        why.append("A loss was carried forward from an earlier year (§ 56 EStDV).")
    return why


def maybe_mandatory(year, profile):
    """Answers that could make a return compulsory once the papers are in."""
    t, lim = profile.get("topics") or {}, R.get(year)["side_limit"]
    return [m for k, m in (("foreign_broker", "Your foreign account: any interest, dividend or gain there must be declared."),
                           ("benefits", f"Parental, unemployment, sick or similar pay above {lim} EUR."),
                           ("business", f"Self-employed income above {lim} EUR."), ("side_income", f"Other income above {lim} EUR."),
                           ("pension", "A pension, if your income is above the limit."),
                           ("foreign_income", f"Income abroad above {lim} EUR.")) if t.get(k) == "yes"]


def deadline(year, compulsory, today=None):
    today = today or dt.date.today()
    x = R.get(year).dates
    m, adv, vol = (dt.date.fromisoformat(x[k]) for k in ("due", "adviser", "voluntary"))
    due = m if compulsory else vol
    return {"compulsory": compulsory, "due": due.isoformat(), "with_adviser": adv.isoformat(), "compulsory_due": m.isoformat(),
            "days_left": (due - today).days, "year_over": today.year > year}
