import unittest, datetime as dt
from decimal import Decimal as D
from steuermappe import engine as E, rulebook as R


def f(cat, amount, person="A", **k):
    return {"cat": cat, "amount": amount, "person": person, **k}


def rec(res, key):
    return next((D(l["amount"]) for l in res["lines"] if l["key"] == key), None)


class Tariff(unittest.TestCase):
    def test_zones_join_without_a_jump(self):
        """A typo in any coefficient would break the join between two zones."""
        for y in R.years():
            t = R.get(y)["tariff"]
            for edge in (t["free"], *(z["to"] for z in t["zones"] if z["to"])):
                edge = int(edge)
                step = E.basic_tax(y, D(edge + 1)) - E.basic_tax(y, D(edge))
                self.assertTrue(0 <= step <= 1, (y, edge, step))

    def test_hand_calculated_points(self):
        # 2026 from § 32a: 0.42*100000-11135.63 = 30864.37
        self.assertEqual(E.basic_tax(2026, D(100000)), 30864)
        self.assertEqual(E.basic_tax(2025, D(12096)), 0)
        # z=3.2557: (176.64z+2397)z+1015.13 = 10691.3
        self.assertEqual(E.basic_tax(2025, D(50000)), 10691)
        self.assertEqual(E.tariff(2025, D(100000), True), 2 * 10691)

    def test_unknown_year_is_refused(self):
        for y in (2017, 2035):
            with self.assertRaises(ValueError):
                E.basic_tax(y, D(50000))
            with self.assertRaises(ValueError):
                E.assess(y, {}, [])


