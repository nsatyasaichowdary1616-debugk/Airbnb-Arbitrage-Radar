"""Airbnb Arbitrage Radar | Hyderabad | Phase 2. Python 3.10+."""

import argparse
import csv
import gzip
import io
import re
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

# Scenario assumptions, not observed FX or fee quotes. All costs are shares of gross.
USD_TO_INR = 85.0
COSTS = {"Platform": 0.03, "Utilities": 0.06, "Cleaning": 0.08, "Maintenance": 0.04}
WEIGHTS = {"Yield": 0.35, "Occupancy": 0.30, "Affordability": 0.25, "Competition": 0.10}
MIN_RENTS = 5
MAX_KM = 1.5
NEIGHBORS = 15
MIN_SHARE = 0.40
LO, HI = 0.01, 0.99
ROOT = Path(__file__).resolve().parent
FILES = {
    "listings": "part-00633-309568b5-c920-4145-8d4f-ceba05b66a72.c000",
    "history": "part-00633-105da2c0-e18a-4a05-977b-3b993414a3ee.c000",
    "forward": "part-00633-a80ace59-8a24-433c-875b-f0d55a8950bc.c000",
    "reviews": "part-00633-c407fd83-df8d-43ab-bf6f-030b1803c76f.c000",
    "rent": "hyd_v2",
    "secondary": "Hyderabad_House_Data",
}
KEYS = {
    "listings": ["listing_id"],
    "rent": ["id"],
    "secondary": [],
    **{k: ["listing_id", "date"] for k in ["history", "forward", "reviews"]},
}
REQUIRED = {
    "listings": "room_type num_reviews latitude longitude bedrooms currency ttm_revenue_native ttm_revenue ttm_avg_rate_native ttm_avg_rate ttm_total_days ttm_reserved_days ttm_blocked_days listing_type superhost rating_overall",
    "history": "reserved_days vacant_days revenue native_revenue native_booked_rate_avg booked_rate_avg",
    "rent": "locality location rent_amount type_bhk propertyType active sharedAccomodation",
    "secondary": "Locality Price Bedrooms",
    "forward": "reserved_days",
    "reviews": "num_reviews",
}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


# 1. Preserve identifiers as text. Reject malformed rows rather than silently skipping.
def load(path, air=False):
    path = Path(path)
    compressed = path.suffix.lower() == ".gz"
    name = path.stem if compressed else path.name
    if name.lower().endswith((".parquet", ".pq")):
        if compressed:
            with gzip.open(path, "rb") as f:
                return pd.read_parquet(io.BytesIO(f.read()))
        return pd.read_parquet(path)
    check(name.lower().endswith(".csv"), "Expected CSV or Parquet, optionally gzipped")
    with (gzip.open if compressed else open)(path, "rb") as f:
        data = f.read()
    encodings = (
        ["utf-16"]
        if data.startswith((b"\xff\xfe", b"\xfe\xff"))
        else ["utf-8-sig", "cp1252", "latin1"]
    )
    for enc in encodings:
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"Unable to decode {path.name}")
    # AirROI quotes embedded in descriptions use backslash escapes.
    for escape in [chr(92), None] if air else [None, chr(92)]:
        try:
            rows = csv.reader(io.StringIO(text), escapechar=escape, strict=True)
            header = next(rows)
            if any(len(row) != len(header) for row in rows if row):
                continue
        except csv.Error:
            continue
        print(path.name, enc, "escape", repr(escape))
        return pd.read_csv(
            io.StringIO(text),
            escapechar=escape,
            dtype={"listing_id": "string", "id": "string"},
            low_memory=False,
        )
    raise ValueError(f"Inconsistent CSV quoting or column count in {name}")


