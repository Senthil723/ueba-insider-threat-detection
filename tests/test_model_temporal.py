import argparse
import unittest

import pandas as pd

from src.model import (
    MODEL_COLS,
    _parse_cutoff,
    prepare_features,
    rank_users,
    score_days,
    split_temporal,
)


class FakeForest:
    def __init__(self, sample_scores):
        self.sample_scores = sample_scores
        self.seen = None

    def score_samples(self, values):
        self.seen = values.copy()
        return pd.Series(self.sample_scores).to_numpy()


class TemporalModelTests(unittest.TestCase):
    def test_preparation_preserves_version_one_feature_rules(self):
        raw = pd.DataFrame({
            "user": ["a", "a", "a"],
            "day": ["2020-01-01", "2020-01-02", "2020-01-03"],
            "past_days": [9, 10, 11],
            "first_logon_z": [1.0, None, -2.0],
            "usb_connects_z": [2.0, -3.0, 4.0],
            "files_copied_z": [1.0, -5.0, None],
            "first_usb_use": [0, 0, 1],
        })
        prepared = prepare_features(raw)
        self.assertEqual(len(prepared), 2)
        self.assertEqual(prepared.iloc[0][MODEL_COLS].tolist(), [0.0, 0.0, 0.0, 0.0])
        self.assertEqual(prepared.iloc[1][MODEL_COLS].tolist(), [-2.0, 4.0, 0.0, 1.0])

    def test_temporal_split_includes_cutoff_only_in_training(self):
        raw = pd.DataFrame({
            "user": ["a", "a", "b"],
            "day": ["2020-01-01", "2020-01-02", "2020-01-03"],
            "past_days": [10, 11, 10],
            "first_logon_z": [0.0, 1.0, 2.0],
            "usb_connects_z": [0.0, 0.0, 0.0],
            "files_copied_z": [0.0, 0.0, 0.0],
            "first_usb_use": [0, 0, 0],
        })
        train, later = split_temporal(prepare_features(raw), "2020-01-02")
        self.assertEqual(len(train), 2)
        self.assertEqual(len(later), 1)
        self.assertLess(train["day"].max(), later["day"].min())
        self.assertTrue((train["day"] <= pd.Timestamp("2020-01-02")).all())
        self.assertTrue((later["day"] > pd.Timestamp("2020-01-02")).all())

    def test_temporal_split_rejects_empty_period(self):
        raw = pd.DataFrame({
            "user": ["a", "a"],
            "day": ["2020-01-01", "2020-01-02"],
            "past_days": [10, 11],
            "first_logon_z": [0.0, 1.0],
            "usb_connects_z": [0.0, 0.0],
            "files_copied_z": [0.0, 0.0],
            "first_usb_use": [0, 0],
        })
        with self.assertRaisesRegex(ValueError, "both contain eligible days"):
            split_temporal(prepare_features(raw), "2020-01-02")

    def test_only_later_rows_are_scored_and_ranked(self):
        raw = pd.DataFrame({
            "user": ["a", "a", "a", "b"],
            "day": ["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-03"],
            "past_days": [10, 11, 12, 10],
            "first_logon_z": [0.0, 1.0, 3.0, -4.0],
            "usb_connects_z": [0.0, 2.0, 1.0, 0.0],
            "files_copied_z": [0.0, 0.0, 0.0, 0.0],
            "first_usb_use": [0, 0, 1, 0],
        })
        _, later = split_temporal(prepare_features(raw), "2020-01-01")
        forest = FakeForest([-0.3, -0.8, -0.6])
        scored = score_days(later, forest)
        alerts = rank_users(scored)
        self.assertEqual(len(forest.seen), 3)
        self.assertEqual(len(scored), 3)
        self.assertEqual(alerts["user"].tolist(), ["a", "b"])
        self.assertEqual(alerts["day"].iloc[0], pd.Timestamp("2020-01-03"))
        self.assertEqual(alerts["top_signal"].iloc[0], "first_usb_use")
        self.assertEqual(alerts["rank"].tolist(), [1, 2])

    def test_cutoff_requires_iso_calendar_date(self):
        self.assertEqual(_parse_cutoff("2020-09-14").isoformat(), "2020-09-14")
        with self.assertRaises(argparse.ArgumentTypeError):
            _parse_cutoff("09/14/2020")


if __name__ == "__main__":
    unittest.main()