class Rules(unittest.TestCase):
    def test_own_burden_is_stepwise(self):
        # married, 2 children, 60,000: 2% of 15,340 + 3% of 35,790 + 4% of 8,870
        self.assertEqual(E.own_burden(R.get(2025)["burden"], D(60000), True, 2), D("306.80") + D("1073.70") + D("354.80"))

    def test_commute_by_year(self):
        self.assertEqual(E.km_cost(R.get(2025), 30, 100), D("980"))    # (20*.30+10*.38)*100
        self.assertEqual(E.km_cost(R.get(2026), 30, 100), D("1140"))

    def test_lump_sum_then_actual(self):
        r = E.assess(2025, {"status": "single"}, [f("wage_gross", 50000)])
        self.assertEqual(rec(r, "wk_A"), -1230)
        r = E.assess(2025, {"status": "single"}, [f("wage_gross", 50000), f("work_training", 3000)])
        self.assertEqual(rec(r, "wk_A"), -3000)

    def test_union_on_top_only_from_2026(self):
        fx = [f("wage_gross", 50000), f("union", 300)]
        self.assertEqual(rec(E.assess(2025, {}, fx), "wk_A"), -1230)
        self.assertEqual(rec(E.assess(2026, {}, fx), "wk_A"), -1530)

    def test_childcare_cap_and_age(self):
        def go(year, birth):
            pr = {"status": "married", "children": [{"name": "K", "birth": birth}]}
            return rec(E.assess(year, pr, [f("wage_gross", 90000), f("childcare", 9000, "child:0")]), "care")
        self.assertEqual(go(2025, "2020-05-01"), -4800)
        self.assertEqual(go(2024, "2020-05-01"), -4000)
        self.assertIsNone(go(2025, "2005-05-01"))

    def test_child_benefit_or_allowance(self):
        pr = {"status": "married", "children": [{"name": "K", "birth": "2020-05-01"}]}
        self.assertEqual(E.assess(2025, pr, [f("wage_gross", 50000)])["child_choice"], "child benefit better")
        self.assertIn("1 of 1", E.assess(2025, pr, [f("wage_gross", 200000)])["child_choice"])

    def test_capital_flat_tax_saver_allowance_and_share_loss_pot(self):
        w = f("wage_gross", 90000)
        r = E.assess(2025, {}, [w, f("cap_income", 3000)])
        self.assertEqual(rec(r, "cap"), 500)
        r = E.assess(2025, {}, [w, f("cap_income", 3000), f("cap_stock_loss", 5000)])
        self.assertEqual(rec(r, "cap"), 500)            # share losses never reduce interest
        r = E.assess(2025, {}, [w, f("cap_stock_gain", 3000), f("cap_loss", 1000)])
        self.assertEqual(rec(r, "cap"), 250)            # other losses may reduce share gains

    def test_low_income_gets_personal_rate_on_capital(self):
        r = E.assess(2025, {}, [f("wage_gross", 9000), f("cap_income", 3000), f("cap_tax", 500)])
        self.assertIn("personal", r["cap_choice"])
        self.assertEqual(D(r["refund"]), 500)

    def test_private_sale_limit(self):
        for amt, yr, want in ((999, 2025, None), (1000, 2025, 1000), (700, 2023, 700), (700, 2025, None)):
            r = E.assess(yr, {}, [f("private_sale_gain", amt)])
            self.assertEqual(rec(r, "ps_A"), want, (amt, yr))

    def test_household_caps(self):
        r = E.assess(2025, {}, [f("wage_gross", 80000), f("craftsman", 10000), f("household", 1000)])
        self.assertEqual(rec(r, "credit"), -1400)

    def support(self, year, people, sent, **k):
        """What counts for each person when the money in sent {date: amount} goes to the first one."""
        people = [{"id": f"s{n}", **x} for n, x in enumerate(people)]
        r = E.assess(year, {"status": "abroad", "support": people, **k}, [f("wage_gross", 90000)] + [f("support", a, ref="s0", date=d) for d, a in sent.items()])
        return [-(rec(r, f"support_{n}") or 0) for n in range(len(people))], " ".join(r["warnings"])

    def test_support_like_the_finance_ministry(self):
        """The examples of its letter of 15 October 2025 (IV C 3 - S 2285/00031/001/024)."""
        parent, spouse = {"relation": "parent"}, {"relation": "spouse"}
        go = lambda people, sent: self.support(2025, people, sent)[0]
        self.assertEqual(go([{**spouse, "heads": 4}, {**parent, "with": "s0"}, {"relation": "other", "with": "s0"}], {"2025-01-10": 6000}), [1500, 1500, 0])      # 2
        self.assertEqual(go([parent], {f"2025-{m:02}-01": 800 for m in range(6, 13)}), [5600])                                                                 # 5
        self.assertEqual(go([parent], {"2025-12-05": 3000}), [1008])                                                                                           # 6
        self.assertEqual(go([spouse], {"2025-07-05": 5000}), [5000])                                                                                           # 7
        self.assertEqual(go([{**parent, "factor": "0.75"}], {"2025-02-05": 1200, "2025-11-05": 2000}), [3200])                                                 # 8
        self.assertEqual(go([parent], {"2025-07-05": 7000}), [6048])                                                                                           # 9
        self.assertEqual(go([parent], {f"2025-{m:02}-05": 3000 for m in (2, 6, 8, 11)}), [11088])                                                              # 10
        both = [{**parent, "factor": "0.75", "own_income": 1000}, {**parent, "factor": "0.75", "own_income": 1158, "with": "s0"}]
        self.assertEqual(sum(go(both, {"2025-04-03": 750, "2025-09-06": 750})), 1500)                                                                          # 12
        self.assertEqual(sum(go(both, {"2025-04-03": 30000})), 12692)                                                                                          # 12, the maximum

    def test_support_before_the_first_payment(self):
        mum = {"name": "Mum", "relation": "parent", "factor": "0.25"}
        self.assertEqual(self.support(2025, [mum], {"2025-07-10": 5000})[0], [1512])
        got, warn = self.support(2025, [{**mum, "all_year": True}], {"2025-07-10": 5000})
        self.assertEqual(got, [3024])
        self.assertIn("first payment", warn)
        self.assertIn("Opfergrenze", warn)
        self.assertNotIn("Opfergrenze", self.support(2025, [{**mum, "relation": "spouse"}], {"2025-07-10": 5000})[1])

    def test_support_is_split_by_heads(self):
        self.assertEqual(self.support(2025, [{"relation": "spouse", "factor": "0.25", "heads": 3}], {"2025-01-10": 3000})[0], [1000])
        self.assertEqual(self.support(2025, [{"relation": "parent"}, {"relation": "parent", "with": "s0"}], {"2025-01-10": 3000})[0], [1500, 1500])      # two people are at least two heads
        self.assertEqual(self.support(2025, [{"relation": "parent"}, {"relation": "parent"}], {"2025-01-10": 3000})[0], [3000, 0])                      # two households

    def test_support_that_does_not_count(self):
        for country, counts in (("DE", 5000), ("IN", 3024), ("", 3024), ("?", 3024)):                                                             # Germany has no group, a country not chosen yet has one
            self.assertEqual(self.support(2025, [{"relation": "parent", "country": country, "factor": "0.25"}], {"2025-01-10": 5000})[0], [counts], country)
        got, warn = self.support(2025, [{"relation": "spouse", "country": "PL", "factor": "0.5"}], {"2025-01-10": 5000}, status="married")        # § 26b
        self.assertEqual(got, [0])
        self.assertIn("cannot deduct money for each other", warn)
        self.assertEqual(self.support(2025, [{"relation": "parent"}, {"relation": "spouse", "with": "s0"}], {"2025-01-10": 5000}, status="married")[0], [2500, 0])

    def test_children_outside_the_eu(self):
        """No child benefit (§ 63(1)), so the allowance lowers the income tax; full amount if the other parent lives there too (§ 32(6))."""
        kid = {"id": "k", "birth": "2015-01-01", "country": "IN", "factor": "0.25"}
        w = [f("wage_gross", 80000)]
        alone, none = E.assess(2025, {"status": "abroad", "children": [kid]}, w), E.assess(2025, {"status": "abroad"}, w)
        self.assertEqual(rec(alone, "kidallow"), -(2 * 3336 // 4 + 2 * 1464 // 4))
        self.assertEqual(D(none["zve"]) - D(alone["zve"]), 2400)
        self.assertIsNone(rec(none, "kidallow"))
        paid = E.assess(2025, {"status": "abroad", "children": [{**kid, "benefit": "yes"}]}, w)
        self.assertEqual(paid["child_choice"], "child benefit better")

    def test_a_passed_law_is_mentioned_only_to_those_it_helps(self):
        says = lambda **kid: any("Annual Tax Act 2026" in x for x in E.assess(2025, {"status": "married", "children": [{"id": "k", "birth": "2015-01-01", **kid}]}, [f("wage_gross", 80000)])["warnings"])
        self.assertTrue(says(country="PL", factor="0.5"))
        for kid in ({"country": "PL", "factor": "1"}, {"country": "IN", "factor": "0.25"}, {"country": "CH", "factor": "0.5"}, {}):
            self.assertFalse(says(**kid), kid)

    def test_voluntary_health_insurance_and_employer_subsidy(self):
        """Field 25 holds the full contribution; the subsidy in field 24 comes off, and the 4% cut is taken from the rest."""
        fx = [f("wage_gross", 70000), f("health_ee", 8000), f("health_er", 4000), f("care_ee", 1600), f("care_er", 800)]
        self.assertEqual(rec(E.assess(2025, {}, fx), "health"), -(8000 - 160 + 1600 - 4800))

    def test_student_child_away(self):
        c = {"name": "K", "birth": "2004-01-01", "education": True, "away": True, "away_months": 12}
        r = E.assess(2025, {"status": "married", "children": [c]}, [f("wage_gross", 80000), f("study_cost", 9000, "child:0")])
        self.assertEqual(rec(r, "train_0"), -1200)      # tuition itself has no effect

    def test_depreciation(self):
        h = {"id": "h1", "use": "let", "built": 1990, "bought": "2025-07-01", "price": 300000, "land_pct": 20, "owner": "A"}
        r = E.assess(2025, {"homes": [h]}, [f("rent_income", 12000, ref="h1")])
        self.assertEqual(rec(r, "rent_0"), 12000 - 2400)     # 240,000 * 2% * 6/12

    def test_equipment_spread_over_years(self):
        r = E.assess(2025, {}, [f("wage_gross", 50000), f("work_equipment", 3600, years=3, date="2025-07-02")])
        self.assertEqual(r["work"]["A"]["parts"]["Work equipment"], "600.00")
        each = [E.assess(y, {}, [f("wage_gross", 50000), f("work_equipment", 3600, years=3, date="2022-07-02")])["work"]["A"]["parts"].get("Work equipment") for y in range(2022, 2027)]
        self.assertEqual(each, ["600.00", "1200.00", "1200.00", "600.00", None])

    def test_soli_zone(self):
        r = E.assess(2025, {}, [f("wage_gross", 90000)])
        tax = rec(r, "tax")
        self.assertGreater(tax, 19950)
        self.assertEqual(rec(r, "soli"), E.cents(min(tax * D("0.055"), (tax - 19950) * D("0.119"))))

    def test_benefits_raise_the_rate(self):
        a = rec(E.assess(2025, {}, [f("wage_gross", 50000)]), "tax")
        b = rec(E.assess(2025, {}, [f("wage_gross", 50000), f("benefit", 8000)]), "tax")
        self.assertGreater(b, a)

    def test_joint_beats_or_equals_and_split_adds_up(self):
        pr = {"status": "married", "A": {"church": True}, "B": {}, "state": "NW"}
        r = E.assess(2025, pr, [f("wage_gross", 90000), f("wage_gross", 20000, "B"), f("medical", 9000, "joint")])
        self.assertEqual(r["better"], "joint")
        self.assertGreater(D(r["refund"]), D(r["separate_refund"]))

    def test_unlinked_items_warn_instead_of_vanishing(self):
        r = E.assess(2025, {}, [f("childcare", 100), f("rent_income", 100), f("support", 100), f("severance", 100)])
        self.assertEqual(len([w for w in r["warnings"] if "not linked" in w]), 3)
        self.assertTrue(any("Severance" in w for w in r["warnings"]))

    def test_papers_of_a_spouse_outside_this_return_do_not_count(self):
        own = [f("wage_gross", 50000), f("wage_tax", 7000)]
        both = own + [f("wage_gross", 80000, "B"), f("wage_tax", 17000, "B"), f("health_ee", 5600, "B")]
        for status in ("single", "separated", "divorced", "widowed", "abroad"):
            pr = {"status": status, "B": {"name": "Bernd"}}
            self.assertEqual(E.assess(2025, pr, both), E.assess(2025, pr, own))
            self.assertEqual(D(E.assess(2025, pr, both)["refund"]), -3245)

    def test_widowed_table_in_the_year_after_the_death(self):
        tax = lambda year: rec(E.assess(2025, {"status": "widowed", "spouse_died": year}, [f("wage_gross", 60000)]), "tax")
        self.assertEqual([tax(y) for y in (2024, "2024", 2023, None)], [8248, 8248, 13924, 13924])       # § 32a(6) no. 1
        pr = {"status": "widowed", "spouse_died": 2024, "children": [{"id": "k", "birth": "2015-01-01", "benefit": "no"}]}
        r = E.assess(2025, pr, [f("wage_gross", 60000), f("cap_income", 3000)])
        self.assertEqual((rec(r, "kidallow"), rec(r, "cap")), (-(6672 + 2928), 500))                      # whole child allowance, but one saver allowance

    def test_a_house_is_written_off_only_once(self):
        def net(year, bought, built=1960):
            h = {"id": "h", "use": "let", "built": built, "bought": bought, "price": 200000, "land_pct": 20, "owner": "A"}
            return rec(E.assess(year, {"homes": [h]}, [f("rent_income", 12000, ref="h")]), "rent_0")
        self.assertEqual([net(y, "1970-01-15") for y in (2019, 2020, 2025)], [8800, 12000, 12000])         # 50 years at 2%
        self.assertEqual([net(y, "1969-07-15") for y in (2018, 2019, 2020)], [8800, 10400, 12000])         # the last half year

    def test_more_refunded_than_paid_is_income(self):
        """§ 10(4b): otherwise the refund of an earlier year would stay untaxed."""
        w = f("wage_gross", 50000)
        r = E.assess(2025, {}, [w, f("church_refund", 3000)])
        self.assertEqual((rec(r, "tax"), rec(r, "surplus"), rec(r, "gde")), (11311, 3000, 48770))
        r = E.assess(2025, {}, [w, f("health_private", 1000), f("health_refund", 1400)])
        self.assertEqual((rec(r, "surplus"), rec(r, "health")), (400, 0))

    def test_disability_and_the_way_to_work(self):
        job = {"km": 30, "office_days": 200, "car": True}
        tax = lambda **q: rec(E.assess(2025, {"A": {"jobs": [{**job}], **q}}, [f("wage_gross", 50000)]), "tax")
        self.assertEqual(tax(gdb=80), 8708)                                                               # 0.30 EUR per km there and back, § 9(2)
        self.assertEqual(tax(gdb=60, mark="G"), E.tariff(2025, D(50000 - 3600 - 36 - 1440), False))
        self.assertEqual(tax(gdb=60), E.tariff(2025, D(50000 - 1960 - 36 - 1440), False))
        r = E.assess(2025, {"A": {"jobs": [{**job, "car": False}], "gdb": 80}}, [f("wage_gross", 50000)])
        self.assertEqual(rec(r, "wk_A"), -1960)

    def test_trips_because_of_a_disability(self):
        """The lump sum of § 33(2a) counts like medical costs, so only what is above the own share helps."""
        go = lambda year, **q: E.assess(year, {"A": q}, [f("wage_gross", 20000)])
        own = E.own_burden(R.get(2025)["burden"], D(20000 - 1230), False, 0)
        self.assertEqual(rec(go(2025, gdb=100, mark="aG"), "medical"), -(4500 - own))
        self.assertIsNone(rec(go(2025, gdb=80), "medical"))                                                # 900 is below the own share
        self.assertIsNone(rec(go(2020, gdb=100, mark="aG"), "medical"))                                    # since 2021
        self.assertEqual(rec(go(2025, mark="H"), "disab_0") or rec(go(2025, mark="H"), "disab"), -7400)

    def test_business_trips_by_own_car(self):
        r = E.assess(2025, {"A": {"trip_km": 6000}}, [f("wage_gross", 50000)])
        self.assertEqual(rec(r, "wk_A"), -1800)

    def test_a_mini_job_is_left_out(self):
        jobs = [{"km": 30, "office_days": 200, "car": True}, {"km": 50, "office_days": 200, "car": True, "mini": True}]
        self.assertEqual(rec(E.assess(2025, {"A": {"jobs": jobs}}, [f("wage_gross", 50000)]), "wk_A"), -1960)

    def test_first_year_of_an_employer_pension(self):
        fx = [f("wage_gross", 49000), f("wage_pension", 9000)]
        r = E.assess(2025, {"A": {"wage_pension_from": 2025, "wage_pension_months": 3}}, fx)
        self.assertEqual((rec(r, "cpen_A"), rec(r, "tax")), (-322, 9749))                                  # 3/12 of 990 + 297, § 19(2)
        self.assertEqual(rec(E.assess(2025, {"A": {"wage_pension_from": 2025}}, fx), "cpen_A"), -1287)

    def test_old_age_relief_on_investment_income_at_the_personal_rate(self):
        q = {"birth_year": 1953, "pension_free": 4800}
        r = E.assess(2025, {"A": q}, [f("pension_income", 22000), f("cap_income", 6000), f("health_private", 1700), f("care_ee", 700)])
        self.assertIn("personal", r["cap_choice"])
        self.assertEqual((rec(r, "age_A"), rec(r, "tax")), (-912, E.tariff(2025, D(22000 - 4800 - 102 - 36 - 2400 + 5000 - 912), False)))

    def test_the_personal_rate_raises_the_own_share_for_medical_costs(self):
        r = E.assess(2025, {}, [f("other_income", 12000), f("cap_income", 6000), f("medical", 2000)])         # 17,000 EUR of income: own share 767 + 99.60 EUR
        self.assertEqual((rec(r, "cap_own"), rec(r, "medical"), rec(r, "tax")), (5000, D("-1133.4"), E.tariff(2025, D("17000") - D("1133.4") - 36, False)))
        self.assertIn("personal", r["cap_choice"])
        self.assertEqual(r["gde"], "12000.00")                       # the investment income alone never makes a return compulsory

    def test_answers_that_are_hidden_do_not_count(self):
        q = {"work": "none", "jobs": [{"km": 30, "office_days": 200, "car": True, "parallel": True}, {}], "trip_km": 5000}
        fx = [f("wage_gross", 50000)]
        r = E.assess(2025, {"A": q}, fx)
        self.assertEqual((rec(r, "wk_A"), E.mandatory(2025, {"A": q}, r, fx)), (-1230, []))
        kid = lambda **k: E.assess(2025, {"children": [{"birth": "2015-05-01", "share": "1", **k}]}, fx)["total_tax"]
        self.assertEqual(kid(factor="0.25", country="de "), kid())       # moved to Germany: the country group no longer counts
        self.assertNotEqual(kid(factor="0.25", country="IN"), kid())

    def test_when_a_return_is_compulsory(self):
        why = lambda y, q, *fx: E.mandatory(y, q, E.assess(y, q, fx), fx)
        self.assertEqual(why(2025, {}, f("wage_gross", 60000), f("severance", 20000)), [])                    # § 46(2) no. 5: no longer
        self.assertEqual(why(2024, {}, f("wage_gross", 60000), f("severance_in", 20000)), [])                 # field 19: taxed like normal pay
        self.assertIn("severance", why(2024, {}, f("wage_gross", 60000), f("severance", 20000))[0])
        jobs = lambda *j: {"A": {"work": "employed", "jobs": list(j)}}
        self.assertEqual(why(2024, jobs({"parallel": True}, {"mini": True}), f("wage_gross", 60000)), [])
        self.assertIn("tax class VI", why(2024, jobs({"parallel": True}, {}), f("wage_gross", 60000))[0])
        self.assertIn("health insurance", why(2026, {}, f("wage_gross", 50000), f("health_refund", 800))[0])     # § 46(2) no. 3, from 2026
        self.assertEqual(why(2026, {}, f("wage_gross", 13000), f("health_refund", 800)) + why(2026, {}, f("wage_gross", 50000), f("health_refund", 400)) + why(2025, {}, f("wage_gross", 50000), f("health_refund", 800)), [])

    def test_childcare_until_the_14th_birthday(self):
        q = {"children": [{"id": "k", "name": "Kim", "birth": "2011-05-01", "share": "1"}]}
        care = lambda **k: rec(E.assess(2025, q, [f("wage_gross", 50000), f("childcare", 1200, "child:k", **k)]), "care")
        self.assertEqual((care(date="2025-04-30"), care(date="2025-05-01")), (-960, None))
        self.assertEqual((care(), care(date="2025-12-31", kind="annual_certificate")), (-320, -320))          # 4 of 12 months
        r = E.assess(2025, q, [f("wage_gross", 50000), f("childcare", 1200, "child:k", date="2025-09-01")])
        self.assertTrue(any("14th birthday" in w for w in r["warnings"]))
        part = lambda n, a, b: care_of(E.assess(2025, q, [f("wage_gross", 50000), f("childcare", n, "child:k", date=b, kind="annual_certificate", **{"from": a, "to": b})]))
        care_of = lambda r: rec(r, "care")
        self.assertEqual((part(1200, "2025-01-01", "2025-04-30"), part(2100, "2025-01-01", "2025-07-31"), part(900, "2025-06-01", "2025-12-31")), (-960, -960, None))       # the months the paper is for

    def test_two_thirds_of_childcare(self):
        q = {"children": [{"id": "k", "birth": "2019-05-01", "share": "1"}]}
        self.assertEqual([rec(E.assess(2024, q, [f("wage_gross", 50000), f("childcare", n, "child:k", date="2024-05-02")]), "care") for n in (1200, 4500, 100, 9000)], [-800, -3000, D("-66.67"), -4000])

    def test_single_parent_from_the_month_the_spouse_died(self):
        """§ 24b(3) and (4)"""
        q = {"status": "married", "A": {}, "B": {}, "single_parent": True, "died_month": "4", "children": [{"birth": "2018-02-03", "share": "1"}]}
        fx = [f("wage_gross", 60000), f("wage_gross", 10000, "B")]
        self.assertEqual(rec(E.assess(2025, q, fx), "single_parent"), -3195)                                  # 9/12 of 4,260
        self.assertIsNone(rec(E.assess(2025, q | {"died_month": ""}, fx), "single_parent"))
        both = lambda born, died: rec(E.assess(2025, q | {"died_month": died, "children": [{"birth": born, "share": "1"}]}, fx), "single_parent")
        self.assertEqual((both("2007-03-10", "9"), both("2007-03-10", "2"), both("2025-10-05", "5"), both("2025-03-05", "11")), (None, -710, -1065, -710))      # months in which both are true

    def test_single_parent_with_a_child_that_leaves_and_one_that_comes(self):
        """§ 24b(4): a twelfth less only for a month without any child"""
        def got(*kids):
            r = E.assess(2025, {"status": "single", "single_parent": True, "children": [{"share": "1", **k} for k in kids]}, [f("wage_gross", 50000)])
            return next(x["note"] for x in r["lines"] if x["key"] == "single_parent"), any("first ones" in w for w in r["warnings"])
        self.assertEqual(got({"birth": "2007-08-10"}, {"birth": "2025-09-05"}), ("", False))
        self.assertEqual(got({"birth": "2007-07-12"}, {"birth": "2025-11-05"}), ("for 9 of 12 months", False))
        self.assertEqual(got({"birth": "2004-03-10", "education": True, "months": "5"}, {"birth": "2025-09-05"}), ("for 5 of 12 months", True))           # nobody knows which five

    def test_single_parent_increase_only_for_months_with_a_further_child(self):
        def got(*kids):
            r = E.assess(2025, {"status": "single", "single_parent": True, "children": [{"share": "1", **k} for k in kids]}, [f("wage_gross", 50000)])
            return rec(r, "single_parent")
        self.assertEqual(got({"birth": "2015-01-10"}, {"birth": "2017-01-10"}), -4500)
        self.assertEqual(got({"birth": "2015-01-10"}, {"birth": "2025-10-05"}), -4320)          # 4260 and three months of 240
        self.assertEqual(got({"birth": "2007-08-10"}, {"birth": "2025-09-05"}), -4260)          # one leaves, one comes: never two

    def test_benefits_count_less_the_unused_lump_sum(self):
        """§ 32b(2) no. 1"""
        r = E.assess(2025, {}, [f("other_income", 30000), f("benefit", 12000)])
        self.assertEqual((rec(r, "tax"), r["benefits"]), (5558, "12000.00"))
        r = E.assess(2025, {"status": "married"}, [f("wage_gross", 55000), f("benefit", 14000, "B")])
        self.assertEqual(rec(r, "tax"), 8466)

    def test_severance_without_another_wage_gets_the_lump_sum(self):
        r = E.assess(2025, {}, [f("severance", 100000)])
        self.assertEqual((rec(r, "wk_A"), rec(r, "tax")), (-1230, 7880))

    def test_only_a_wage_earner_loses_the_sick_pay_share(self):
        self.assertEqual(rec(E.assess(2025, {}, [f("wage_gross", 50000), f("health_ee", 5000)]), "health"), -4800)
        self.assertEqual(rec(E.assess(2025, {}, [f("pension_income", 20000), f("health_ee", 5000)]), "health"), -5000)

    def test_months_of_a_child_come_from_the_birth_date(self):
        def m(birth, year=2025, **c):
            return E.child_months({"birth": birth, **c}, year)
        self.assertEqual([m("2025-01-31"), m("2025-11-02"), m("2026-01-01"), m("2015-05-05")], [12, 2, 0, 12])
        self.assertEqual([m("2007-05-05"), m("2007-05-01"), m("2007-01-01"), m("2006-05-05")], [5, 4, 0, 0])       # until the 18th birthday
        self.assertEqual([m("2006-05-05", education="yes"), m("2000-05-05", education=True), m("1999-05-05", education="yes")], [12, 5, 0])
        self.assertEqual([m("1999-05-05", months="3"), m("2015-05-05", months=0), m(""), m("2006-05-05", education="no")], [3, 0, 12, 0])

    def test_2022_voluntary_deadline(self):
        x = E.deadline(2022, False, dt.date(2026, 12, 22))
        self.assertEqual((x["due"], x["days_left"]), ("2026-12-31", 9))


if __name__ == "__main__":
    unittest.main()