def audit(raw, dest):
    frames = {}
    for label, stem in FILES.items():
        paths = [
            p
            for p in raw.iterdir()
            if p.name.lower()
            in {
                stem.lower() + s + g
                for s in (".csv", ".parquet", ".pq")
                for g in ("", ".gz")
            }
        ]
        if not paths and label in ("forward", "reviews", "secondary"):
            continue
        check(len(paths) == 1, f"Expected one {stem} input. Found {paths}")
        d = load(paths[0], label in ("listings", "history", "forward", "reviews"))
        d.columns = d.columns.str.strip()
        keys = KEYS[label]
        missing = set(keys + REQUIRED[label].split()) - set(d.columns)
        check(not missing and len(d) > 0, f"{label} empty or missing {missing}")
        for col in set(keys) & {"listing_id", "id"}:
            check(
                not pd.api.types.is_float_dtype(d[col]),
                "Re-export IDs as text or integers to preserve precision",
            )
            d[col] = d[col].astype("string").str.strip().replace("", pd.NA)
        print(
            label,
            "shape",
            d.shape,
            "duplicate rows",
            d.duplicated().sum(),
            "duplicate key extras",
            d.duplicated(keys).sum() if keys else "no stable ID",
        )
        if "date" in d:
            print(
                "range",
                d.date.min(),
                d.date.max(),
                "distinct listings",
                d.listing_id.nunique(),
            )
        stats = pd.DataFrame(
            {
                "type": d.dtypes.astype(str),
                "null_pct": d.isna().mean().mul(100).round(3),
                "distinct": d.nunique(),
            }
        )
        # No example text, owner names, URLs or reviewer IDs in diagnostics.
        numeric = d.select_dtypes("number").drop(
            columns=["host_id", "host_profile_id", "reviewers"], errors="ignore"
        )
        if not numeric.empty:
            stats = stats.join(numeric.describe().T)
        stats.to_csv(dest / (label + "_schema.csv"))
        print(stats.to_string())
        frames[label] = d
    return frames


# 2. Clean currencies, locality labels, supply and lease comparables.
def money(s, default="INR"):
    v = s.astype("string").str.strip().str.upper()
    usd = v.str.contains(r"USD|\$", na=False)
    inr = v.str.contains(r"INR|₹|^RS\.?", na=False)
    n = pd.to_numeric(
        v.str.replace(r"USD|INR|^RS\.?|[₹$,\s]", "", regex=True), errors="coerce"
    ).astype(float)
    factor = pd.Series(default, index=s.index, dtype="string").str.upper().str.strip()
    factor = factor.mask(usd, "USD").mask(inr, "INR").mask(usd & inr)
    return (n * factor.map({"USD": USD_TO_INR, "INR": 1.0})).replace(
        [np.inf, -np.inf], np.nan
    )


def inr(d, native, usd):
    primary = money(d[native], d.currency)
    return primary.fillna(money(d[usd], "USD"))


def locality(value):
    if pd.isna(value):
        return None
    s = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    s = re.sub(r",?\s+hyderabad(?:,?\s+telangana)?$", "", s)
    s = re.sub(r"[\s._-]+", " ", s).strip(" ,")
    key = s.replace(" ", "")
    if not s or s in {"hyderabad", "unknown", "na"}:
        return None
    return {
        "hiteccity": "HITEC City",
        "hitechcity": "HITEC City",
        "gachibowli": "Gachibowli",
        "gachibouli": "Gachibowli",
        "banjarahills": "Banjara Hills",
        "jubileehills": "Jubilee Hills",
        "madhapur": "Madhapur",
        "kondapur": "Kondapur",
        "tolichowki": "Toli Chowki",
        "serilingampalle": "Serilingampally",
        "ramachandrapuram": "Ramachandrapuram",
        "kphb": "KPHB",
    }.get(key, s.title())


def trim(df, col, label):
    check(not df.empty, f"No eligible rows for {label}")
    low, high = df[col].quantile([LO, HI])
    keep = df[col].between(low, high)
    print(
        label, "P01/P99", round(low, 2), round(high, 2), "excluded", int((~keep).sum())
    )
    return df.loc[keep].copy()


