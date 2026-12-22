"""Euro reference rates of the European Central Bank."""
import csv, datetime as dt, io, re, urllib.request
from decimal import Decimal as D
from functools import lru_cache

URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{}.EUR.SP00.A?startPeriod={}&endPeriod={}&format=csvdata"


@lru_cache(64)
def series(cur, start, end):
    if not re.fullmatch(r"[A-Z]{3}", cur):
        raise ValueError(f"Unknown currency {cur}. Enter the EUR amount by hand.")
    try:
        with urllib.request.urlopen(URL.format(cur, start, end), timeout=15) as r:
            rows = list(csv.DictReader(io.StringIO(r.read().decode())))
    except OSError:
        raise ValueError(f"No European Central Bank rate for {cur}. Enter the EUR amount by hand.")
    out = [(x["TIME_PERIOD"], D(x["OBS_VALUE"])) for x in rows if x.get("OBS_VALUE") and x["OBS_VALUE"] != "NaN"]
    if not out:
        raise ValueError(f"No European Central Bank rate for {cur} in this period. Enter the EUR amount by hand.")
    return out


def convert(cur, amount, date, year, cat, kind, get=series):
    cur = (cur or "").upper().strip()
    cur = {"$": "USD", "\u00a3": "GBP", "\u20b9": "INR"}.get(cur, cur)
    if cat == "support":            # § 33a(1) sentence 8: rate at the end of September of the year before
        d, r = get(cur, f"{year - 1}-09-15", f"{year - 1}-09-30")[-1]
        how = f"ECB rate of {d}, as § 33a requires"
    elif kind == "foreign_bank_or_broker_statement" or not date or date.endswith("12-31"):
        s = get(cur, f"{year}-01-01", f"{year}-12-31")
        r = (sum(x for _, x in s) / len(s)).quantize(D("0.0001"))
        how = f"ECB average {year}. Approximate: strictly, each payment, purchase and sale uses its own day's rate"
    else:
        t = dt.date.fromisoformat(date)
        d, r = get(cur, (t - dt.timedelta(days=9)).isoformat(), date)[-1]
        how = f"ECB rate of {d}"
    return (amount / r).quantize(D("0.01")), f"{amount} {cur} at {r} ({how})."
