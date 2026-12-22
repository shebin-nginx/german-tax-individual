"""The rule files that come with the app, and the updater. The AI is replaced: it answers right, wrong or invents things."""
import copy, datetime as dt, re, tempfile, types, unittest
from pathlib import Path
from unittest import mock
from steuermappe import lawtext as L, rulebook as R, runtimes, store, update as U
from steuermappe.spec import NAME, PROVISIONS, S


class Files(unittest.TestCase):
    def test_every_year_is_there(self):
        self.assertTrue(set(range(2018, 2028)) <= {int(p.stem) for p in R.BUILTIN.glob("20??.json")})

    def test_every_amount_has_a_name_for_people(self):
        self.assertEqual(set(NAME), set(S))
        self.assertLessEqual(max(map(len, NAME.values())), 64)

    def test_every_amount_names_its_source(self):
        for y in range(2018, 2028):
            r = R.check(__import__("json").loads((R.BUILTIN / f"{y}.json").read_text("utf8")))
            for k, e in r["values"].items():
                with self.subTest(year=y, key=k):
                    self.assertRegex(e["u"], r"^https://(web\.archive\.org/web/\d{14}/https?://)?www\.(gesetze-im-internet|recht\.bund)\.de/")
                    self.assertIn(e["s"], ("read", "unchanged", "table", "computed", "none"))
                    kind = S[k][1]
                    if float(e["v"]) if kind in ("eur", "pct", "int") else not kind.startswith("cohort") and e["v"]:
                        self.assertTrue(e.get("q"))
                    if e["s"] in ("read", "unchanged") and kind in ("eur", "pct", "int") and float(e["v"]):
                        self.assertTrue(L.has_number(e["v"], e["q"]), e["q"])

    def test_quotes_of_this_year_are_in_the_kept_text(self):
        r, book = R.raw(2026), L.kept(2026)
        for k, e in r["values"].items():
            if e.get("q") and e["s"] != "computed":
                law, par, _ = PROVISIONS[S[k][0]]
                self.assertTrue(L.has_quote(e["q"], book["laws"][law]["pars"][par]), k)

    def test_final_only_when_the_year_is_over_and_nothing_is_under_way(self):
        r = copy.deepcopy(R.raw(2025))
        self.assertTrue(R.Rules(r).final)
        self.assertFalse(R.Rules(r | {"checked": "2025-12-01"}).final)
        self.assertFalse(R.Rules(r | {"pending": [{"title": "x", "status": "law"}]}).final)

    def test_a_broken_file_is_never_used(self):
        r = copy.deepcopy(R.raw(2025))
        for k, v in (("saver", 99), ("cap_rate", 25), ("kindergeld", [0, 0, 0, 0])):
            bad = copy.deepcopy(r)
            bad["values"][k]["v"] = v
            with self.assertRaises(ValueError, msg=k):
                R.check(bad)


BOOK = L.kept(2026)
DAY = "2026-12-22"


class Day(dt.date):
    @classmethod
    def today(cls):
        return cls.fromisoformat(DAY)


def later(**changed):
    """The official text of a later day, with some paragraphs reworded."""
    b = copy.deepcopy(BOOK)
    for par, (old, new) in changed.items():
        p = b["laws"]["EStG"]["pars"]
        assert old in p[par.strip("p")], par
        p[par.strip("p")] = p[par.strip("p")].replace(old, new)
    return b