def rents(d):
    r = d.copy()
    r["Locality"] = r.locality.map(locality)
    r["Rent"] = money(r.rent_amount)
    r["Bedrooms"] = pd.to_numeric(
        r.type_bhk.astype(str).str.extract(r"^BHK(\d+)$")[0], errors="coerce"
    )
    ok = (
        r.active.astype(str).str.lower().isin(["true", "1"])
        & r.sharedAccomodation.astype(str).str.lower().isin(["false", "0"])
        & r.propertyType.eq("RENT")
        & r.id.notna()
        & r.Locality.notna()
        & r.Rent.gt(0)
    )
    r = r[ok].copy()
    conflicts = (
        r.groupby("id")[["Rent", "Bedrooms", "Locality", "location"]]
        .nunique(dropna=False)
        .max(axis=1)
        .gt(1)
    )
    print("Rent eligible", len(r), "conflicting ids excluded", int(conflicts.sum()))
    r = r[~r.id.isin(conflicts[conflicts].index)].drop_duplicates("id")
    coords = (
        r.location.str.split(",", n=1, expand=True)
        .reindex(columns=[0, 1])
        .apply(pd.to_numeric, errors="coerce")
    )
    r["lat"], r["lon"] = coords[0], coords[1]
    print("Distinct eligible rentals", len(r))
    return trim(r, "Rent", "Monthly rent")


def locate(listings, r):
    # One vote per distinct coordinate. A small radius limits cross-city assignments.
    spots = (
        r[r.lat.between(17, 18) & r.lon.between(78, 79)]
        .sort_values("Locality")
        .drop_duplicates(["lat", "lon"])
    )
    lat, lon = np.radians(spots.lat.to_numpy()), np.radians(spots.lon.to_numpy())
    labels = spots.Locality.to_numpy()

    def vote(row):
        a, b = np.radians([row.latitude, row.longitude])
        h = (
            np.sin((lat - a) / 2) ** 2
            + np.cos(a) * np.cos(lat) * np.sin((lon - b) / 2) ** 2
        )
        km = 12742 * np.arcsin(np.sqrt(h.clip(0, 1)))
        ix = np.flatnonzero(km <= MAX_KM)
        ix = ix[np.argsort(km[ix], kind="stable")[:NEIGHBORS]]
        if len(ix) < 3:
            return ["Unmapped", len(ix), np.nan, np.nan]
        counts = Counter(labels[ix]).most_common()
        name, n = counts[0]
        share = n / len(ix)
        if n < 3 or share < MIN_SHARE or (len(counts) > 1 and counts[1][1] == n):
            name = "Unmapped"
        return [name, len(ix), round(share * 100, 2), round(km[ix[-1]], 3)]

    return pd.DataFrame(
        [vote(x) for x in listings.itertuples()],
        index=listings.index,
        columns=["Locality", "Geo_Points", "Geo_Vote_Pct", "Geo_Radius_Km"],
    )


