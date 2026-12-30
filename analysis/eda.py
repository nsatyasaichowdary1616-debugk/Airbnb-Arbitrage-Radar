"""Phase 3 • Hyderabad. Rebuild analysis tables and figures with python eda.py."""

from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter

ROOT = Path(__file__).resolve().parent
DATA, OUT = ROOT / "data/processed", ROOT / "output"
MIN_N, HIGH_N = 5, 10
MIN_EXACT, MIN_CLEAR = 5, 3
CITIES = [
    "Gachibowli",
    "Kondapur",
    "Banjara Hills",
    "Madhapur",
    "HITEC City",
    "Jubilee Hills",
]
TEAL, BLUE, RED, INK, GREY = "#007c74", "#405cc6", "#bc5029", "#162e48", "#63788d"


def save(name, frame):
    frame.to_csv(
        OUT / (name + ".csv"), index=False, float_format="%.6f", encoding="utf-8-sig"
    )
    return frame


def tier(n):
    return "High" if n >= HIGH_N else "Medium" if n >= MIN_N else "Low"


def read():
    f = pd.read_csv(DATA / "fact_listings.csv", dtype={"Listing_ID": str})
    s = pd.read_csv(DATA / "fact_seasonality.csv", parse_dates=["Month"])
    d = pd.read_csv(DATA / "dim_locality.csv")
    ref = pd.read_csv(DATA / "reference.csv")
    assert f.Listing_ID.is_unique and d.Locality_ID.is_unique
    assert not s.duplicated(["Locality_ID", "Month"]).any()
    for x in [s, f]:
        assert x.Locality_ID.map(d.set_index("Locality_ID").Locality).equals(x.Locality)
    assert (
        f.groupby("Locality_ID")
        .size()
        .eq(d.set_index("Locality_ID").ADR_Sample_N)
        .drop(d.loc[d.Locality.eq("Unmapped"), "Locality_ID"])
        .all()
    )
    assert np.allclose(
        f.Monthly_Gross_Revenue_INR - f.Est_Monthly_Expenses_INR - f.Monthly_Rent_INR,
        f.Est_Net_Arbitrage_Profit_INR,
        atol=0.00001,
        equal_nan=True,
    )
    f = f.rename(
        columns={
            "ADR_INR": "ADR",
            "Occupancy_Pct": "Occ",
            "RevPAN_INR": "RevPAN",
            "Monthly_Gross_Revenue_INR": "Monthly",
            "Est_Net_Arbitrage_Profit_INR": "Spread",
            "Monthly_Rent_INR": "Rent",
        }
    )
    f["Exact"] = f.Rent_Match.eq("Locality + BHK")
    f["Fallback"] = f.Rent_Match.eq("Locality only")
    f["Clear"] = ~f.Review_Required
    f["Stress"] = f.Spread - 0.2 * f.Rent
    f["CalendarNet"] = (
        f.History_Revenue_INR.where(f.History_Months.eq(12))
        / 12
        * (1 - f.Est_Monthly_Expenses_INR / f.Monthly)
    )
    f["Reconcile"] = f.Revenue_Check.eq("Reconcile")
    assert (f.Exact | f.Fallback).equals(f.Rent.notna())
    return f, s, d, ref


