import unittest
from steuermappe import gaps as G, guide, engine as E


def ids(pr, facts, year=2025):
    return {m["id"] for m in G.missing(year, pr, facts, True)}


def fx(cat, doc="a.pdf", person="A", **k):
    return {"cat": cat, "amount": "100", "person": person, "date": "2025-05-01", "doc": doc, "page": 1, "flags": [], "status": "ok", "ref": "", **k}


class Gaps(unittest.TestCase):
    def test_one_wage_statement_per_job_and_spouse(self):
        pr = {"status": "married", "A": {"name": "M", "work": "employed", "jobs": [{}, {}]}, "B": {"name": "E", "work": "employed", "jobs": [{}]}}
        got = ids(pr, [fx("wage_gross"), fx("wage_tax")])
        self.assertIn("lstb_A", got)
        self.assertIn("lstb_B", got)

    def test_topics(self):
        t = lambda **k: {"topics": k}
        self.assertIn("t_depot", ids({}, []))
        self.assertNotIn("t_depot", ids({}, [fx("cap_income", de_tax="yes")]))                 # already found
        self.assertIn("d_medical", ids(t(medical="yes"), []))                    # yes, but no paper
        self.assertIn("c_medical", ids(t(medical="no"), [fx("medical")]))        # contradiction
        german = [fx("cap_income", de_tax="yes")]
        self.assertIn("d_foreign_broker", ids(t(foreign_broker="yes"), german))  # German papers do not prove it
        self.assertNotIn("d_foreign_broker", ids(t(foreign_broker="yes"), german + [fx("cap_income", "ib.pdf", de_tax="no")]))

    def test_who_pays_health_insurance_without_an_employer_is_asked(self):
        must = lambda pr, facts: {m["id"] for m in G.missing(2025, pr, facts, True) if m["level"] == "must"}
        self.assertIn("t_health", must({"A": {"work": "self"}}, [fx("self_profit")]))
        self.assertNotIn("t_health", must({"A": {"work": "employed"}}, [fx("wage_gross"), fx("health_ee", kind="annual_wage_statement")]))

    def test_nothing_that_changes_the_tax_is_left_empty_without_a_question(self):
        self.assertIn("dhm_A", ids({"A": {"work": "employed", "second_home": {"active": True}}}, []))
        self.assertIn("church_A", ids({}, [fx("wage_church")]))
        self.assertNotIn("church_A", ids({"A": {"church": True}}, [fx("wage_church")]))
        two = {"status": "married", "A": {"tax_class": "3"}, "B": {}}
        got = ids(two, [fx("wage_gross"), fx("wage_gross", person="B")])
        self.assertTrue("class_B" in got and "class_A" not in got)
        self.assertTrue({"vfrom_A"} <= ids({}, [fx("wage_pension")]))
        self.assertIn("vmonths_A", ids({"A": {"wage_pension_from": "2025"}}, [fx("wage_pension")]))
        self.assertIn("died", ids({"status": "widowed"}, []))
        self.assertIn("other", ids({"status": "divorced"}, [fx("wage_tax", person="B")]))
        kid = lambda **k: {"has_children": "yes", "children": [{"name": "K", "birth": "2004-05-01", **k}]}
        self.assertIn("edu_0", ids(kid(), []))
        self.assertNotIn("edu_0", ids(kid(education="no"), []))
        self.assertIn("old_0", ids(kid(birth="1995-01-01", months="12"), []))

    def test_a_mini_job_needs_no_wage_statement(self):
        got = ids({"A": {"work": "employed", "jobs": [{"id": "1", "mini": True}]}}, [])
        self.assertFalse([k for k in got if k.startswith(("lstb_", "km_", "ho_"))])

    def test_people_you_send_money_to(self):
        wife, dad, mum = {"id": "w", "relation": "spouse", "country": "IN", "factor": "0.25", "heads": 3}, {"id": "d", "relation": "parent", "heads": 2}, {"id": "m", "relation": "parent", "with": "d"}
        got = lambda *people, facts=(): ids({"status": "abroad", "support": list(people)}, list(facts))
        self.assertIn("spouse_support", got())
        self.assertIn("spouse_support", got(dad))
        self.assertNotIn("spouse_support", got(wife))
        self.assertIn("rel_x", got({"id": "x", "relation": "wife"}))                                             # free text of an older version
        self.assertTrue({"sent_w", "sent_d", "sent_m"} <= got(wife, dad, mum))
        paid = got(wife, dad, mum, facts=[fx("support", ref="d"), fx("support", ref="w")])                       # the money for both parents went to one account
        self.assertFalse([k for k in paid if k.startswith(("sent_", "heads_", "rel_", "sg_"))])
        self.assertFalse([k for k in got({"id": "x", "relation": "other"}) if k.endswith("_x")])

    def test_cash_on_trips_home_counted_until_2024(self):
        pr = {"status": "abroad", "support": [{"id": "w", "relation": "spouse"}]}
        wage = [fx("wage_gross", amount="60000"), fx("wage_tax", amount="12000"), fx("pension_ee", amount="6000"), fx("health_ee", amount="6000")]

        def tip(year, sent):
            facts = wage + [fx("support", ref="w", amount=str(sent), date=f"{year}-06-01")]
            return next((x for x in G.savings(year, pr, facts, E.assess(year, pr, facts)) if "trips home" in x["title"]), None)
        self.assertIn("3000 EUR", tip(2024, 1000)["detail"])
        self.assertGreater(float(tip(2024, 1000)["eur"]), 900)
        self.assertIsNone(tip(2024, 12000))                    # four net monthly wages are used up
        self.assertIsNone(tip(2025, 1000))                     # only bank transfers count since 2025
        pr["status"] = "married"
        self.assertIsNone(tip(2024, 1000))

    def test_equipment_of_an_earlier_year(self):
        old = [fx("work_equipment", id="9", vendor="Laptop", years="3", amount="1800.00", date="2023-10-01")]
        got = lambda year, facts=(): any(m["id"] == "spread_9" for m in G.missing(year, {}, list(facts), True, old))
        self.assertTrue(got(2024) and got(2026))
        self.assertFalse(got(2027) or got(2025, [{**old[0], "id": "10", "amount": "1800"}]))

    def test_unclear_money_is_asked_about(self):
        got = ids({}, [fx("transfer_unclear"), fx("flight_unclear")])
        self.assertTrue({"transfer_unclear", "flight_unclear"} <= got)

    def test_let_property_needs_depreciation_data(self):
        got = ids({"homes": [{"id": "h", "use": "let"}]}, [])
        self.assertTrue({"price_h", "built_h", "bought_h", "land_pct_h", "ri_h"} <= got)

    def test_sheet_is_safe_and_complete(self):
        facts = [fx("donation", doc="=cmd.pdf"), fx("private")]
        r = guide.rows(2025, {}, facts, E.assess(2025, {}, facts))
        self.assertEqual([x["value"] for x in r if x["field"] == "Donations"], ["100"])
        self.assertFalse(any("Private" in x["field"] for x in r))
        self.assertIn("'=cmd.pdf", guide.to_csv(r))
        self.assertNotIn("<script>", guide.to_html(2025, [{**r[0], "proof": "<script>"}], E.assess(2025, {}, facts), 0))

    def sheet(self, year, pr, facts):
        res = E.assess(year, pr, facts)
        rs = guide.rows(year, pr, facts, res)
        return {x["field"]: (x["value"], x["note"]) for x in rs}, guide.to_html(year, rs, res, 0)

    def test_sheet_shows_the_part_of_the_year(self):
        """§ 7(1): 3,600 EUR over three years, bought in July"""
        desk = fx("work_equipment", amount="3600", date="2025-07-02", years=3, vendor="Desk")
        got = [self.sheet(y, {}, [desk])[0]["Work equipment"] for y in (2025, 2026, 2027)]
        self.assertEqual([v for v, _ in got], ["600.00", "1200.00", "1200.00"])
        self.assertIn("one part of 3600 EUR (Desk, bought 2025-07-02, 3 years of use)", got[0][1])

    def test_sheet_shows_only_what_counts(self):
        pr = {"status": "single", "children": [{"id": "k", "name": "Kim", "birth": "2011-05-01", "share": "1"}, {"id": "o", "name": "Olli", "birth": "2009-05-01", "share": "1"}],
              "support": [{"id": "t", "name": "Tom", "relation": "other"}, {"id": "m", "name": "Mum", "relation": "parent"}, {"id": "b", "name": "Ben", "relation": "other", "with": "m"}]}
        rows, _ = self.sheet(2025, pr, [fx("wage_gross", amount="60000"), *(fx("childcare", person=f"child:{k}", amount="1200", date="2025-12-31", kind="annual_certificate") for k in "ko"),
                                        *(fx("support", ref=k, amount="5000", date="2025-01-05") for k in "tmb")])
        self.assertEqual({k: v for k, (v, _) in rows.items() if k.startswith(("Childcare", "Support"))}, {"Childcare": "400.00", "Support sent to relatives (Mum)": "5000", "Support sent to relatives (Ben)": "5000"})
        self.assertIn("until the 14th birthday", rows["Childcare"][1])

    def test_what_is_not_counted_is_said_and_not_on_the_sheet(self):
        let = lambda **k: {"use": "let", "label": "Flat", "country": "DE", **k}
        for pr, facts, why in (({}, [fx("double_rent", amount="7200"), fx("double_travel", amount="900")], "no second home is ticked"),
                               ({"children": [{"id": k, "birth": "2020-05-01", "share": "1"} for k in "ab"]}, [fx("childcare", amount="1800", person="joint")], "not linked to a child"),
                               ({"support": [{"id": k, "relation": "parent"} for k in "ab"]}, [fx("support", amount="3000", date="2025-01-05")], "not linked to a supported relative"),
                               ({"homes": [let(id="a"), let(id="b")]}, [fx("rent_repair", amount="4000")], "not linked to a let property"),
                               ({"homes": [let(id="p", country="PT")]}, [fx("rent_income", amount="9000", ref="p")], "tax treaty"),
                               ({"support": [{"id": "m", "name": "Mum", "relation": "parent", "own_income": "15000"}]}, [fx("support", amount="6000", ref="m", date="2025-01-05")], "own income uses up")):
            pr = {"status": "single", **pr}
            rows, _ = self.sheet(2025, pr, [fx("wage_gross", amount="60000"), *facts])
            self.assertFalse({f["amount"] for f in facts} & {v for v, _ in rows.values()}, why)
            self.assertTrue(any(why in w for w in E.assess(2025, pr, facts)["warnings"]), why)
        self.assertIn("dhq_A", ids({"status": "single", "A": {"work": "employed"}}, [fx("double_rent")]))
        self.assertNotIn("dhq_A", ids({"status": "single", "A": {"work": "employed"}}, [fx("work_travel")]))

    def test_the_sheet_after_a_transfer_became_childcare(self):
        pr = {"status": "single", "children": [{"id": "k", "name": "Kim", "birth": "2011-05-01", "share": "1"}], "support": [{"id": "e", "name": "Erika", "relation": "parent"}]}
        rows, _ = self.sheet(2025, pr, [fx("childcare", person="child:k", ref="e", amount=a, date=d) for a, d in (("300", "2025-02-03"), ("900", "2025-09-03"))])
        self.assertEqual([(k, v) for k, (v, _) in rows.items() if k.startswith("Childcare")], [("Childcare", "300.00")])

    def test_sheet_names_the_result_of_two_separate_returns(self):
        facts = [fx("wage_gross", amount="50000"), fx("wage_tax", amount="7700"), fx("severance_in", person="B", amount="70000"), fx("wage_gross", person="B", amount="70000"), fx("wage_tax", person="B", amount="9000")]
        pr = {"status": "married", "A": {}, "B": {}}
        res, (rows, page) = E.assess(2025, pr, facts), self.sheet(2025, pr, facts)
        self.assertEqual((res["better"], rows["Assessment"][0]), ("separate", "Einzelveranlagung"))
        self.assertIn(f"refund of {res['separate_refund']} EUR in total", page.replace("payment due", "refund"))
        self.assertIn("Calculation if you file together", page)

    def test_sheet_names_every_relief_that_counts(self):
        job = {"employer": "Firm", "km": 3, "office_days": 200, "ticket": 900}
        q = {"status": "single", "single_parent": True, "A": {"work": "employed", "jobs": [job], "care_level": 3, "second_home": {"active": True, "months": 6, "km": 400, "trips": 20}},
             "children": [{"id": "k", "name": "Kim", "birth": "2015-05-01", "share": "1", "gdb": 50}]}
        rows, _ = self.sheet(2025, q, [fx("wage_gross", amount="50000")])
        self.assertEqual({k: v for k, (v, _) in rows.items() if k.startswith(("Firm: tickets", "Second home:", "Care grade", "Degree", "Single-parent"))},
                         {"Firm: tickets for public transport, whole year": "900", "Second home: months / km between the homes / trips home": "6 / 400 / 20",
                          "Care grade of the relative you nurse unpaid (Pflege-Pauschbetrag)": "3", "Degree of disability / mark, transferred to you": "50 / none",
                          "Single-parent relief (Entlastungsbetrag für Alleinerziehende)": "4260.00"})
        rows, _ = self.sheet(2025, q | {"A": q["A"] | {"work": "none"}}, [])
        self.assertFalse([k for k in rows if k.startswith(("Firm", "Second home"))])

    def test_no_wage_tax_on_a_small_wage(self):
        need = lambda wage: {m["id"]: m["level"] for m in G.missing(2025, {"A": {"work": "employed", "jobs": [{}]}}, [fx("wage_gross", amount=wage)], True)}["lst_A"]
        self.assertEqual((need("9000"), need("45000")), ("should", "must"))

    def test_the_profit_of_one_spouse_is_not_the_profit_of_the_other(self):
        got = ids({"status": "married", "A": {"work": "self"}, "B": {"work": "both"}}, [fx("self_profit")])
        self.assertTrue("self_B" in got and "self_A" not in got)

    def test_kap_total_matches_the_certificate(self):
        """Anlage KAP wants the printed total, not our internal split."""
        g = [fx("cap_income", "bank.pdf", amount="880", de_tax="yes"), fx("cap_stock_gain", "bank.pdf", amount="600", de_tax="yes"),
             fx("cap_income", "ib.pdf", amount="500", de_tax="no"), fx("cap_stock_loss", "ib.pdf", amount="200", de_tax="no")]
        r = {x["field"].strip(): x["value"] for x in guide.rows(2025, {}, g, E.assess(2025, {}, g)) if x["form"] == "Anlage KAP"}
        self.assertEqual(r["Investment income with German tax withheld, total (Kapitalerträge)"], "1480")
        self.assertEqual(r["contained in it: gains from shares"], "600")
        self.assertEqual(r["Investment income without German tax withheld, total"], "300")

    def test_foreign_account_alone_is_not_compulsory(self):
        pr = {"topics": {"foreign_broker": "yes"}}
        self.assertFalse(E.mandatory(2025, pr, E.assess(2025, pr, []), []))
        self.assertTrue(E.maybe_mandatory(2025, pr))
        self.assertTrue(E.mandatory(2025, pr, E.assess(2025, pr, []), [fx("cap_income", "ib.pdf", de_tax="no")]))
        hand = [fx("cap_income", "")]              # origin unknown: ask, do not claim
        self.assertFalse(E.mandatory(2025, pr, E.assess(2025, pr, []), hand))
        self.assertIn("de_tax", ids(pr, hand))


if __name__ == "__main__":
    unittest.main()
