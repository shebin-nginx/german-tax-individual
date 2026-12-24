import itertools, json, re, shutil, subprocess, unittest
from pathlib import Path
from unittest import mock
from steuermappe import catalog, engine, gaps, guide, lang, rulebook, server, update

HOME = Path(__file__).resolve().parent.parent
TABLE = json.loads((HOME / "web" / "de.json").read_text("utf8"))
CODE = {p.name: p.read_text("utf8") for p in (HOME / "web").glob("*.js")}
german = mock.patch.object(lang, "now", lambda: "de")


def templates(s):
    """The texts written as T`...` in a page script, with {} for each value."""
    def template(i):
        out = ""
        while s[i] != "`":
            if s.startswith("${", i):
                i, out = code(i + 2) + 1, out + "{}"
            else:
                i, out = i + 1, out + s[i]
        return i, out

    def code(i):
        depth = 0
        while s[i] != "}" or depth:
            depth += (s[i] == "{") - (s[i] == "}")
            i = template(i + 1)[0] + 1 if s[i] == "`" else i + 1
        return i
    return {template(m.end())[1] for m in re.finditer(r"(?<!\w)T`", s)}


class Table(unittest.TestCase):
    def test_both_languages_have_the_same_values_and_numbers(self):
        digits = lambda t: sorted(re.findall(r"\d+", re.sub(r"\{\d?\}", "", t)))
        for en, de in [*TABLE["program"].items(), *TABLE["page"].items()]:
            self.assertTrue(de.strip(), en)
            self.assertEqual(en.count("{}"), len(re.findall(r"\{\d?\}", de)), en)
            if en not in ("1st / 2nd / 3rd / each further child", "Annual Tax Act 2026 (Jahressteuergesetz 2026)", "Income tax reform 2027 (Einkommensteuerreformgesetz 2027)"):
                self.assertEqual(digits(en), digits(de), en)

    def test_a_german_text_is_not_taken_for_an_english_one(self):
        """The page looks up what the program has put into German already: 'Kind' is a child there, not a kind of paper."""
        known = {**TABLE["program"], **TABLE["page"]}
        self.assertEqual({v: known[v] for v in known.values() if known.get(v, v) != v}, {})

    def test_a_text_with_values_finds_its_own_german(self):
        """Two texts can look alike, like 'maximum 5' and 'maximum 5 for 3 of 12 months'."""
        for en, de in TABLE["program"].items():
            v = [f"V{n}" for n in range(en.count("{}"))]
            n = itertools.count()
            want = re.sub(r"\{(\d?)\}", lambda m: v[int(m[1]) - 1 if m[1] else next(n)], de)
            self.assertEqual(lang.german(re.sub(r"\{\}", lambda m, i=iter(v): next(i), en)), want, en)

    def test_every_text_of_the_page_has_german(self):
        known = {**TABLE["program"], **TABLE["page"]}
        used = set().union(*map(templates, (CODE["app.js"], CODE["folder.js"])))
        used |= {t.replace('\\"', '"') for s in CODE.values() for t in re.findall(r'"([A-Z][a-z](?:[^"\\]|\\.)*)"', s)}
        self.assertGreater(len(used), 300)
        same = {"Content-Type", "Deutsch", "English", "Enter", "Mecklenburg-Vorpommern", "Schleswig-Holstein", "Steuermappe"}
        self.assertEqual([t for t in sorted(used - same) if re.search("[A-Za-z]{2}", t) and t not in known], [])

    def test_every_text_of_the_catalog_the_questions_and_the_rules_has_german(self):
        texts = {t for v in catalog.C.values() for t in (*v[:2], v[4]) if t} | set(update.NAME.values())
        for y in rulebook.years():
            r = rulebook.get(y)
            texts |= {x for t in gaps.topics(r) for x in (t[1], t[3])}
            raw = json.loads((HOME / "rules" / f"{y}.json").read_text("utf8"))
            texts |= {x[k] for part in ("changes", "not_covered", "pending") for x in raw.get(part) or [] for k in ("title", "what", "why") if x.get(k)}
            texts |= {v["n"] for v in raw["values"].values() if v.get("n")}
        self.assertGreater(len(texts), 200)
        same = {t for t in texts if lang.german(t) == t}
        self.assertEqual({t for t in same if re.search(r"\b(?:the|of|and|for|per|is|paid|only)\b", t)}, set())


