"""What is missing, what is doubtful, and what could still lower the tax. Plain rules, no AI."""
from decimal import Decimal as D
from . import engine as E, rulebook
from .guide import KAP

# id, question, categories that prove it, what to look for
TOPICS = [
 ("depot", "Did you have savings, shares, funds or ETFs at a German bank or broker?", ["cap_income", "cap_stock_gain", "cap_stock_loss", "cap_loss", "cap_tax"], "the annual tax certificate (Jahressteuerbescheinigung) of every bank and broker"),
 ("foreign_broker", "Did you have an account at a broker or bank outside Germany (for example Interactive Brokers, Degiro, Revolut, or a bank in another country)?", ["cap_income", "cap_stock_gain", "cap_stock_loss", "cap_loss", "cap_equity_fund"], "the annual activity statement: dividends, interest, gains, losses and foreign tax, converted to EUR"),
 ("crypto", "Did you sell or swap crypto, gold or similar within one year of buying it?", ["private_sale_gain", "private_sale_loss"], "a gain and loss report for the year"),
 ("benefits", "Did you receive parental, maternity, unemployment, sick or short-time pay?", ["benefit"], "the certificate from the paying office (Leistungsnachweis)"),
 ("business", "Did either of you have self-employed or business income?", ["self_profit"], "the profit calculation (EÜR)"),
 ("side_income", "Any other income: one-off commission, staking, renting out things, app or online sales as a business?", ["other_income"], "payout statements"),
 ("pension", "Did either of you receive a pension?", ["pension_income", "wage_pension"], "the pension statement (Rentenbezugsmitteilung) or the wage statement of the pension office"),
 ("volunteer", "Were either of you paid for voluntary or part-time work as a trainer, instructor, carer or in a club?", ["trainer_income", "volunteer_income"], "the club's or organisation's payment statement"),
 ("wage_allowance", "Did you have a tax allowance entered for your wage tax (Lohnsteuer-Ermäßigung), other than for children or disability?", [], ""),
 ("losses", "Did the tax office carry forward a loss from an earlier year?", ["loss_forward"], "the notice on the remaining loss (Verlustfeststellungsbescheid)"),
 ("foreign_income", "Did either of you earn wages or rent outside Germany, or live abroad for part of the year?", [], ""),
 ("severance", "Did either of you receive severance pay?", ["severance", "severance_in"], "the wage statement and termination agreement"),
 ("transfers", "Did you send money to parents or other relatives you support?", ["support"], "bank transfer receipts and the official declaration of need (Unterhaltserklärung)"),
 ("flights", "Did you pay yourself for flights, trains or hotels for work?", ["work_travel", "double_travel"], "tickets plus something that shows the work purpose"),
 ("equipment", "Did you buy things you use for work (laptop, phone, desk, chair, books)?", ["work_equipment", "work_phone"], "invoices"),
 ("training", "Did you pay for courses, exams, language classes for work, or a second degree?", ["work_training"], "invoices and proof of payment"),
 ("moving", "Did you move home because of a job?", ["work_moving"], "removal, travel and double-rent receipts"),
 ("craft", "Did you pay for tradespeople, cleaning, gardening, or a yearly service charge (Nebenkosten)?", ["craftsman", "household", "minijob_home"], "invoices paid by bank transfer; tenants: the landlord's service charge statement"),
 ("energy", "Did you renovate your own home to save energy (heating, windows, insulation)?", ["energy"], "the contractor's certificate on the official form"),
 ("health", "Did either of you pay health or care insurance yourselves: private, voluntary, as a student, or out of a pension?", ["health_private", "health_ee"], "the yearly statement of the health insurer, or the pension statement"),
 ("insurance", "Do you pay for liability, accident, disability or term life insurance, or a private or basic pension?", ["insurance_other", "ruerup", "riester"], "the yearly insurance statements"),
 ("donations", "Did you donate, or pay fees to a charity or a political party?", ["donation", "donation_party"], "donation receipts (up to 300 EUR a bank statement is enough)"),
 ("medical", "Did you pay for dentist, glasses, medicine, hospital or therapy yourselves?", ["medical"], "receipts and prescriptions"),
 ("church_direct", "Did you pay or get back church tax or income tax with a tax bill this year?", ["church_paid", "church_refund", "prepaid"], "the tax bill (Steuerbescheid) and prepayment notice"),
]


