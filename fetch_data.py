import os
import subprocess
from pathlib import Path
from typing import Optional

REPO_URL = "https://github.com/vaastav/Fantasy-Premier-League"
DIR_NAME = "Fantasy-Premier-League"


def fetch_latest_data(base_path: Optional[Path] = None) -> Path:
    """
    Clone or update the Fantasy-Premier-League data repository.

    Parameters
    ----------
    base_path : Optional[Path]
        Base directory to clone the repository into. Defaults to the
        directory containing this file.

    Returns
    -------
    Path
        Path to the up-to-date repository.
    """

    base_path = Path(base_path) if base_path is not None else Path(__file__).resolve().parent
    repo_path = base_path / DIR_NAME

    if not repo_path.exists():
        subprocess.check_call(["git", "clone", REPO_URL, str(repo_path)], cwd=base_path)
    else:
        subprocess.check_call(["git", "fetch", "origin"], cwd=repo_path)
        subprocess.check_call(["git", "reset", "--hard", "origin/master"], cwd=repo_path)

    return repo_path


__all__ = ["fetch_latest_data", "DIR_NAME", "REPO_URL"]
