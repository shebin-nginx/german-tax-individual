"""The rule files that come with the app, and the updater. The AI is replaced: it answers right, wrong or invents things."""
import copy, datetime as dt, re, tempfile, types, unittest
from pathlib import Path
from unittest import mock
from steuermappe import lawtext as L, rulebook as R, runtimes, store, update as U
from steuermappe.spec import NAME, PROVISIONS, S


class Files(unittest.TestCase):
    def setUp(self):                                     # only the files that come with the app, not updates saved on this computer
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = mock.patch.object(store, "ROOT", Path(t.name))
        p.start()
        self.addCleanup(p.stop)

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
        self.assertIn("passed", R.Rules(r | {"pending": [{"title": "x", "status": "law"}]}).open)
        r["values"]["saver"]["s"] = "unproven"
        self.assertIn("proven", R.Rules(r).open)

    def test_every_last_day_is_a_working_day(self):
        for y in range(2018, 2028):
            for k, d in R.raw(y)["dates"].items():
                self.assertEqual(R.workday(dt.date.fromisoformat(d)).isoformat(), d, (y, k))

    def test_time_to_look_again(self):
        r = copy.deepcopy(R.raw(2027))
        for day, early in (("2026-12-23", False), ("2027-01-02", True)):
            with mock.patch.object(R, "dt", types.SimpleNamespace(date=type("Day", (dt.date,), {"today": classmethod(lambda c, day=day: c.fromisoformat(day))}))):
                self.assertEqual(R.Rules(r).early, early)
                self.assertEqual(R.Rules(r | {"checked": "2027-01-02"}).early, False)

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
            got = [c(model) if callable(c) else c for c in self.changes]
            self.listed = prompt.split("Listed already")[1].split("\n")[0] if "Listed already" in prompt else ""
            return {"changes": [c for c in got if f'<change id="{c["id"]}"' in prompt]}
        out = []
        for k in re.findall(r"(?m)^- (\w+): ", prompt.split("Requested keys:")[1].split("<law_text")[0]):
            self.asked.append(k)
            e = R.raw(2026)["values"][k]
            v, q = self.said.get((k, model)) or self.said.get(k) or (e["v"], e.get("q") or "")
            out.append({"key": k, "value": __import__("json").dumps(v), "quote": q})
        return {"values": out}

    def find(self, book, year=2027, day=None, save=False):
        """day: when it is looked up. save: like a person who takes the rules over."""
        book = book | {"read": day or DAY}
        with mock.patch.object(L, "today", lambda: book), mock.patch.dict(globals(), DAY=day or DAY):
            if not save:
                return U.find(year, "claude", "sonnet")
            job = U.run(year, "claude", "sonnet")
            self.assertEqual(job["error"], "")
            return R.raw(year), job["open"], None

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
        book["laws"]["EStG"]["signed"] = "2026-12-28"                # another law was signed later: that proves nothing
        r, _, _ = self.find(book, 2026)
        self.assertEqual(r["pending"][0]["status"], "law")
        r, _, _ = self.find(self.passed(), 2026, "2027-02-01")
        self.assertEqual([(x["title"][:15], x["status"], x["what"][:9]) for x in r["pending"]], [("Annual Tax Act ", "open", "In force.")])
        self.assertTrue(R.Rules(r).final)

    def passed(self, **k):
        """The official text after the Annual Tax Act 2026 was published."""
        return later(p32=("einkommensteuerpflichtiges Kind können", "einkommensteuerpflichtiges Kind ohne Wohnsitz in einem Mitgliedstaat der Europäischen Union können"), **k)

    def test_a_past_year_is_final_only_with_a_text_read_after_its_end(self):
        early = self.passed()
        early["read"] = "2027-02-10"
        L.keep(2027, early)
        r, _, _ = self.find(self.passed(), 2027, "2028-01-15")
        self.assertTrue(R.Rules(r).final)                             # every sentence is still there in January
        book = self.passed(p9a=("1 230 Euro", "1 430 Euro"))          # today's text has only the amount of the next year
        r, bad, _ = self.find(book, 2027, "2028-01-15")
        self.assertEqual((r["values"]["employee_lump"]["v"], r["text_read"], bad), (1230, "2027-02-10", {}))
        self.assertFalse(R.Rules(r).final)

    def test_an_added_sentence_is_read(self):
        more = "Für die Veranlagungszeiträume 2027 und 2028 beträgt der Pauschbetrag nach Satz 1 Nummer 1 Buchstabe a 1 500 Euro."
        self.said = {"employee_lump": (1500, more)}
        r, bad, _ = self.find(later(p9a=("Der Pauschbetrag", more + "\nDer Pauschbetrag")))
        self.assertEqual((r["values"]["employee_lump"]["v"], bad.get("employee_lump")), (1500, None))

    def test_the_same_text_again_needs_no_ai(self):
        self.find(later(p9a=("1 230 Euro", "1 430 Euro")), save=True)                        # the AI still says 1,230: refused
        self.asked.clear()
        r, bad, _ = self.find(later(p9a=("1 230 Euro", "1 430 Euro")))
        self.assertEqual(set(self.asked), {"employee_lump"})                                  # only what was not proven the first time
        self.assertEqual(r["values"]["employee_lump"]["s"], "unproven")

    def test_a_relief_stays_in_the_next_year_and_is_never_listed_twice(self):
        self.changes = [self.relief()]
        r, _, _ = self.find(self.new_text(), day="2027-02-01", save=True)
        first = r["extra"][0]["id"]
        r["extra"][0]["on"] = False
        R.save(r)
        self.changes = [self.relief(label="Bicycle purchase (Fahrradkauf)") | {"title": "Buying a bicycle", "law": "§ 10(1) sentence 1 no. 99", "quote": "50 Prozent der Aufwendungen für ein Fahrrad"}]
        r, _, _ = self.find(self.new_text(), day="2027-03-01", save=True)
        self.assertEqual([(x["id"], x["on"]) for x in r["extra"]], [(first, False)])          # the same relief in other words
        self.changes = []
        r, _, _ = self.find(self.new_text(), 2028, "2028-01-10")
        self.assertEqual([(x["id"], x["on"]) for x in r["extra"]], [(first, False)])
        self.assertIn("New private pension saving", [x["title"] for x in r["not_covered"]])
        used = R.raw(2027)
        used["extra"][0]["on"] = True
        R.save(used)
        r, _, _ = self.find(later(), 2028, "2028-01-10")                                      # the sentence is gone: it no longer counts, and the app says so
        self.assertEqual(r["extra"], [])
        self.assertIn("Bicycle purchase (Fahrradkauf): ended or reworded", [x["title"] for x in r["not_covered"]])
        with self.assertRaisesRegex(ValueError, "twice"):
            R.check(r | {"extra": [self.relief()["rule"] | {"id": "a"}] * 2})

    def test_two_reliefs_of_one_paragraph_are_both_kept(self):
        one = {"id": "p_10_2027", "law": "§ 10", "u": "u", "q": "höchstens 600 Euro für ein Fahrrad", "kind": "special", "pct": 1, "cap": 600, "per": "person", "label": "A"}
        two = one | {"q": "höchstens 900 Euro für ein Boot", "cap": 900, "label": "B"}
        got, ended = U.reliefs([two, two], [one], lambda z: True)
        self.assertEqual([x["label"] for x in got], ["B", "A"])
        self.assertEqual(len({x["id"] for x in got}), 2)
        self.assertTrue(U.over("für die Jahre 2027 und 2028", 2029))
        self.assertFalse(U.over("ab dem Jahr 2027", 2029) or U.over("für die Jahre 2027 und 2028", 2028))

    def test_a_change_that_starts_later_is_asked_about_when_it_starts(self):
        self.changes = [self.relief() | {"quote": "Der Abzug von Vorsorgeaufwendungen", "effect": "other", "rule": None}]
        book = later(p10=("(2b)", "Der Abzug von Vorsorgeaufwendungen\n(2b)"))
        L.keep(2027, book)
        r, _, _ = self.find(book, 2028, "2028-01-10")                 # § 52 names 31 December 2027 for a part of § 10
        self.assertIn("Bicycle", [x["title"] for x in r["changes"]])

    def test_what_the_ai_finds_is_added_to_the_list_that_came_with_the_app(self):
        self.changes = [self.relief() | {"title": "Children in the EU", "effect": "other", "rule": None}]
        r, _, _ = self.find(self.new_text(), day="2027-01-20", save=True)
        self.assertEqual([x["title"] for x in r["changes"]], ["Pension account for children", "Children in the EU"])
        self.assertEqual([x["title"] for x in r["not_covered"]], ["New private pension saving", "Children in the EU"])
        self.assertIn("New private pension saving", self.listed)
        with mock.patch.object(U, "new_law", side_effect=runtimes.RuntimeFailed("no answer")):
            r, _, _ = self.find(self.new_text(), day="2027-01-21", save=True)
        self.assertEqual([x["title"] for x in r["not_covered"]][-1], U.FAILED)
        r, _, _ = self.find(self.new_text(), day="2027-01-22")
        self.assertNotIn(U.FAILED, [x["title"] for x in r["not_covered"]])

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


class Download(unittest.TestCase):
    def test_a_broken_download_costs_one_try(self):
        import io, zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("a.xml", "<norm>in der knappschaftlichen Rentenversicherung jährlich 124 800 Euro; in der knappschaftlichen Rentenversicherung 24,7 Prozent</norm>")
        good, sent = b.getvalue(), []
        with tempfile.TemporaryDirectory() as t, mock.patch.object(store, "ROOT", Path(t)), mock.patch.object(L.time, "sleep"), \
                mock.patch.object(L.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(sent.pop(0) if sent else good)):
            sent[:] = [good[:len(good) // 2], b"<html>", b""]
            for _ in range(3):
                with self.assertRaises(L.NoText):
                    L.pension_cap(2027)
            self.assertEqual(L.pension_cap(2027)["v"], 30826)


class Notes(unittest.TestCase):
    def test_date_of_the_newest_law(self):
        self.assertEqual(L.signed("Stand zuletzt geändert durch Art. 3 G v. 8.12.2026 I Nr. 371; Hinweis Änderung durch Art. 2 G v.22.12.2026 I Nr. 400"), "2026-12-22")
        self.assertEqual(L.signed("Stand neu gefasst"), "")


if __name__ == "__main__":
    unittest.main()
