"""Run python -m unittest -v after installing requirements."""

import gzip
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

import phase2 as p


class PipelineTests(unittest.TestCase):
    def test_money(self):
        s = pd.Series(
            ["₹1,23,456.50", "$20.50", "INR 1,200", None, "n/a", "USD 10", "Rs. 50"]
        )
        np.testing.assert_allclose(
            p.money(s),
            [
                123456.5,
                20.5 * p.USD_TO_INR,
                1200,
                np.nan,
                np.nan,
                10 * p.USD_TO_INR,
                50,
            ],
            equal_nan=True,
        )
        d = pd.DataFrame(
            dict(
                currency=["INR", "USD", "INR"], native=[110, 10, None], usd=[100, 9, 4]
            )
        )
        np.testing.assert_allclose(
            p.inr(d, "native", "usd"), [110, 10 * p.USD_TO_INR, 4 * p.USD_TO_INR]
        )

    def test_aliases(self):
        for x in [" Hitech City ", "Hi-Tech City", "HITEC City", "HI TEC CITY"]:
            self.assertEqual(p.locality(x), "HITEC City")
        self.assertIsNone(p.locality(None))

    def test_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            text = "listing_id,name\n0012,Café\n"
            (path / "a.csv.gz").write_bytes(gzip.compress(text.encode("cp1252")))
            d = p.load(path / "a.csv.gz")
            self.assertEqual(d.iloc[0].tolist(), ["0012", "Café"])
            d.to_parquet(path / "a.parquet", index=False)
            (path / "a.parquet.gz").write_bytes(
                gzip.compress((path / "a.parquet").read_bytes())
            )
            for ext in ("parquet", "parquet.gz"):
                self.assertEqual(
                    p.load(path / ("a." + ext)).iloc[0].tolist(), ["0012", "Café"]
                )
            (path / "broken.csv").write_text("id,price\n12,1,234\n")
            with self.assertRaises(ValueError):
                p.load(path / "broken.csv")

    def test_finance_and_missing_rent(self):
        d = pd.DataFrame(
            dict(
                Locality=["A", "A", "B"],
                Bedrooms=[2, 3, 1],
                Geo_Vote_Pct=[100] * 3,
                listing_type=["Entire home"] * 3,
                Monthly_Gross_Revenue_INR=[60000] * 3,
                Monthly_Sellable_Nights=[30] * 3,
                ADR_INR=[4000] * 3,
                Occupancy_Pct=[50] * 3,
                Competition_Density=[2, 2, 1],
            )
        )
        r = pd.DataFrame(
            dict(
                Locality=["A"] * 11,
                Bedrooms=[2] * 5 + [1] * 6,
                Rent=[30000] * 5 + [18000] * 6,
            )
        )
        f = p.features(d, r)
        self.assertEqual(
            f.Rent_Match.tolist(), ["Locality + BHK", "Locality only", "Insufficient"]
        )
        self.assertEqual(f.Monthly_Rent_INR.iloc[1], 18000)
        self.assertTrue(pd.isna(f.Arbitrage_Opportunity_Score.iloc[2]))
        self.assertAlmostEqual(f.Est_Net_Arbitrage_Profit_INR.iloc[0], 17400)
        self.assertAlmostEqual(
            f.Break_Even_Occupancy_Pct.iloc[0], 100 * 30000 / (120000 * 0.79)
        )
        self.assertTrue(f.Price_to_Benchmark_Ratio.isna().all())

    def test_zero_and_weighting(self):
        d = pd.DataFrame(
            dict(
                listing_id=["a", "b", "a"],
                date=["2025-01-01", "2025-01-01", "2025-02-01"],
                reserved_days=[1, 3, 0],
                vacant_days=[30, 28, 28],
                native_revenue=[1000, 9000, 0],
                revenue=[0] * 3,
                native_booked_rate_avg=[1000, 3000, None],
                booked_rate_avg=[None] * 3,
            )
        )
        listing = pd.DataFrame(dict(listing_id=["a", "b"], currency=["INR"] * 2))
        f = pd.DataFrame(
            dict(
                Listing_ID=["a", "b"],
                Locality=["A", "A"],
                Monthly_Gross_Revenue_INR=[10, 20],
                Review_Required=[False] * 2,
                Revenue_Method=["TTM / 12"] * 2,
                ADR_Sample_N=[2, 2],
            )
        )
        _, s = p.calendar(d, listing, f)
        self.assertEqual(s.Avg_ADR_INR.iloc[0], 2500)
        self.assertAlmostEqual(s.Avg_Occupancy_Pct.iloc[0], 400 / 62)
        self.assertTrue(pd.isna(s.Avg_ADR_INR.iloc[1]))
        self.assertEqual(s.Avg_Revenue_INR.iloc[1], 0)

    def test_partial_and_missing_ttm(self):
        row = dict(
            listing_id="1",
            room_type="entire_home",
            num_reviews=1,
            latitude=17.4,
            longitude=78.4,
            bedrooms=2,
            ttm_reserved_days=20,
            ttm_total_days=100,
            ttm_blocked_days=20,
            ttm_revenue_native=None,
            ttm_revenue=None,
            ttm_avg_rate_native=1000,
            ttm_avg_rate=None,
            currency="INR",
        )
        r = pd.DataFrame(
            dict(lat=[17.4, 17.401, 17.402], lon=[78.4] * 3, Locality=["Test"] * 3)
        )
        l = p.supply(
            pd.DataFrame([row, {**row, "listing_id": "2", "num_reviews": 0}]), r
        )
        self.assertEqual(len(l), 1)
        self.assertAlmostEqual(
            l.Monthly_Gross_Revenue_INR.iloc[0], 1000 * 20 / 100 * 365 / 12
        )
        self.assertEqual(l.Occupancy_Pct.iloc[0], 25)
