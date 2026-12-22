import tempfile, unittest
from pathlib import Path
from unittest import mock
from steuermappe import documents as D, extract as X
from . import papers


class Reading(unittest.TestCase):
    def test_amount_formats(self):
        a = D.amounts("Brutto 54.321,00 Steuer 8.765,43 US 1,234.56 rund 300 Spalte 12.345 67 CH 1'200.50")
        for c in (5432100, 876543, 123456, 30000, 1234567, 120050):
            self.assertIn(c, a)
        self.assertNotIn(99999, a)

    def test_nothing_is_skipped_silently_and_links_are_not_followed(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "sub").mkdir()
            (t / "sub/a.txt").write_text("x")
            (t / "b.zip").write_text("x")
            (t / "empty.pdf").write_text("")
            try:
                (t / "l.txt").symlink_to(t / "sub/a.txt")
            except OSError:                                          # Windows without the right to make links
                (t / "l.txt").write_text("")
            ok, sk = D.listing(t)
            self.assertEqual(ok, ["sub/a.txt"])
            self.assertEqual({s["file"] for s in sk}, {"b.zip", "empty.pdf", "l.txt"})

    def test_a_short_pdf_keeps_its_text(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "a.pdf").write_bytes(papers.pdf("Rechnung", "1.840,50 EUR"))
            for seen in ("", "x", "1.840,50 EUR Rechnung"):                 # OCR missing, useless or as good
                with mock.patch.object(D, "ocr", return_value=seen):
                    r = D.read(Path(t) / "a.pdf", t)
                self.assertIn("1.840,50", r["text"])
                self.assertEqual(r["images"], ["page-01.png"])
            with mock.patch.object(D, "ocr", return_value="a long page that only a scan has, with 77,10 EUR and much more"):
                self.assertIn("77,10", D.read(Path(t) / "a.pdf", t)["text"])

    def test_person_matching_never_guesses(self):
        pr = {"status": "married", "A": {"name": "Max Muster"}, "B": {"name": "Eva Muster"}, "children": [{"name": "Lia"}]}
        self.assertEqual(X.who("Frau Eva Muster", pr), "B")
        self.assertEqual(X.who("Muster", pr), "")
        self.assertEqual(X.who("Max und Eva Muster", pr), "")

    def test_flags(self):
        r = {"facts": [{"cat": "wage_gross", "amount": 5.0, "date": "2024-12-31", "currency": "INR", "confidence": "low", "in_text": False}]}
        f = X.to_facts(r, "a.pdf", "f" * 64, 2025, {"status": "married"})[0]
        self.assertEqual(set(f["flags"]), {"amount", "year", "currency", "unsure", "person"})

    def test_family_entered_after_the_scan(self):
        r = {"facts": [{"cat": "wage_gross", "amount": 5.0, "date": "2025-12-31", "currency": "EUR", "person_name": "Eva Muster", "in_text": True},
                       {"cat": "support", "amount": 9.0, "date": "2025-02-01", "currency": "EUR", "vendor": "Anna Muster", "in_text": True}]}
        f = X.to_facts(r, "a.pdf", "f" * 64, 2025, {})
        self.assertEqual(f[0]["person"], "A")
        pr = {"status": "married", "A": {"name": "Max"}, "B": {"name": "Eva"}, "support": [{"id": "s1", "name": "Anna Muster"}]}
        X.rematch(f, pr)
        self.assertEqual((f[0]["person"], f[1]["ref"]), ("B", "s1"))
        f[0].update(person="A", person_set=True)
        X.rematch(f, pr)
        self.assertEqual(f[0]["person"], "A")

    def test_certificate_total_is_split_in_code(self):
        mk = lambda c, a: {"cat": c, "amount": a, "date": "", "currency": "EUR", "in_text": True}
        f = X.to_facts({"facts": [mk("cap_total", 1480.0), mk("cap_stock_gain", 600.0)]}, "a", "f" * 64, 2025, {})
        self.assertEqual([(x["cat"], x["amount"], x["flags"]) for x in f], [("cap_income", "880.00", []), ("cap_stock_gain", "600.00", [])])


if __name__ == "__main__":
    unittest.main()
