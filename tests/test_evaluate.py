"""Small, synthetic checks for attack-window and daily-queue evaluation."""

import unittest

import pandas as pd

from src.evaluate import (
    _roc_auc_score,
    build_daily_queue,
    evaluate_attack_window_overlap,
    evaluate_daily_queue,
    prepare_answer_windows,
    windows_in_scored_period,
)


class AucTests(unittest.TestCase):
    def test_tied_scores_receive_half_credit(self):
        labels = [0, 1, 0, 1]
        scores = [0.1, 0.2, 0.2, 0.3]

        self.assertAlmostEqual(_roc_auc_score(labels, scores), 0.875)


class AnswerWindowTests(unittest.TestCase):
    def test_prepare_filters_release_and_normalizes_calendar_days(self):
        answers = pd.DataFrame(
            [
                {
                    "dataset": 4.2,
                    "user": "A",
                    "scenario": 1,
                    "start": "2020-01-10 23:59:00",
                    "end": "2020-01-12 00:01:00",
                },
                {
                    "dataset": 4.1,
                    "user": "OTHER_RELEASE",
                    "scenario": 2,
                    "start": "2020-01-01",
                    "end": "2020-01-02",
                },
            ]
        )

        windows = prepare_answer_windows(answers)

        self.assertEqual(windows["user"].tolist(), ["A"])
        self.assertEqual(windows.iloc[0]["start_day"], pd.Timestamp("2020-01-10"))
        self.assertEqual(windows.iloc[0]["end_day"], pd.Timestamp("2020-01-12"))

    def test_duplicate_users_are_rejected(self):
        answers = pd.DataFrame(
            [
                {"user": "A", "scenario": 1, "start": "2020-01-01", "end": "2020-01-02"},
                {"user": "A", "scenario": 2, "start": "2020-02-01", "end": "2020-02-02"},
            ]
        )

        with self.assertRaises(ValueError):
            prepare_answer_windows(answers)

    def test_reversed_window_is_rejected(self):
        answers = pd.DataFrame(
            [{"user": "A", "scenario": 1, "start": "2020-01-12", "end": "2020-01-10"}]
        )

        with self.assertRaises(ValueError):
            prepare_answer_windows(answers)

    def test_scored_period_includes_touching_boundaries_and_excludes_neighbors(self):
        answers = pd.DataFrame(
            [
                {"user": "BEFORE", "scenario": 1, "start": "2020-01-01", "end": "2020-01-09"},
                {"user": "FIRST", "scenario": 1, "start": "2020-01-01", "end": "2020-01-10"},
                {"user": "INSIDE", "scenario": 2, "start": "2020-01-12", "end": "2020-01-13"},
                {"user": "LAST", "scenario": 2, "start": "2020-01-20", "end": "2020-01-31"},
                {"user": "AFTER", "scenario": 3, "start": "2020-01-21", "end": "2020-01-31"},
            ]
        )
        scored = pd.DataFrame(
            [
                {"user": "A", "day": "2020-01-20 23:59:00", "anomaly_score": 0.8},
                {"user": "B", "day": "2020-01-10 00:01:00", "anomaly_score": 0.7},
            ]
        )

        cohort, first_day, last_day = windows_in_scored_period(answers, scored)

        self.assertEqual(cohort["user"].tolist(), ["FIRST", "INSIDE", "LAST"])
        self.assertEqual(first_day, pd.Timestamp("2020-01-10"))
        self.assertEqual(last_day, pd.Timestamp("2020-01-20"))

    def test_empty_scored_period_is_rejected(self):
        answers = pd.DataFrame(
            [{"user": "A", "scenario": 1, "start": "2020-01-10", "end": "2020-01-12"}]
        )
        scored = pd.DataFrame(columns=["day"])

        with self.assertRaises(ValueError):
            windows_in_scored_period(answers, scored)


