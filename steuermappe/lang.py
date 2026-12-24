"""English or German for what the program says. It thinks, stores and calculates in English; its texts are put into German here, on
their way to the page. So the language can be changed at any time, also for a folder that was read long ago.

web/de.json: {"program": {English: German}, "page": {the same for the page's own texts}}. "{}" stands for a value, "{2}" for the second one."""
import functools, json, re
from pathlib import Path
from . import store

TABLE = Path(__file__).resolve().parent.parent / "web" / "de.json"
# the fields with words in them. All others are data: names, file names, ids, what a paper says
FIELDS = {"label", "note", "why", "title", "what", "detail", "law", "hint", "form", "text", "error", "summary", "warnings", "maybe", "log", "child_choice", "basis", "where", "place", "look", "q", "n", "groups"}
DATA = {"profile", "review"}
CUT = re.compile(r"(; | / | · |: |, | \(|\)(?=$|[ .;])|(?<=[.!?]) )")


def now():
    return (store.read_json(".", "settings") or {}).get("lang", "")


def choose(code):
    if code not in ("en", "de"):
        raise ValueError("Unknown language")
    store.write_json(".", "settings", {**(store.read_json(".", "settings") or {}), "lang": code})


@functools.cache
def table():
    known = json.loads(TABLE.read_text("utf8"))["program"]
    shape = lambda k: re.compile("(.*?)".join(re.escape(x) for x in k.split("{}")), re.S)
    return known, [(shape(k), known[k]) for k in sorted(known, key=lambda k: -len(k)) if "{}" in k]


def law(t):
    """§ 9(1) no. 4 sentence 2 -> § 9 Abs. 1 Nr. 4 Satz 2"""
    for a, b in ((r"\((\d+\w?)\)", r" Abs. \1"), (r"\bno\.", "Nr."), (r"\bsentences\b", "Sätze"), (r"\bsentence\b", "Satz"), (r" and ", " und "), (r" to ", " bis ")):
        t = re.sub(a, b, t)
    return t


@functools.lru_cache(20000)
def german(t):
    known, shapes = table()
    if t in known:
        return known[t]
    if t != t.strip():
        return t.replace(t.strip(), german(t.strip())) if t.strip() else t
    if re.search(r"\.\w+ p\.\d+(;|$)", t):                      # files with their pages: a file name stays as it is
        return re.sub(r" p\.(\d+)(?=;|$)", r" S. \1", t).replace("entered by hand", known["entered by hand"])
    if re.fullmatch(r"-?\d[\d,]*\.\d+%?", t):
        return t.translate(str.maketrans(".,", ",."))
    if re.fullmatch(r"\d{4}-\d\d-\d\d", t):
        return f"{t[8:]}.{t[5:7]}.{t[:4]}"
    for shape, de in shapes:
        m = shape.fullmatch(t)
        if m:
            v, n = [german(x) for x in m.groups()], iter(range(len(m.groups())))
            return re.sub(r"\{(\d?)\}", lambda x: v[int(x[1]) - 1 if x[1] else next(n)], de)
    if t.startswith("§"):
        m = re.match(r"(.*?(?<! no))\. (.+)", t)                   # a note after the paragraph
        return f"{law(m[1])}. {german(m[2])}" if m else law(t)
    if t[:1].islower() and t[0].upper() + t[1:] in known:       # inside another sentence
        return known[t[0].upper() + t[1:]]
    parts = CUT.split(t)                                        # 3.840 between other words: a German thousand in a note of the AI
    return "".join(x if n % 2 or re.fullmatch(r"\d+\.\d{3}", x) else german(x) for n, x in enumerate(parts)) if len(parts) > 1 else t


def tr(t):
    return german(t) if now() == "de" else t


def say(answer):
    """An answer for the page with its texts in the chosen language."""
    def walk(x, on):
        if isinstance(x, dict):
            return {k: v if k in DATA else walk(v, on or k in FIELDS) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, on) for v in x]
        return german(x) if on and isinstance(x, str) else x
    return walk(answer, False) if now() == "de" else answer


def please(fields):
    """For the AI: in which language it writes what the person reads."""
    return f"Write {fields} in German.\n" if now() == "de" else ""
