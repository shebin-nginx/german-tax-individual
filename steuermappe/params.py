"""Year-specific German income tax amounts. A year not listed here is refused, never guessed.

Sources are listed in docs/SOURCES.md. gesetze-im-internet.de shows only the law in
force today, so older years come from the amending acts and published tables.
"""
from decimal import Decimal as D

CHECKED = "2026-12-22"

# zone: (basic allowance, end zone 2, end zone 3, end zone 4, a2, a3, c3, c4, c5)
TARIFF = {
    2022: (10347, 14926, 58596, 277825, "1088.67", "206.43", "869.32", "9336.45", "17671.20"),
    2023: (10908, 15999, 62809, 277825, "979.18", "192.59", "966.53", "9972.98", "18307.73"),
    2024: (11784, 17005, 66760, 277825, "954.80", "181.19", "991.21", "10636.31", "18971.06"),
    2025: (12096, 17443, 68480, 277825, "932.30", "176.64", "1015.13", "10911.92", "19246.67"),
    2026: (12348, 17799, 69878, 277825, "914.51", "173.10", "1034.87", "11135.63", "19470.38"),
}


def _y(**k):
    return {a: (D(str(b)) if isinstance(b, (int, float, str)) else b) for a, b in k.items()}


YEARS = {
    2022: _y(employee_lump=1200, saver=801, home_day=5, home_cap=600, km_near="0.30", km_far="0.38",
             child_allow=5620, child_bea=2928, childcare_pct="0.6666667", childcare_cap=4000,
             soli_free=16956, single_parent=4008, training_allow=924, pension_cap=25639,
             pension_pct="0.94", private_sale=600),
    2023: _y(employee_lump=1230, saver=1000, home_day=6, home_cap=1260, km_near="0.30", km_far="0.38",
             child_allow=6024, child_bea=2928, childcare_pct="0.6666667", childcare_cap=4000,
             soli_free=17543, single_parent=4260, training_allow=1200, pension_cap=26528,
             pension_pct=1, private_sale=600),
    2024: _y(employee_lump=1230, saver=1000, home_day=6, home_cap=1260, km_near="0.30", km_far="0.38",
             child_allow=6612, child_bea=2928, childcare_pct="0.6666667", childcare_cap=4000,
             soli_free=18130, single_parent=4260, training_allow=1200, pension_cap=27566,
             pension_pct=1, private_sale=1000),
    2025: _y(employee_lump=1230, saver=1000, home_day=6, home_cap=1260, km_near="0.30", km_far="0.38",
             child_allow=6672, child_bea=2928, childcare_pct="0.80", childcare_cap=4800,
             soli_free=19950, single_parent=4260, training_allow=1200, pension_cap=29344,
             pension_pct=1, private_sale=1000),
    2026: _y(employee_lump=1230, saver=1000, home_day=6, home_cap=1260, km_near="0.38", km_far="0.38",
             child_allow=6828, child_bea=2928, childcare_pct="0.80", childcare_cap=4800,
             soli_free=20350, single_parent=4260, training_allow=1200, pension_cap=30826,
             pension_pct=1, private_sale=1000),
}

# monthly child benefit by birth order (last value repeats); 2022 also had a one-off 100 EUR bonus
KINDERGELD = {2022: [219, 219, 225, 250], 2023: [250], 2024: [250], 2025: [255], 2026: [259]}
KINDERGELD_BONUS = {2022: 100}

DISABILITY = [(100, 2840), (90, 2460), (80, 2120), (70, 1780), (60, 1440), (50, 1140), (40, 860), (30, 620), (20, 384)]
CARE = {2: 600, 3: 1100, 4: 1800, 5: 1800}

# (mandatory return, with adviser, voluntary return: must ARRIVE by)
DEADLINES = {
    2022: ("2023-10-02", "2024-07-31", "2026-12-31"),
    2023: ("2024-09-02", "2025-06-02", "2027-12-31"),
    2024: ("2025-07-31", "2026-04-30", "2028-12-31"),
    2025: ("2026-07-31", "2027-03-01", "2029-12-31"),
    2026: ("2027-08-02", "2028-02-29", "2030-12-31"),
}
