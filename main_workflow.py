from pathlib import Path
from typing import Optional

from feature_engineering import DEFAULT_SEASON, generate_features
from fetch_data import fetch_latest_data


def run_workflow(current_gameweek: int, season: str = DEFAULT_SEASON, base_path: Optional[Path] = None):
    """
    Execute the data refresh + feature build pipeline.

    This step focuses on ensuring the upstream data is synced and the
    player/fixture links are constructed using numeric ids so downstream
    models can train against a consistent table.
    """

    repo_path = fetch_latest_data(base_path)
    features = generate_features(season=season, base_path=base_path, save_path=Path("feature_engineering.csv"))

    print(f"Synced data in {repo_path}")
    print(f"Built feature table for season {season} with {len(features)} rows")

    return features


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the Fantasy Premier League feature pipeline")
    parser.add_argument("gameweek", type=int, help="Current gameweek (for logging only)")
    parser.add_argument("--season", default=DEFAULT_SEASON, help="Season folder to use, e.g., 2022-23")
    args = parser.parse_args()

    run_workflow(args.gameweek, season=args.season)
