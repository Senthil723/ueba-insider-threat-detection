"""Compare each user-day with that user's earlier active days."""

import numpy as np
import pandas as pd

if __package__:
    from .config import get_paths
else:
    from config import get_paths


MIN_HISTORY = 10
SETTINGS = (("first_logon", 0.5), ("usb_connects", 1.0), ("files_copied", 1.0))


def add_user_baselines(features, min_history=MIN_HISTORY):
    """Add past-day counts, deviation scores and first USB use without I/O."""
    feat = features.sort_values(["user", "day"]).reset_index(drop=True).copy()
    group = feat.groupby("user")
    feat["past_days"] = group.cumcount()

    def past_stat(col, how):
        # shift(1) excludes the current day from its own baseline.
        return group[col].transform(lambda s: getattr(s.shift(1).expanding(), how)())

    for col, floor in SETTINGS:
        mean = past_stat(col, "mean")
        std = past_stat(col, "std").fillna(0).clip(lower=floor)
        z = (feat[col] - mean) / std
        z[feat["past_days"] < min_history] = np.nan
        feat[f"{col}_z"] = z

    usb_before = group["usb_connects"].transform(lambda s: s.shift(1).fillna(0).cumsum())
    feat["first_usb_use"] = (
        (feat["usb_connects"] > 0)
        & (usb_before == 0)
        & (feat["past_days"] >= min_history)
    ).astype(int)
    return feat


def main():
    output_dir = get_paths().output_dir
    feat = pd.read_csv(output_dir / "features_daily.csv", parse_dates=["day"])
    feat = add_user_baselines(feat)
    z_cols = [f"{col}_z" for col, _ in SETTINGS]

    print("user-days:", len(feat))
    print("user-days with enough history:", (feat["past_days"] >= MIN_HISTORY).sum())
    first = feat[feat["first_usb_use"] == 1]
    print("first-time USB days:", len(first), "| users:", first["user"].nunique())
    print()
    print(feat[z_cols].describe(percentiles=[0.5, 0.9, 0.99]).T)
    print()
    for col in z_cols:
        print(col, "- days with |z| > 3:", (feat[col].abs() > 3).sum())

    feat.to_csv(output_dir / "features_baseline.csv", index=False)
    print("saved to", output_dir / "features_baseline.csv")


if __name__ == "__main__":
    main()
