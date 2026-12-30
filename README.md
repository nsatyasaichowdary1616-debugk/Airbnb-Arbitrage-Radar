# Airbnb Arbitrage Radar — Hyderabad Edition

[![Play the 58-second Hyderabad rental case study](docs/radar-cover.jpg)](docs/radar.mp4)

**[Watch the film · 58 seconds](docs/radar.mp4)** · **[Download the Power BI project (ZIP)](https://github.com/nsatyasaichowdary1616-debugk/Airbnb-Arbitrage-Radar/archive/refs/heads/main.zip)** · [Browse report files](powerbi/)

The interactive demo uses 34 fictional homes. Extract the ZIP, then open `powerbi/Radar-Demo.pbip` in Power BI Desktop for Windows.

<details>
<summary>Film transcript and data notes</summary>

| Time | What the analysis shows |
|---|---|
| 00:00 | Can short stays cover the monthly lease on a Hyderabad home? |
| 00:11 | Of 100 listings, 72 whole homes qualified. I matched 60 to asking rents and deducted 21% of gross revenue for estimated operating costs. |
| 00:22 | Across those 60 homes, raising each asking rent by 10% reduced the median monthly spread from +₹1,028 to −₹330. The number with a surplus fell from 33 to 30. |
| 00:32 | In a separate test, I applied a flat ₹20,000 lease to eight Kondapur homes, cut occupancy by five percentage points and raised nightly rates by 10%. |
| 00:46 | The median remained positive at ₹2,645 per month. All eight revenue histories need reconciliation. |
| 00:52 | Verify current lease quotes and booking receipts. Each locality has fewer than 20 observations, rent dates are unknown, and setup costs, taxes and financing are excluded. |

The film uses AI-generated location scenes and animated reconstructions of the report with research-sample calculations. The downloadable report uses synthetic data. The citywide rent increase is a Python sensitivity test. The Power BI slider sets a fixed monthly lease.

</details>

**Could a small increase in rent erase the return on a short-term rental?** Across 60 homes with comparable asking rents, the median monthly operating surplus fell from **₹1,028 to −₹330** when I raised each rent benchmark by 10%.

[Power BI files](powerbi/) · [Analysis code](analysis/) · [Method and reproduction](docs/method.md) · [Calendar check](powerbi/Check-calendar.dax)

![Median monthly operating spread at four rent assumptions, starting at ₹1,028 and declining to a loss of ₹2,818 at 30% higher rent](docs/sensitivity.png)

> The findings below come from a small Hyderabad extract. The downloadable Power BI project uses **34 fictional homes** so reviewers can explore the same report without the original listing records. Its figures differ by design.

## Decision

**Verify current lease quotes and payout histories before shortlisting a property.** Only 9 of 60 matched homes cleared all review flags. Those nine had a median monthly loss of ₹7,629. The small subset also has a different property mix, so it cannot establish a citywide loss rate.

| Asking rent assumption | Median monthly spread | Homes above zero |
|---|---:|---:|
| Original benchmark | ₹1,028 | 33 / 60 |
| 10% higher | −₹330 | 30 / 60 |
| 20% higher | −₹1,818 | 25 / 60 |
| 30% higher | −₹2,818 | 24 / 60 |

The [sensitivity sweep](analysis/sensitivity.py) tested 301 assumptions. The median crossed zero between **8.1% and 8.2%** higher rent with bookings and operating costs held constant. This threshold depends on the sample and the unknown dates of the rent quotes.

**Kondapur merits a closer look.** Eight homes showed a median surplus of ₹2,455 at 20% higher rent. Using calendar receipts reduced it to ₹1,834. Every one of those homes had a discrepancy between annual and monthly revenue totals. No locality passed all screening rules.

## Try the report in 60 seconds

[Download the repository ZIP](https://github.com/nsatyasaichowdary1616-debugk/Airbnb-Arbitrage-Radar/archive/refs/heads/main.zip) and extract it fully. In Windows Power BI Desktop, open **powerbi/Radar-Demo.pbip** and choose **Home → Refresh** if prompted. Keep the adjacent folders together. No credentials or Python are needed for the report.

1. **Market Radar** — With filters clear, check 34 fictional homes. Choose Kondapur. Set lease to ₹20,000, occupancy to −5 percentage points and ADR to +10%. Compare the new monthly spread with the baseline.
2. **Pricing & Seasonality** — Clear the locality filter. Compare booked rates with calendar occupancy. The room comparison includes private rooms outside the lease analysis.
3. **Deal Screener** — Sort by net monthly spread. Check the area sample and audit status before opening a row.
4. **Property Unit Economics** — Right-click a listing ID and choose Drill through → Property Unit Economics. Reconcile gross revenue, lease, expenses and net. Use Back to return.

The three scenario controls use disconnected numeric tables. Zero lease restores the individual rent benchmarks. A positive lease applies **one fixed INR amount** to every selected home. Python applies the percentage shocks in the case study individually.

## How the model works

```mermaid
flowchart LR
    L[Locality] --> F[Listing snapshot]
    L --> S[Locality by month]
    M[Month] --> S
    L --> R[Room comparison]
    F --> D[Scenario measures]
    W[Lease, occupancy and rate inputs] -.-> D
```

The [Python pipeline](analysis/phase2.py) cleans prices, maps coordinates and constructs bedroom-level rent benchmarks. The [EDA](analysis/eda.py) checks alternative rent assumptions, revenue reconciliation and sample depth. The [Power BI model](powerbi/Radar.SemanticModel/model.bim) keeps monthly observations separate from listing economics.

For each home, monthly spread equals gross receipts × 0.79 minus rent. The report takes the median **after** calculating each home’s spread. The operating allowance excludes setup, taxes, deposits and financing.

## Evidence and limitations

- The supplied extract contained 100 listing records. After eligibility checks and rate trimming, 72 whole homes remained. Of these, 47 matched locality and bedroom count, 13 used broader locality rents and 12 lacked a defensible match.
- Of 30 mapped localities, 27 had fewer than five homes. Every locality had fewer than 20. Supply counts describe this extract only.
- The calendar has 362 locality-month observations across one cycle. Monthly occupancy uses calendar nights. Annual listing occupancy excludes blocked nights.

![Monthly rate, calendar occupancy and revenue per observed home in the original extract](docs/seasonality.png)

Six Python tests passed. The synthetic model was checked for keys, revenue, booked nights and spread arithmetic. Native rendering, slider and drill-through checks on the final public copy remain pending in Windows Desktop.

## Data access

AirROI Hyderabad exports and the residential asking-rent file hyd_v2.csv informed the case study. Their raw data and the original row-level model are excluded. The public project is a static DAX snapshot. Refresh recalculates the embedded example. [Reproduction instructions](docs/method.md) distinguish the analysis from the synthetic demo.
