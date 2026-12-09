"""Run the local UEBA stages in dependency order."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

if __package__:
    from .config import get_paths
else:
    from config import get_paths


STAGES = ("features.py", "baseline.py", "model.py", "explain.py", "evaluate.py")


def run_pipeline(paths, *, runner=None, executable=None):
    """Run every stage using the same configured paths; stop on first failure."""
    runner = runner or subprocess.run
    executable = executable or sys.executable
    env = os.environ.copy()
    env.update(
        UEBA_DATA_DIR=str(paths.data_dir),
        UEBA_OUTPUT_DIR=str(paths.output_dir),
        UEBA_ANSWERS=str(paths.answers_path),
    )
    for script in STAGES:
        print(f"Running {script}", flush=True)
        runner([executable, str(Path(__file__).with_name(script))], check=True, env=env)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="folder with logon.csv, device.csv and file.csv")
    parser.add_argument("--output-dir", type=Path, help="folder for generated CSV files")
    parser.add_argument("--answers", type=Path, help="path to insiders.csv for evaluation")
    args = parser.parse_args(argv)
    paths = get_paths(args.data_dir, args.output_dir, args.answers)

    required = [paths.data_dir / name for name in ("logon.csv", "device.csv", "file.csv")]
    required.append(paths.answers_path)
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        parser.error("missing input file(s): " + ", ".join(missing))

    run_pipeline(paths)


if __name__ == "__main__":
    main()