RELATIONS = ("spouse", "parent", "child", "other")


def topics(rules):
    return [t for t in TOPICS if t[0] != "energy" or rules["energy_pct"]] + [("x_" + x["id"], x["question"], ["x_" + x["id"]], x.get("hint") or "proof of payment") for x in rules.extra if x.get("question")]


def item(level, id, title, why, go):
    return {"level": level, "id": id, "title": title, "why": why, "go": go}


def missing(year, pr, facts, scanned, spread=()):
    """facts: everything not rejected. spread: equipment from earlier years of the same folder that is written off over several years."""
    out, p, couple = [], rulebook.get(year), E.married(pr)
    A = lambda *a: out.append(item(*a))
    other, facts = len(facts), E.mine(pr, facts)
    other -= len(facts)
    has = lambda *cats: any(f["cat"] in cats for f in facts)
    if other:
        A("must", "other", f"{other} {'amount belongs' if other == 1 else 'amounts belong'} to {(pr.get('B') or {}).get('name') or 'your spouse'}",
          "You file alone this year, so only your own papers count. Correct the family status, or the person under Check the amounts, if that is wrong.", "family")
    if not scanned:
        A("should" if facts else "must", "scan", "Your folder has not been read yet", "Choose the folder and start reading.", "docs")
    if not pr.get("status"):
        A("must", "status", "Family status is missing", "It decides the tax table and whether you can file together.", "family")
    if not pr.get("state"):
        A("must", "state", "Federal state is missing", "Church tax is 8% in Bavaria and Baden-Württemberg, 9% elsewhere.", "family")
    if pr.get("status") == "widowed":
        died = E.i(pr.get("spouse_died"))
        if not died:
            A("must", "died", "In which year did your spouse die?", "In that year you can still file together. In the year after it the lower tax table for couples applies to you (§ 32a(6)).", "family")
        elif died >= year:
            A("must", "died", f"Choose Married for {year}", "You were married in this year, so you can still file together, also in the year of death (§ 26(1)). Add the papers of both of you. If you have a child, answer the question about the death on the page Children: it can bring single-parent relief.", "family")
    for w in ("A", "B") if couple else ("A",):
        q = pr.get(w) or {}
        nm = q.get("name") or ("you" if w == "A" else "your spouse")
        if not q.get("name"):
            A("must", f"name_{w}", f"Name of {nm} is missing", "Names are how papers are matched to the right person.", "family")
        if not q.get("work"):
            A("must", f"work_{w}", f"Did {nm} work in {year}?", "Say employed, self-employed, both or no work.", "family")
            continue
        if q["work"] in ("employed", "both"):
            every = q.get("jobs") or []
            jobs = [j for j in every if not j.get("mini")]             # a mini-job is taxed by the employer: nothing to declare
            wages = [f for f in facts if f["cat"] == "wage_gross" and f["person"] == w]
            if not every:
                A("must", f"jobs_{w}", f"Add the job or jobs of {nm}", "Commute and home-office days are usually the largest deductions.", "jobs")
            if every and not jobs:
                pass
            elif len(wages) < max(1, len(jobs)):
                A("must", f"lstb_{w}", f"Annual wage statement missing for {nm} ({len(wages)} of {max(1, len(jobs))})", "Lohnsteuerbescheinigung: one per employer. Ask payroll or fetch it with Belegabruf in Mein ELSTER.", "docs")
            elif not any(f["cat"] == "wage_tax" and f["person"] == w for f in facts):
                low = sum((E.d(f["amount"]) for f in wages), D(0)) <= 2 * p["tariff"]["free"]
                A("should" if low else "must", f"lst_{w}", f"No wage tax found for {nm}", "Look at field 4 of the wage statement. " + ("With a small wage it can be 0.00: then nothing is missing." if low else "Without it the refund is wrong."), "check")
            for n, j in enumerate(jobs):
                lab = j.get("employer") or f"job {n + 1}"
                if j.get("km") in (None, "") or j.get("office_days") in (None, ""):
                    A("must", f"km_{w}{n}", f"{lab}: distance and office days", "One-way km and days travelled give the commuting allowance.", "jobs")
                if j.get("home_days") in (None, "") and p["home_day"]:
                    A("should", f"ho_{w}{n}", f"{lab}: home-office days", f"{p['home_day']} EUR for each day worked mainly at home.", "jobs")
        if q["work"] in ("self", "both") and not any(f["cat"] == "self_profit" and f["person"] in (w, "joint") for f in facts):
            A("must", f"self_{w}", f"Profit from self-employment missing for {nm}", "Needed for Anlage S or G.", "docs")
        dh = E.at_work(q).get("second_home") or {}
        if dh.get("active"):
            if not dh.get("months"):
                A("must", f"dhm_{w}", f"How many months did {nm} have the second home?", "Its rent counts only for these months.", "jobs")
            if not any(f["cat"] == "double_rent" for f in facts):
                A("must", f"dh_{w}", "Rent of the second home is missing", f"Contract and payments; up to {p['second_home_cap']} EUR a month.", "docs")
            if not dh.get("trips"):
                A("should", f"dht_{w}", "How many trips home from the second home?", "One a week counts.", "jobs")
        elif any(f["cat"] in ("double_rent", "double_travel") and f["person"] in (w, "joint") for f in facts):
            A("must", f"dhq_{w}", f"Did {nm} have a second home near the workplace?", "There is rent or a trip home for it. It counts only after you tick the second home and enter its months.", "jobs")
    if pr.get("has_children") is None and not pr.get("children"):
        A("must", "kids", "Do you have children?", "Say yes or no.", "children")
    if pr.get("has_children") == "yes" and not pr.get("children"):
        A("must", "kids_add", "Add your children", "Allowances, childcare, school and study depend on it.", "children")
    for n, c in enumerate(pr.get("children") or []):
        nm, age, me = c.get("name") or f"child {n + 1}", E.child_age(c, year), E.child_key(c, n)
        if age is None:
            A("must", f"birth_{n}", f"Date of birth of {nm}", "Age decides which reliefs apply.", "children")
            continue
        if not c.get("tax_id"):
            A("should", f"kid_id_{n}", f"Have the tax ID of {nm} ready", "Anlage Kind asks for it. The app does not store the number.", "children")
        if age <= p["childcare_age"] and not any(f["cat"] == "childcare" and f["person"] == me for f in facts) and c.get("childcare") != "no":
            A("should", f"care_{n}", f"Childcare for {nm}?", f"Kita, childminder or after-school care: {round(p['childcare_pct'] * 100)}% counts, up to {p['childcare_cap']} EUR.", "children")
        if age >= 18:
            if c.get("education") in (None, "", False) and age <= 25:
                A("must", f"edu_{n}", f"Was {nm} studying or in training?", "From the 18th birthday on, a child normally counts only then, up to the 25th. Until you answer, those months are left out.", "children")
            elif E.studying(c) and not c.get("study_place"):
                A("should", f"place_{n}", f"Where does {nm} study, and does the child live there?", f"Living away from home gives {p['training_allow']} EUR.", "children")
            if age > 25 and E.child_months(c, year) and not E.i(c.get("gdb")):
                A("must", f"old_{n}", f"{nm} is over 25", "Child benefit normally ends at 25. Leave the months empty unless your child cannot support itself because of a disability.", "children")
        if c.get("country") == "?":
            A("must", f"cc_{n}", f"In which country does {nm} live?", "Choose it from the list.", "children")
        elif E.abroad(c) and not c.get("factor"):
            A("must", f"cg_{n}", f"Country group for {nm}", "Amounts are cut to 3/4, 1/2 or 1/4 for some countries.", "children")
    if not pr.get("homes"):
        A("must", "home", "Where did you live, and do you own property?", "Rented, owned or let property all have different reliefs.", "homes")
    for n, h in enumerate(pr.get("homes") or []):
        lab, ref = h.get("label") or f"home {n + 1}", h.get("id") or str(n)
        if h.get("use") == "let":
            if not any(f["cat"] == "rent_income" and f.get("ref") == ref for f in facts):
                A("must", f"ri_{ref}", f"{lab}: rent received", "Tenant payments or the rental contract. Link the item to this property.", "check")
            for k, t in (("price", "purchase price"), ("built", "year built"), ("bought", "purchase date"), ("land_pct", "land share in %")):
                if h.get(k) in (None, ""):
                    A("must", f"{k}_{ref}", f"{lab}: {t}", "Needed for depreciation (AfA), often the largest rental deduction.", "homes")
            if not any(f["cat"] == "rent_interest" and f.get("ref") == ref for f in facts):
                A("should", f"int_{ref}", f"{lab}: loan interest", "The bank's annual statement separates interest from repayment.", "docs")
    t = pr.get("topics") or {}
    for id, q, cats, look in topics(p):
        a = t.get(id)
        found = has(*cats)
        if id in ("foreign_broker", "depot"):
            found = any(f["cat"] in cats and f.get("de_tax") == ("no" if id == "foreign_broker" else "yes") for f in facts)
        if id == "health":                      # what is on a wage statement was paid through the employer
            found = any(f["cat"] in cats and f.get("kind") != "annual_wage_statement" for f in facts)
        alone = id == "health" and any((pr.get(w) or {}).get("work") in ("self", "both", "none") for w in (("A", "B") if couple else ("A",)))
        if found and a != "no" and id != "foreign_broker":
            continue
        if found and a == "no":
            A("must", f"c_{id}", f"You said no, but papers show otherwise: {q[0].lower() + q[1:]}", "Correct the answer, or leave the item out.", "check")
            continue
        if a not in ("yes", "no"):
            A("must" if alone or id in ("depot", "foreign_broker", "benefits", "foreign_income", "transfers") else "should", f"t_{id}", q, "Answer yes or no.", "topics")
        elif a == "yes" and cats and not found:
            A("must", f"d_{id}", f"You said yes: {q[0].lower() + q[1:]}", f"No paper found. Look for {look}.", "docs")
    if any(f["cat"] in KAP and not f.get("de_tax") for f in facts):
        A("must", "de_tax", "Investment income: was German tax withheld?", "It decides which line of Anlage KAP applies and whether you must file.", "check")
    for w in ("A", "B") if couple else ("A",):
        q = pr.get(w) or {}
        nm = q.get("name") or ("you" if w == "A" else "your spouse")
        if any(f["cat"] == "pension_income" and f["person"] in (w, "joint") for f in facts):
            if not q.get("pension_from"):
                A("must", f"pfrom_{w}", f"Year the pension of {nm} started", "It decides which share is taxed.", "family")
            elif int(E.d(q["pension_from"])) < year - 1 and not q.get("pension_free"):
                A("should", f"pfree_{w}", f"Fixed tax-free pension amount of {nm}", "Rentenfreibetrag, on the last tax bill. It stays the same in euro for life.", "family")
        if any(f["cat"] == "wage_pension" and f["person"] == w for f in facts) and not q.get("wage_pension_from"):
            A("must", f"vfrom_{w}", f"Year the employer pension of {nm} started", "It decides the tax-free part.", "family")
        if any(f["cat"] == "wage_pension" and f["person"] == w for f in facts) and E.i(q.get("wage_pension_from")) == year and not q.get("wage_pension_months"):
            A("must", f"vmonths_{w}", f"Months in {year} in which {nm} got the employer pension", "Field 31 of the wage statement. The tax-free part counts only for these months.", "family")
        paid = {f["person"] for f in facts if f["cat"] in ("wage_church", "cap_church")}
        if not q.get("church") and (w in paid or "joint" in paid and not any((pr.get(k) or {}).get("church") for k in "AB")):
            A("must", f"church_{w}", f"Does {nm} pay church tax?", "A paper shows church tax that was taken off, but the box on the page Family is not ticked.", "family")
        if couple and not q.get("tax_class") and any(f["cat"] == "wage_gross" and f["person"] == w for f in facts):
            A("must", f"class_{w}", f"Tax class of {nm}", "It is on the wage statement. With classes 3 and 5, or 4 with factor, a return is compulsory.", "family")
        if not q.get("birth_year"):
            A("should", f"born_{w}", f"Year of birth of {nm}", "From 65 on there is an extra relief.", "family")
    if t.get("foreign_income") == "yes":
        A("must", "x_foreign", "Income earned abroad is not calculated here", "Tax treaties decide this (Anlage AUS, N-AUS, WA-ESt). Please get advice for this part.", "topics")
    people = pr.get("support") or []
    if pr.get("status") == "abroad" and all(x.get("relation") in RELATIONS[1:] for x in people) and t.get("transfers") != "no":
        A("must", "spouse_support", "Did you send money to your spouse abroad?", "Add your spouse under Money sent to relatives. You also need the yearly declaration of need (Unterhaltserklärung), signed by an authority there.", "support")
    homes = E.households(people)
    for n, x in enumerate(people):
        k, nm = str(x.get("id") or n), x.get("name") or "the person you support"
        if x.get("relation") not in RELATIONS:
            A("must", f"rel_{k}", f"How is {nm} related to you?", "Money for a husband or wife counts for the whole year. Brothers, sisters and friends do not count.", "support")
        if x.get("relation") == "other":
            continue
        if x.get("country") in (None, "", "?"):
            A("must", f"sc_{k}", f"In which country does {nm} live?", "It decides whether the full amount, 3/4, 1/2 or 1/4 counts.", "support")
        elif E.abroad(x) and not x.get("factor"):
            A("must", f"sg_{k}", f"Country group for {nm}", "The maximum is cut to 3/4, 1/2 or 1/4 for some countries.", "support")
        if homes[k] == k and not x.get("heads"):
            A("should", f"heads_{k}", f"How many people live in the household of {nm}?", "The money counts in equal parts for everybody living there.", "support")
        if not any(f["cat"] == "support" and homes.get(str(f.get("ref") or "")) == homes[k] for f in facts):
            A("must", f"sent_{k}", f"No payment for {nm} yet", "Choose this person for the transfer under Check the amounts. If somebody else in the same household got the money, choose Lives with.", "check")
    if t.get("transfers") == "yes" and not pr.get("support"):
        A("must", "support", "Who did you send money to?", "Relation, country and the person's own income decide how much counts.", "support")
    for cat, title, why in (("transfer_unclear", ("money transfer", "money transfers"), "Support for a relative counts. Gifts, savings and loans do not."),
                            ("flight_unclear", ("flight or trip", "flights or trips"), "Work trips and weekly trips home from a second home count. Holidays do not.")):
        k = [f for f in facts if f["cat"] == cat]
        if k:
            A("must", cat, f"{len(k)} {title[len(k) > 1]} with unknown purpose", why, "check")
    for f in spread:
        if E.months_off(f["date"], 12 * E.i(f["years"]), year) and not any(k["cat"] == f["cat"] and E.d(k["amount"]) == E.d(f["amount"]) and k["date"] == f["date"] for k in facts):
            A("should", f"spread_{f['id']}", f"{f['vendor'] or 'Work equipment'} from {f['date'][:4]}: a part still counts in {year}",
              f"Add {f['amount']} EUR by hand as work equipment, with the date {f['date']}, then enter {f['years']} years of use. The app works out the part of this year.", "check")
    if pr.get("status") == "separated":
        A("should", "sep", "Did you still live together for part of the year?", "If yes, joint filing is allowed for that year: choose Married.", "family")
    return out


