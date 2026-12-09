"""Shared paths for the local UEBA pipeline.

Environment variables let each script run from any checkout without edits.
Explicit arguments, used by the pipeline runner, take precedence.
"""

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_DATA_DIR = Path(r"D:\ueba-data\r4.2")
DEFAULT_OUTPUT_DIR = Path(r"D:\ueba-data\output")
DEFAULT_ANSWERS_PATH = Path(r"D:\ueba-data\answers\insiders.csv")


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    output_dir: Path
    answers_path: Path


def _select_path(override, env_name, default):
    value = override if override is not None else os.environ.get(env_name)
    return Path(value).expanduser() if value else default


def get_paths(data_dir=None, output_dir=None, answers_path=None):
    """Resolve paths from overrides, then environment, then local defaults."""
    return Paths(
        data_dir=_select_path(data_dir, "UEBA_DATA_DIR", DEFAULT_DATA_DIR),
        output_dir=_select_path(output_dir, "UEBA_OUTPUT_DIR", DEFAULT_OUTPUT_DIR),
        answers_path=_select_path(answers_path, "UEBA_ANSWERS", DEFAULT_ANSWERS_PATH),
    )
