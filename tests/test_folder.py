"""One folder with papers of many years: sorting, moving, undoing, reading. No AI: its answers are made up here."""
import shutil, tempfile, time, unittest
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

    def test_a_birthday_is_not_a_tax_year(self):
        self.assertEqual(seen("x.pdf", "Patient geb. 01.02.2019\nRechnung vom 03.11.2025")[0], [2025])

    def test_a_bank_list_belongs_to_every_year_it_names(self):
        t = "Datum;Empfänger;Verwendungszweck;Betrag\n2024-02-03;A;Miete;-300,00\n2025-03-03;A;Miete;-300,00\n"
        self.assertEqual(seen("bank.csv", t, ".csv"), ([2024, 2025], "transfers", True))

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


class Moving(Base):
    def fill(self):
        self.put("scan1.pdf", papers.pdf(*WAGE.format(y=2024).split("\n")))
        self.put("alt/scan1.pdf", papers.pdf(*WAGE.format(y=2023).split("\n")))
        self.put("Kopie von scan1.pdf", papers.pdf(*WAGE.format(y=2024).split("\n")))
        self.put("Bücher.txt", "Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR")
        self.put("2024/1_wages/Lohn.txt", WAGE.format(y=2024) + " Zweitjob")
        self.put("nichts.txt", "Hallo")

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
        ready = mock.patch.object(runtimes, "available", return_value=[{"id": "claude", "ready": True, "models": ["sonnet"], "note": ""}])
        ai = mock.patch.object(extract, "document", side_effect=answer)
        ready.start()
        self.ai = ai.start()
        self.addCleanup(ready.stop)
        self.addCleanup(ai.stop)

    def wait(self, v):
        for _ in range(400):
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


if __name__ == "__main__":
    unittest.main()
