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
