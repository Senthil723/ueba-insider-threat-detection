"""Synthetic checks for configurable, import-safe pipeline stages."""

import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.baseline import add_user_baselines
from src.config import Paths, get_paths
from src.features import build_daily_features
from src.run_pipeline import run_pipeline


class FeatureTests(unittest.TestCase):
    def test_outer_join_keeps_logon_usb_and_file_only_days(self):
        logon = pd.DataFrame(
            [
                {"date": "01/01/2020 08:00:00", "user": "A", "pc": "PC1", "activity": "Logon"},
                {"date": "01/01/2020 09:00:00", "user": "A", "pc": "PC2", "activity": "Logon"},
                {"date": "01/01/2020 10:00:00", "user": "A", "pc": "PC2", "activity": "Logoff"},
            ]
        )
        device = pd.DataFrame(
            [
                {"date": "01/01/2020 08:30:00", "user": "A", "activity": "Connect"},
                {"date": "01/01/2020 09:30:00", "user": "A", "activity": "Disconnect"},
                {"date": "01/02/2020 11:00:00", "user": "B", "activity": "Connect"},
            ]
        )
        files = pd.DataFrame(
            [
                {"date": "01/01/2020 08:45:00", "user": "A"},
                {"date": "01/01/2020 08:46:00", "user": "A"},
                {"date": "01/03/2020 12:00:00", "user": "C"},
            ]
        )

        features = build_daily_features(logon, device, files).set_index("user")

        self.assertEqual(features.index.tolist(), ["A", "B", "C"])
        self.assertEqual(
            features.loc["A", ["logon_count", "pcs_used", "usb_connects", "files_copied"]].tolist(),
            [2, 2, 1, 2],
        )
        self.assertEqual(features.loc["A", "first_logon"], 8.0)
        self.assertEqual(features.loc["A", "last_logon"], 9.0)
        self.assertEqual(features.loc["B", ["logon_count", "usb_connects", "files_copied"]].tolist(),
                         [0, 1, 0])
        self.assertTrue(pd.isna(features.loc["B", "first_logon"]))
        self.assertEqual(features.loc["C", ["logon_count", "usb_connects", "files_copied"]].tolist(),
                         [0, 0, 1])
        self.assertNotIn("day", logon.columns)


class BaselineTests(unittest.TestCase):
    def test_current_day_is_excluded_and_first_usb_requires_history(self):
        features = pd.DataFrame(
            [
                {
                    "user": "A",
                    "day": pd.Timestamp("2020-01-01") + pd.Timedelta(days=day),
                    "first_logon": 6.0 if day == 10 else 8.0,
                    "usb_connects": 1 if day in (10, 11) else 0,
                    "files_copied": 3 if day == 10 else 0,
                }
                for day in range(12)
            ]
        )

        baseline = add_user_baselines(features)
        spike = baseline.iloc[10]

        self.assertEqual(spike["past_days"], 10)
        self.assertTrue(baseline.iloc[:10]["first_logon_z"].isna().all())
        self.assertTrue(baseline.iloc[:10]["first_usb_use"].eq(0).all())
        self.assertEqual(spike["first_logon_z"], -4.0)
        self.assertEqual(spike["usb_connects_z"], 1.0)
        self.assertEqual(spike["files_copied_z"], 3.0)
        self.assertEqual(spike["first_usb_use"], 1)
        self.assertEqual(baseline.iloc[11]["first_usb_use"], 0)
        self.assertNotIn("past_days", features.columns)


class ConfigurationAndRunnerTests(unittest.TestCase):
    def test_cli_override_takes_precedence_over_environment(self):
        with patch.dict(os.environ, {
            "UEBA_DATA_DIR": "env-data",
            "UEBA_OUTPUT_DIR": "env-output",
            "UEBA_ANSWERS": "env-answers.csv",
        }):
            paths = get_paths(output_dir="cli-output")

        self.assertEqual(paths.data_dir, Path("env-data"))
        self.assertEqual(paths.output_dir, Path("cli-output"))
        self.assertEqual(paths.answers_path, Path("env-answers.csv"))

    def test_runner_passes_paths_and_stops_on_stage_failure(self):
        calls = []
        paths = Paths(Path("data"), Path("output"), Path("answers.csv"))

        def fake_runner(command, *, check, env):
            calls.append((Path(command[1]).name, check, env))
            if Path(command[1]).name == "baseline.py":
                raise subprocess.CalledProcessError(1, command)

        with redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                run_pipeline(paths, runner=fake_runner, executable="python")

        self.assertEqual([call[0] for call in calls], ["features.py", "baseline.py"])
        self.assertTrue(all(call[1] for call in calls))
        self.assertEqual(calls[0][2]["UEBA_DATA_DIR"], "data")
        self.assertEqual(calls[0][2]["UEBA_OUTPUT_DIR"], "output")
        self.assertEqual(calls[0][2]["UEBA_ANSWERS"], "answers.csv")

    def test_runner_orders_all_stages(self):
        called = []
        paths = Paths(Path("data"), Path("output"), Path("answers.csv"))

        def fake_runner(command, *, check, env):
            called.append(Path(command[1]).name)

        with redirect_stdout(io.StringIO()):
            run_pipeline(paths, runner=fake_runner, executable="python")

        self.assertEqual(called, ["features.py", "baseline.py", "model.py", "explain.py", "evaluate.py"])


if __name__ == "__main__":
    unittest.main()
