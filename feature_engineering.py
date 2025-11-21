from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from data_preprocessing import preprocess_data

DEFAULT_SEASON = "2022-23"


def load_feature_sources(season: str = DEFAULT_SEASON, base_path: Optional[Path] = None):
    processed_history, teams, player_lookup, fixtures = preprocess_data(
        season=season, base_path=base_path
    )
    return processed_history, teams, fixtures, player_lookup


def generate_features(
    season: str = DEFAULT_SEASON,
    base_path: Optional[Path] = None,
    save_path: Optional[Path] = None,
) -> pd.DataFrame:
    """
    Build a feature table keyed on stable identifiers (player_id, team ids).

    The function aligns player history with fixture metadata using numeric
    ids so joins remain stable across files.
    """

    history, teams, fixtures, player_lookup = load_feature_sources(
        season=season, base_path=base_path
    )

    team_lookup = teams.set_index("id")["name"].to_dict()
    history["team_name"] = history["team"].map(team_lookup)
    history["opponent_team_name"] = history["opponent_team"].map(team_lookup)

    # Add basic home/away information from the fixtures table using ids
    fixture_cols = ["gw", "team_h", "team_a", "kickoff_time"]
    fixture_slice = fixtures[fixture_cols].rename(columns={"event": "gw"}, errors="ignore")

    home_merge = history.merge(
        fixture_slice,
        left_on=["round", "team"],
        right_on=["gw", "team_h"],
        how="left",
        suffixes=("", "_home"),
    )
    away_merge = history.merge(
        fixture_slice,
        left_on=["round", "team"],
        right_on=["gw", "team_a"],
        how="left",
        suffixes=("", "_away"),
    )

    history["is_home"] = np.where(home_merge["team_h"].notna(), 1, 0)
    history["kickoff_time"] = home_merge["kickoff_time"].combine_first(away_merge["kickoff_time"])

    # Attach player metadata using numeric ids to avoid name collisions
    player_name_map = player_lookup.set_index("player_id")["full_name"].to_dict()
    history["name"] = history["player_id"].map(player_name_map)

    # Rolling features already computed during preprocessing; ensure clean ordering
    history.sort_values(["player_id", "round"], inplace=True)

    if save_path:
        save_path = Path(save_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        history.to_csv(save_path, index=False)

    return history


__all__ = ["generate_features", "load_feature_sources", "DEFAULT_SEASON"]
