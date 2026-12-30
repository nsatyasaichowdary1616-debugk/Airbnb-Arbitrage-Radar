"""Check the serialized demo rather than the in-memory generator."""

import calendar, json, math
from pathlib import Path
from statistics import median

base = Path(__file__).resolve().parents[1] / "powerbi"
db = json.loads((base / "Radar.SemanticModel/model.bim").read_text(encoding="utf8"))[
    "model"
]


def read(name):
    t = next(t for t in db["tables"] if t["name"] == name)
    exp = t["partitions"][0]["source"]["expression"]
    body = "".join(exp[exp.index("  {") + 1 : exp.index("  }")])
    records = json.loads("[" + body.replace("{", "[").replace("}", "]") + "]")
    return [
        dict(zip([c["name"] for c in t["columns"]], r, strict=True)) for r in records
    ]


homes = read("fact_listings")
areas = read("dim_locality")
dates = read("dim_month")
history = read("fact_seasonality")
assert len(homes) == len({r["Listing_ID"] for r in homes}) == 34
assert all(r["Listing_ID"].startswith("DEMO-") for r in homes)
assert len(read("RoomMix")) == 44
assert len(areas) == 5 and len(dates) == 12
assert len(history) == 60 and {(r["Locality_ID"], r["MonthKey"]) for r in history} == {
    (a["Locality_ID"], d["MonthKey"]) for a in areas for d in dates
}
for area in areas:
    a = area["Locality_ID"]
    group = [r for r in homes if r["Locality_ID"] == a]
    panel = [r for r in history if r["Locality_ID"] == a]
    assert len(group) == area["ADR_Sample_N"]
    assert sum(r["Revenue_INR"] for r in panel) == sum(
        r["History_Revenue_INR"] for r in group
    )
    assert sum(r["Reserved_Nights"] for r in panel) == sum(
        r["Reserved_Nights"] for r in group
    )
    for row in panel:
        k = row["MonthKey"]
        assert (
            row["Reserved_Nights"]
            <= row["Calendar_Nights"]
            == calendar.monthrange(k // 100, k % 100)[1] * len(group)
        )
for r in homes:
    assert math.isclose(
        r["Est_Net_Arbitrage_Profit_INR"],
        r["Monthly_Gross_Revenue_INR"] * 0.79 - r["Monthly_Rent_INR"],
        abs_tol=1e-5,
    )
assert math.isclose(
    median(r["Est_Net_Arbitrage_Profit_INR"] for r in homes),
    12055.855,
    abs_tol=0.000001,
)
print(
    "PASS | 34 demo homes, 5 areas, 60 area-months. Revenue, nights and spread reconciled."
)
