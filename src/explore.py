# explore.py - first look at the CERT r4.2 logs
import pandas as pd

if __package__:
    from .config import get_paths
else:
    from config import get_paths

# Folder where we extracted the data (outside the GitHub project)
DATA_DIR = get_paths().data_dir

# The three logs that match our scope
FILES = ["logon.csv", "device.csv", "file.csv"]

for name in FILES:
    df = pd.read_csv(DATA_DIR / name)

    print("=" * 60)
    print("FILE:", name)
    print("rows, columns:", df.shape)       # how big is it?
    print("columns:", list(df.columns))     # what information does it hold?

    # Show the first 3 rows. file.csv has a long text column called
    # "content", so we hide it to keep the output readable.
    print(df.head(3).drop(columns=["content"], errors="ignore").to_string())

    print("missing values per column:")
    print(df.isna().sum())
