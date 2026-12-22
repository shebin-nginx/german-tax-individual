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


if __name__ == "__main__":
    unittest.main()
