# Method and verification

## Public example

Open the extracted powerbi/Radar-Demo.pbip in Windows Desktop. A baseline of roughly ₹12,056 is expected for the fictional homes. Clear slicers and run Check-calendar.dax in DAX Query View to inspect 12 months. Confirm that the native report opens, the monthly chart renders and Back retains the screener selection.

The public model contains 34 generated whole homes, 10 extra private rooms, five labelled localities and 60 locality-month rows. Coordinates are illustrative. The generator writes only the data partitions of the bundled demo. Use a separate copy for changes.

From the repository root, these checks use only the Python 3.12 standard library.

```bash
python analysis/check_demo.py
python analysis/make_demo.py
python analysis/check_demo.py
```

## Reproducing the original research with authorized data

Place CSVs in analysis/data/raw using [the input names](../analysis/input_names.txt). Required files are the AirROI listings export starting with part-00633-309568b5, monthly history starting with part-00633-105da2c0 and hyd_v2.csv. Forward bookings, reviews and Hyderabad_House_Data.csv are optional diagnostics. The last file lacks a verified monthly rental basis.

Run from the repository root in an activated Python 3.12 environment.

```bash
python -m pip install -r analysis/requirements.txt
python -m unittest discover -s analysis -v
python analysis/phase2.py
python analysis/prepare_reference.py analysis/data/raw
python analysis/eda.py
python analysis/sensitivity.py
```

The analysis writes intermediate files under analysis/data/processed, diagnostics under analysis/audit and results under analysis/output. These commands do not overwrite the synthetic Power BI model. Changing the extract requires reviewing schema assumptions, thresholds and figures. Results in the README are tied to the original files.

## Measurement choices

- **Coverage.** Require a reviewed whole unit with reserved nights. There were 74 eligible homes before trimming the top and bottom ADR tails. Of 19,110 rental records, 17,821 remained after filters, deduplication and global 1st–99th percentile trimming. Trimming may exclude genuine luxury properties.
- **Location.** Use up to 15 distinct rental coordinates within 1.5 km. Require a unique winner with at least three votes and at least 40% support. Agreement below 70% triggers review. A boundary property may be assigned incorrectly.
- **Rent.** Use the area and bedroom median with five or more rental comparisons. Otherwise require five locality observations. Missing rent stays missing. Among the 47 bedroom-matched homes the base median spread was ₹480, falling to −₹2,252 at 20% higher rent.
- **Revenue.** Prefer INR receipts. Estimate ADR from booked nights and RevPAN from sellable nights. Monthly gross uses trailing receipts divided by 12 where available. Flag annual discrepancies over ₹100 against the full calendar history. Monthly charts use the separately cleaned panel and include zero-booking observations.
- **Operating assumptions.** Platform 3%, utilities 6%, cleaning 8% and maintenance 4% of gross. These are scenario inputs. Actual utilities can have fixed costs and cleaning depends on turnovers.
- **Ranking.** The score weights normalized yield 35%, occupancy 30%, affordability 25% and inverse observed supply 10%. Multiply by min(1, area sample / 20). This discounts small groups. It is a heuristic with overlapping inputs and no calibrated probability interpretation.
- **Shortlist.** Require at least five homes, five bedroom-level rent matches, three clear of review flags and positive median spread under 20% higher rent. This screen is fixed separately from the interactive lease controls.
- **Calendar.** Booked ADR divides pooled receipts by reservations measured in nights. Occupancy divides booked nights by calendar nights. Compare gross per observed home as cohort sizes change. A single December–November cycle cannot demonstrate repeatable seasonal demand.
