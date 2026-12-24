"""The rule files that come with the app, and the updater. The AI is replaced: it answers right, wrong or invents things."""
import copy, datetime as dt, re, shutil, tempfile, types, unittest
from pathlib import Path
from unittest import mock
from steuermappe import lawtext as L, rulebook as R, runtimes, server, store, update as U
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
    said, news, changes, no_answer = {}, (), (), None

    def on(self, day):
        """Another day for the rule files."""
        p = mock.patch.object(R, "dt", types.SimpleNamespace(date=type("Day", (dt.date,), {"today": classmethod(lambda c: c.fromisoformat(day))}), datetime=dt.datetime, timedelta=dt.timedelta))
        p.start()
        self.addCleanup(p.stop)
        return True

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
        self.model = model
        if self.no_answer and self.no_answer(prompt):
            raise runtimes.RuntimeFailed("no answer")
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

    def new_text(self, more=""):
        """more: a sentence in § 52"""
        return later(p10=("(2b)", "99. 50 Prozent der Aufwendungen für ein Fahrrad, höchstens 600 Euro;\n(2b)"), **{"p52": ("\n(5)", f"\n{more}\n(5)")} if more else {})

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
        got, _ = U.reliefs([one, one | {"law": "§ 10 Abs. 1", "id": "b"}], [], lambda z: True, [two | {"id": "boat"}, one | {"id": "bike", "law": "§ 10 no. 1"}])
        self.assertEqual([x["id"] for x in got], ["bike"])             # told twice in other words, and known from another year
        self.assertTrue(U.over("für die Jahre 2027 und 2028", 2029))
        self.assertFalse(U.over("ab dem Jahr 2027", 2029) or U.over("für die Jahre 2027 und 2028", 2028))

    def test_two_numbers_with_one_sentence_are_two_reliefs(self):
        """Like § 34g no. 1 and no. 2: one maximum, named once, for both"""
        one = {"id": "a", "law": "§ 34h no. 1", "u": "u", "q": "höchstens 600 Euro, jeweils nach den Nummern 1 und 2", "kind": "credit", "pct": .5, "cap": 600, "per": "person", "label": "A"}
        two = one | {"id": "b", "law": "§ 34h no. 2", "label": "B"}
        self.assertEqual([{x["label"] for x in U.reliefs(new, old, lambda z: True)[0]} for new, old in (([one, two], []), ([two], [one]))], [{"A", "B"}] * 2)

    def test_the_question_says_from_when_the_text_counts(self):
        """§ 52(1): a change without a sentence of its own"""
        asked, real = [], self.ask
        with mock.patch.object(runtimes, "ask", lambda rt, model, system, prompt, schema, **k: (asked.append(prompt), real(rt, model, system, prompt, schema, **k))[1]):
            self.find(self.new_text())
        self.assertTrue(any("Application rule for every change" in p and "erstmals für den Veranlagungszeitraum" in p for p in asked))

    def test_a_change_that_starts_later_is_asked_about_when_it_starts(self):
        self.changes = [self.relief() | {"quote": "Der Abzug von Vorsorgeaufwendungen", "effect": "other", "rule": None}]
        book = later(p10=("(2b)", "Der Abzug von Vorsorgeaufwendungen\n(2b)"))
        R.save(R.raw(2027) | {"law": L.keep(2027, book)})
        r, _, _ = self.find(book, 2028, "2028-01-10")                 # § 52 names 31 December 2027 for a part of § 10
        self.assertIn("Bicycle", [x["title"] for x in r["changes"]])

    def test_what_the_ai_finds_is_added_to_the_list_that_came_with_the_app(self):
        self.changes = [self.relief() | {"title": "Children in the EU", "effect": "other", "rule": None}]
        r, _, _ = self.find(self.new_text(), day="2027-01-20", save=True)
        self.assertEqual([x["title"] for x in r["changes"]], ["Pension account for children", "Children in the EU"])
        self.assertEqual([x["title"] for x in r["not_covered"]], ["New private pension saving", "Children in the EU"])
        self.assertIn("New private pension saving", self.listed)

    def test_changes_that_could_not_be_read_are_looked_at_again(self):
        self.changes, text = [self.relief()], self.new_text()
        self.no_answer = lambda prompt: "Known amounts" in prompt
        r, _, _ = self.find(text, day="2027-02-01", save=True)
        self.assertEqual(([x["title"] for x in r["not_covered"]][-1], r["extra"], r["law"]), (R.FAILED, [], R.raw(2026)["law"]))
        rules = lambda day: R.Rules(r | {"checked": "2028-02-01", "text_read": "2028-02-01", "pending": []}) if self.on(day) else None
        self.assertEqual((rules("2028-02-01").open, rules("2028-02-01").early, rules("2028-02-02").early), ("the changes of the law could not be read.", False, True))
        self.on(DAY)
        self.no_answer = None
        r, _, _ = self.find(text, day="2027-02-02", save=True)
        self.assertEqual(([x["label"] for x in r["extra"]], R.failed(r)), (["Bicycle (Fahrrad)"], False))
        self.assertNotEqual(r["law"], R.raw(2026)["law"])

    def test_one_part_that_fails_does_not_lose_the_others(self):
        real, more = U.changed, lambda a, b: (lambda x, y: (x, y + "\n" + "x" * 40000))(*real(a, b))
        self.changes = [self.relief(), self.relief() | {"id": "p9a", "title": "Lump sum", "quote": "1 430 Euro", "effect": "other", "rule": None}]
        text = later(p10=("(2b)", "99. 50 Prozent der Aufwendungen für ein Fahrrad, höchstens 600 Euro;\n(2b)"), p9a=("1 230 Euro", "1 430 Euro"))
        self.no_answer = lambda prompt: '<change id="p9a"' in prompt
        with mock.patch.object(U, "changed", more):
            r, _, _ = self.find(text)
        self.assertEqual(([x["label"] for x in r["extra"]], R.failed(r)), (["Bicycle (Fahrrad)"], True))
        self.no_answer = lambda prompt: self.model == "opus" and "Known amounts" in prompt                    # the second reading fails
        r, _, _ = self.find(text)
        self.assertEqual((r["extra"], R.failed(r), "Bicycle" in [x["title"] for x in r["changes"]]), ([], True, False))        # not listed: the next time it is asked about again

    def test_rules_find_the_text_they_were_read_from(self):
        book = later(p9a=("1 230 Euro", "1 430 Euro"))
        self.said = {"employee_lump": (1430, "ein Arbeitnehmer-Pauschbetrag von 1 430 Euro")}
        self.find(book, save=True)
        R.undo(2027)                                                    # back to 1,230 and to the text it was read from
        r, _, _ = self.find(book, save=True)
        self.assertEqual((r["values"]["employee_lump"]["v"], r["values"]["employee_lump"]["s"]), (1430, "read"))
        self.assertEqual(L.text(r["law"])["laws"], book["laws"])
        self.assertIsNone(L.text("text_unknown") or L.text(None))
        for y in (2026, 2027):
            self.assertEqual(L.text(__import__("json").loads((R.BUILTIN / f"{y}.json").read_text("utf8"))["law"]), BOOK)

    def test_a_new_relief_is_found_after_the_year_before_was_looked_up(self):
        self.find(self.new_text(), 2026, save=True)                     # nothing of it counts in 2026
        self.changes = [self.relief()]
        r, _, _ = self.find(self.new_text(), 2027)
        self.assertEqual([x["label"] for x in r["extra"]], ["Bicycle (Fahrrad)"])

    def test_a_relief_that_ends(self):
        self.changes = [self.relief()]
        r, _, _ = self.find(self.new_text(), day="2027-02-01", save=True)
        self.changes = []
        got = lambda more, year=2028: [x["label"] for x in self.find(self.new_text(more), year, f"{year}-01-10")[0]["extra"]]
        self.assertEqual(got("(4a) § 10 Absatz 1 Nummer 99 ist letztmals für den Veranlagungszeitraum 2028 anzuwenden."), ["Bicycle (Fahrrad)"])
        self.assertEqual(got("(4a) § 10 Absatz 1 Nummer 99 ist letztmals für den Veranlagungszeitraum 2027 anzuwenden."), [])
        self.assertEqual(got("(4a) § 10 Absatz 1 Nummer 99 ist erstmals für den Veranlagungszeitraum 2026 und letztmalig für den Veranlagungszeitraum 2027 anzuwenden."), [])
        for last in ("§ 10 Absatz 1 Nummer 98 und 99 ist letztmals für den Veranlagungszeitraum 2027 anzuwenden.", "§ 10 Absatz 1 Nummer 99 ist bis zum 31. Dezember 2027 anzuwenden.",
                     "§ 10 Absatz 1 Nummer 99 ist für nach dem 31. Dezember 2026 und vor dem 1. Januar 2028 angeschaffte Fahrräder anzuwenden.",
                     "Der Abzug nach § 10 Absatz 1 Nummer 99 kann letztmalig für den Veranlagungszeitraum 2027 geltend gemacht werden."):
            self.assertEqual(got(f"(4a) {last}"), [], last)
        self.assertEqual(got("(4a) § 10 Absatz 1 Nummer 98 ist letztmals für den Veranlagungszeitraum 2027 anzuwenden."), ["Bicycle (Fahrrad)"])
        self.assertEqual(got("(4a) § 10 Absatz 1 Nummer 99 in der am 1. Juni 2020 geltenden Fassung ist letztmals für den Veranlagungszeitraum 2020 anzuwenden."), ["Bicycle (Fahrrad)"])

    def test_a_relief_that_ends_before_its_year_begins(self):
        """2027 was looked up in December 2026, and a law of the last days of 2026 ends the relief."""
        for more in ("", " in der am 1. Dezember 2026 geltenden Fassung"):
            shutil.rmtree(store.ROOT / "rules", True)
            shutil.rmtree(store.ROOT / "law", True)
            self.changes = [self.relief()]
            r, _, _ = self.find(self.new_text(), save=True)
            self.assertEqual(len(r["extra"]), 1)
            self.changes = []
            for year, day in ((2027, "2027-01-10"), (2028, "2028-01-10")):
                r, _, _ = self.find(self.new_text(f"(4a) § 10 Absatz 1 Nummer 99{more} ist letztmals für den Veranlagungszeitraum 2026 anzuwenden."), year, day, save=True)
                self.assertEqual(r["extra"], [], (more, year))

    def test_a_relief_overlooked_the_first_time(self):
        for before in (False, True):                                    # was the year before looked up on the same text?
            shutil.rmtree(store.ROOT / "rules", True)
            shutil.rmtree(store.ROOT / "law", True)
            self.changes = []
            if before:
                self.find(self.new_text(), 2026, "2026-12-30", save=True)
            self.find(self.new_text(), 2027, "2027-02-01", save=True)
            self.changes = [self.relief()]
            for year, day in ((2027, "2027-02-02"), (2028, "2028-01-10")):
                self.assertEqual([x["label"] for x in self.find(self.new_text(), year, day)[0]["extra"]], ["Bicycle (Fahrrad)"], (year, before))

    def test_every_year_is_compared_with_the_text_of_the_year_before(self):
        self.find(self.new_text(), 2027, "2027-02-01", save=True)
        self.find(self.new_text(), 2028, "2028-02-01", save=True)
        self.assertEqual((R.raw(2027)["since"], R.raw(2028)["since"]), (R.raw(2026)["law"], R.raw(2027)["law"]))

    def test_the_order_in_which_two_years_are_looked_up(self):
        """A relief whose own sentence starts it in 2028 is no news for 2027."""
        said = "Für ein nach dem 31. Dezember 2027 gekauftes Fahrrad ermäßigt sich die Einkommensteuer auf Antrag um 50 Prozent der Aufwendungen, höchstens 600 Euro."
        real, new, text = self.ask, self.relief(kind="credit") | {"id": "p35a", "law": "§ 35a(6)", "quote": said}, later(p35a=("(3) Für die", f"(6) {said}\n(3) Für die"))

        def ask(rt, model, system, prompt, schema, **k):
            self.changes = [new] if "Tax year: 2028" in prompt else []
            return real(rt, model, system, prompt, schema, **k)
        for order in ((2028, 2027), (2027, 2028), (2026, 2027, 2028)):
            shutil.rmtree(store.ROOT / "rules", True)
            shutil.rmtree(store.ROOT / "law", True)
            with mock.patch.object(runtimes, "ask", ask):
                for y in order:
                    self.find(text, y, "2027-12-20", save=True)
            self.assertEqual([[x["label"] for x in R.raw(y)["extra"]] for y in (2027, 2028)], [[], ["Bicycle (Fahrrad)"]], order)
        shutil.rmtree(store.ROOT / "rules", True)
        shutil.rmtree(store.ROOT / "law", True)
        self.changes = []
        for y in (2027, 2028):                                           # overlooked in 2028
            self.find(text, y, "2027-12-20", save=True)
        self.changes = [new]
        self.assertEqual([x["label"] for x in self.find(text, 2028, "2027-12-28")[0]["extra"]], ["Bicycle (Fahrrad)"])

    def test_the_same_relief_after_undo(self):
        """Accepted papers point to its id."""
        self.changes = [self.relief()]
        first, _, _ = self.find(self.new_text(), day="2027-02-01", save=True)
        R.undo(2027)
        self.assertEqual(R.raw(2027)["extra"], [])
        self.changes = [self.relief() | {"law": "§ 10 Abs. 1 Nr. 99 EStG"}]
        again, _, _ = self.find(self.new_text(), day="2027-02-01", save=True)
        self.assertEqual([x["id"] for x in first["extra"]], [x["id"] for x in again["extra"]])

    def test_the_last_year_in_a_sentence(self):
        for q, last in {"für die Jahre 2027 und 2028": 2028, "die nach dem 31. Dezember 2026 und vor dem 1. Januar 2029 angeschafft werden": 2028, "vor dem 1. Oktober 2029 gestellten Bauantrags": 2029,
                        "in der Zeit vom 26. Oktober 2022 bis zum 31. Dezember 2028": 2028, "§ 3 Nummer 37 ist letztmals für den Veranlagungszeitraum 2030 anzuwenden": 2030,
                        "nach dem 31. Dezember 2026 angeschaffte Fahrräder": None, "ab dem Jahr 2027": None, "bis 2028 100 Euro und ab 2029 50 Euro": None, "bis zu 2000 Euro im Jahr": None,
                        "in der Fassung des Gesetzes vom 16. September 2022 (BGBl. I S. 1454)": None, "höchstens 600 Euro": None}.items():
            self.assertEqual([U.over(q, y) for y in (last or 2039, (last or 2039) + 1)], [False, last is not None], q)
        self.assertEqual([U.place(x) for x in ("§ 3 Nr. 37 EStG", "§ 10(1) sentence 1 no. 99", "§ 10 Absatz 1 Satz 2 und 3 Nummer 5 ist", "(8d) § 4k in der", "x")],
                         [("3", "", "37"), ("10", "1", "99"), ("10", "1", "5"), ("4k", "", ""), ("", "", "")])

    def test_an_answer_with_an_unexpected_field(self):
        self.assertIn("unexpected field", U.proven("afa", [{"from": 0, "rate": 0.02, "note": "old houses"}], "2 Prozent der Kosten", "2 Prozent der Kosten"))

    def test_stop_undo_and_switch_while_rules_are_looked_up(self):
        self.changes = [self.relief()]
        r, _, _ = self.find(self.new_text(), day="2027-02-01", save=True)
        rid, real = r["extra"][0]["id"], U.news

        def meanwhile(*a, **k):                                          # the last step of a look-up
            self.do()
            return real(*a, **k)
        with mock.patch.object(U, "news", meanwhile), mock.patch.object(server, "a_rules", lambda b: None):
            self.do = lambda: server.a_rule_switch({"year": 2027, "rule": rid, "on": False})
            r, _, _ = self.find(self.new_text(), day="2027-03-01", save=True)
            self.assertEqual([x["on"] for x in r["extra"]], [False])

            def undo():
                with self.assertRaisesRegex(ValueError, "Stop the look-up"):
                    server.a_rules_undo({"year": 2027})
                U.JOBS[2027]["stop"] = True
            self.do, before = undo, R.raw(2027)
            with mock.patch.object(L, "today", lambda: self.new_text() | {"read": "2027-04-01"}):
                self.assertIn("Nothing was changed", U.run(2027, "claude", "sonnet")["error"])
            self.assertEqual(R.raw(2027), before)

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


class Schema(unittest.TestCase):
    def test_every_object_is_closed_for_codex(self):
        rule = runtimes.strict(U.SORT_SCHEMA)["properties"]["changes"]["items"]["properties"]["rule"]
        self.assertEqual((rule["type"], rule["additionalProperties"], len(rule["required"])), (["object", "null"], False, len(rule["properties"])))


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
