"""One folder with papers of many years: sorting, moving, undoing, reading. No AI: its answers are made up here."""
import datetime as dt, os, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
from unittest import mock
from steuermappe import documents, extract, runtimes, server, sorter, store
from . import papers

WAGE = "Ausdruck der elektronischen Lohnsteuerbescheinigung für {y}\nArbeitnehmer: Max Beispiel\n3. Bruttoarbeitslohn 50.000,00"


def seen(rel, text, ext=".pdf"):
    x = sorter.decide(rel, sorter.evidence(text, ext))
    return x["years"], x["group"], x["sure"]


class YearAndKind(unittest.TestCase):
    def test_the_paper_wins_over_folder_and_scan_date(self):
        self.assertEqual(seen("alt/2022/a.pdf", WAGE.format(y=2023) + "\nDatum 02.01.2024"), ([2023], "wages", True))

    def test_dates_decide_when_no_period_is_printed(self):
        self.assertEqual(seen("scan.pdf", "Zahnarzt Rechnung vom 03.11.2025, bezahlt am 20.11.2025")[0::2], ([2025], True))

    def test_short_dates(self):
        ticket = "E-Ticket\nIssued 05SEP2024\nXY 123 06SEP24 MUC LIS\nXY 124 09SEP24 LIS MUC\nReturn 9 Sep 24\nConditions of 4 March 2023"
        self.assertEqual(seen("ticket.pdf", ticket), ([2024], "travel", True))
        self.assertEqual(seen("beleg.pdf", "Apotheke\nBeleg 03.11.25 14:32\nSumme 12,90")[0], [2025])
        self.assertEqual(seen("lohn.pdf", "Abrechnung 01.01.25 - 31.12.25 Entgeltabrechnung")[::2], ([2025], True))
        for no in ("XY 123 15AUG 25K baggage", "15 AUG 25 KG", "15 Aug 22:30", "15 Aug 24 hours before", "Version 1.12.10.22", "Tel. 030.12.11.22", "07/09/20y21o,u18r:45",
                   "03 Jan 12,50 EUR", "15 Aug 10 am", "15 Aug 12.30 Uhr", "03 Jan 25 EUR", "03 Jan 25 €", "5 May 20 pieces"):
            self.assertEqual(seen("x.pdf", "Flight " + no)[0], [], no)

    def test_a_birthday_is_not_a_tax_year(self):
        self.assertEqual(seen("x.pdf", "Patient geb. 01.02.2019\nRechnung vom 03.11.2025")[0], [2025])

    def test_a_bank_list_belongs_to_every_year_it_names(self):
        t = "Datum;Empfänger;Verwendungszweck;Betrag\n2024-02-03;A;Miete;-300,00\n2025-03-03;A;Miete;-300,00\n"
        self.assertEqual(seen("bank.csv", t, ".csv"), ([2024, 2025], "transfers", True))

    def test_the_tax_notice_of_a_charity_is_not_the_year_of_the_donation(self):
        t = ("Bestätigung über Geldzuwendungen\nBetrag der Zuwendung 150,00 EUR, Tag der Zuwendung: 14.12.2024\nWir sind nach dem Freistellungsbescheid bzw. nach der Anlage zum "
             "Körperschaftsteuerbescheid des Finanzamtes Musterstadt vom 12.05.2022 für den letzten Veranlagungszeitraum 2021 von der Körperschaftsteuer befreit.\nMusterstadt, 20.01.2025")
        self.assertEqual(seen("spende.pdf", t)[:2], ([2024], "donations"))

    def test_nothing_is_guessed(self):
        self.assertEqual(seen("IMG_1.jpg", ""), ([], "other", False))
        self.assertFalse(seen("2022/a.pdf", "Rechnung vom 03.11.2025")[2])              # folder and paper disagree


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.top = Path(t.name).resolve()
        p = mock.patch.object(store, "ROOT", self.top / "home")
        p.start()
        self.addCleanup(p.stop)
        self.dir = self.top / "papers"
        self.dir.mkdir()

    def put(self, rel, data):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())

    def tree(self):
        return {f.relative_to(self.dir).as_posix(): f.read_bytes() for f in self.dir.rglob("*") if f.is_file()}


class Saving(Base):
    def test_a_file_that_is_being_read_can_be_saved(self):
        """Windows refuses to replace a file while the page or a virus scanner has it open."""
        store.write_json("x", "a", {"n": 0})
        done, real, tries = threading.Event(), os.replace, []

        def look():
            while not done.is_set():
                self.assertIn("n", store.read_json("x", "a"))

        def busy(a, b):
            tries.append(a)
            if len(tries) < 3:
                raise PermissionError(13, "Access is denied")
            real(a, b)
        t = threading.Thread(target=look)
        t.start()
        try:
            for n in range(40):
                store.write_json("x", "a", {"n": n})
            with mock.patch("os.replace", busy):
                store.write_json("x", "a", {"n": 99})
        finally:
            done.set()
            t.join()
        self.assertEqual((store.read_json("x", "a"), len(tries)), ({"n": 99}, 3))