class Update(unittest.TestCase):
    """What the updater does with the answers of an AI, for 2027 on the text of 2026."""
    said, news, changes = {}, (), ()

    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        self.asked = []
        for p in (mock.patch.object(store, "ROOT", Path(self.t.name)), mock.patch.object(U, "dt", types.SimpleNamespace(date=Day)),
                  mock.patch.object(runtimes, "ask", self.ask), mock.patch.object(runtimes, "search", lambda *a, **k: {"bills": list(self.news)}),
                  mock.patch.object(L, "pension_cap", side_effect=L.NoText("not published yet"))):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, rt, model, system, prompt, schema, **k):
        if system == U.SORT:
            return {"changes": [c(model) if callable(c) else c for c in self.changes]}
        out = []
        for k in re.findall(r"(?m)^- (\w+): ", prompt.split("Requested keys:")[1].split("<law_text")[0]):
            self.asked.append(k)
            e = R.raw(2026)["values"][k]
            v, q = self.said.get((k, model)) or self.said.get(k) or (e["v"], e.get("q") or "")
            out.append({"key": k, "value": __import__("json").dumps(v), "quote": q})
        return {"values": out}

    def find(self, book, year=2027):
        with mock.patch.object(L, "today", lambda: book):
            return U.find(year, "claude", "sonnet")

    def test_unchanged_sentences_need_no_ai(self):
        r, bad, _ = self.find(later())
        self.assertEqual(U.differences(R.raw(2027), r), [])
        self.assertNotIn("employee_lump", self.asked)
        self.assertEqual(r["values"]["employee_lump"]["s"], "unchanged")
        self.assertEqual(r["values"]["pension_cap"], R.raw(2027)["values"]["pension_cap"])          # proven before, not weakened now

    def test_a_changed_amount_is_read_and_proven(self):
        book = later(p9a=("1 230 Euro", "1 430 Euro"))
        self.said = {"employee_lump": (1430, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro")}
        r, bad, _ = self.find(book)
        self.assertEqual((r["values"]["employee_lump"]["v"], r["values"]["employee_lump"]["s"]), (1430, "read"))
        self.assertEqual([d["key"] for d in U.differences(R.raw(2027), r)], ["employee_lump"])

    def refused(self, why):
        r, bad, _ = self.find(later(p9a=("1 230 Euro", "1 430 Euro")))
        e = r["values"]["employee_lump"]
        self.assertEqual((float(e["v"]), e["s"]), (1230.0, "unproven"))
        self.assertIn(why, bad["employee_lump"])

    def test_two_readings_that_disagree(self):
        self.said = {("employee_lump", "sonnet"): (1430, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro"), ("employee_lump", "opus"): (1340, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro")}
        self.refused("disagree")

    def test_an_invented_quote(self):
        self.said = {"employee_lump": (1500, "ein Arbeitnehmer-Pauschbetrag von 1 500 Euro")}
        self.refused("not in the law text")

    def test_a_number_that_is_not_in_its_sentence(self):
        self.said = {"employee_lump": (1500, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro")}
        self.refused("not in the quoted sentence")

    def relief(self, model="", **k):
        rule = {"kind": "special", "pct": 0.5, "cap": 600, "per": "person", "label": "Bicycle (Fahrrad)", "question": "Did you buy one?", "hint": "invoice", "form": ""} | k
        return {"id": "p10", "title": "Bicycle", "what": "Half of the price, at most 600 EUR", "law": "§ 10(1) no. 99", "quote": "50 Prozent der Aufwendungen für ein Fahrrad, höchstens 600 Euro", "effect": "new_relief", "rule": rule}

    def new_text(self):
        return later(p10=("(2b)", "99. 50 Prozent der Aufwendungen für ein Fahrrad, höchstens 600 Euro;\n(2b)"))

    def test_a_new_relief_is_added(self):
        self.changes = [self.relief()]
        r, _, _ = self.find(self.new_text())
        self.assertEqual([(x["label"], x["cap"], x["on"]) for x in r["extra"]], [("Bicycle (Fahrrad)", 600, True)])
        self.assertEqual(r["not_covered"][0]["title"], "New private pension saving")                  # what the app shipped with stays listed

    def test_a_relief_two_readings_describe_differently_is_only_listed(self):
        self.changes = [lambda model: self.relief(cap=600 if model == "sonnet" else 6000)]
        r, _, _ = self.find(self.new_text())
        self.assertEqual(r["extra"], [])

    def test_a_passed_law_stays_listed_until_the_text_has_it(self):
        self.news = [{"title": "Some bill", "status": "cabinet", "what": "x", "url": "https://www.bundestag.de/x"}, {"title": "Bad", "status": "", "what": "", "url": "javascript:alert(1)"}]
        r, _, _ = self.find(later(), 2026)
        self.assertEqual([x["title"][:21] for x in r["pending"]], ["Annual Tax Act 2026 (", "Some bill"])
        self.assertFalse(R.Rules(r | {"checked": "2027-02-01"}).final)
        book = later()
        book["laws"]["EStG"]["signed"] = "2026-12-28"
        r, _, _ = self.find(book, 2026)
        self.assertEqual([x["title"] for x in r["pending"]], ["Some bill"])
        self.assertTrue(R.Rules(r | {"checked": "2027-02-01"}).final)

    def test_a_past_year_without_a_kept_text_is_refused(self):
        with self.assertRaisesRegex(ValueError, "only today's law"):
            self.find(later(), 2024)

    def test_saved_and_undone(self):
        self.said = {"employee_lump": (1430, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro")}
        with mock.patch.object(L, "today", lambda: later(p9a=("1 230 Euro", "1 430 Euro"))):
            job = U.run(2027, "claude", "sonnet")
        self.assertEqual(job["error"], "")
        self.assertEqual(R.get(2027)["employee_lump"], 1430)
        self.assertIsNotNone(L.kept(2027))
        R.undo(2027)
        self.assertEqual(R.get(2027)["employee_lump"], 1230)


class Notes(unittest.TestCase):
    def test_date_of_the_newest_law(self):
        self.assertEqual(L.signed("Stand zuletzt geändert durch Art. 3 G v. 8.12.2026 I Nr. 371; Hinweis Änderung durch Art. 2 G v.22.12.2026 I Nr. 400"), "2026-12-22")
        self.assertEqual(L.signed("Stand neu gefasst"), "")


if __name__ == "__main__":
    unittest.main()
