import datetime as dt, unittest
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

    def test_one_flight_in_two_papers(self):
        x = [f("flight_unclear", 512.40, "ticket.pdf", "2025-07-06"), f("flight_unclear", 512.40, "mail.pdf", "2025-07-06"), f("transfer_unclear", 512.40, "bank.csv", "2025-07-09", "bank_statement")]
        S.mark_duplicates(x)
        self.assertEqual([len(i["flags"]) for i in x], [1, 0, 1])                    # one of the three stays to be answered
        x[1].update(cat="double_travel", status="ok")
        S.mark_duplicates(x)
        self.assertEqual([i["flags"] for i in x], [["duplicate"], [], ["duplicate"]])

    def test_money_sent_on_two_days_was_sent_twice(self):
        x = [f("support", 700, "sent1.pdf", "2024-09-02", "other"), f("support", 700, "sent2.pdf", "2024-09-08", "other"),
             f("transfer_unclear", 700, "bank.csv", "2024-09-03", "bank_statement"), f("transfer_unclear", 700, "bank.csv", "2024-09-09", "bank_statement")]
        S.mark_duplicates(x)
        self.assertEqual([i["flags"] for i in x], [[], [], ["duplicate"], ["duplicate"]])
        self.assertEqual(sum(D(i["amount"]) for i in S.usable(x, False)), 1400)

    def counted(self, x, status=False):
        S.mark_duplicates(x)
        return sum(D(i["amount"]) for i in S.usable(x, status))

    def test_two_equal_bills_and_the_two_lines_that_paid_them(self):
        x = [f("work_travel", 60, "t1.pdf", "2025-03-03"), f("work_travel", 60, "t2.pdf", "2025-03-10"), *(f("work_travel", 60, "bank.csv", d, "bank_statement") for d in ("2025-03-04", "2025-03-11"))]
        self.assertEqual(self.counted(x), 120)
        for i in x[:2]:
            i["status"] = "ok"
        S.mark_duplicates(x)
        self.assertEqual([i["flags"] for i in x], [[], [], ["duplicate"], ["duplicate"]])

    def test_a_bank_line_accepted_in_the_next_year_still_explains_the_bill_of_december(self):
        """Two AIs name two days of one line: booked on 3 January, value on 30 December"""
        line = lambda **k: f("work_travel", 45, "bank.csv", "2025-01-03", "bank_statement", **k)
        this, following = [f("work_travel", 45, "ticket.pdf", "2024-12-04"), {**line(), "day": "2024-12-30"}], [line(status="ok")]
        S.mark_duplicates(this, [following])
        S.mark_duplicates(following, [this])
        self.assertEqual([len(S.usable(x, False)) for x in (this, following)], [0, 1])

    def test_the_confirmation_of_march_belongs_to_march(self):
        x = [f("support", 250, "bank.csv", f"2025-{m:02}-01", "bank_statement") for m in range(1, 6)] + [f("support", 250, "sent.pdf", "2025-03-01", "other")]
        S.mark_duplicates(x)
        self.assertEqual([i["date"] for i in x if i["flags"]], ["2025-03-01"])

    def test_the_same_amount_every_week(self):
        days = [(dt.date(2025, 3, 4) + dt.timedelta(7 * n)).isoformat() for n in range(8)]
        for kind in ("bank_statement", "invoice_or_receipt"):
            self.assertEqual(self.counted([f("childcare", 60, f"{d[:7] if kind == 'bank_statement' else d}.pdf", d, kind) for d in days]), 480, kind)

    def test_a_bill_and_its_receipt_and_two_statements_of_one_payment(self):
        self.assertEqual(self.counted([f("work_training", 90, "bill.pdf", "2025-03-03"), f("work_training", 90, "receipt.pdf", "2025-03-10")]), 90)
        self.assertEqual(self.counted([f("insurance_other", 90, "month.pdf", "2025-04-17", "bank_statement"), f("insurance_other", 90, "year.csv", "2025-04-22", "bank_statement")]), 90)        # Easter in between
        weeks = [f("childcare", 60, f"k{d}.pdf", f"2025-03-{d:02}") for d in (4, 11, 18)] + [f("childcare", 60, "bank.csv", f"2025-03-{d:02}", "bank_statement") for d in (6, 13, 20)]
        self.assertEqual(self.counted(weeks), 180)

    def test_what_belongs_to_two_people_is_not_a_copy(self):
        both = [f("pension_ee", 8983.80, f"{p}.pdf", "2025-12-31", "annual_wage_statement", p) for p in "AB"]           # both earn more than the ceiling
        two = [f("support", 200, f"{r}.pdf", "2025-03-01", "other", ref=r) for r in ("m", "o")]
        self.assertEqual((self.counted(both), self.counted(two)), (D("17967.60"), 400))

    def test_the_paper_for_the_whole_year_and_its_parts(self):
        year = lambda c, n, k="annual_certificate", p="A": f(c, n, "year.pdf", "2025-12-31", k, p)
        months = lambda c, n, k="bank_statement", p="joint", doc="bank.csv": [f(c, n, doc, f"2025-{m:02}-05", k, p) for m in range(1, 13)]
        for c in ("health_ee", "pension_income", "donation", "rent_interest", "benefit"):
            self.assertEqual(self.counted([year(c, 1200), *months(c, 100)]), 1200, c)
        self.assertEqual(self.counted([year("cap_income", 1200, "german_bank_tax_certificate"), *months("cap_income", 100, p="A")]), 1200)
        self.assertEqual(self.counted([year("severance", 9000, "annual_wage_statement"), f("severance", 9000, "slip.pdf", "2025-06-30", "payslip")]), 9000)
        done = months("childcare", 100, "invoice_or_receipt", "child:a", "bills.pdf")                                     # accepted before the paper of the year came
        for i in done:
            i["status"] = "ok"
        self.assertEqual((self.counted([*done, late := year("childcare", 1200, p="child:a")]), late["flags"]), (1200, ["in_total"]))
        self.assertEqual(self.counted([year("childcare", 1200, p="child:a"), *months("childcare", 100, p="child:b")]), 2400)

    def test_a_corrected_bill_is_still_the_bill_that_was_paid(self):
        for k in ({"amount": "20"}, {"cat": "work_training"}):                                                            # only half of it is for work; another kind
            bill, line = f("work_phone", 40, "bill.pdf", "2025-03-03"), f("work_phone", 40, "bank.csv", "2025-03-07", "bank_statement")
            bill.update(status="ok", **k)
            self.assertEqual((self.counted([bill, line]), line["flags"]), (D(bill["amount"]), ["duplicate"]))

    def test_a_bill_of_december_paid_in_january(self):
        bill, scan = (f("work_equipment", 60, d, "2024-12-18") for d in ("bill.pdf", "scan.pdf"))
        month, year = (f("work_equipment", 60, d, "2025-01-08", "bank_statement") for d in ("januar.pdf", "2025.csv"))
        for old, new in (([bill], [year]), ([bill, scan], [year]), ([bill], [month, year]), ([bill, scan], [month, year])):          # copies change nothing
            S.mark_duplicates(old, [new])
            S.mark_duplicates(new, [old])
            self.assertEqual([len(S.usable(x, False)) for x in (old, new)], [0, 1])
        order = [f("support", 30, f"{y}.csv", d, "bank_statement") for y, d in ((2024, "2024-12-28"), (2025, "2025-01-02"))]                     # two payments of a standing order
        S.mark_duplicates(order[:1], [order[1:]])
        self.assertEqual(order[0]["flags"], [])
        photo, summer = f("donation", 150, "photo.jpg", ""), f("donation", 150, "2025.csv", "2025-06-03", "bank_statement")            # no day can be read on it
        for line, n in ((f("donation", 150, "2025.csv", "2025-01-03", "bank_statement"), 0), (summer, 1)):
            S.mark_duplicates([photo], [[line]])
            self.assertEqual(len(S.usable([photo], False)), n)
        line = f("work_equipment", 60, "two_years.csv", "2024-12-18", "bank_statement")                                             # accepted in both years by hand
        S.mark_duplicates([line], [[{**line, "status": "ok"}]])
        self.assertEqual(line["flags"], ["other_year"])

    def test_something_unclear_never_pushes_out_what_is_clear(self):
        x = [f("transfer_unclear", 100, "a.pdf", "2025-05-02", "other"), f("donation", 100, "b.pdf", "2025-05-05"), f("medical", 100, "c.pdf", "2025-05-05")]
        S.mark_duplicates(x)
        self.assertEqual([i["flags"] for i in x], [["duplicate"], [], []])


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