def localities(f, d, ref):
    # Raw means refer to reviewed, active entire homes before listing ADR trimming.
    raw = ref.query("room_type=='entire_home'")
    cols = ["ADR", "Occ", "RevPAN", "Monthly", "Spread"]
    pre = raw.groupby("Locality")[cols].mean().add_prefix("Pretrim_Mean_")
    post = f.groupby("Locality")
    audit = post.agg(
        N=("Listing_ID", "size"),
        Exact_N=("Exact", "sum"),
        Fallback_N=("Fallback", "sum"),
        Clear_N=("Clear", "sum"),
        Reconcile_N=("Reconcile", "sum"),
        Rent_N=("Rent", "count"),
        Median_Rent=("Rent", "median"),
        Median_Lease_Yield_Pct=("Lease_Yield_Pct", "median"),
        Median_Stress=("Stress", "median"),
        Median_Score=("Arbitrage_Opportunity_Score", "median"),
    )
    audit["Unmatched_N"] = audit.N - audit.Rent_N
    audit["Tier"] = audit.N.map(tier)
    audit.loc["Unmapped", "Tier"] = "Unmapped"
    audit["Reason"] = np.select(
        [
            audit.index == "Unmapped",
            audit.N < MIN_N,
            audit.Exact_N < MIN_EXACT,
            audit.Clear_N < MIN_CLEAR,
            audit.Median_Stress.le(0) | audit.Median_Stress.isna(),
        ],
        [
            "No locality",
            "Thin sample",
            "Few BHK matches",
            "Too many review flags",
            "No stressed surplus",
        ],
        default="Pass",
    )
    audit["Top_Pick"] = audit.Reason.eq("Pass")
    audit["Pretrim_N"] = raw.groupby("Locality").size()
    audit["Sample_Competition"] = d.set_index("Locality").Competition_Density
    audit["Exact_Median_Spread"] = f[f.Exact].groupby("Locality").Spread.median()
    audit["Rent_for_zero_spread"] = (
        (f.Monthly - f.Est_Monthly_Expenses_INR).groupby(f.Locality).median()
    )
    med = post[cols].median().add_prefix("Median_")
    means = post[cols].mean().add_prefix("Trimmed_Mean_")
    # Exposure-weighted rates use sums of nights, never averages of averages.
    t = post[["Reserved_Nights", "Sellable_Nights", "Monthly"]].sum()
    pooled = pd.DataFrame(
        {
            "Pooled_ADR": 12 * t.Monthly / t.Reserved_Nights,
            "Pooled_Occ": 100 * t.Reserved_Nights / t.Sellable_Nights,
            "Pooled_RevPAN": 12 * t.Monthly / t.Sellable_Nights,
        }
    )
    audit = (
        audit.join([pre, means, med, pooled])
        .reset_index()
        .sort_values(["N", "Locality"], ascending=[False, True])
    )
    save("localities", audit)
    views = []
    for name, x in [("Pretrim", raw), ("Trimmed", f)]:
        x = x[x.Locality != "Unmapped"]
        for col in cols:
            y = x.groupby("Locality")[col].agg(["mean", "count"]).dropna()
            weighted = np.average(y["mean"], weights=y["count"])
            assert np.isclose(weighted, x[col].mean())
            views.append(
                [
                    name,
                    col,
                    len(y),
                    y["count"].sum(),
                    y["mean"].mean(),
                    weighted,
                    x[col].median(),
                ]
            )
    save(
        "weighting",
        pd.DataFrame(
            views,
            columns=[
                "View",
                "Metric",
                "Areas",
                "Homes",
                "Equal_area_mean",
                "Listing_weighted_mean",
                "Listing_median",
            ],
        ),
    )
    return audit


def sensitivity(f):
    results = []
    for label, x in [
        ("All matched", f.dropna(subset=["Rent"])),
        ("Exact BHK", f[f.Exact]),
        ("Cleared only", f[f.Clear]),
    ] + [(k, f[f.Locality == k]) for k in CITIES]:
        x = x.dropna(subset=["Rent"])
        for shock in [0, 0.1, 0.2, 0.3]:
            # Reprice only the lease. Keep TTM revenue and Phase 2 expense rates fixed.
            spread = x.Spread - shock * x.Rent
            alternative = x.CalendarNet - (1 + shock) * x.Rent
            results.append(
                [
                    label,
                    round(100 * shock),
                    len(x),
                    spread.median(),
                    spread.gt(0).sum(),
                    (x.Spread.gt(0) & spread.le(0)).sum(),
                    alternative.median(),
                    alternative.gt(0).sum(),
                ]
            )
    return save(
        "rent_stress",
        pd.DataFrame(
            results,
            columns=[
                "Scope",
                "Rent_increase_pct",
                "N",
                "Median_spread_INR",
                "Positive_N",
                "Lost_surplus_N",
                "Calendar_median_INR",
                "Calendar_positive_N",
            ],
        ),
    )