class Words(unittest.TestCase):
    def test_numbers_days_and_paragraphs(self):
        for en, de in {"1234.50": "1234,50", "-12.00": "-12,00", "2025-07-02": "02.07.2025", "7": "7", "§ 9(1) no. 4a, 5a": "§ 9 Abs. 1 Nr. 4a, 5a", "§ 10(1) sentence 2 no. 5": "§ 10 Abs. 1 Satz 2 Nr. 5",
                       "§ 9(1) no. 6. 2025 is one part of 3600 EUR (Desk, bought 2025-07-02, 3 years of use)": "§ 9 Abs. 1 Nr. 6. 2025 ist ein Teil von 3600 EUR (Desk, gekauft 02.07.2025, 3 Nutzungsjahre)",
                       "  losses from shares": "  Verluste aus Aktien", "": "", " ": " "}.items():
            self.assertEqual(lang.german(en), de)

    def test_german_notes_of_the_ai_stay(self):
        for t in ("Gesamt: 3.840", "Einbehaltene Lohnsteuer (Zeile 4)", "Betreuungskosten Januar bis Dezember 2025, ohne Essensgeld; per Überweisung bezahlt", "Kita: 3.840; Essen 960,00 EUR", "Zeitraum 01.01.–31.12.2025."):
            self.assertEqual(lang.german(t), t)

    def test_names_and_files_stay(self):
        for t in ("Kim Muster", "Rent, May 2025.pdf", "Tickets/Income tax (old).pdf p.3; entered by hand"):
            self.assertIn(re.split(r" p\.", t)[0], lang.german(t))
        say = {"facts": [{"vendor": "Childcare", "doc": "Computer.pdf", "note": "Computer"}], "profile": {"note": "Computer"}, "groups": {"none": "Not for taxes"}, "group": "none"}
        with german:
            out = lang.say(say)
        self.assertEqual((out["facts"][0]["vendor"], out["facts"][0]["doc"], out["group"], out["profile"]), ("Childcare", "Computer.pdf", "none", {"note": "Computer"}))

    def test_in_english_nothing_changes(self):
        with mock.patch.object(lang, "now", lambda: "en"):
            x = {"title": "Income tax", "why": "1234.50", "error": "Folder not found"}
            self.assertEqual(lang.say(x), x)
            self.assertEqual((lang.tr("Income tax"), lang.please("note")), ("Income tax", ""))


class Choice(unittest.TestCase):
    def setUp(self):
        self.kept = {}
        for name, f in (("read_json", lambda fid, n: self.kept.get(n)), ("write_json", lambda fid, n, x: self.kept.update({n: x}))):
            p = mock.patch.object(lang.store, name, f)
            p.start()
            self.addCleanup(p.stop)

    def test_the_browser_gives_the_first_guess_and_the_person_decides(self):
        with mock.patch.object(server.runtimes, "available", lambda: []), mock.patch.object(server.store, "recent", lambda: []):
            self.assertEqual(server.a_start({})["lang"], "en")
            self.assertEqual(server.a_start({"lang": "de"})["lang"], "de")
            server.a_language({"lang": "en"})
            self.assertEqual(server.a_start({"lang": "de"})["lang"], "en")
        with self.assertRaises(ValueError):
            server.a_language({"lang": "fr"})
        self.assertEqual(lang.now(), "en")


class Sheet(unittest.TestCase):
    def sheet(self, code):
        pr = {"status": "single", "land": "HE", "A": {"name": "Kim Muster", "work": "employed", "jobs": [{"employer": "Muster AG", "km": 20, "days": 100}]}, "homes": [], "children": [], "answers": {}}
        base = {"person": "A", "currency": "EUR", "status": "ok", "flags": [], "date": "2025-06-30", "ref": "", "vendor": "", "page": 1}
        facts = [{**base, "id": str(n), "cat": c, "amount": a, "doc": d} for n, (c, a, d) in enumerate((("wage_gross", "52000.00", "Lohn.pdf"), ("wage_tax", "9500.00", "Lohn.pdf"), ("medical", "-12.50", "")))]
        with mock.patch.object(lang, "now", lambda: code):
            res = engine.assess(2025, pr, facts)
            rows = guide.rows(2025, pr, facts, res)
            return guide.to_csv(rows), guide.to_html(2025, rows, res, 2)

    def test_the_entry_sheet_is_in_the_chosen_language(self):
        csv, page = self.sheet("de")
        self.assertIn("Formular;Person;Feld;Wert;Nachweis;Hinweis", csv)
        self.assertIn("Kim Muster;Bruttoarbeitslohn;52000,00;Lohn.pdf S. 1;§ 19", csv)
        self.assertIn(";-12,50;von Hand eingetragen;", csv)
        self.assertIn("<html lang=de>", page)
        for t in ("Steuererklärung 2025: Eingabeblatt", "2 offene Posten sind hier nicht enthalten.", "Was einzutragen ist", "Zu versteuerndes Einkommen", "Geschätzte"):
            self.assertIn(t, page)
        text = re.sub(r"<style>.*?</style>|<[^>]*>", " ", page)
        self.assertEqual(re.findall(r"\b(?:the|of|and|for|is|with|tax|income)\b", text), [])
        self.assertIn("Gross wage;52000.00;Lohn.pdf p.1;", self.sheet("en")[0])


@unittest.skipUnless(shutil.which("node"), "needs node")
class Both(unittest.TestCase):
    def test_the_page_and_the_program_say_the_same(self):
        js = "const localStorage = { getItem: () => 'de' };\n" + CODE["lang.js"].replace('"use strict";', "") + f"\nwords = {json.dumps(TABLE['program'])};\nconst n = 7;\n" + \
            "console.log(JSON.stringify([tr('2025-07-02'), tr('Income tax'), T`Tax rules for ${2025}, checked on ${'2026-12-22'}.`, T`${n} papers in your folder have no tax year yet`, dec(0.3)]));"
        out = json.loads(subprocess.run(["node", "-"], input=js.encode("utf8"), capture_output=True, check=True, timeout=60).stdout)
        self.assertEqual(out, [*map(lang.german, ("2025-07-02", "Income tax", "Tax rules for 2025, checked on 2026-12-22.", "7 papers in your folder have no tax year yet")), "0,3"])


if __name__ == "__main__":
    unittest.main()