def supply(d, r):
    l = d.dropna(subset=["listing_id"]).drop_duplicates().copy()
    check(l.listing_id.is_unique, "Conflicting listing IDs")
    for col in [
        "latitude",
        "longitude",
        "bedrooms",
        "num_reviews",
        "ttm_reserved_days",
        "ttm_total_days",
        "ttm_blocked_days",
    ]:
        l[col] = pd.to_numeric(l[col], errors="coerce")
    days = l.ttm_total_days
    booked = l.ttm_reserved_days
    l["Sellable_Nights"] = days - l.ttm_blocked_days
    # AirROI lacks a current active flag. Require observed activity in the trailing window.
    ok = (
        l.room_type.eq("entire_home")
        & l.num_reviews.gt(0)
        & booked.gt(0)
        & days.between(1, 366)
        & l.ttm_blocked_days.ge(0)
        & booked.le(l.Sellable_Nights)
    )
    if "active" in l:
        ok &= l.active.astype(str).str.lower().isin(["true", "1"])
    l["Occupancy_Pct"] = 100 * booked / l.Sellable_Nights.where(l.Sellable_Nights > 0)
    # Preserve the sellable fraction when annualizing a shorter exposure window.
    l["Monthly_Sellable_Nights"] = (
        l.Sellable_Nights / days.where(days.gt(0)) * days.clip(lower=365) / 12
    )
    rev = inr(l, "ttm_revenue_native", "ttm_revenue")
    rate = inr(l, "ttm_avg_rate_native", "ttm_avg_rate")
    full = days.ge(365) & rev.gt(0)
    l["ADR_INR"] = (rev / booked.where(booked > 0)).where(rev.gt(0), rate)
    l["Revenue_Method"] = np.where(full, "TTM / 12", "Occupancy x ADR")
    l["Monthly_Gross_Revenue_INR"] = (rev / 12).where(
        full, l.ADR_INR * l.Occupancy_Pct / 100 * l.Monthly_Sellable_Nights
    )
    l["RevPAN_INR"] = l.Monthly_Gross_Revenue_INR / l.Monthly_Sellable_Nights.where(
        l.Monthly_Sellable_Nights > 0
    )
    l = l[ok & l.ADR_INR.gt(0)].copy()
    print("Active proxy reviewed whole units before trim", len(l))
    check(not l.empty, "No usable whole units")
    l = l.join(locate(l, r))
    l["Competition_Density"] = (
        l.groupby("Locality")
        .listing_id.transform("size")
        .where(l.Locality.ne("Unmapped"))
    )
    l = l.rename(
        columns={
            "bedrooms": "Bedrooms",
            "listing_id": "Listing_ID",
            "ttm_reserved_days": "Reserved_Nights",
            "ttm_blocked_days": "Blocked_Nights",
        }
    )
    return trim(l, "ADR_INR", "Whole-unit ADR")


# 3. Join only comparable lease segments. Never fill a missing lease with zero.
def features(l, r):
    known = r.dropna(subset=["Bedrooms"])
    exact = (
        known.groupby(["Locality", "Bedrooms"])
        .Rent.agg(BHK_Rent="median", BHK_N="size")
        .reset_index()
    )
    area = (
        r.groupby("Locality").Rent.agg(Area_Rent="median", Area_N="size").reset_index()
    )
    f = l.merge(
        exact, how="left", on=["Locality", "Bedrooms"], validate="many_to_one"
    ).merge(area, on="Locality", how="left", validate="many_to_one")
    matched = f.BHK_N.ge(MIN_RENTS)
    fallback = f.Area_N.ge(MIN_RENTS)
    f["Monthly_Rent_INR"] = f.BHK_Rent.where(matched, f.Area_Rent.where(fallback))
    f["Rent_Match"] = np.select(
        [matched, fallback], ["Locality + BHK", "Locality only"], default="Insufficient"
    )
    f["Rent_Sample_N"] = f.BHK_N.where(matched, f.Area_N).fillna(0).astype(int)
    f["Geo_Confidence"] = np.select(
        [f.Locality.eq("Unmapped"), f.Geo_Vote_Pct.ge(70)],
        ["Unmapped", "Higher agreement"],
        default="Review",
    )
    f["Review_Required"] = (
        ~matched
        | f.Geo_Confidence.ne("Higher agreement")
        | f.listing_type.str.contains("villa|farm|bungalow", case=False, na=False)
    )
    g = f.Monthly_Gross_Revenue_INR
    rent = f.Monthly_Rent_INR
    for name, share in COSTS.items():
        f[name + "_INR"] = g * share
    f["Est_Monthly_Expenses_INR"] = g * sum(COSTS.values())
    f["Est_Net_Arbitrage_Profit_INR"] = g - rent - f.Est_Monthly_Expenses_INR
    f["Break_Even_Occupancy_Pct"] = (
        100 * rent / (f.Monthly_Sellable_Nights * f.ADR_INR * (1 - sum(COSTS.values())))
    )
    f["Rent_to_Revenue_Ratio"] = rent / g
    f["Lease_Yield_Pct"] = 100 * f.Est_Net_Arbitrage_Profit_INR / rent
    group = f.groupby("Locality").ADR_INR
    valid = f.Locality.ne("Unmapped")
    f["ADR_Sample_N"] = group.transform("size").where(valid, 0)
    f["Locality_Median_ADR_INR"] = group.transform("median").where(valid)
    f["Price_to_Benchmark_Ratio"] = (f.ADR_INR / f.Locality_Median_ADR_INR).where(
        f.ADR_Sample_N.ge(3)
    )
    ratio = f.Price_to_Benchmark_Ratio
    f["Price_Tag"] = np.select(
        [ratio.isna(), ratio.lt(0.9), ratio.gt(1.1)],
        ["Insufficient peers", "Underpriced", "Overpriced"],
        default="Fair",
    )
    # Fixed bounds avoid unstable sample ranks. Rent burden and yield are correlated.
    parts = {
        "Yield": (f.Lease_Yield_Pct + 100) / 200,
        "Occupancy": f.Occupancy_Pct / 100,
        "Affordability": 1 - f.Rent_to_Revenue_Ratio,
        "Competition": 1 - (f.Competition_Density - 1) / 9,
    }
    for key, s in parts.items():
        f[key + "_Points"] = s.clip(0, 1) * 100 * WEIGHTS[key]
    f["Arbitrage_Opportunity_Score"] = sum(f[k + "_Points"] for k in WEIGHTS)
    return f