def monthly(s):
    t = (
        s.groupby("Month")[
            ["Reserved_Nights", "Calendar_Nights", "Listings_N", "Revenue_INR"]
        ]
        .sum()
        .sort_index()
    )
    assert (t.Calendar_Nights >= t.Reserved_Nights).all()
    t["ADR"] = t.Revenue_INR / t.Reserved_Nights.replace(0, np.nan)
    t["Occ"] = 100 * t.Reserved_Nights / t.Calendar_Nights
    t["Per_home"] = t.Revenue_INR / t.Listings_N
    t["Rev_per_calendar_night"] = t.Revenue_INR / t.Calendar_Nights
    t["ADR_MoM_pct"] = 100 * t.ADR.pct_change(fill_method=None)
    t["Occ_change_pp"] = t.Occ.diff()
    t["Per_home_MoM_pct"] = 100 * t.Per_home.pct_change(fill_method=None)
    assert np.allclose(t.ADR * t.Occ / 100, t.Rev_per_calendar_night)
    return save("monthly", t.reset_index())


def segments(f, ref):
    f = f.copy()
    f["Bedroom_band"] = f.Bedrooms.map(
        lambda n: "Missing" if pd.isna(n) else "4+ BHK" if n >= 4 else f"{n:.0f} BHK"
    )
    f["Review_band"] = pd.cut(
        f.Reviews, [0, 24, 49, 99, np.inf], labels=["1–24", "25–49", "50–99", "100+"]
    )
    rows = []
    for key in [
        "room_type",
        "Property_Type",
        "Bedroom_band",
        "Superhost",
        "Review_band",
        "Price_Tag",
    ]:
        frame = ref if key == "room_type" else f
        for label, x in frame.groupby(key, observed=True, dropna=False):
            rows.append(
                [
                    key,
                    str(label),
                    len(x),
                    tier(len(x)),
                    x.ADR.median(),
                    x.Occ.median(),
                    x.Monthly.median(),
                    x.ADR.mean(),
                    x.Monthly.mean(),
                ]
            )
    # Compare only within shared locality × bedrooms cells. One difference per cell.
    paired = []
    for (area, bhk), x in f[f.Locality != "Unmapped"].groupby(["Locality", "Bedrooms"]):
        if x.Superhost.nunique() != 2:
            continue
        a, b = x[x.Superhost], x[~x.Superhost]
        paired.append(
            [
                area,
                bhk,
                len(a),
                len(b),
                a.ADR.median() - b.ADR.median(),
                a.Monthly.median() - b.Monthly.median(),
            ]
        )
    save(
        "host_pairs",
        pd.DataFrame(
            paired,
            columns=[
                "Locality",
                "Bedrooms",
                "Super_N",
                "Other_N",
                "ADR_delta",
                "Monthly_delta",
            ],
        ),
    )
    return save(
        "segments",
        pd.DataFrame(
            rows,
            columns=[
                "Feature",
                "Segment",
                "N",
                "Tier",
                "Median_ADR",
                "Median_Occ",
                "Median_Monthly",
                "Mean_ADR",
                "Mean_Monthly",
            ],
        ),
    )


def pricing(f):
    # Stronger screen than the area tag. Exclude the subject from peer comparisons.
    rows = []
    for _, x in f.iterrows():
        peers = f[
            (f.Locality == x.Locality)
            & (f.Bedrooms == x.Bedrooms)
            & (f.Listing_ID != x.Listing_ID)
            & (f.Locality != "Unmapped")
        ]
        ratio = x.ADR / peers.ADR.median() if len(peers) >= 2 else np.nan
        gap = x.Occ - peers.Occ.median() if len(peers) >= 2 else np.nan
        action = "No signal"
        if pd.isna(ratio) or x.Price_Tag == "Insufficient peers":
            action = "Insufficient peers"
        elif x.Price_Tag == "Underpriced" and ratio < 0.90 and gap > 0:
            action = "Review for higher rate"
        elif x.Price_Tag == "Overpriced" and ratio > 1.10 and gap < 0:
            action = "Review for lower rate"
        rows.append(
            [
                x.Listing_ID,
                x.Locality,
                x.Bedrooms,
                x.Price_Tag,
                x.Price_to_Benchmark_Ratio,
                x.ADR,
                x.Occ,
                len(peers),
                ratio,
                gap,
                action,
                x.Review_Required,
                x.Rent_Match,
                x.Revenue_Check,
            ]
        )
    return save(
        "pricing",
        pd.DataFrame(
            rows,
            columns=[
                "Listing_ID",
                "Locality",
                "BHK",
                "Tag",
                "Area_ratio",
                "ADR",
                "Occ",
                "Other_peers",
                "Peer_ratio",
                "Occ_gap_pp",
                "Action",
                "Review",
                "Lease_match",
                "Revenue_check",
            ],
        ),
    )


