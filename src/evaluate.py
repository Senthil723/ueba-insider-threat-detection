"""Evaluate retrospective user rankings and a daily analyst queue."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .config import get_paths
else:
    from config import get_paths

TOP_K = (10, 25, 50, 100, 200)


def _require_columns(frame, columns, name):
    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{name} is missing columns: {', '.join(missing)}")


def _require_users(frame, name, unique=False):
    if frame["user"].isna().any() or frame["user"].astype(str).str.strip().eq("").any():
        raise ValueError(f"{name} contains a missing user")
    if unique and frame["user"].duplicated().any():
        raise ValueError(f"{name} contains duplicate users")


def _calendar_days(values, name):
    days = pd.to_datetime(values, format="mixed", dayfirst=False, errors="raise").dt.normalize()
    if days.isna().any():
        raise ValueError(f"{name} contains a missing date")
    return days


def prepare_answer_windows(key):
    """Return one r4.2 window per insider, with inclusive calendar-day bounds.

    A key with start_day/end_day can be passed back to the evaluation functions.
    The raw answer file has dataset, user, scenario, start, and end columns.
    """
    _require_columns(key, ["user", "scenario"], "answer key")
    if "dataset" in key.columns:
        key = key.loc[pd.to_numeric(key["dataset"], errors="coerce").eq(4.2)]
    if key.empty:
        raise ValueError("answer key has no r4.2 insiders")
    _require_users(key, "answer key", unique=True)
    if key["scenario"].isna().any():
        raise ValueError("answer key contains a missing scenario")

    result = key[["user", "scenario"]].copy()
    if {"start_day", "end_day"}.issubset(key.columns):
        result["start_day"] = _calendar_days(key["start_day"], "answer key start_day")
        result["end_day"] = _calendar_days(key["end_day"], "answer key end_day")
    else:
        _require_columns(key, ["start", "end"], "answer key")
        for column in ("start", "end"):
            parsed = pd.to_datetime(key[column], format="mixed", dayfirst=False, errors="raise")
            if parsed.isna().any():
                raise ValueError(f"answer key contains a missing {column}")
            result[f"{column}_day"] = parsed.dt.normalize()

    if (result["start_day"] > result["end_day"]).any():
        raise ValueError("answer key contains a window whose start follows its end")
    return result.reset_index(drop=True)


def windows_in_scored_period(key, scored):
    """Keep attack windows that overlap the scored calendar-date range."""
    windows = prepare_answer_windows(key)
    _require_columns(scored, ["day"], "scored days")
    if scored.empty:
        raise ValueError("scored days is empty")
    days = _calendar_days(scored["day"], "scored days day")
    first_day, last_day = days.min(), days.max()
    overlapping = windows.loc[
        (windows["start_day"] <= last_day) & (windows["end_day"] >= first_day)
    ].reset_index(drop=True)
    return overlapping, first_day, last_day


def _prepare_alerts(alerts, require_score=True):
    required = ["user", "day", "rank"] + (["anomaly_score"] if require_score else [])
    _require_columns(alerts, required, "alerts")
    if alerts.empty:
        raise ValueError("alerts is empty")
    _require_users(alerts, "alerts", unique=True)
    result = alerts.copy()
    result["day"] = _calendar_days(result["day"], "alerts day")
    result["rank"] = pd.to_numeric(result["rank"], errors="raise")
    if require_score:
        result["anomaly_score"] = pd.to_numeric(result["anomaly_score"], errors="raise")
    if (result["rank"].isna().any() or (result["rank"] < 1).any()
            or (result["rank"] % 1 != 0).any() or result["rank"].duplicated().any()):
        raise ValueError("alerts contains invalid or duplicate ranks")
    if require_score and not np.isfinite(result["anomaly_score"]).all():
        raise ValueError("alerts contains an invalid anomaly score")
    return result.sort_values("rank").reset_index(drop=True)


def evaluate_attack_window_overlap(alerts, key, ks=TOP_K):
    """Count ranked insiders whose selected alert day is before/inside/after the key window."""
    ranked = _prepare_alerts(alerts, require_score=False)
    windows = prepare_answer_windows(key)
    matched = ranked[["user", "day", "rank"]].merge(
        windows[["user", "start_day", "end_day"]], on="user", how="inner", validate="one_to_one"
    )
    rows = []
    for k in ks:
        if not isinstance(k, int) or k < 1:
            raise ValueError("top-k values must be positive integers")
        sub = matched.loc[matched["rank"] <= k]
        rows.append({
            "k": k,
            "insider_users": len(sub),
            "within_window": int(sub["day"].between(sub["start_day"], sub["end_day"]).sum()),
            "before_window": int((sub["day"] < sub["start_day"]).sum()),
            "after_window": int((sub["day"] > sub["end_day"]).sum()),
        })
    return pd.DataFrame(rows)


def build_daily_queue(scored, top_n=10):
    """Select the N highest-scoring user-days for each calendar day."""
    if not isinstance(top_n, int) or top_n < 1:
        raise ValueError("daily top N must be a positive integer")
    _require_columns(scored, ["user", "day", "anomaly_score"], "scored days")
    _require_users(scored, "scored days")
    queue = scored[["user", "day", "anomaly_score"]].copy()
    queue["day"] = _calendar_days(queue["day"], "scored days day")
    queue["anomaly_score"] = pd.to_numeric(queue["anomaly_score"], errors="raise")
    if not np.isfinite(queue["anomaly_score"]).all():
        raise ValueError("scored days contains an invalid anomaly score")
    if queue.duplicated(["user", "day"]).any():
        raise ValueError("scored days contains duplicate user-days")
    queue["_user_sort"] = queue["user"].astype(str)
    queue = queue.sort_values(
        ["day", "anomaly_score", "_user_sort"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    queue = queue.groupby("day", sort=False).head(top_n)
    return queue.drop(columns="_user_sort").reset_index(drop=True)


def evaluate_daily_queue(scored, key, top_n=10):
    """Summarize a retrospective daily top-N queue against key date windows."""
    queue = build_daily_queue(scored, top_n)
    windows = prepare_answer_windows(key)
    matched = queue.merge(
        windows[["user", "start_day", "end_day"]], on="user", how="left", validate="many_to_one"
    )
    in_window = matched["day"].between(matched["start_day"], matched["end_day"])
    detections = matched.loc[in_window].groupby("user", sort=False)["day"].min()
    starts = windows.set_index("user").loc[detections.index, "start_day"]
    delays = (detections - starts).dt.days
    return {
        "days_scored": int(queue["day"].nunique()),
        "alerts_reviewed": len(queue),
        "within_window_alerts": int(in_window.sum()),
        "distinct_insiders_detected": len(detections),
        "total_insiders": len(windows),
        "median_first_detection_delay_days": float(delays.median()) if len(delays) else None,
    }


def _roc_auc_score(labels, scores):
    """Use scikit-learn when available, otherwise the equivalent rank statistic."""
    try:
        from sklearn.metrics import roc_auc_score
    except ImportError:
        positive = pd.Series(labels).eq(1)
        n_positive = int(positive.sum())
        n_negative = len(positive) - n_positive
        ranks = pd.Series(scores).rank(method="average")
        return float((ranks[positive].sum() - n_positive * (n_positive + 1) / 2)
                     / (n_positive * n_negative))
    return float(roc_auc_score(labels, scores))


def main(argv=None):
    paths = get_paths()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alerts", type=Path, default=paths.output_dir / "alerts_users.csv")
    parser.add_argument("--answers", type=Path, default=paths.answers_path)
    parser.add_argument("--scored", type=Path, default=paths.output_dir / "features_scored.csv")
    parser.add_argument("--daily-top-n", type=int, default=10)
    args = parser.parse_args(argv)

    alerts = _prepare_alerts(pd.read_csv(args.alerts))
    _require_columns(alerts, ["top_signal"], "alerts")
    full_key = prepare_answer_windows(pd.read_csv(args.answers))
    scored = pd.read_csv(args.scored, usecols=["user", "day", "anomaly_score"])
    key, first_day, last_day = windows_in_scored_period(full_key, scored)
    if key.empty:
        raise ValueError("no answer-key attack windows overlap the scored period")

    # Keep the original retrospective user-ranking evaluation.
    alerts = alerts.merge(key[["user", "scenario"]], on="user", how="left", validate="one_to_one")
    alerts["is_insider"] = alerts["scenario"].notna().astype(int)
    n_users = len(alerts)
    n_insiders = int(alerts["is_insider"].sum())
    if n_insiders == 0 or n_insiders == n_users:
        raise ValueError("ROC AUC requires both insider and non-insider ranked users")
    print("users ranked:", n_users, "| insiders among them:", n_insiders)
    print("scored period:", first_day.date(), "to", last_day.date())
    print("answer-key windows overlapping scored period:", len(key), "of", len(full_key))
    print("in-period insiders absent from ranking:", len(key) - n_insiders)
    print()

    for k in TOP_K:
        found = int(alerts.head(k)["is_insider"].sum())
        random_found = k * n_insiders / n_users
        print(f"top {k:>3}: found {found:>2} | precision {found / k:.2f} "
              f"| recall {found / len(key):.2f} | random picking finds {random_found:.1f}")

    auc = _roc_auc_score(alerts["is_insider"], alerts["anomaly_score"])
    print()
    print(f"ROC AUC: {auc:.3f}")

    print()
    for s in sorted(key["scenario"].unique()):
        sub = alerts[alerts["scenario"] == s]
        print(f"scenario {s}: insiders {len(sub)} | in top 100: "
              f"{int((sub['rank'] <= 100).sum())} | median rank {sub['rank'].median():.0f}")

    print()
    print("Top 50 by main signal (0 = not an insider, 1 = insider):")
    print(alerts.head(50).groupby(["top_signal", "is_insider"]).size().unstack(fill_value=0))

    print()
    print("Selected alert day vs answer-key window (inclusive calendar days):")
    for row in evaluate_attack_window_overlap(alerts, key).itertuples(index=False):
        print(f"top {row.k:>3}: insider users {row.insider_users:>2} | "
              f"within {row.within_window:>2} | before {row.before_window:>2} "
              f"| after {row.after_window:>2}")

    daily = evaluate_daily_queue(scored, key, args.daily_top_n)
    print()
    print(f"Retrospective daily top-{args.daily_top_n} queue (one user-day per alert):")
    print(f"days scored: {daily['days_scored']} | alerts reviewed: {daily['alerts_reviewed']}")
    print(f"within-window alerts: {daily['within_window_alerts']} | "
          f"distinct insider users detected: {daily['distinct_insiders_detected']}"
          f"/{daily['total_insiders']}")
    delay = daily["median_first_detection_delay_days"]
    print("median first in-window detection delay (calendar days):",
          f"{delay:g}" if delay is not None else "none")


if __name__ == "__main__":
    main()
