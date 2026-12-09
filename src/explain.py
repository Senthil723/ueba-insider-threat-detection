"""Turn the numbers behind each alert into plain-language reasons."""

import argparse

import pandas as pd

if __package__:
    from .config import get_paths
else:
    from config import get_paths


Z_MIN = 2.0
LOW_CONF_DAYS = 30


def hhmm(x):
    """Convert a fractional hour such as 7.75 to 07:45."""
    h = int(x)
    m = int(round((x - h) * 60))
    if m == 60:
        h, m = h + 1, 0
    return f"{h:02d}:{m:02d}"


def explain(row):
    reasons, checks, mitre = [], [], []

    if row["first_usb_use"] == 1:
        reasons.append(f"first USB use after {int(row['past_days'])} earlier active days with none")
        checks.append("is the USB device approved, and what was copied?")
        mitre.append("T1052.001")
    if row["usb_connects_z"] >= Z_MIN:
        reasons.append(f"{int(row['usb_connects'])} USB connects vs usual "
                       f"{row['usual_usb_connects']:.1f} per active day")
        checks.append("was there a project or migration that explains the USB use?")
        mitre.append("T1052.001")
    if row["files_copied_z"] >= Z_MIN:
        reasons.append(f"{int(row['files_copied'])} files copied to USB vs usual "
                       f"{row['usual_files_copied']:.1f} per active day")
        checks.append("what file types were copied, and are they work-related?")
        mitre.append("T1052.001")
    if abs(row["first_logon_z"]) >= Z_MIN:
        reasons.append(f"first logon at {hhmm(row['first_logon'])} vs usual "
                       f"{hhmm(row['usual_first_logon'])}")
        checks.append("was this an approved overnight task? which PC was used?")
        mitre.append("T1078")
    if not reasons:
        reasons.append("moderate deviation across several signals")
        checks.append("review the user's activity timeline for that day")

    conf = "low" if row["past_days"] < LOW_CONF_DAYS else "normal"
    return pd.Series({
        "reasons": "; ".join(reasons),
        "checks": " | ".join(dict.fromkeys(checks)),
        "mitre": ", ".join(dict.fromkeys(mitre)) or "none",
        "confidence": conf,
    })


def build_explanations(base, alerts):
    """Join alerts to their earlier-day baselines and add analyst guidance."""
    base = base.sort_values(["user", "day"]).reset_index(drop=True).copy()
    group = base.groupby("user")
    for col in ("first_logon", "usb_connects", "files_copied"):
        base[f"usual_{col}"] = group[col].transform(lambda s: s.shift(1).expanding().mean())

    keep = ["user", "day", "first_logon", "first_logon_z", "usb_connects", "usb_connects_z",
            "files_copied", "files_copied_z", "first_usb_use", "past_days",
            "usual_first_logon", "usual_usb_connects", "usual_files_copied"]
    rows = alerts.merge(base[keep], on=["user", "day"], how="left")
    return pd.concat([rows, rows.apply(explain, axis=1)], axis=1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", nargs="?", type=int, default=0, help="first zero-based rank to print")
    parser.add_argument("end", nargs="?", type=int, default=10, help="exclusive last rank to print")
    args = parser.parse_args(argv)
    output_dir = get_paths().output_dir

    base = pd.read_csv(output_dir / "features_baseline.csv", parse_dates=["day"])
    alerts = pd.read_csv(output_dir / "alerts_users.csv", parse_dates=["day"])
    rows = build_explanations(base, alerts)
    rows.to_csv(output_dir / "alerts_explained.csv", index=False)

    # Print no user IDs or dates. The full rows remain local in the CSV.
    for _, row in rows.iloc[args.start:args.end].iterrows():
        print(f"#{int(row['rank'])}  score {row['anomaly_score']:.3f}  |  "
              f"{row['confidence']} confidence")
        print("   why  :", row["reasons"])
        print("   MITRE:", row["mitre"])
        print("   check:", row["checks"])
        print()

    print("low-confidence alerts in the top 50:",
          int((rows.head(50)["confidence"] == "low").sum()))
    print("saved to", output_dir / "alerts_explained.csv")


if __name__ == "__main__":
    main()