def main():
    OUT.mkdir(exist_ok=True)
    f, s, d, ref = read()
    loc = localities(f, d, ref)
    stress = sensitivity(f)
    m = monthly(s)
    seg = segments(f, ref)
    prices = pricing(f)
    plot_months(m)
    plot_spreads(loc, stress)
    plot_segments(seg)
    print(loc.groupby("Tier").N.agg(["size", "sum"]))
    print("Passed Top Picks gate", int(loc.Top_Pick.sum()))
    print(stress.head(12).round(2).to_string(index=False))
    print(m.round(2).to_string(index=False))
    print(seg.round(2).to_string(index=False))
    print(
        prices[prices.Action.str.startswith("Review")].round(2).to_string(index=False)
    )


# Chart labels and extrema come from the exported data. No live services required.
def canvas(title, subtitle, h=7):
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": GREY,
            "ytick.color": GREY,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.spines.bottom": False,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
        }
    )
    fig = plt.figure(figsize=(12, h), facecolor="white")
    fig.text(0.045, 0.947, title, fontsize=19, weight="bold", va="top")
    fig.text(0.045, 0.878, subtitle, fontsize=10.5, color=GREY, va="top")
    return fig


def finish(fig, name, foot):
    fig.text(0.045, 0.038, foot, fontsize=9, color=GREY)
    fig.savefig(OUT / (name + ".png"), dpi=155)
    plt.close(fig)


def plot_months(m):
    fig = canvas(
        "One year of rates, occupancy and revenue",
        "Hyderabad  /  Entire homes  •  Monthly calendar, including zero-booking months  •  Dots mark the high and low in each series",
        8,
    )
    t = np.arange(len(m))
    labels = m.Month.dt.strftime("%b\n%Y")
    for i, (col, label, unit) in enumerate(
        [
            ("ADR", "Booked rate", "INR / night"),
            ("Occ", "Occupancy", "% of calendar nights"),
            ("Per_home", "Gross revenue", "INR / home"),
        ]
    ):
        ax = fig.add_axes([0.205, 0.605 - 0.225 * i, 0.75, 0.175])
        y = m[col]
        ax.fill_between(t, y, y.min() - 0.25 * np.ptp(y), color=BLUE, alpha=0.05)
        ax.plot(t, y, color=BLUE, lw=2.4, marker="o", ms=4)
        for j, c, dy in [(y.idxmax(), TEAL, 12), (y.idxmin(), RED, -15)]:
            ax.scatter(j, y[j], s=48, c=c, zorder=5)
            ax.annotate(
                (f"{y[j]:.1f}%" if col == "Occ" else f"{y[j]:,.0f}"),
                (j, y[j]),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va="center",
                color=c,
                weight="bold",
            )
        ax.set_xticks(t, labels if i == 2 else [""] * len(t))
        ax.set_ylim(y.min() - 0.36 * np.ptp(y), y.max() + 0.38 * np.ptp(y))
        ax.set_yticks([])
        ax.grid(axis="x", alpha=0.17)
        ax.text(-0.21, 0.55, label, transform=ax.transAxes, fontsize=12, weight="bold")
        ax.text(-0.21, 0.34, unit, transform=ax.transAxes, color=GREY, fontsize=9)
    finish(
        fig,
        "seasonality",
        f"AirROI  •  {m.Listings_N.min()}–{m.Listings_N.max()} observed homes per month. Separate vertical scales. A single annual cycle cannot establish a recurring pattern.",
    )