# 4. Historical listing-month panel. Forward snapshots and review events stay separate.
def calendar(d, listing, f):
    c = d.drop_duplicates().copy()
    c["Month"] = (
        pd.to_datetime(c.date, errors="raise").dt.to_period("M").dt.to_timestamp()
    )
    check(
        c.Month.notna().all()
        and c.listing_id.notna().all()
        and not c.duplicated(["listing_id", "Month"]).any(),
        "Missing/duplicate calendar key",
    )
    c = c.merge(
        listing[["listing_id", "currency"]].drop_duplicates(),
        how="left",
        on="listing_id",
        validate="many_to_one",
    )
    c["Booked"] = pd.to_numeric(c.reserved_days, errors="coerce")
    c["Vacant"] = pd.to_numeric(c.vacant_days, errors="coerce")
    c["Days"] = c.Booked + c.Vacant
    rate = inr(c, "native_booked_rate_avg", "booked_rate_avg")
    c["Revenue"] = inr(c, "native_revenue", "revenue").fillna(c.Booked * rate)
    ok = (
        c.Days.between(1, c.Month.dt.days_in_month)
        & c.Booked.ge(0)
        & c.Vacant.ge(0)
        & c.Revenue.ge(0)
        & c.Booked.mod(1).eq(0)
        & c.Vacant.mod(1).eq(0)
        & (c.Booked.gt(0) == c.Revenue.gt(0))
    )
    print("Invalid calendar rows excluded", int((~ok).sum()))
    c = c[ok].rename(columns={"listing_id": "Listing_ID"})
    c = c.merge(f[["Listing_ID", "Locality"]], on="Listing_ID", validate="many_to_one")
    hist = c.groupby("Listing_ID").agg(
        History_Months=("Month", "nunique"),
        History_Revenue_INR=("Revenue", "sum"),
        History_Booked=("Booked", "sum"),
    )
    f = f.merge(hist, how="left", on="Listing_ID", validate="one_to_one")
    f["History_Months"] = f.History_Months.fillna(0).astype(int)
    f["TTM_Less_Calendar_INR"] = (
        f.Monthly_Gross_Revenue_INR * 12 - f.History_Revenue_INR
    )
    f["Revenue_Check"] = np.select(
        [
            f.Revenue_Method.ne("TTM / 12"),
            f.History_Months.ne(12),
            f.TTM_Less_Calendar_INR.abs().gt(100),
        ],
        ["Modelled", "Partial history", "Reconcile"],
        default="Within INR 100",
    )
    f["Review_Required"] |= f.Revenue_Check.ne("Within INR 100") | f.ADR_Sample_N.lt(3)
    print(
        "Calendar reconciliation before monthly tail trim",
        f.History_Months.value_counts().to_dict(),
        "months per listing",
        "absolute differences > INR 100:",
        int(f.TTM_Less_Calendar_INR.abs().gt(100).sum()),
    )
    # Keep genuine zero-booking months. Never impute missing calendar rows.
    c["Rate"] = c.Revenue / c.Booked.where(c.Booked.gt(0))
    paid = c[c.Booked.gt(0)]
    if len(paid) >= 50:
        c = pd.concat([trim(paid, "Rate", "Monthly booked ADR"), c[c.Booked.eq(0)]])
    s = c.groupby(["Month", "Locality"], as_index=False).agg(
        Listings_N=("Listing_ID", "size"),
        Reserved_Nights=("Booked", "sum"),
        Calendar_Nights=("Days", "sum"),
        Revenue_INR=("Revenue", "sum"),
    )
    s["Avg_ADR_INR"] = s.Revenue_INR / s.Reserved_Nights.where(s.Reserved_Nights.gt(0))
    s["Avg_Occupancy_Pct"] = 100 * s.Reserved_Nights / s.Calendar_Nights
    s["Avg_Revenue_INR"] = s.Revenue_INR / s.Listings_N
    s["Month"] = s.Month.dt.strftime("%Y-%m-%d")
    print(
        "Retained listing-months",
        len(c),
        "zero-booking months",
        int(c.Booked.eq(0).sum()),
    )
    return f, s


