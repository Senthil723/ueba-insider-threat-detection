"""Build one feature row per user per day from logon, device and file logs."""

import pandas as pd

if __package__:
    from .config import get_paths
else:
    from config import get_paths


FMT = "%m/%d/%Y %H:%M:%S"


def _with_time_features(log):
    """Return a copy with the calendar day and fractional hour added."""
    result = log.copy()
    result["date"] = pd.to_datetime(result["date"], format=FMT)
    result["day"] = result["date"].dt.normalize()
    result["hour_frac"] = result["date"].dt.hour + result["date"].dt.minute / 60
    return result


def build_daily_features(logon, device, files):
    """Aggregate raw log DataFrames without reading or writing files."""
    logon = _with_time_features(logon)
    device = _with_time_features(device)
    files = _with_time_features(files)

    logon_on = logon[logon["activity"] == "Logon"]
    f_logon = logon_on.groupby(["user", "day"]).agg(
        logon_count=("activity", "size"),
        first_logon=("hour_frac", "min"),
        last_logon=("hour_frac", "max"),
        pcs_used=("pc", "nunique"),
    ).reset_index()
    f_usb = (
        device[device["activity"] == "Connect"]
        .groupby(["user", "day"]).size().reset_index(name="usb_connects")
    )
    f_file = files.groupby(["user", "day"]).size().reset_index(name="files_copied")

    # An outer join retains days seen in only one of the three logs.
    feat = f_logon.merge(f_usb, on=["user", "day"], how="outer")
    feat = feat.merge(f_file, on=["user", "day"], how="outer")
    for col in ("logon_count", "pcs_used", "usb_connects", "files_copied"):
        feat[col] = feat[col].fillna(0).astype(int)
    return feat.sort_values(["user", "day"]).reset_index(drop=True)


def main():
    paths = get_paths()
    data_dir = paths.data_dir
    output_dir = paths.output_dir
    logon = pd.read_csv(data_dir / "logon.csv", usecols=["date", "user", "pc", "activity"])
    device = pd.read_csv(data_dir / "device.csv", usecols=["date", "user", "activity"])
    files = pd.read_csv(data_dir / "file.csv", usecols=["date", "user"])
    feat = build_daily_features(logon, device, files)

    print("rows (user-days):", len(feat))
    print("users:", feat["user"].nunique())
    print("logon total check:", feat["logon_count"].sum(),
          "should equal", int(logon["activity"].eq("Logon").sum()))
    print("user-days with USB use:", (feat["usb_connects"] > 0).sum())
    print()
    print(feat.drop(columns=["user", "day"]).describe().T)

    output_dir.mkdir(parents=True, exist_ok=True)
    feat.to_csv(output_dir / "features_daily.csv", index=False)
    print("saved to", output_dir / "features_daily.csv")


if __name__ == "__main__":
    main()