class SelectedAlertTests(unittest.TestCase):
    def test_top_k_distinguishes_inclusive_boundaries_before_and_after(self):
        answers = pd.DataFrame(
            [
                {"user": user, "scenario": 1, "start": "2020-01-10", "end": "2020-01-12"}
                for user in "ABCD"
            ]
        )
        alerts = pd.DataFrame(
            [
                {"rank": 1, "user": "A", "day": "2020-01-10 00:01:00"},
                {"rank": 2, "user": "B", "day": "2020-01-12 23:59:00"},
                {"rank": 3, "user": "C", "day": "2020-01-09 23:59:00"},
                {"rank": 4, "user": "D", "day": "2020-01-13 00:01:00"},
                {"rank": 5, "user": "BENIGN", "day": "2020-01-11 00:00:00"},
            ]
        )

        result = evaluate_attack_window_overlap(alerts, answers, ks=(2, 4, 5))

        self.assertEqual(
            result[
                ["k", "insider_users", "within_window", "before_window", "after_window"]
            ].to_dict("records"),
            [
                {"k": 2, "insider_users": 2, "within_window": 2, "before_window": 0, "after_window": 0},
                {"k": 4, "insider_users": 4, "within_window": 2, "before_window": 1, "after_window": 1},
                {"k": 5, "insider_users": 4, "within_window": 2, "before_window": 1, "after_window": 1},
            ],
        )

    def test_top_k_with_no_insiders_has_zero_overlap(self):
        answers = pd.DataFrame(
            [{"user": "A", "scenario": 1, "start": "2020-01-10", "end": "2020-01-12"}]
        )
        alerts = pd.DataFrame([{"rank": 1, "user": "BENIGN", "day": "2020-01-11"}])

        result = evaluate_attack_window_overlap(alerts, answers, ks=(1,))

        self.assertEqual(
            result.loc[0, ["insider_users", "within_window", "before_window", "after_window"]].tolist(),
            [0, 0, 0, 0],
        )


class DailyQueueTests(unittest.TestCase):
    def test_nonpositive_daily_capacity_is_rejected(self):
        scored = pd.DataFrame(
            [{"user": "A", "day": "2020-01-01", "anomaly_score": 0.9}]
        )

        with self.assertRaises(ValueError):
            build_daily_queue(scored, top_n=0)

    def test_queue_limits_each_day_and_breaks_score_ties_by_user(self):
        scored = pd.DataFrame(
            [
                {"user": "C", "day": "2020-01-01 09:00", "anomaly_score": 0.8},
                {"user": "B", "day": "2020-01-01 10:00", "anomaly_score": 0.9},
                {"user": "A", "day": "2020-01-01 11:00", "anomaly_score": 0.9},
                {"user": "C", "day": "2020-01-02 09:00", "anomaly_score": 0.95},
                {"user": "A", "day": "2020-01-02 10:00", "anomaly_score": 0.7},
            ]
        )

        queue = build_daily_queue(scored, top_n=2)

        self.assertEqual(queue["user"].tolist(), ["A", "B", "C", "A"])
        self.assertEqual(
            pd.to_datetime(queue["day"]).dt.normalize().tolist(),
            [pd.Timestamp("2020-01-01")] * 2 + [pd.Timestamp("2020-01-02")] * 2,
        )

    def test_detection_counts_first_queued_day_and_delay(self):
        answers = pd.DataFrame(
            [
                {"user": "A", "scenario": 1, "start": "2020-01-03", "end": "2020-01-04"},
                {"user": "B", "scenario": 2, "start": "2020-01-03", "end": "2020-01-06"},
                {"user": "C", "scenario": 3, "start": "2020-01-05", "end": "2020-01-05"},
            ]
        )
        scored = pd.DataFrame(
            [
                {"user": "A", "day": "2020-01-01", "anomaly_score": 0.9},
                {"user": "BENIGN", "day": "2020-01-03", "anomaly_score": 0.99},
                {"user": "B", "day": "2020-01-03", "anomaly_score": 0.8},
                {"user": "B", "day": "2020-01-04", "anomaly_score": 0.9},
                {"user": "A", "day": "2020-01-04", "anomaly_score": 0.8},
                {"user": "C", "day": "2020-01-05", "anomaly_score": 0.95},
                {"user": "B", "day": "2020-01-05", "anomaly_score": 0.85},
                {"user": "B", "day": "2020-01-06", "anomaly_score": 0.88},
            ]
        )

        result = evaluate_daily_queue(scored, answers, top_n=1)

        self.assertEqual(result["days_scored"], 5)
        self.assertEqual(result["alerts_reviewed"], 5)
        self.assertEqual(result["within_window_alerts"], 3)
        self.assertEqual(result["distinct_insiders_detected"], 2)
        self.assertEqual(result["total_insiders"], 3)
        self.assertEqual(result["median_first_detection_delay_days"], 0.5)

    def test_no_in_window_detection_has_missing_delay(self):
        answers = pd.DataFrame(
            [{"user": "A", "scenario": 1, "start": "2020-01-03", "end": "2020-01-04"}]
        )
        scored = pd.DataFrame(
            [
                {"user": "A", "day": "2020-01-01", "anomaly_score": 0.9},
                {"user": "A", "day": "2020-01-05", "anomaly_score": 0.8},
            ]
        )

        result = evaluate_daily_queue(scored, answers, top_n=1)

        self.assertEqual(result["within_window_alerts"], 0)
        self.assertEqual(result["distinct_insiders_detected"], 0)
        self.assertTrue(pd.isna(result["median_first_detection_delay_days"]))


if __name__ == "__main__":
    unittest.main()