def validate(dim, f, s):
    check(not f.empty and not s.empty, "Empty listing or seasonality fact")
    check(f.Listing_ID.is_unique and f.Listing_ID.notna().all(), "Listing key")
    check(dim.Locality_ID.is_unique and dim.Locality.is_unique, "Locality key")
    check(not s.duplicated(["Month", "Locality_ID"]).any(), "Seasonality grain")
    for df in [s, f]:
        check(df.Locality_ID.isin(dim.Locality_ID).all(), "Orphan key")
        check(
            not np.isinf(df.select_dtypes("number").to_numpy(dtype=float)).any(),
            "Infinite values",
        )
    check(
        f.Occupancy_Pct.between(0, 100).all()
        and s.Avg_Occupancy_Pct.between(0, 100).all(),
        "Occupancy range",
    )
    check(f.Arbitrage_Opportunity_Score.dropna().between(0, 100).all(), "Score range")
    check(
        f.Arbitrage_Opportunity_Score.isna().equals(f.Monthly_Rent_INR.isna()),
        "Score eligibility",
    )
    check(
        np.allclose(f.RevPAN_INR, f.ADR_INR * f.Occupancy_Pct / 100), "RevPAN identity"
    )
    check(
        np.allclose(
            f.Monthly_Gross_Revenue_INR
            - f.Monthly_Rent_INR
            - f.Est_Monthly_Expenses_INR,
            f.Est_Net_Arbitrage_Profit_INR,
            equal_nan=True,
        ),
        "Profit identity",
    )
    check(
        np.allclose(s.Avg_Revenue_INR * s.Listings_N, s.Revenue_INR),
        "Calendar identity",
    )
    check(s.Avg_ADR_INR.isna().equals(s.Reserved_Nights.eq(0)), "Missing booked ADR")


