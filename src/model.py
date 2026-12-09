"""Score user-days with Isolation Forest and rank each user's highest day."""

import argparse
from datetime import date
from pathlib import Path

import pandas as pd


MIN_HISTORY = 10
MODEL_COLS = ["first_logon_z", "usb_connects_z", "files_copied_z", "first_usb_use"]


def _output_dir_from_config():
    # The package import supports tests; the direct import supports python src/model.py.
    try:
        from .config import get_paths
    except ImportError:
        from config import get_paths
    return get_paths().output_dir


def prepare_features(frame):
    """Apply the version 1 eligibility, clipping, and missing-value rules."""
    required = {"user", "day", "past_days", *MODEL_COLS}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"features are missing columns: {', '.join(missing)}")
    if frame["user"].isna().any() or frame["day"].isna().any():
        raise ValueError("features contain a missing user or day")

    feat = frame.copy()
    feat["day"] = pd.to_datetime(feat["day"], format="mixed", errors="raise").dt.normalize()
    feat["past_days"] = pd.to_numeric(feat["past_days"], errors="raise")
    if feat["past_days"].isna().any():
        raise ValueError("features contain a missing past_days value")
    feat = feat.loc[feat["past_days"] >= MIN_HISTORY].copy()
    if feat.empty:
        raise ValueError("no user-days have enough earlier history")
    if feat.duplicated(["user", "day"]).any():
        raise ValueError("features contain duplicate eligible user-days")

    for col in MODEL_COLS:
        feat[col] = pd.to_numeric(feat[col], errors="raise")
    feat["usb_connects_z"] = feat["usb_connects_z"].clip(lower=0)
    feat["files_copied_z"] = feat["files_copied_z"].clip(lower=0)
    feat[MODEL_COLS] = feat[MODEL_COLS].fillna(0)
    return feat


def split_temporal(feat, train_through):
    """Split eligible rows by an inclusive training cutoff, independent of labels."""
    cutoff = pd.Timestamp(train_through).normalize()
    if pd.isna(cutoff):
        raise ValueError("training cutoff must be a date")
    days = pd.to_datetime(feat["day"], format="mixed", errors="raise").dt.normalize()
    train = feat.loc[days <= cutoff].copy()
    later = feat.loc[days > cutoff].copy()
    train["day"] = days.loc[train.index]
    later["day"] = days.loc[later.index]
    if train.empty or later.empty:
        raise ValueError("training and later scoring periods must both contain eligible days")
    if train["day"].max() >= later["day"].min():
        raise ValueError("training and later scoring periods overlap")
    return train, later


def fit_isolation_forest(train):
    """Fit the fixed version 1 forest on the supplied eligible training rows."""
    from sklearn.ensemble import IsolationForest

    model = IsolationForest(
        n_estimators=200,
        contamination="auto",
        random_state=42,
        n_jobs=-1,
    )
    model.fit(train[MODEL_COLS])
    return model


def score_days(feat, model):
    """Score only the supplied rows; larger anomaly_score means more unusual."""
    scored = feat.copy()
    scored["anomaly_score"] = -model.score_samples(scored[MODEL_COLS])
    signals = scored[["first_logon_z", "usb_connects_z", "files_copied_z"]].abs()
    scored["top_signal"] = signals.idxmax(axis=1)
    scored.loc[scored["first_usb_use"] == 1, "top_signal"] = "first_usb_use"
    return scored


def rank_users(scored):
    """Rank users by their single highest scored day, as in version 1."""
    if scored.empty:
        raise ValueError("no scored user-days to rank")
    idx = scored.groupby("user")["anomaly_score"].idxmax()
    alerts = (
        scored.loc[idx, ["user", "day", "anomaly_score", "top_signal"]]
        .sort_values("anomaly_score", ascending=False)
        .reset_index(drop=True)
    )
    alerts["rank"] = alerts.index + 1
    return alerts


def _parse_cutoff(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("cutoff must be YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("cutoff must be YYYY-MM-DD")
    return parsed


def _report_and_save(scored, alerts, output_dir):
    print("user-days scored:", len(scored))
    print("users ranked:", len(alerts))
    print()
    print("daily anomaly score percentiles:")
    print(scored["anomaly_score"].describe(percentiles=[0.5, 0.9, 0.99, 0.999]))
    print()
    print("top 10 alerts (user IDs are in the saved file, not printed):")
    print(alerts.head(10).drop(columns="user").to_string(index=False))
    print()

    output_dir.mkdir(parents=True, exist_ok=True)
    scored.to_csv(output_dir / "features_scored.csv", index=False)
    alerts.to_csv(output_dir / "alerts_users.csv", index=False)
    print("saved to", output_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-through", type=_parse_cutoff, metavar="YYYY-MM-DD",
                        help="fit on eligible days through this date; score later days only")
    parser.add_argument("--temporal-output-dir", type=Path,
                        help="separate directory for temporal scored and ranked CSVs")
    args = parser.parse_args(argv)
    if args.temporal_output_dir is not None and args.train_through is None:
        parser.error("--temporal-output-dir requires --train-through")

    source_dir = _output_dir_from_config()
    raw = pd.read_csv(source_dir / "features_baseline.csv", parse_dates=["day"])
    eligible = raw.loc[pd.to_numeric(raw["past_days"], errors="raise") >= MIN_HISTORY]
    print("missing z-scores filled with 0:", int(eligible[MODEL_COLS].isna().sum().sum()))
    feat = prepare_features(raw)

    if args.train_through is None:
        train = feat
        to_score = feat
        output_dir = source_dir
    else:
        train, to_score = split_temporal(feat, args.train_through)
        output_dir = args.temporal_output_dir or (
            source_dir / f"temporal_train_through_{args.train_through.isoformat()}"
        )
        if output_dir.resolve() == source_dir.resolve():
            parser.error("temporal output directory must differ from the version 1 output directory")
        print("train through:", args.train_through.isoformat())
        print("eligible training user-days:", len(train))
        print("later eligible user-days to score:", len(to_score))
        print("training period:", train["day"].min().date(), "to", train["day"].max().date())
        print("scoring period:", to_score["day"].min().date(), "to", to_score["day"].max().date())
        print()

    model = fit_isolation_forest(train)
    scored = score_days(to_score, model)
    alerts = rank_users(scored)
    _report_and_save(scored, alerts, output_dir)


if __name__ == "__main__":
    main()
