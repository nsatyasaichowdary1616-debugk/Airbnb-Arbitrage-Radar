"""Optional regeneration of the de-identified comparison sample from Phase 2 inputs."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase2 as p

raw = Path(sys.argv[1])
r = p.rents(p.load(raw / "hyd_v2.csv"))
l = p.load(raw / (p.FILES["listings"] + ".csv"), air=True)
l = l[l.num_reviews.gt(0) & l.ttm_reserved_days.gt(0)].copy()
l = l.join(p.locate(l, r))
l["Revenue"] = p.inr(l, "ttm_revenue_native", "ttm_revenue")
l["Sellable"] = l.ttm_total_days - l.ttm_blocked_days
l["ADR"] = l.Revenue / l.ttm_reserved_days
l["Occ"] = 100 * l.ttm_reserved_days / l.Sellable
l["RevPAN"] = l.Revenue / l.Sellable
l["Monthly"] = l.Revenue / 12
# Compute the same lease assumptions before the two listing-level exclusions.
homes = l[l.room_type == "entire_home"].copy()
homes["Competition_Density"] = homes.groupby("Locality").room_type.transform("size")
homes = homes.rename(
    columns={
        "bedrooms": "Bedrooms",
        "Monthly": "Monthly_Gross_Revenue_INR",
        "ADR": "ADR_INR",
        "Occ": "Occupancy_Pct",
    }
)
homes["Monthly_Sellable_Nights"] = homes.Sellable / 12
h = p.features(homes, r)
l["Spread"] = l.listing_id.map(h.set_index("listing_id").Est_Net_Arbitrage_Profit_INR)
l[["room_type", "Locality", "ADR", "Occ", "RevPAN", "Monthly", "Spread"]].to_csv(
    HERE / "data/processed/reference.csv", index=False
)
