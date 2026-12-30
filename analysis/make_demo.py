"""Regenerate the fictional review dataset in the bundled PBIP. No external inputs."""

import calendar
import json
from pathlib import Path
from statistics import median
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1] / "powerbi"
model = ROOT / "Radar.SemanticModel/model.bim"
db = json.loads(model.read_text(encoding="utf8"))
db["name"] = "RadarDemo"
months = [202512] + list(range(202601, 202612))
groups = [
    ("Kondapur", 8, 17.46, 78.36),
    ("Madhapur", 4, 17.45, 78.39),
    ("Gachibowli", 11, 17.44, 78.35),
    ("Banjara Hills", 6, 17.42, 78.44),
    ("Jubilee Hills", 5, 17.43, 78.41),
]
rows = defaultdict(list)


def clamp(x):
    return min(1, max(0, x))


for key, (city, n, lat, lon) in enumerate(groups, 1):
    rates = [1750 + 300 * key + ((i * 743) % 2400) for i in range(n)]
    leases = [11000 + 2500 * key + 4500 * (i % 3) for i in range(n)]
    rows["dim_locality"].append(
        [
            key,
            city,
            n,
            median(rates),
            n,
            60,
            leases[1],
            lat,
            lon,
            "Low" if n < 5 else "Medium" if n < 10 else "High",
        ]
    )
    totals = [[0, 0, 0] for m in months]
    for i, (adr, rent) in enumerate(zip(rates, leases)):
        nights = 0
        for j, m in enumerate(months):
            days = calendar.monthrange(m // 100, m % 100)[1]
            sold = (
                4 + (i * 5 + key * 3) % 13 + [5, 3, 2, 1, -2, 0, 2, 3, 1, -1, 2, 4][j]
            )
            nights += sold
            totals[j][0] += sold
            totals[j][1] += days
            totals[j][2] += sold * adr
        gross = nights * adr / 12
        net = gross * 0.79 - rent
        ratio = adr / median(rates)
        score = (
            35 * clamp((net / rent + 1) / 2)
            + 30 * nights / 365
            + 25 * clamp(1 - rent / gross)
            + 10 * clamp(1 - (n - 1) / 9)
        )
        host = int(i % 2 == 0)
        rows["fact_listings"].append(
            [
                f"DEMO-{key}{i:02}",
                key,
                ["Entire condo", "Entire rental unit"][i % 2],
                1 + i % 3,
                host,
                4.2 + 0.1 * (i % 7),
                8 + i * 7,
                "Review" if i == 0 else "Higher agreement",
                int(i == 0),
                nights,
                0,
                365,
                adr,
                100 * nights / 365,
                nights * adr / 365,
                gross,
                rent,
                "Locality + BHK",
                20,
                gross * 0.21,
                net,
                1200 * rent / (365 * adr * 0.79),
                100 * net / rent,
                ratio,
                "Underpriced"
                if ratio < 0.9
                else "Overpriced"
                if ratio > 1.1
                else "Fair",
                score,
                nights * adr,
                "Within INR 100",
            ]
        )
        rows["RoomMix"].append(
            [key, "Entire Home", "Superhost" if host else "Other host", gross, adr]
        )
    for i in range(2):
        rows["RoomMix"].append(
            [
                key,
                "Private Room",
                ["Superhost", "Other host"][i],
                9000 + key * 400 + i * 1200,
                1200 + key * 80 + i * 10,
            ]
        )
    for m, values in zip(months, totals):
        rows["fact_seasonality"].append([key, m, n, *values])
rows["dim_month"] = [
    [m, calendar.month_abbr[m % 100] + " " + str(m // 100)] for m in months
]
for t in db["model"]["tables"]:
    expr = t["partitions"][0]["source"]["expression"]
    if t["name"] not in rows:
        assert expr[0].startswith("GENERATESERIES")
        continue
    data = rows[t["name"]]
    assert all(len(r) == len(t["columns"]) for r in data)
    lines = [
        "    {"
        + ", ".join(json.dumps(round(x, 6) if isinstance(x, float) else x) for x in r)
        + "}"
        for r in data
    ]
    expr[expr.index("  {") + 1 : expr.index("  }")] = (",\n".join(lines)).splitlines()
model.write_text(json.dumps(db, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
print(
    "Demo homes",
    len(rows["fact_listings"]),
    "Median spread",
    round(median(r[20] for r in rows["fact_listings"]), 2),
)
