import unittest
from decimal import Decimal as D
from steuermappe import engine as E, extract as X, rates, server as S


def f(cat, amount, doc, date, kind="invoice_or_receipt", person="A", **k):
    return {"id": doc + date + cat, "cat": cat, "amount": str(amount), "person": person, "date": date, "doc": doc, "kind": kind, "flags": [], "status": "new", "ref": "", "orig": f"{cat} {amount}", "vendor": "", "note": "", **k}


class CountedOnce(unittest.TestCase):
    def test_payslips_beside_the_annual_statement(self):
        x = [f("wage_gross", 60000, "lstb.pdf", "2025-12-31", "annual_wage_statement")] + [f("wage_gross", 5000, f"p{m}.pdf", f"2025-{m:02}-28", "payslip") for m in range(1, 13)]
        S.mark_duplicates(x)
        self.assertEqual(sum(D(i["amount"]) for i in S.usable(x, False)), 60000)

    def test_monthly_bills_beside_the_yearly_certificate(self):
        x = [f("childcare", 3840, "jahr.pdf", "2025-12-31", "annual_certificate", "child:0")] + [f("childcare", 320, f"k{m}.pdf", f"2025-{m:02}-01", person="child:0") for m in range(1, 13)]
        S.mark_duplicates(x)
        self.assertEqual(sum(D(i["amount"]) for i in S.usable(x, False)), 3840)

    def test_invoice_and_the_bank_line_that_paid_it(self):
        x = [f("craftsman", 500, "bill.pdf", "2025-03-01"), f("craftsman", 500, "bank.csv", "2025-03-28", "bank_statement")]
        S.mark_duplicates(x)
        self.assertEqual([i["flags"] for i in x], [[], ["duplicate"]])

    def test_bank_line_to_a_tradesperson_includes_material(self):
        x = [f("craftsman", 500, "bill.pdf", "2025-03-01"), f("craftsman", 710, "bank.csv", "2025-03-28", "bank_statement")]
        S.mark_duplicates(x)
        self.assertEqual(sum(D(i["amount"]) for i in S.usable(x, False)), 500)

    def test_equal_monthly_bills_are_not_duplicates(self):
        bills = [f("childcare", 320, f"k{m}.pdf", f"2025-{m:02}-01") for m in (1, 2, 3)]
        S.mark_duplicates(bills)
        self.assertEqual(len(S.usable(bills, False)), 3)
        both = bills + [f("childcare", 320, "bank.csv", f"2025-{m:02}-05", "bank_statement") for m in (1, 2, 3)]
        S.mark_duplicates(both)
        self.assertEqual(sum(D(i["amount"]) for i in S.usable(both, False)), 960)

    def test_two_children_cost_the_same(self):
        x = [f("childcare", 320, f"k{n}.pdf", "2025-05-01", person=f"child:{n}") for n in "ab"]
        S.mark_duplicates(x)
        self.assertEqual(len(S.usable(x, False)), 2)

    def test_standing_order_in_one_statement_counts_every_month(self):
        x = [f("support", 300, "bank.csv", f"2025-{m:02}-03", "bank_statement") for m in range(1, 7)]
        S.mark_duplicates(x)
        self.assertEqual(len(S.usable(x, False)), 6)


class Decisions(unittest.TestCase):
    def test_reading_again_keeps_decisions(self):
        old = [f("donation", 50, "d.pdf", "2025-01-01", status="ok", amount_note=1), f("medical", 9, "d.pdf", "2025-01-01", status="no"), f("union", 7, "d.pdf", "2025-01-01", status="ok")]
        new = X.keep_decisions(old, [f("donation", 50, "d.pdf", "2025-01-01"), f("medical", 9, "d.pdf", "2025-01-01")], False)
        self.assertEqual([(i["cat"], i["status"]) for i in new], [("donation", "ok"), ("medical", "no"), ("union", "ok")])

    def test_changed_paper_asks_again_instead_of_dropping(self):
        new = X.keep_decisions([f("donation", 50, "d.pdf", "2025-01-01", status="ok")], [f("donation", 80, "d.pdf", "2025-01-01")], True)
        self.assertEqual([(i["amount"], i["status"], i["flags"]) for i in new], [("80", "new", ["changed"]), ("50", "new", ["changed"])])

    def test_removing_a_child_does_not_move_papers(self):
        kids = [{"id": "aa", "name": "Lena", "birth": "2020-01-01"}, {"id": "bb", "name": "Tom", "birth": "2021-01-01"}]
        x = [f("wage_gross", 90000, "w", "2025-12-31"), f("childcare", 1000, "k", "2025-05-01", person="child:aa")]
        care = lambda c: [l["amount"] for l in E.assess(2025, {"status": "married", "children": c}, x)["lines"] if l["key"] == "care"]
        self.assertEqual(care(kids), ["-800.00"])
        self.assertEqual(care(kids[1:]), [])


class Rates(unittest.TestCase):
    def test_which_rate(self):
        seen = []

        def get(c, a, b):
            seen.append((c, a, b))
            return [("x", D(1)), ("y", D(2))]
        self.assertEqual(rates.convert("USD", D(100), "2025-06-02", 2025, "work_travel", "", get)[0], D("50.00"))
        self.assertEqual(rates.convert("$", D(150), "2025-12-31", 2025, "cap_income", "", get)[0], D("100.00"))
        rates.convert("INR", D(1), "2025-06-02", 2025, "support", "", get)
        self.assertEqual(seen, [("USD", "2025-05-24", "2025-06-02"), ("USD", "2025-01-01", "2025-12-31"), ("INR", "2024-09-15", "2024-09-30")])


if __name__ == "__main__":
    unittest.main()