class Moving(Base):
    def fill(self):
        self.put("scan1.pdf", papers.pdf(*WAGE.format(y=2024).split("\n")))
        self.put("alt/scan1.pdf", papers.pdf(*WAGE.format(y=2023).split("\n")))
        self.put("Kopie von scan1.pdf", papers.pdf(*WAGE.format(y=2024).split("\n")))
        self.put("Bücher.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        self.put("2024/1_wages/Lohn.txt", WAGE.format(y=2024) + " Zweitjob")
        self.put("nichts.txt", "Hallo")

    def test_a_file_that_cannot_be_opened_says_why(self):
        shut = papers.pdf(WAGE.format(y=2023)).replace(b"/Root 1 0 R", b"/Root 1 0 R/Encrypt<</Filter/Standard/V 1/R 2/O<%s>/U<%s>/P -4>>/ID[<00><00>]" % (b"00" * 32, b"00" * 32))
        self.put("lohn.pdf", shut)
        for _ in range(2):
            f = sorter.scan(self.dir)["files"]["lohn.pdf"]
            self.assertEqual((f["years"], f["sure"], f["why"]), ([], False, "PDF is password-protected. Save a copy without the password."))
        sorter.assign(x := sorter.scan(self.dir), "lohn.pdf", [2023], "wages", "You chose this", "you")
        sorter.save(x)
        self.assertEqual(sorter.scan(self.dir)["files"]["lohn.pdf"]["years"], [2023])                # what a person chose stays

    def test_move_and_undo(self):
        self.fill()
        before = self.tree()
        x = sorter.scan(self.dir)
        r = sorter.apply(x)
        self.assertEqual(r, {"moved": 4, "failed": []})
        after = self.tree()
        self.assertEqual(sorted(after.values()), sorted(before.values()))                # nothing lost, nothing changed
        self.assertEqual(set(after), {"2024/1_wages/scan1.pdf", "2023/1_wages/scan1.pdf", "duplicates/Kopie von scan1.pdf", "2025/8_work-and-study/Bücher.txt", "2024/1_wages/Lohn.txt", "nichts.txt"})
        self.assertEqual(sorter.plan(sorter.scan(self.dir)), [])                          # a sorted folder stays as it is
        self.assertEqual(sorter.undo(sorter.load(x["id"]))["failed"], [])
        self.assertEqual(self.tree(), before)
        self.assertFalse((self.dir / "2023").exists())

    def test_undo_can_be_tried_again(self):
        self.fill()
        before = self.tree()
        x = sorter.scan(self.dir)
        sorter.apply(x)
        self.put("Bücher.txt", "in the way")
        x = sorter.load(x["id"])
        self.assertEqual([f["file"] for f in sorter.undo(x)["failed"]], ["2025/8_work-and-study/Bücher.txt"])
        (self.dir / "Bücher.txt").unlink()
        self.assertEqual(sorter.undo(sorter.load(x["id"])), {"moved": 1, "failed": []})
        self.assertEqual(self.tree(), before)

    def test_never_over_an_existing_file(self):
        self.put("a.txt", WAGE.format(y=2024))
        self.put("2024/1_wages/a.txt", WAGE.format(y=2024) + " anderer Text")
        sorter.apply(sorter.scan(self.dir))
        self.assertEqual(set(self.tree()), {"2024/1_wages/a.txt", "2024/1_wages/a (2).txt"})

    def test_a_file_changed_in_the_meantime_is_not_moved(self):
        self.put("a.txt", WAGE.format(y=2024))
        x = sorter.scan(self.dir)
        self.put("a.txt", "something else")
        self.assertEqual(sorter.apply(x)["moved"], 0)
        self.assertEqual(set(self.tree()), {"a.txt"})

    def test_it_stays_inside_the_folder(self):
        self.put("a.txt", "x")
        with self.assertRaises(ValueError):
            sorter.move(self.dir, "a.txt", "../a.txt")
        self.assertTrue((self.dir / "a.txt").exists())


def answer(path, rel, runtime, model):
    """What the AI would say about the made-up papers."""
    f = lambda cat, amount, date, **k: {"cat": cat, "amount": amount, "date": date, "currency": "EUR", "confidence": "high", "in_text": True, "page": 1, **k}
    t = documents.text_of(path)
    y = next(y for y in (2023, 2024, 2025) if str(y) in t)
    facts = [f("transfer_unclear", 300.0, f"{a}-03-03", vendor="Anna") for a in (2024, 2025)] if rel.endswith(".csv") else [f("wage_gross", 50000.0, f"{y}-12-31", person_name="Max Beispiel")] if "Lohnsteuer" in t else [f("work_equipment", 49.9, f"{y}-11-03")]
    return {"facts": facts, "years": [2024, 2025] if rel.endswith(".csv") else [y], "group": "other", "doc_type": "x", "summary": "", "pages": 1, "note": "", "scan": False, "kind": "text"}


class ManyYears(Base):
    def setUp(self):
        super().setUp()
        ready = mock.patch.object(runtimes, "available", return_value=[{"id": "claude", "ready": True, "models": ["sonnet", "opus"], "note": ""}])
        ai = mock.patch.object(extract, "document", side_effect=answer)
        ready.start()
        self.ai = ai.start()
        self.addCleanup(ready.stop)
        self.addCleanup(ai.stop)

    def wait(self, v):
        for _ in range(3000):
            if not v["job"]["running"]:
                self.assertFalse(v["job"]["error"])
                return v
            time.sleep(0.02)
            v = server.a_folder({"id": v["id"]})
        self.fail("still busy")

    def facts(self, v, year):
        c = server.a_case({"id": v["id"], "year": year})["case"]
        return sorted((f["cat"], f["amount"], f["date"][:4]) for f in c["facts"])

    def test_every_amount_lands_in_its_year(self):
        self.put("w24.txt", WAGE.format(y=2024))
        self.put("w23.txt", WAGE.format(y=2023))
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        self.put("bank.csv", "Datum;Empfänger;Verwendungszweck;Betrag\n2024-03-03;Anna;Danke;-300,00\n2025-03-03;Anna;Danke;-300,00\n")
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        self.assertEqual({y["year"]: y["files"] for y in v["years"]}, {2025: 2, 2024: 2, 2023: 1})
        v = self.wait(server.a_read({"id": v["id"], "years": [2024, 2025], "runtime": "claude", "model": "sonnet"}))
        self.assertEqual(self.ai.call_count, 3)                                           # 2023 was not ticked, the bank list is read once
        self.assertEqual(self.facts(v, 2024), [("transfer_unclear", "300.00", "2024"), ("wage_gross", "50000.00", "2024")])
        self.assertEqual(self.facts(v, 2025), [("transfer_unclear", "300.00", "2025"), ("work_equipment", "49.90", "2025")])
        # accept an amount, move the files: the amount stays accepted and follows its paper
        c = server.a_case({"id": v["id"], "year": 2024})["case"]
        w = next(f for f in c["facts"] if f["cat"] == "wage_gross")
        server.a_fact({"id": c["id"], "fact": {"id": w["id"], "status": "ok", "person": "A"}})
        server.a_sort({"id": v["id"]})
        w = next(f for f in server.a_case({"id": v["id"], "year": 2024})["case"]["facts"] if f["cat"] == "wage_gross")
        self.assertEqual((w["status"], w["doc"]), ("ok", "2024/1_wages/w24.txt"))
        # the third year later: only its own paper is read
        self.wait(server.a_read({"id": v["id"], "years": [2023], "runtime": "claude", "model": "sonnet"}))
        self.assertEqual(self.ai.call_count, 4)
        self.assertEqual(self.facts(v, 2023), [("wage_gross", "50000.00", "2023")])

    def test_a_person_can_put_a_paper_into_another_year(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        v = server.a_assign({"id": v["id"], "files": ["b.txt"], "years": [2024], "group": "work"})
        self.assertEqual([y["year"] for y in v["years"] if y["files"]], [2024])
        self.put("neu/c.txt", (self.dir / "b.txt").read_bytes())
        (self.dir / "b.txt").unlink()                                                     # renamed outside the app: the decision stays
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        self.assertEqual(v["files"][0]["years"], [2024])

    def open_and_read(self, *years):
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        return self.wait(server.a_read({"id": v["id"], "years": list(years), "runtime": "claude", "model": "sonnet"}))

    def of(self, v, year):
        return server.a_case({"id": v["id"], "year": year})["case"]["facts"]

    def test_decisions_survive_a_trip_to_another_year(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.open_and_read(2024, 2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        server.a_fact({"id": c["id"], "fact": {"id": c["facts"][0]["id"], "amount": "39.90", "vendor": "Verlag"}})
        server.a_fact({"id": c["id"], "fact": {"id": c["facts"][0]["id"], "status": "ok"}})
        move = lambda y: server.a_assign({"id": v["id"], "files": ["b.txt"], "years": [y], "group": "work"})
        move(2024)
        self.assertEqual(self.of(v, 2025), [])
        there = self.of(v, 2024)
        self.assertEqual([(f["amount"], f["vendor"], f["status"], "changed" in f["flags"]) for f in there], [("39.90", "Verlag", "new", True)])     # the correction goes along, but is asked again
        move(2025)
        self.assertEqual([(f["amount"], f["status"]) for f in self.of(v, 2025)], [("39.90", "ok")])
        self.assertEqual(self.of(v, 2024), [])

    def test_a_look_that_was_stopped_or_failed_changes_no_decision(self):
        for n in "ab":
            self.put(f"{n}.txt", f"Rechnung vom 03.11.2025\nBuch {n}")
        v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        for f in c["facts"]:
            server.a_fact({"id": c["id"], "fact": {"id": f["id"], "status": "ok"}})
        server.a_assign({"id": v["id"], "files": ["a.txt"], "years": [2025], "group": "donations"})
        def after(**k):
            sorter.scan(self.dir, **k)
            server.sync(sorter.load(v["id"]))
            self.assertEqual(sorted((f["doc"], f["status"]) for f in self.of(v, 2025)), [("a.txt", "ok"), ("b.txt", "ok")])
            self.assertEqual({r: f["group"] for r, f in sorter.load(v["id"])["files"].items()}["a.txt"], "donations")
        after(stop=lambda: True)
        with mock.patch.object(documents, "sha", side_effect=OSError("in use")):
            after()

    def test_a_correction_without_accepting_it_is_kept_too(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        server.a_fact({"id": c["id"], "fact": {"id": c["facts"][0]["id"], "amount": "39.90"}})
        c = store.load(c["id"])
        c["docs"]["b.txt"]["by"] = "another reader"
        store.save(c)
        self.wait(server.a_open({"folder": str(self.dir)}))
        self.assertEqual([f["amount"] for f in self.of(v, 2025)], ["39.90"])

    def decide(self, v, year, n=0, **k):
        c = server.a_case({"id": v["id"], "year": year})["case"]
        server.a_fact({"id": c["id"], "fact": {"id": sorted(c["facts"], key=lambda f: f["doc"])[n]["id"], **k}})

    def short(self, v, year):
        return [(f["doc"], f["amount"], f["status"], "changed" in f["flags"]) for f in sorted(self.of(v, year), key=lambda f: f["doc"])]

    def book(self, name, amount, more=""):
        self.put(name, f"Rechnung vom 03.11.2025\nBuch {amount},00 EUR{more}")

    def by_text(self):
        """The made-up AI reads the amount that is printed."""
        return mock.patch.object(extract, "document", side_effect=lambda p, *a: {**answer(p, *a), "facts": [{"cat": "work_equipment", "amount": float(p.read_text("utf8").split("Buch ")[1][:2]), "date": "2025-11-03", "currency": "EUR", "in_text": True}]})

    def test_a_paper_that_was_saved_again_keeps_its_year_and_amounts(self):
        self.book("a.txt", 10)
        self.book("b.txt", 20)
        with self.by_text():
            v = self.open_and_read(2024, 2025)
            v = server.a_assign({"id": v["id"], "files": ["a.txt", "b.txt"], "years": [2024], "group": "work"})
            for n in (0, 1):
                self.decide(v, 2024, n, status="ok")
            self.book("a.txt", 10, "\nBezahlt")                                    # the same bill with a note
            self.book("b.txt", 25)                                                 # really another amount
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            self.assertEqual([(f["years"], f["sure"], f["why"]) for f in v["files"]], [([2024], False, sorter.CHANGED)] * 2)
            self.assertEqual([y["read"] for y in v["years"] if y["year"] == 2024], [0])
            v = self.wait(server.a_read({"id": v["id"], "years": [2024, 2025], "runtime": "claude", "model": "sonnet"}))
        self.assertEqual(self.short(v, 2024), [("a.txt", "10.00", "ok", False), ("b.txt", "25.00", "new", True), ("b.txt", "20.00", "new", True)])
        self.assertEqual(self.of(v, 2025), [])

    def test_a_paper_that_is_missing_for_a_while(self):
        """A stick that was pulled out, a cloud folder that is not there yet."""
        for n, name in enumerate("abc", 1):
            self.book(f"{name}.txt", n * 10)
        with self.by_text():
            v = self.open_and_read(2025)
            self.decide(v, 2025, 0, status="ok", amount="9", vendor="Verlag")
            self.decide(v, 2025, 1, status="no")
            self.decide(v, 2025, 2, amount="29")
            before = self.of(v, 2025)
            (self.dir / "b.txt").rename(self.top / "b.txt")
            (self.dir / "a.txt").rename(self.top / "a.txt")
            (self.dir / "c.txt").rename(self.top / "c.txt")
            self.wait(server.a_open({"folder": str(self.dir)}))
            self.assertEqual(self.short(v, 2025), [("a.txt", "9.00", "new", True), ("b.txt", "20.00", "no", False), ("c.txt", "29.00", "new", True)])
            for name in "abc":
                (self.top / f"{name}.txt").rename(self.dir / f"{name}.txt")
            self.wait(server.a_open({"folder": str(self.dir)}))
            by = lambda fs: sorted(fs, key=lambda f: f["doc"])
            self.assertEqual(by(self.of(v, 2025)), by(before))

    def test_the_newest_decision_travels_with_the_paper(self):
        self.book("b.txt", 40)
        with self.by_text():
            v = self.open_and_read(2024, 2025)
            move = lambda y: server.a_assign({"id": v["id"], "files": ["b.txt"], "years": [y], "group": "work"})
            self.decide(v, 2025, status="ok")
            move(2024)
            self.decide(v, 2024, amount="30", status="ok")
            move(2025)
            self.assertEqual(self.short(v, 2025), [("b.txt", "30.00", "new", True)])            # not the old one, and asked again
            move(2024)
            self.assertEqual(self.short(v, 2024), [("b.txt", "30.00", "ok", False)])

    def test_another_model_reads_a_paper_differently(self):
        self.book("b.txt", 40)
        with self.by_text():
            v = self.open_and_read(2025)
            self.decide(v, 2025, status="ok")
        other = lambda p, *a: {**answer(p, *a), "facts": [{"cat": "work_travel", "amount": 41.0, "date": "2025-11-03", "currency": "EUR", "in_text": True}]}
        with mock.patch.object(extract, "document", side_effect=other):
            v = self.wait(server.a_read({"id": v["id"], "years": [2025], "runtime": "claude", "model": "opus"}))
        self.assertEqual(self.short(v, 2025), [("b.txt", "41.00", "new", True), ("b.txt", "40.00", "ok", False)])
        x = server.a_case({"id": v["id"], "year": 2025})["case"]
        self.assertEqual([f["amount"] for f in server.usable(x["facts"], False)], ["40.00"])                    # never both without asking

    def test_one_payment_counts_in_one_year(self):
        self.put("bill.txt", "Rechnung vom 18.12.2024\nBuch")
        self.put("bank.csv", "Datum;Empfänger;Verwendungszweck;Betrag\n2025-01-08;Verlag;Rechnung;-60,00\n2025-03-03;Verlag;Buch;-60,00\n")
        f = lambda date: {"cat": "work_equipment", "amount": 60.0, "date": date, "currency": "EUR", "in_text": True}
        def read(p, *a):
            bank = p.suffix == ".csv"
            return {**answer(p, *a), "years": [2025 if bank else 2024], "kind": "bank_statement" if bank else "invoice_or_receipt", "facts": [f("2025-01-08"), f("2025-03-03")] if bank else [f("2024-12-18")]}
        flags = lambda y: [f["flags"] for f in self.of(v, y)]
        with mock.patch.object(extract, "document", side_effect=read):
            v = self.open_and_read(2024, 2025)
            self.assertEqual((flags(2024), flags(2025)), ([["other_year"]], [[], []]))            # paid in January: the bank line counts
            self.decide(v, 2024, status="ok")                                                    # the person wants it in 2024 all the same
            self.assertEqual((flags(2024), flags(2025)), ([[]], [["other_year"], []]))

    def test_an_amount_leaves_when_its_paper_gets_a_second_year(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nBuch 40,00")
        two = lambda p, *a: {**answer(p, *a), "facts": [{"cat": "work_equipment", "amount": 40.0, "date": "2024-11-03", "currency": "EUR", "in_text": True}]}
        with mock.patch.object(extract, "document", side_effect=two):
            v = self.open_and_read(2024, 2025)
            self.decide(v, 2025, status="ok")
            v = server.a_assign({"id": v["id"], "files": ["b.txt"], "years": [2024, 2025], "group": "work"})
            self.assertEqual((self.short(v, 2024), self.short(v, 2025)), ([("b.txt", "40.00", "new", False)], [("b.txt", "40.00", "new", True)]))
            server.a_assign({"id": v["id"], "files": ["b.txt"], "years": [2025], "group": "work"})
            self.assertEqual((self.short(v, 2024), self.short(v, 2025)), ([], [("b.txt", "40.00", "ok", False)]))

    def test_scans_that_swap_their_names(self):
        for n, amount in ((1, "10,00"), (2, "20,00"), (3, "30,00")):
            self.put(f"scan{n}.txt", f"Rechnung vom 03.11.2025\nBuch {amount} EUR")
        with mock.patch.object(extract, "document", side_effect=lambda p, *a: {**answer(p, *a), "facts": [{"cat": "work_equipment", "amount": float(p.read_text().split("Buch ")[1][:2]), "date": "2025-11-03", "currency": "EUR", "in_text": True}]}):
            v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        for f in c["facts"]:
            server.a_fact({"id": c["id"], "fact": {"id": f["id"], "status": "ok", "note": f"seen {f['amount']}"}})
        (self.dir / "scan1.txt").unlink()                                       # the first one is deleted, the others move up
        (self.dir / "scan2.txt").rename(self.dir / "scan1.txt")
        (self.dir / "scan3.txt").rename(self.dir / "scan2.txt")
        self.wait(server.a_open({"folder": str(self.dir)}))
        got = sorted((f["doc"], f["amount"], f["status"], f["note"]) for f in self.of(v, 2025))
        self.assertEqual(got, [("scan1.txt", "20.00", "ok", "seen 20.00"), ("scan1.txt (removed)", "10.00", "new", "seen 10.00"), ("scan2.txt", "30.00", "ok", "seen 30.00")])

    def test_the_ai_finds_a_second_year_in_a_paper(self):
        self.put("a.txt", "Kontoauszug 2024\nJahresbeitrag 31.12.2024")
        two = {"facts": [{"cat": "donation", "amount": a, "date": d, "currency": "EUR", "in_text": True} for a, d in ((5.0, "2024-12-31"), (7.0, "2025-01-02"))], "years": [2024, 2025], "group": "donations", "doc_type": "x", "summary": "", "pages": 1, "note": "", "scan": False, "kind": "bank_statement"}
        with mock.patch.object(extract, "document", return_value=two):
            v = self.open_and_read(2024, 2025)
        self.assertEqual([[f["amount"] for f in self.of(v, y)] for y in (2024, 2025)], [["5.00"], ["7.00"]])

    def test_a_choice_holds_for_every_copy(self):
        for n in ("a.txt", "b.txt"):
            self.put(n, "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        self.assertEqual([f["years"] for f in server.a_assign({"id": v["id"], "files": ["a.txt"], "years": [2024]})["files"]], [[2024], [2024]])

    def test_a_folder_that_was_moved_keeps_its_answers(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        server.a_profile({"id": c["id"], "profile": {"status": "single"}})
        server.a_fact({"id": c["id"], "fact": {"id": c["facts"][0]["id"], "status": "ok"}})
        old, new = str(self.dir), self.top / "Steuer neu"
        with self.assertRaises(ValueError):
            server.a_moved({"old": old, "folder": str(self.top)})                 # still there
        self.dir.rename(new)
        self.assertEqual([(r["there"], r["years"]) for r in store.recent()], [(False, [2025])])
        v = self.wait(server.a_moved({"old": old, "folder": str(new)}))
        self.assertEqual([(r["there"], r["folder"]) for r in store.recent()], [(True, str(new))])
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        self.assertEqual((c["profile"]["status"], [f["status"] for f in c["facts"]]), ("single", ["ok"]))

    def test_a_moved_folder_that_was_opened_first(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.open_and_read(2025)
        self.decide(v, 2025, status="ok")
        old, new, wrong = str(self.dir), self.top / "neu", self.top / "falsch"
        self.dir.rename(new)
        wrong.mkdir()
        (wrong / "x.txt").write_text("something else")
        with self.assertRaisesRegex(ValueError, "None of your papers"):
            server.a_moved({"old": old, "folder": str(wrong)})
        x = sorter.load(v["id"])
        sorter.save({**x, "files": {**x["files"], "c.txt": {"sha": "c"}, "d.txt": {"sha": "d"}}})
        (wrong / "b.txt").write_text("another paper with a common name")
        with self.assertRaisesRegex(ValueError, "None of your papers"):
            server.a_moved({"old": old, "folder": str(wrong)})
        sorter.save(x)
        w = self.wait(server.a_open({"folder": str(new)}))                          # opened as if it were new, nothing entered
        server.a_case({"id": w["id"], "year": 2025})
        v = self.wait(server.a_moved({"old": old, "folder": str(new)}))
        self.assertEqual([f["status"] for f in self.of(v, 2025)], ["ok"])
        third = self.top / "drei"
        new.rename(third)
        w = self.wait(server.a_open({"folder": str(third)}))
        c = server.a_case({"id": w["id"], "year": 2025})["case"]
        server.a_profile({"id": c["id"], "rev": c["rev"], "profile": {"status": "single"}})
        with self.assertRaisesRegex(ValueError, "already answers"):                 # now something was entered there
            server.a_moved({"old": str(new), "folder": str(third)})

    # papers whose lines say what the made-up AI reads: category|amount|day|kind
    def lines(self, name, *rows, note=""):
        self.put(name, "\n".join([*(f"Rechnung vom {d[8:]}.{d[5:7]}.{d[:4]}" for _, _, d, *_ in rows), *("L|" + "|".join(map(str, (*r, "invoice_or_receipt")[:4])) for r in rows), note]))

    def by_lines(self, later=0):
        """later: another AI, which names a day some days later (the day a bill is due)."""
        def read(p, rel, runtime, model):
            rows = [x.split("|")[1:] for x in p.read_text("utf8").splitlines() if x.startswith("L|")]
            day = lambda d: (dt.date.fromisoformat(d) + dt.timedelta(days=later if model == "opus" else 0)).isoformat()
            return {**answer(p, rel, runtime, model), "facts": [{"cat": c, "amount": float(a), "date": day(d), "currency": "EUR", "in_text": True} for c, a, d, _ in rows], "years": sorted({int(d[:4]) for _, _, d, _ in rows}), "kind": rows[0][3]}
        return mock.patch.object(extract, "document", side_effect=read)

    def again(self, v, *years, model="sonnet"):
        return self.wait(server.a_read({"id": v["id"], "years": list(years), "runtime": "claude", "model": model}))

    def to(self, v, name, *years):
        return server.a_assign({"id": v["id"], "files": [name], "years": list(years), "group": "work"})

    def rows(self, v, year):
        return sorted((f["amount"], f["date"], f["status"], *f["flags"]) for f in self.of(v, year))

    def test_a_failed_reading_in_between_changes_no_decision(self):
        fails = mock.patch.object(extract, "document", side_effect=RuntimeError("usage limit"))
        for fail in (False, True):
            self.lines("a.txt", ("work_equipment", 20, "2025-11-03"), note=f"{fail}")
            self.lines("b.txt", ("work_travel", 400, "2025-11-03"), note=f"{fail}")
            with self.by_lines():
                v = self.open_and_read(2025)
                self.decide(v, 2025, 0, status="ok")
                self.decide(v, 2025, 1, amount="40", status="ok")
                self.lines("a.txt", ("work_equipment", 25, "2025-11-03"), note=f"{fail}")
                v = self.to(self.wait(server.a_open({"folder": str(self.dir)})), "b.txt", 2024)
                if fail:
                    with fails:
                        self.again(v, 2024, 2025, model="opus")
                self.again(v, 2024, 2025, model="opus")
            self.assertEqual(self.rows(v, 2025), [("20.00", "2025-11-03", "new", "changed"), ("25.00", "2025-11-03", "new", "changed")], fail)
            self.assertEqual(self.rows(v, 2024), [("40.00", "2025-11-03", "new", "changed", "year")], fail)
            for c in store.cases(str(self.dir)):
                store.forget("cases", c["id"])
            store.forget("folders", v["id"])

    def test_a_paper_put_into_another_year_after_another_ai_failed(self):
        self.lines("a.txt", ("work_equipment", 45, "2024-11-09"), ("work_equipment", 45, "2025-03-05"))
        with self.by_lines():
            v = self.open_and_read(2024, 2025)
            with mock.patch.object(extract, "document", side_effect=RuntimeError("usage limit")):
                self.again(v, 2025, model="opus")
            v = self.to(v, "a.txt", 2024)
            self.assertEqual(self.rows(v, 2024), [("45.00", "2024-11-09", "new"), ("45.00", "2025-03-05", "new", "year")])
            self.assertEqual({y["year"]: y.get("read") for y in v["years"]}[2024], 1)
            for p in (store.ROOT / "read").iterdir():                   # as after an update that reads better: nobody has read it yet
                p.unlink()
            v = self.to(v, "a.txt", 2024, 2025)
            self.assertEqual({y["year"]: y.get("read") for y in v["years"]}, {2024: 0, 2025: 0})

    def test_a_paper_that_comes_back_a_second_time(self):
        self.lines("a.txt", ("work_equipment", 11, "2025-01-05"), ("work_equipment", 18, "2024-06-06"))
        self.lines("b.txt", ("work_equipment", 40, "2025-11-03"))
        with self.by_lines():
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            self.to(v, "a.txt", 2024)
            v = self.again(v, 2024, 2025)
            pick = lambda y, amount: next(f["id"] for f in self.of(v, y) if f["amount"] == amount)
            say = lambda y, amount, status: server.a_fact({"id": server.a_case({"id": v["id"], "year": y})["case"]["id"], "fact": {"id": pick(y, amount), "status": status}})
            say(2024, "11.00", "ok")
            self.to(v, "a.txt", 2025)
            say(2025, "11.00", "ok")
            self.to(v, "a.txt", 2024, 2025)
            self.assertEqual([r[2] for r in self.rows(v, 2024) if r[0] == "11.00"], ["new"])
            self.assertTrue({"changed", "year", "other_year"} <= {x for r in self.rows(v, 2024) for x in r})                  # accepted in 2025, where it belongs
            self.assertEqual([r[2:] for r in self.rows(v, 2025) if r[0] == "11.00"], [("ok",)])
            say(2025, "40.00", "ok")
            self.to(v, "b.txt", 2024)
            say(2024, "40.00", "no")
            self.to(v, "b.txt", 2025)
            self.assertEqual([r[2:] for r in self.rows(v, 2025) if r[0] == "40.00"], [("new", "changed")])                    # the two decisions disagree
            self.to(v, "b.txt", 2024, 2025)
            self.assertEqual([r for r in self.rows(v, 2024) if r[0] == "40.00" and r[2] != "no"], [])                         # a question ends with the paper

    def test_a_decision_stays_on_its_own_payment(self):
        same = [("support", 300, f"{d}-03", "bank_statement") for d in ("2024-12", "2025-01", "2025-02")]
        self.lines("bank.txt", *same)
        with self.by_lines(later=9):
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            self.to(v, "bank.txt", 2025)
            v = self.again(v, 2024, 2025)
            c = server.a_case({"id": v["id"], "year": 2025})["case"]
            server.a_fact({"id": c["id"], "fact": {"id": next(f["id"] for f in c["facts"] if f["date"] == "2024-12-03"), "status": "no"}})
            self.to(v, "bank.txt", 2024, 2025)
            self.assertEqual((self.rows(v, 2024), self.rows(v, 2025)), ([("300.00", "2024-12-03", "new")], [("300.00", "2024-12-03", "no", "year"), ("300.00", "2025-01-03", "new"), ("300.00", "2025-02-03", "new")]))
            c = server.a_case({"id": v["id"], "year": 2025})["case"]
            server.a_fact({"id": c["id"], "fact": {"id": next(f["id"] for f in c["facts"] if f["date"] == "2025-02-03"), "status": "ok"}})
            self.again(v, 2025, model="opus")                                                                                 # names the day it is due, 9 days later
            self.assertEqual([r[1:3] for r in self.rows(v, 2025) if r[2] != "no"], [("2025-01-12", "new"), ("2025-02-03", "ok")])

    def test_the_mark_for_another_year_follows_the_day(self):
        self.lines("a.txt", ("work_equipment", 40, "2024-11-03"))
        with self.by_lines():
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            v = self.again(self.to(v, "a.txt", 2025), 2024, 2025)
            self.assertEqual(self.rows(v, 2025), [("40.00", "2024-11-03", "new", "year")])
            self.decide(v, 2025, date="2025-11-03")                                                                           # the AI misread it
            self.assertEqual(self.rows(v, 2025), [("40.00", "2025-11-03", "new")])

    def test_the_year_chosen_for_a_paper_that_was_missing(self):
        self.lines("a.txt", ("work_equipment", 40, "2025-01-03"))
        with self.by_lines():
            v = self.to(self.wait(server.a_open({"folder": str(self.dir)})), "a.txt", 2024)
            v = self.again(v, 2024, 2025)
            self.decide(v, 2024, status="ok")
            (self.dir / "a.txt").rename(self.top / "a.txt")
            self.wait(server.a_open({"folder": str(self.dir)}))
            (self.top / "a.txt").rename(self.dir / "a.txt")
            v = self.wait(server.a_open({"folder": str(self.dir)}))
        self.assertEqual((v["files"][0]["years"], self.rows(v, 2024), self.rows(v, 2025)), ([2024], [("40.00", "2025-01-03", "ok", "year")], []))

    def test_a_suggestion_waits_for_a_paper_that_is_missing(self):
        """Corrected in 2024, put into 2025, saved again, and then away for a while."""
        self.lines("a.txt", ("work_equipment", 40, "2025-06-02"))
        with self.by_lines():
            v = self.to(self.wait(server.a_open({"folder": str(self.dir)})), "a.txt", 2024)
            v = self.again(v, 2024, 2025)
            self.decide(v, 2024, amount="30")
            self.to(v, "a.txt", 2025)
            self.lines("a.txt", ("work_equipment", 40, "2025-06-02"), note="paid")
            self.wait(server.a_open({"folder": str(self.dir)}))
            self.again(v, 2025)
            here = [("30.00", "2025-06-02", "new", "changed")]
            self.assertEqual(self.rows(v, 2025), here)
            (self.dir / "a.txt").rename(self.top / "a.txt")
            self.wait(server.a_open({"folder": str(self.dir)}))
            self.assertEqual(self.rows(v, 2025), [])
            (self.top / "a.txt").rename(self.dir / "a.txt")
            self.wait(server.a_open({"folder": str(self.dir)}))
            self.assertEqual(self.rows(v, 2025), here)

    def test_a_paper_saved_again_while_it_is_in_another_year(self):
        """Left out in 2025, put into 2024, saved again there, and then back."""
        for years in ([2025], [2024, 2025]):
            self.lines("a.txt", ("work_equipment", 40, "2025-06-02"), note=f"first {years}")
            with self.by_lines():
                v = self.again(self.to(self.wait(server.a_open({"folder": str(self.dir)})), "a.txt", 2025), 2025)
                self.decide(v, 2025, status="no")
                self.again(self.to(v, "a.txt", 2024), 2024)
                self.lines("a.txt", ("work_equipment", 40, "2025-06-02"), note=f"again {years}")
                self.wait(server.a_open({"folder": str(self.dir)}))
                self.again(self.to(v, "a.txt", *years), 2024, 2025)
                self.assertEqual(self.rows(v, 2025), [("40.00", "2025-06-02", "new", "changed")], years)
                self.assertEqual(self.rows(v, 2024), [], years)
            for c in store.cases(str(self.dir)):
                store.forget("cases", c["id"])
            store.forget("folders", v["id"])

    def test_a_paper_saved_again_and_put_into_another_year(self):
        self.lines("a.txt", ("work_equipment", 40, "2025-01-03"))
        with self.by_lines():
            v = self.again(self.to(self.wait(server.a_open({"folder": str(self.dir)})), "a.txt", 2024), 2024)
            self.decide(v, 2024, status="no")
            self.lines("a.txt", ("work_equipment", 40, "2025-01-03"), note="signed")
            self.wait(server.a_open({"folder": str(self.dir)}))
            self.again(self.to(v, "a.txt", 2025), 2024, 2025)                                                                 # before it was read again
            self.assertEqual(self.rows(v, 2025), [("40.00", "2025-01-03", "new", "changed")])

    def test_another_ai_names_a_day_in_the_next_year(self):
        """The day it was booked, or the day it counts from. What was decided is asked in the other year."""
        for k, first in (({"status": "ok"}, ("40.00", "2024-12-30", "ok")), ({"status": "no"}, ("40.00", "2024-12-30", "no"))):
            self.lines("bank.txt", ("donation", 40, "2024-12-30", "bank_statement"), ("donation", 7, "2025-06-03", "bank_statement"), note=str(k))
            with self.by_lines(later=5):
                v = self.again(self.wait(server.a_open({"folder": str(self.dir)})), 2024, 2025)
                self.decide(v, 2024, **k)
                self.again(v, 2024, 2025, model="opus")
            self.assertEqual(self.rows(v, 2024), [first])
            self.assertEqual([(r[0], r[2], "changed" in r[3:]) for r in self.rows(v, 2025)], [("40.00", "new", True), ("7.00", "new", False)])
            for c in store.cases(str(self.dir)):
                store.forget("cases", c["id"])
            store.forget("folders", v["id"])

    def test_one_paper_of_two_years_has_one_reader(self):
        self.lines("bank.txt", ("donation", 40, "2024-12-30", "bank_statement"), ("donation", 7, "2025-06-03", "bank_statement"))
        with self.by_lines(later=5):
            v = self.again(self.wait(server.a_open({"folder": str(self.dir)})), 2024)
            self.again(v, 2025, model="opus")
        self.assertEqual([[r[0] for r in self.rows(v, y)] for y in (2024, 2025)], [[], ["40.00", "7.00"]])

    def test_the_ai_and_the_look_disagree_about_the_year(self):
        self.put("a.txt", "Rechnung vom 03.11.2024")
        with mock.patch.object(extract, "document", side_effect=lambda *a: {**answer(*a), "facts": [], "years": [2025]}):
            v = self.open_and_read(2024)
            for _ in range(2):
                self.assertEqual((v["files"][0]["sure"], "Please check" in v["files"][0]["why"]), (False, True))
                v = self.wait(server.a_open({"folder": str(self.dir)}))

    def test_papers_are_read_again_when_the_reader_got_better(self):
        self.book("a.txt", 10)
        with mock.patch.object(extract, "document", side_effect=lambda *a: {**answer(*a), "facts": []}), mock.patch.object(extract, "VERSION", "0"):
            v = self.open_and_read(2025)
            self.assertEqual(self.of(v, 2025), [])
        with self.by_text():
            v = self.open_and_read(2025)
        self.assertEqual(self.short(v, 2025), [("a.txt", "10.00", "new", False)])

    def test_an_answer_that_cannot_be_calculated_is_not_kept(self):
        self.book("a.txt", 10)
        with self.by_text():
            v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        with mock.patch.object(server.engine, "assess", side_effect=ArithmeticError):
            with self.assertRaises(ArithmeticError):
                server.a_profile({"id": c["id"], "rev": c.get("rev"), "profile": {**c["profile"], "status": "single"}})
        self.assertNotEqual(store.load(c["id"])["profile"].get("status"), "single")

    def test_the_folder_page_and_the_page_of_a_year_agree(self):
        for y in (2024, 2025):
            self.lines(f"w{y}.txt", ("wage_gross", 50000, f"{y}-12-31", "annual_wage_statement"), ("wage_tax", 9000, f"{y}-12-31", "annual_wage_statement"))
        self.lines("bill.txt", ("work_equipment", 3000, "2024-12-18"))
        with self.by_lines():
            v = self.open_and_read(2024)
            self.lines("bank.txt", ("work_equipment", 3000, "2025-01-08", "bank_statement"))
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            v = self.again(v, 2025)
            page = lambda: {y["year"]: y["refund"] for y in server.folder_view(v["id"])["years"]}
            first = page()
            self.assertEqual(first, {y: server.a_case({"id": v["id"], "year": y})["draft"]["refund"] for y in (2024, 2025)})
            self.decide(v, 2025, 0, status="no")                                    # not the bank line: then the bill of December counts
            self.assertNotEqual(page(), first)
            self.assertEqual(page(), {y: server.a_case({"id": v["id"], "year": y})["draft"]["refund"] for y in (2024, 2025)})

    def test_a_new_paper_under_an_old_name_belongs_to_another_year(self):
        self.lines("a.txt", ("work_equipment", 20, "2024-11-03"))
        with self.by_lines():
            v = self.open_and_read(2024, 2025)
            self.decide(v, 2024, status="ok")
            self.lines("a.txt", ("work_equipment", 30, "2025-11-03"))
            v = self.wait(server.a_open({"folder": str(self.dir)}))
            v = self.again(v, 2024, 2025)
        self.assertEqual(([r[2:] for r in self.rows(v, 2024)], [r[:2] for r in self.rows(v, 2025)]), ([("new", "changed")], [("30.00", "2025-11-03")]))

    def test_an_older_window_never_overwrites_newer_answers(self):
        v = self.wait(server.a_open({"folder": str(self.dir)}))
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        first = server.a_profile({"id": c["id"], "rev": c["rev"], "profile": {"status": "single", "state": "BE"}})
        late = server.a_profile({"id": c["id"], "rev": c["rev"], "profile": {"status": "married"}})
        self.assertEqual((late["newer"], late["case"]["profile"]), (True, {"status": "single", "state": "BE"}))
        again = server.a_profile({"id": c["id"], "rev": first["case"]["rev"], "profile": {"status": "married"}})
        self.assertEqual((again.get("newer"), store.load(c["id"])["profile"]), (None, {"status": "married"}))

    def test_amounts_as_people_type_them(self):
        got = lambda a: server.clean({"cat": "donation", "amount": a, "status": "ok", "date": "2025-01-01"}, {}, {"donation"})["amount"]
        for a, want in {"12.000": "12000.00", "1.234": "1234.00", "1,234": "1234.00", "1.234,56": "1234.56", "1,234.56": "1234.56", "12,5": "12.50", "12.50": "12.50",
                        "1 234,5 €": "1234.50", "1'234.50": "1234.50", "1.234.567": "1234567.00", "0,12": "0.12", "1000": "1000.00"}.items():
            self.assertEqual(got(a), want, a)
        for bad in ("", "0", "-5", "abc"):
            with self.assertRaises(ValueError, msg=bad):
                got(bad)
        with self.assertRaisesRegex(ValueError, "whole date"):
            server.clean({"cat": "donation", "amount": "1", "status": "ok", "date": "0002-06-30"}, {}, {"donation"})

    def test_the_second_look_sends_no_names(self):
        self.put("b.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        v = self.open_and_read(2025)
        c = server.a_case({"id": v["id"], "year": 2025})["case"]
        job = {"employer": "Geheim GmbH", "km": 5}
        server.a_profile({"id": c["id"], "profile": {"status": "married", "A": {"name": "Maxi Geheim", "work": "employed", "jobs": [job]}, "B": {"name": "Evi Geheim"}, "has_children": "yes",
                                                     "children": [{"id": "k", "name": "Lia Geheim", "study_place": "Geheim"}], "homes": [{"id": "h", "label": "Geheimweg 3", "use": "let"}], "support": [{"id": "s", "name": "Oma Geheim"}]}})
        sent = []
        with mock.patch.object(extract, "review", side_effect=lambda rt, m, x: sent.append(str(x)) or {"questions": [], "ideas": []}):
            server.a_review({"id": c["id"]})
        self.assertNotIn("geheim", sent[0].lower())
        for name in ("Maxi", "Evi", "Lia", "Oma"):
            self.assertNotIn(name, sent[0])


class Server(Base):
    """The page and other programs on this computer."""
    def setUp(self):
        super().setUp()
        self.s = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.base = f"http://127.0.0.1:{self.s.server_port}"

    def call(self, path, body=None, **head):
        q = urllib.request.Request(self.base + path, body, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in head.items()}})
        try:
            with runtimes.LOCAL.open(q, timeout=10) as a:
                return a.status, a.read(), a.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), e.headers

    def test_nothing_without_the_key(self):
        self.assertEqual(self.call("/api/ping", b"{}")[0], 403)
        self.assertEqual(self.call("/api/ping", b"{}", X_Key="wrong")[0], 403)
        self.assertEqual(self.call("/api/ping", b"{}", Cookie=f"sm{self.s.server_port}={server.KEY}")[0], 403)
        self.assertEqual(self.call("/export.csv?id=abc")[0], 403)
        self.assertEqual(self.call("/export.csv?id=abc&key=" + server.KEY)[0], 400)        # allowed, but no such case
        self.assertEqual(self.call("/api/ping", b"{}", X_Key=server.KEY)[0], 200)
        self.assertEqual(self.call("/api/ping", b"{}", X_Key=server.KEY, Origin="http://127.0.0.1:1")[0], 403)
        self.assertEqual(self.call("/", None, Host="example.org")[0], 403)
        code, body, head = self.call("/")
        self.assertEqual((code, head["Set-Cookie"]), (200, None))                             # a cookie would reach every port of this computer
        self.assertNotIn(server.KEY.encode(), body)

    def test_the_app_leaves_only_when_no_page_was_open(self):
        naps, last = [], [5, 5, 9, 9, 9, 9, 9]
        with mock.patch.object(server, "SERVER", {"last": 5}) as S, mock.patch.object(server.time, "sleep", side_effect=lambda s: (naps.append(s), S.update(last=last[len(naps) - 1]))):
            gone = mock.Mock()
            server.idle(gone, 1)
        self.assertEqual((len(naps), gone.shutdown.call_count), (5, 1))                       # a page was open at the third look

    def test_quit_waits_for_a_look_at_the_tax_rules(self):
        with mock.patch.dict(server.update.JOBS, {2027: {"running": True}}):
            self.assertEqual(self.call("/api/quit", b"{}", X_Key=server.KEY)[0], 400)

    def test_an_old_copy_makes_room_after_an_update(self):
        store.write_json(".", "running", {"port": self.s.server_port, "key": server.KEY})
        self.assertEqual(server.already(), f"{self.base}/#{server.KEY}")
        with mock.patch.object(server, "SERVER", {"server": self.s}), mock.patch.object(server, "a_ping", None):
            busy = mock.patch.dict(server.JOBS, {"x": {"running": True}})
            old = mock.patch.dict(server.ACTIONS, {"ping": lambda b: {"steuermappe": True}})
            with old, busy:
                self.assertEqual(server.already(), f"{self.base}/?key={server.KEY}")         # it is reading papers. Version 1.0.0 had the key there
            with old, mock.patch.object(self.s, "shutdown", side_effect=lambda f=self.s.shutdown: (f(), self.s.server_close())):
                self.assertIsNone(server.already())


if __name__ == "__main__":
    unittest.main()