def add(facts, cat, amount, **k):
    return facts + [{"cat": cat, "amount": str(amount), "person": "A", "date": "", **k}]


def savings(year, pr, facts, res):
    """Ideas with a number from re-running the calculation, never from the AI."""
    out = []
    p = rulebook.get(year)
    base = D(res["refund"])
    gain = lambda fx, prof=pr: D(E.assess(year, prof, fx)["refund"]) - base
    law = lambda s: s

    def I(title, detail, law, eur=None):
        out.append({"title": title, "detail": detail, "law": law, "eur": None if eur is None else str(E.cents(eur))})
    for w in res["who"]:
        k = res["work"][w]
        room = D(k["lump"]) - D(k["actual"])
        nm = (pr.get(w) or {}).get("name") or ("You" if w == "A" else "Spouse")
        if D(k["gross"]) <= 0:
            continue
        if room > 0:
            I(f"{nm}: {E.cents(room)} EUR below the work-cost lump sum", "Work receipts only start to pay off above it. Check commute, home-office days, equipment, phone and training first.", "§ 9a")
        else:
            I(f"{nm}: every further 100 EUR of work costs counts", "You are above the lump sum, so small receipts are worth finding.", "§ 9", gain(add(facts, "work_other", 100, person=w)))
    have = lambda *c: any(f["cat"] in c for f in facts)
    if not have("craftsman", "household"):
        I("Service charge statement or tradespeople", "Example: 500 EUR of labour cost. Tenants find it in the yearly Nebenkosten statement: caretaker, cleaning, chimney sweep, lift.", "§ 35a", gain(add(facts, "craftsman", 500)))
    if D(res["saver_unused"]) > 0 and have("cap_tax") and D(res["cap_taxable"]) == 0:
        I("Get back withheld investment tax", "Your saver's allowance is not used up. File Anlage KAP and apply for the check (§ 32d(4)). Set exemption orders (Freistellungsauftrag) for next year.", "§ 20(9)")
    if have("cap_stock_loss") and not have("cap_stock_gain"):
        I("Share losses at one bank can offset gains at another", "Ask the bank for a loss certificate (Verlustbescheinigung) by 15 December of the year; otherwise the loss stays in that bank's pot.", "§ 20(6), § 43a(3)")
    mate = next((str(x.get("id") or n) for n, x in enumerate(pr.get("support") or []) if x.get("relation") == "spouse"), None)
    if year < 2025 and mate is not None and not E.married(pr):                 # since 2025 only bank transfers count, § 33a(1) sentence 12
        total = lambda *cats: sum((D(f["amount"]) for f in facts if f["cat"] in cats and f["person"] != "B"), D(0))
        net = (total("wage_gross", "health_er", "care_er") - total("wage_tax", "wage_soli", "wage_church", "pension_ee", "health_ee", "care_ee", "unemp_ee")) / 12
        room = min(net, 4 * net - total("support"))
        if room > 0:
            I("Cash you took to your family on trips home", f"For every proven trip to your spouse the tax office accepts one net monthly wage (about {E.floor(net)} EUR) without a receipt, for up to four trips a year. Transfers and cash together then count up to {E.floor(4 * net)} EUR. "
              "If you took cash along, add it by hand as support. Example: one trip.", "§ 33a(1); Finance Ministry, 6 April 2022, no. 18 and 19", gain(add(facts, "support", E.floor(room), ref=mate, date=f"{year}-12-31")))
    if E.married(pr) and res.get("better") == "separate":
        I("Filing separately looks better", "The estimate gives a higher total refund with two separate returns.", "§ 26a", D(res["separate_refund"]) - base)
    for n, c in enumerate(pr.get("children") or []):
        age = E.child_age(c, year)
        if age and age >= 18 and E.studying(c):
            I(f"{c.get('name') or 'Child'}: own tax return for study costs", "Parents cannot deduct tuition. In a second degree (e.g. a master's) the child can declare the costs as a loss and use it in the first working years.", "§ 9(6), § 10d")
    if D(res["medical_gap"]) > 0 and have("medical"):
        I(f"Medical costs: {res['medical_gap']} EUR below your own share", "Bundle treatments (glasses, dental work) in one year to get above it.", "§ 33")
    if res["insurance_room"]:
        I("Other insurance still counts for you", "Your health and care contributions are below the limit, so liability, accident and disability cover lower the tax.", "§ 10(4)", gain(add(facts, "insurance_other", 100)))
    for x in p.extra:
        if not have("x_" + x["id"]) and x["kind"] != "exempt":
            I(f"New rule: {x['label']}", f"{x.get('what', '')} Example: 100 EUR paid.".strip(), x.get("law", ""), gain(add(facts, "x_" + x["id"], 100)))
    if not have("ruerup"):
        I("For next year: basic pension (Rürup)", "Example: 1,000 EUR paid in. The money is locked until retirement, so only if you want the pension anyway.", "§ 10(1) no. 2b", gain(add(facts, "ruerup", 1000)))
    return out