def plot_spreads(loc, stress):
    fig = canvas(
        "How much surplus survives a higher lease?",
        "Median monthly spread in INR  •  After 21% modelled costs  •  Grey rows have fewer than five homes",
    )
    x = loc.set_index("Locality").loc[CITIES]
    ax = fig.add_axes([0.235, 0.175, 0.595, 0.55])
    ax.axvline(0, lw=1, color=INK)
    for i, (name, r) in enumerate(x.iterrows()):
        c = TEAL if r.N >= MIN_N else GREY
        ax.plot([r.Median_Spread, r.Median_Stress], [i, i], lw=3, color=c, alpha=0.4)
        ax.scatter(r.Median_Spread, i, s=80, c=c, zorder=4)
        ax.scatter(
            r.Median_Stress,
            i,
            s=63,
            marker="D",
            color=RED if r.N >= MIN_N else GREY,
            zorder=4,
        )
        ax.text(
            1.04,
            i,
            f"{r.Median_Spread:+,.0f}",
            transform=ax.get_yaxis_transform(),
            va="center",
            weight="bold",
            color=c,
        )
        ax.text(
            1.18,
            i,
            f"{r.Median_Stress:+,.0f}",
            transform=ax.get_yaxis_transform(),
            va="center",
            color=INK,
        )
    ax.set_yticks(
        range(len(x)), [f"{name}   (n={int(r.N)})" for name, r in x.iterrows()]
    )
    ax.set_ylim(len(x) - 0.5, -0.5)
    ax.set_xlim(-22000, 8000)
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="x", alpha=0.18)
    ax.text(1.04, 1.04, "Base", transform=ax.transAxes, color=TEAL, weight="bold")
    ax.text(1.18, 1.04, "+20%", transform=ax.transAxes, color=RED, weight="bold")
    fig.text(0.235, 0.77, "●  Base rent", color=TEAL, weight="bold")
    fig.text(0.4, 0.77, "◆  Rent raised 20%", color=RED, weight="bold")
    finish(
        fig,
        "leases",
        "Rent vintage unknown  •  The shock is a sensitivity test. Rents are asking benchmarks, and the sample count does not measure citywide competition.",
    )


def plot_segments(seg):
    fig = canvas(
        "Nightly rates and monthly receipts by segment",
        "Median INR  •  Groups with at least five homes  •  Bars use separate scales  •  Differences are descriptive",
        9,
    )
    sub = seg[
        (seg.N >= 5)
        & (~seg.Feature.isin(["Price_Tag", "room_type"]))
        & (seg.Segment != "Missing")
    ].copy()
    labs = sub.Segment.replace({"True": "Superhost", "False": "Other host"}).astype(str)
    labs = (
        labs.where(sub.Feature != "Review_band", labs + " reviews")
        + "   ("
        + sub.N.astype(str)
        + ")"
    )
    for j, (col, label, c) in enumerate(
        [("Median_ADR", "ADR / night", BLUE), ("Median_Monthly", "Gross / month", TEAL)]
    ):
        ax = fig.add_axes([0.265 + 0.355 * j, 0.105, 0.32, 0.68])
        y = np.arange(len(sub))
        ax.barh(y, sub[col], height=0.48, color=c)
        ax.set_yticks(y, labs if j == 0 else [""] * len(y))
        ax.set_xticks([])
        ax.invert_yaxis()
        ax.set_xlim(0, sub[col].max() * 1.28)
        for i, v in enumerate(sub[col]):
            ax.text(v + 0.023 * sub[col].max(), i, f"{v:,.0f}", va="center", fontsize=9)
            if i and sub.Feature.iloc[i] != sub.Feature.iloc[i - 1]:
                ax.axhline(i - 0.5, color="#dfe6ef")
        ax.set_title(label, loc="left", color=c, weight="bold", pad=6)
    finish(
        fig,
        "segments",
        "Counts in parentheses  •  Homes appear in multiple segment groups. Four missing bedroom counts are omitted from the bedroom comparison only.",
    )


if __name__ == "__main__":
    main()
