import email.message, tempfile, unittest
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

    def test_euros_and_cents_without_a_gap(self):
        a = D.amounts("3. Bruttoarbeitslohn 41.23456\n5. Einbehaltener Solidaritätszuschlag 7654\n17. Fahrten 12300 18. Pauschal")
        for c in (4123456, 7654, 12300):
            self.assertIn(c, a)
        self.assertNotIn(7654, D.amounts("Rechnung 7654 Betrag 12,00"))

    def test_an_exchange_rate_is_no_wage_statement(self):
        self.assertNotIn(1250, D.amounts("Gesendet: 1250 EUR, 1 EUR = 1.08235 USD"))
        self.assertIn(12300, D.amounts("Lohnsteuerbescheinigung\n12300 1.08235"))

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

    def test_typed_pages_are_text_and_scanned_pages_are_pictures(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "short.pdf").write_bytes(papers.pdf("Rechnung", "1.840,50 EUR"))
            (t / "mixed.pdf").write_bytes(papers.pages(["Lohnsteuerbescheinigung 2025", "Bruttoarbeitslohn 50.000,00"], None, ["Seite drei"], None))
            with mock.patch.object(D, "ocr", side_effect=lambda w, imgs: " ".join(imgs) + " 77,10"):
                r = D.read(t / "short.pdf", t)
                self.assertEqual((r["images"], "1.840,50" in r["text"]), ([], True))           # little text is not a scan
                r = D.read(t / "mixed.pdf", t)
            self.assertEqual((r["images"], r["pages"]), (["page-02.png", "page-04.png"], 4))
            for word in ("50.000,00", "Seite drei"):
                self.assertIn(word, r["typed"])
            self.assertIn("77,10", r["text"])
            self.assertNotIn("77,10", r["typed"])

    def test_a_page_that_lies_on_its_side(self):
        lines = ["Lohnsteuerbescheinigung 2025", "3. Bruttoarbeitslohn 50.000,00", "4. Lohnsteuer 8.123,45"]
        with tempfile.TemporaryDirectory() as t:
            for turn in (0, 90, 180, 270):
                p = Path(t) / f"{turn}.pdf"
                p.write_bytes(papers.pages(lines, turn=turn))
                self.assertEqual([" ".join(x.split()) for x in D.text_of(p).splitlines() if x.strip()], lines, turn)
                p.write_bytes(papers.pages(lines, turn=turn).replace(b"/Rotate %d" % turn, b"/Rotate %d" % ((turn + 90) % 360)))       # shown on its side: the letters decide
                self.assertEqual([" ".join(x.split()) for x in D.text_of(p).splitlines() if x.strip()], lines, turn)

    def rows(self, data):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.pdf"
            p.write_bytes(data)
            return [" ".join(x.split()) for x in D.text_of(p).splitlines() if x.strip()]

    def test_small_print_along_the_edge_does_not_turn_the_page(self):
        edge = b"BT /F1 7 Tf 0 1 -1 0 30 60 Tm (" + b"Beispiel GmbH, Musterstrasse 1, 12345 Musterstadt - Telefon 0000 000000 - " * 2 + b") Tj ET"
        self.assertEqual(self.rows(papers.pages(["Gesamt 1.059,10", "Lohnkosten 480,00"], also=edge))[-2:], ["Gesamt 1.059,10", "Lohnkosten 480,00"])

    def test_letters_with_a_negative_size_stand_upright(self):
        self.assertEqual(self.rows(papers.pages([], also=b"BT /F1 -11 Tf -1 0 0 -1 40 700 Tm (Fachbuch 49,90 EUR) Tj ET")), ["Fachbuch 49,90 EUR"])

    def test_a_scan_that_lies_a_little_askew(self):
        rows = [[f"{n}.", "Zeile", "des", "Formulars", "fuer", f"{n}.234,5{n}"] for n in range(1, 9)]
        for slope in (-.02, 0, .02):                                                     # a little more than one degree. The scanner program puts every word where it stands
            words = b"".join(b"BT /F1 11 Tf 1 0 0 1 %d %g Tm (%s) Tj ET " % (x, 700 - 18 * n + slope * x, w.encode()) for n, r in enumerate(rows) for x, w in zip((60, 80, 120, 150, 215, 460), r))
            self.assertEqual(self.rows(papers.pages(None, also=words)), [" ".join(r) for r in rows], slope)

    def test_what_was_typed_into_a_form_is_read(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "form.pdf"
            p.write_bytes(papers.form("1.234,56"))
            before = p.read_bytes()
            got = D.read(p, t)
            self.assertIn("1.234,56", next(x for x in got["typed"].splitlines() if "Betrag" in x))
            self.assertIn("Bezahlt am 05.11.2025", got["typed"])
            self.assertEqual((got["images"], p.read_bytes()), ([], before))

    def test_dates_and_amounts_of_a_spreadsheet(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.xlsx"
            papers.sheet(p, [["Tag", "Was", "Betrag"], [45964, "Buch", 49.9], [45965.5, "Stift", 300], [45966, "Rest", 0.30000000000000004], [45967, "Kurs", 1.23456]], dates=[0])
            self.assertEqual(D.text_of(p).splitlines()[1:], ["Tag | Was | Betrag", "2025-11-03 | Buch | 49.90", "2025-11-04 | Stift | 300", "2025-11-05 | Rest | 0.30", "2025-11-06 | Kurs | 1.23456"])
            self.assertIn(4990, D.amounts(D.text_of(p)))

    def test_a_mail_names_what_was_not_read(self):
        m = email.message.EmailMessage()
        m["Subject"], m["From"], m["Date"] = "Ihre Rechnung für März", "shop@example.org", "Mon, 03 Nov 2025 10:00:00 +0100"
        m.set_content("Guten Tag,\nBetrag: 49,90 €")
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.eml"
            p.write_bytes(m.as_bytes())
            self.assertEqual(D.read(p, t)["note"], "")
            m.add_alternative("<p>Betrag: <b>49,90 €</b></p>", subtype="html")
            m.add_attachment(papers.pdf("Rechnung"), maintype="application", subtype="pdf", filename="Rechnung Müller.pdf")
            p.write_bytes(m.as_bytes())
            got = D.read(p, t)
            for word in ("Ihre Rechnung für März", "03 Nov 2025", "Betrag: 49,90 €"):
                self.assertIn(word, got["typed"])
            self.assertNotIn("Content-Transfer", got["typed"])
            self.assertIn("Not read: the attachment Rechnung Müller.pdf. Save it as a file in the folder", got["note"])
            p.write_bytes(b"no mail at all\xff")
            self.assertIn("no mail at all", D.text_of(p))

    def test_the_part_of_a_mail_with_the_invoice(self):
        from email.mime.application import MIMEApplication as File
        from email.mime.multipart import MIMEMultipart as Parts
        from email.mime.text import MIMEText as Text
        shown, bill, full = "<p>Betrag: 49,90 EUR</p>", lambda: File(papers.pdf("Rechnung"), "pdf", name="bill.pdf"), Text("Betrag: 49,90 EUR")
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.eml"

            def read(m):
                p.write_bytes(m.as_bytes())
                r = D.read(p, t)
                return "49,90" in r["typed"], "bill.pdf" in r["note"]
            self.assertEqual(read(Parts("alternative", None, [Text("  \n"), Text(shown, "html")])), (True, False))
            self.assertEqual(read(Parts("alternative", None, [Text("Ihr Programm zeigt kein HTML."), Text(shown, "html")])), (True, False))
            self.assertEqual(read(Parts("alternative", None, [full, Text("<img src=x>© 2025", "html")])), (True, False))
            self.assertEqual(read(Parts("mixed", None, [full, Text("<p>Unsere Anschrift: Musterstr. 12345678</p>", "html")])), (True, False))
            self.assertEqual(read(Parts("mixed", None, [Text("<p>Hallo</p>", "html"), bill(), Text(shown, "html")])), (True, True))
            self.assertEqual(read(Parts("alternative", None, [Text("Siehe Anhang"), Parts("mixed", None, [Text(shown, "html"), bill()])])), (True, True))         # like Apple Mail
            self.assertEqual(read(bill()), (False, True))
            m = email.message.EmailMessage()
            m["Subject"], m["Date"] = "Ihre Rechnung", "Mon, 03 Nov 2025 10:00:00 +0100"
            m.set_content("Betrag: 49,90 EUR")
            forward = email.message.EmailMessage()
            forward.set_content("Siehe unten")
            forward.add_attachment(m)
            self.assertEqual(read(forward), (True, False))
            self.assertIn("03 Nov 2025", D.text_of(p))
            packed = Parts("mixed", None, [Text("Siehe unten")])                          # a program that packs the attached mail like a file
            packed.attach(File(m.as_bytes(), "octet-stream"))
            packed.get_payload()[1].replace_header("Content-Type", "message/rfc822")
            self.assertEqual(read(packed), (True, False))
            p.write_bytes(Parts("alternative", None, [full, Text("BEGIN:VCALENDAR", "calendar")]).as_bytes())
            self.assertEqual(D.read(p, t)["note"], "")                                    # nothing to save there

    def test_pictures_with_more_shades_or_without_a_background(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            row = (3000).to_bytes(2, "little") * 20 + (60000).to_bytes(2, "little") * 20
            Image.frombytes("I;16", (40, 20), row * 20).save(t / "deep.tiff")
            clear = Image.new("RGBA", (40, 20), (0, 0, 0, 0))
            clear.paste((0, 0, 0, 255), (0, 0, 20, 20))
            clear.save(t / "clear.png")
            for name in ("deep.tiff", "clear.png"):
                (im,), _ = D.picture(t / name, t)
                with Image.open(t / im) as p:
                    left, right = p.convert("L").getpixel((5, 10)), p.convert("L").getpixel((35, 10))
                self.assertTrue(left < 40 and right > 215, (name, left, right))

    def test_the_ai_gets_the_text_and_the_pictures(self):
        asked = []

        def ask(rt, model, system, prompt, schema, w, images=(), *a):
            asked.append((prompt, list(images)))
            return {"kind": "other", "facts": [], "years": [2025], "group": "wages"}
        with tempfile.TemporaryDirectory() as t, mock.patch.object(D, "ocr", return_value=""), mock.patch.object(X.runtimes, "ask", side_effect=ask):
            p = Path(t) / "mixed.pdf"
            p.write_bytes(papers.pages(["Lohnsteuerbescheinigung 2025", "Bruttoarbeitslohn 50.000,00"], None))
            X.document(p, "mixed.pdf", "claude", "sonnet")
            X.sort_one(p, "mixed.pdf", "claude", "sonnet")
            for prompt, images in asked:
                self.assertIn("50.000,00", prompt)
                self.assertEqual(images, ["page-02.png"])
            note = X.document(p, "mixed.pdf", "ollama", "x")["note"]                      # a local model sees no pictures: say so
            self.assertEqual(asked[-1][1], [])
            self.assertIn("scanned pages were not read", note)

    def test_a_mail_or_web_page_without_its_code(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.html"
            p.write_text("<html><style>p{x}</style><script>var a='9,99'</script><p>Rechnung vom<br>03.11.2025</p><td>49,90&nbsp;&euro;</td>" + "<" * 200000, "utf8")
            got = D.text_of(p)
            self.assertIn("03.11.2025", got)
            self.assertIn("49,90\u00a0€", got)
            self.assertNotIn("9,99", got)

    def test_person_matching_never_guesses(self):
        pr = {"status": "married", "A": {"name": "Max Muster"}, "B": {"name": "Eva Muster"}, "children": [{"name": "Lia"}]}
        self.assertEqual(X.who("Frau Eva Muster", pr), "B")
        self.assertEqual(X.who("Muster", pr), "")
        self.assertEqual(X.who("Max und Eva Muster", pr), "")

    def test_flags(self):
        r = {"facts": [{"cat": "wage_gross", "amount": 5.0, "date": "2024-12-31", "currency": "INR", "confidence": "low", "in_text": False}]}
        f = X.to_facts(r, "a.pdf", "f" * 64, 2025, {"status": "married"})[0]
        self.assertEqual(set(f["flags"]), {"amount", "year", "currency", "unsure", "person"})

    def test_a_paper_of_several_years(self):
        fact = lambda d: {"cat": "donation", "amount": 5.0, "date": d, "currency": "EUR", "in_text": True}
        r = {"facts": [fact("2024-02-01"), fact("2025-02-01"), fact("2026-01-05"), fact("")]}
        got = {y: [(f["date"], f["flags"]) for f in X.to_facts(r, "a.pdf", "f" * 64, y, {}, [2024, 2025])] for y in (2024, 2025)}
        self.assertEqual(got[2024], [("2024-02-01", []), ("", ["which_year"])])
        self.assertEqual(got[2025], [("2025-02-01", []), ("2026-01-05", ["year"]), ("", ["which_year"])])        # nothing is lost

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