def run(raw, out):
    check(
        USD_TO_INR > 0
        and all(0 <= x < 1 for x in COSTS.values())
        and sum(COSTS.values()) < 1,
        "Check cost and FX assumptions",
    )
    check(
        np.isclose(sum(WEIGHTS.values()), 1) and min(WEIGHTS.values()) >= 0,
        "Weights must sum to one",
    )
    dest = (out.parent.parent if out.parent.name == "data" else out.parent) / "audit"
    dest.mkdir(exist_ok=True, parents=True)
    d = audit(raw, dest)
    print("Scenario assumptions", USD_TO_INR, COSTS, WEIGHTS)
    print(
        "Listing currencies",
        d["listings"].currency.value_counts(dropna=False).to_dict(),
    )
    print(
        "Historical months per original listing",
        d["history"].groupby("listing_id").date.nunique().value_counts().to_dict(),
    )
    if "forward" in d:
        check(
            pd.to_datetime(d["history"].date).max()
            < pd.to_datetime(d["forward"].date).min(),
            "Overlapping calendar extracts",
        )
    r = rents(d["rent"])
    l = supply(d["listings"], r)
    f = features(l, r)
    f, s = calendar(d["history"], d["listings"], f)
    # dimension and safe allow-list exclude names, contact information and coordinates.
    dim = f.groupby("Locality", as_index=False).agg(
        Competition_Density=("Competition_Density", "first"),
        Locality_Median_ADR_INR=("Locality_Median_ADR_INR", "first"),
        ADR_Sample_N=("ADR_Sample_N", "first"),
        Rent_Observations=("Area_N", "first"),
        All_BHK_Median_Rent_INR=("Area_Rent", "first"),
    )
    dim.insert(0, "Locality_ID", np.arange(1, len(dim) + 1))
    keys = dim[["Locality_ID", "Locality"]]
    f = f.merge(keys, on="Locality", validate="many_to_one")
    s = s.merge(keys, on="Locality", validate="many_to_one")
    f = f.rename(
        columns={
            "listing_type": "Property_Type",
            "superhost": "Superhost",
            "rating_overall": "Rating",
            "num_reviews": "Reviews",
        }
    )
    cols = [
        "Listing_ID",
        "Locality_ID",
        "Locality",
        "Property_Type",
        "Bedrooms",
        "Superhost",
        "Rating",
        "Reviews",
        "Geo_Points",
        "Geo_Vote_Pct",
        "Geo_Radius_Km",
        "Geo_Confidence",
        "Review_Required",
        "Reserved_Nights",
        "Blocked_Nights",
        "Sellable_Nights",
        "Monthly_Sellable_Nights",
        "ADR_INR",
        "Occupancy_Pct",
        "RevPAN_INR",
        "Revenue_Method",
        "Monthly_Gross_Revenue_INR",
        "Monthly_Rent_INR",
        "Rent_Match",
        "Rent_Sample_N",
        "Platform_INR",
        "Utilities_INR",
        "Cleaning_INR",
        "Maintenance_INR",
        "Est_Monthly_Expenses_INR",
        "Est_Net_Arbitrage_Profit_INR",
        "Break_Even_Occupancy_Pct",
        "Lease_Yield_Pct",
        "Rent_to_Revenue_Ratio",
        "Locality_Median_ADR_INR",
        "ADR_Sample_N",
        "Price_to_Benchmark_Ratio",
        "Price_Tag",
        "Competition_Density",
        "Yield_Points",
        "Occupancy_Points",
        "Affordability_Points",
        "Competition_Points",
        "Arbitrage_Opportunity_Score",
        "History_Months",
        "History_Revenue_INR",
        "History_Booked",
        "TTM_Less_Calendar_INR",
        "Revenue_Check",
    ]
    f = f[cols].sort_values("Listing_ID")
    validate(dim, f, s)
    out.mkdir(exist_ok=True, parents=True)
    for name, df in [
        ("dim_locality", dim),
        ("fact_listings", f),
        ("fact_seasonality", s),
    ]:
        df.to_csv(
            out / (name + ".csv"),
            encoding="utf-8-sig",
            index=False,
            float_format="%.6f",
        )
        nulls = df.isna().sum()
        print(name, df.shape, "nonzero null counts", nulls[nulls.gt(0)].to_dict())
    print("Lease matches", f.Rent_Match.value_counts().to_dict())
    print("Top five by mean opportunity score (diagnostic only, show sample sizes)")
    top = (
        f.dropna(subset=["Arbitrage_Opportunity_Score"])
        .groupby("Locality")
        .agg(
            Mean_Score=("Arbitrage_Opportunity_Score", "mean"),
            Scored_N=("Listing_ID", "size"),
            Review_N=("Review_Required", "sum"),
        )
    )
    print(top.nlargest(5, "Mean_Score").round(2).to_string())
    print("Same diagnostic requiring at least 2 scored homes per locality")
    print(top[top.Scored_N.ge(2)].nlargest(5, "Mean_Score").round(2).to_string())
    print("All integrity checks passed.")
    return dim, f, s


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--out", type=Path, default=ROOT / "data/processed")
    args = parser.parse_args()
    run(args.raw, args.out)
