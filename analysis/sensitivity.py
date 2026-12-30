"""Find the first negative sample median in 0.1 percentage point steps."""

from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

root = Path(__file__).resolve().parent
f = pd.read_csv(root / "data/processed/fact_listings.csv").dropna(
    subset=["Monthly_Rent_INR"]
)
if f.empty:
    raise ValueError("No homes with comparable rent")
rent = f.Monthly_Rent_INR.to_numpy()
gross = f.Monthly_Gross_Revenue_INR.to_numpy()
cost = f.Est_Monthly_Expenses_INR.to_numpy()
shocks = np.arange(301) / 10
net = gross - cost - rent * (1 + shocks[:, None] / 100)
trace = pd.DataFrame(
    dict(
        rent_change_pct=shocks,
        median_spread_inr=np.median(net, axis=1),
        positive_homes=(net > 0).sum(axis=1),
    )
)
out = root / "output"
out.mkdir(exist_ok=True)
trace.to_csv(out / "sensitivity.csv", index=False, float_format="%.4f")
below = trace.index[trace.median_spread_inr < 0]
if len(below):
    i = below[0]
    print(trace.iloc[max(0, i - 1) : i + 1].to_string(index=False))
fig, ax = plt.subplots(figsize=(11, 4.2), facecolor="#10131a")
fig.subplots_adjust(left=0.1, right=0.92, top=0.73, bottom=0.21)
ax.set_facecolor("#10131a")
fig.text(
    0.055,
    0.865,
    "How much higher rent can the typical home absorb?",
    color="white",
    weight="bold",
    fontsize=17,
)
fig.text(
    0.055,
    0.785,
    f"{len(f)} matched Hyderabad homes   /   Median monthly spread in INR   /   Gross receipts and operating costs held fixed",
    color="#bbc5d7",
    fontsize=11,
)
ax.axhline(0, color="#758197", ls="--", lw=1)
ax.plot(shocks, trace.median_spread_inr, color="#a78bfa", lw=3)
for i in [0, 100, 200, 300]:
    y = trace.median_spread_inr.iloc[i]
    color = "#a3e635" if y >= 0 else "#fb7185"
    ax.scatter(i / 10, y, s=60, color=color, zorder=5)
    ax.annotate(
        f"{y:+,.0f}",
        (i / 10, y),
        xytext=(0, 13),
        textcoords="offset points",
        ha="center",
        color=color,
        weight="bold",
        fontsize=12,
    )
ax.set_xticks(range(0, 31, 5))
ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:.0f}%"))
ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:,.0f}"))
ax.margins(x=0.03, y=0.2)
ax.tick_params(colors="#bbc5d7", length=0, pad=8)
ax.spines[:].set_visible(False)
ax.set_xlabel(
    "Increase over each home’s rental benchmark", color="#bbc5d7", labelpad=11
)
fig.savefig(out / "sensitivity.png", dpi=155)
