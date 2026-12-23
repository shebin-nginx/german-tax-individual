import re, unittest
from collections import Counter
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


class Page(unittest.TestCase):
    def test_the_scripts_share_one_scope_without_a_clash(self):
        """Two functions with one name in two files stop the whole page, and no single file shows it."""
        names = Counter(a or b for p in sorted(WEB.glob("*.js")) for a, b in re.findall(r"(?m)^(?:(?:async )?function (\w+)|(?:const|let) (\w+))", p.read_text("utf8")))
        self.assertGreater(len(names), 30)
        self.assertEqual([n for n, c in names.items() if c > 1], [])

    def test_no_local_name_hides_a_function_of_the_page(self):
        code = {p.name: p.read_text("utf8") for p in WEB.glob("*.js")}
        shared = {n for s in code.values() for n in re.findall(r"(?m)^(?:async )?function (\w+)", s)}
        for name, s in code.items():
            for m in re.finditer(r"(?<=[^\n])\b(?:const|let) ([^;\n]*)", s):
                self.assertFalse(shared & set(re.findall(r"(?:^|, )(\w+) = ", m[1])), (name, m[0][:80]))

    def test_every_mark_the_program_sets_has_words_on_the_page(self):
        code = "".join((WEB.parent / "steuermappe" / f"{n}.py").read_text("utf8") for n in ("server", "extract"))
        used = set(re.findall(r'flags(?:(?:"\])?\.append\(| = \[|"\], )"(\w+)"', code))
        known = set(re.findall(r"(\w+): \[", re.search(r"const FLAG = \{(.*)\};", (WEB / "app.js").read_text("utf8"))[1]))
        self.assertTrue({"which_year", "changed", "labour"} <= used <= known, used - known)


if __name__ == "__main__":
    unittest.main()
