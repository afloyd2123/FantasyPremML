from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd

from fetch_data import fetch_latest_data


def load_player_history(
    season: str = "2022-23", base_path: Optional[Path] = None
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Load player gameweek history and team reference data for a season.

    The function relies on the structure of the upstream
    ``vaastav/Fantasy-Premier-League`` repository and keeps everything
    keyed on the numeric identifiers (``team``, ``opponent_team``,
    ``element``) to avoid name-matching issues.
    """

    repo_path = fetch_latest_data(base_path)
    season_dir = Path(repo_path) / "data" / season

    player_history = pd.read_csv(season_dir / "gws" / "merged_gw.csv")
    teams = pd.read_csv(season_dir / "teams.csv")
    players_cleaned = pd.read_csv(season_dir / "cleaned_players.csv")
    player_idlist = pd.read_csv(season_dir / "player_idlist.csv")
    fixtures = pd.read_csv(season_dir / "fixtures.csv")

    return player_history, teams, players_cleaned, player_idlist, fixtures


def compute_form(player_data: pd.DataFrame, window: int = 5) -> pd.DataFrame:
    """Calculate rolling average points for each player."""
    player_data = player_data.sort_values(["player_id", "round"])
    player_data["form"] = (
        player_data.groupby("player_id")["total_points"]
        .rolling(window=window, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
    )
    return player_data


def compute_home_away_advantage(player_data: pd.DataFrame) -> pd.DataFrame:
    """Average points difference between home and away games."""
    home_avg = player_data[player_data["was_home"]].groupby("player_id")["total_points"].mean()
    away_avg = player_data[~player_data["was_home"]].groupby("player_id")["total_points"].mean()
    advantage = home_avg - away_avg
    player_data["home_advantage"] = player_data["player_id"].map(advantage)
    return player_data


def compute_team_strength(player_data: pd.DataFrame, team_data: pd.DataFrame) -> pd.DataFrame:
    strength = team_data.set_index("id")["strength_overall_home"].to_dict()
    player_data["team_strength"] = player_data["team"].map(strength)
    return player_data


def compute_opponent_strength(player_data: pd.DataFrame, team_data: pd.DataFrame) -> pd.DataFrame:
    opponent_strength = team_data.set_index("id")["strength_defence_away"].to_dict()
    player_data["opponent_strength"] = player_data["opponent_team"].map(opponent_strength)
    return player_data


def compute_position_dummies(player_data: pd.DataFrame) -> pd.DataFrame:
    positions = pd.get_dummies(player_data["position"], prefix="position")
    return pd.concat([player_data, positions], axis=1)


def compute_value_efficiency(player_data: pd.DataFrame) -> pd.DataFrame:
    player_data["value_efficiency"] = player_data["total_points"] / player_data["value"]
    return player_data


def compute_rolling_averages(player_data: pd.DataFrame, windows=None) -> pd.DataFrame:
    windows = windows or [2, 3, 4]
    for window in windows:
        col_name = f"avg_last_{window}_gws"
        player_data[col_name] = (
            player_data.sort_values(["player_id", "round"]).groupby("player_id")["total_points"]
            .rolling(window=window, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )
    return player_data


def build_player_lookup(
    players_cleaned: pd.DataFrame, player_idlist: pd.DataFrame
) -> pd.DataFrame:
    """Combine cleaned player metadata and id list into a single lookup table."""

    lookup = players_cleaned.copy()
    lookup.rename(columns={"id": "player_id"}, inplace=True)
    lookup["full_name"] = lookup["first_name"] + " " + lookup["second_name"]

    if "known_as" in player_idlist.columns:
        known_as = player_idlist[["id", "known_as"]].rename(columns={"id": "player_id"})
        lookup = lookup.merge(known_as, on="player_id", how="left")

    return lookup


def build_name_to_id_map(player_lookup: pd.DataFrame) -> Dict[str, int]:
    """Create a flexible mapping from multiple name variants to player ids."""

    name_to_id: Dict[str, int] = {}
    for col in ["full_name", "web_name", "known_as"]:
        if col in player_lookup.columns:
            name_to_id.update(
                {
                    str(name).strip().lower(): pid
                    for name, pid in zip(player_lookup[col], player_lookup["player_id"])
                    if pd.notna(name)
                }
            )
    return name_to_id


def preprocess_data(
    season: str = "2022-23", base_path: Optional[Path] = None
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Load and enrich player gameweek data with consistent identifiers.

    Returns
    -------
    Tuple[pd.DataFrame, pd.DataFrame]
        Enriched player history and reference team data.
    """

    (
        player_history,
        teams,
        players_cleaned,
        player_idlist,
        fixtures,
    ) = load_player_history(season=season, base_path=base_path)

    # Keep the numeric player id alongside names for downstream merges
    player_history.rename(columns={"element": "player_id"}, inplace=True)

    processed = compute_form(player_history)
    processed = compute_home_away_advantage(processed)
    processed = compute_team_strength(processed, teams)
    processed = compute_opponent_strength(processed, teams)

    position_map = players_cleaned.set_index("id")["element_type"].to_dict()
    processed["position_id"] = processed["player_id"].map(position_map)
    processed["position"] = processed["position_id"].map({1: "GK", 2: "DEF", 3: "MID", 4: "FWD"})

    processed = compute_position_dummies(processed)
    processed = compute_value_efficiency(processed)
    processed = compute_rolling_averages(processed)

    lookup = build_player_lookup(players_cleaned, player_idlist)
    name_map = lookup.set_index("player_id")["full_name"].to_dict()
    processed["name"] = processed["player_id"].map(name_map)

    return processed, teams, lookup, fixtures


__all__ = [
    "load_player_history",
    "preprocess_data",
    "compute_form",
    "compute_home_away_advantage",
    "compute_team_strength",
    "compute_opponent_strength",
    "compute_position_dummies",
    "compute_value_efficiency",
    "compute_rolling_averages",
    "build_player_lookup",
    "build_name_to_id_map",
]
