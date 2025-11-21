from pathlib import Path
from typing import Optional, Tuple

import pandas as pd

from data_preprocessing import (
    build_name_to_id_map,
    build_player_lookup,
    load_player_history,
)
from feature_engineering import DEFAULT_SEASON


def _load_lookup_tables(
    season: str = DEFAULT_SEASON, base_path: Optional[Path] = None
) -> Tuple[pd.DataFrame, dict]:
    """Load player metadata to align names/ids across files."""

    _, _, players_cleaned, player_idlist, _ = load_player_history(
        season=season, base_path=base_path
    )
    player_lookup = build_player_lookup(players_cleaned, player_idlist)
    name_to_id = build_name_to_id_map(player_lookup)
    return player_lookup, name_to_id


def _position_from_element_type(element_type: int) -> str:
    """Map FPL ``element_type`` ids to short position codes."""

    return {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}.get(element_type, "")


def _enrich_with_metadata(df: pd.DataFrame, player_lookup: pd.DataFrame) -> pd.DataFrame:
    """Attach position and cost columns from the reference lookup."""

    meta = player_lookup.copy()
    if "position" not in meta.columns and "element_type" in meta.columns:
        meta["position"] = meta["element_type"].map(_position_from_element_type)
    if "position_id" not in meta.columns and "element_type" in meta.columns:
        meta.rename(columns={"element_type": "position_id"}, inplace=True)

    cost_cols = [col for col in ["now_cost", "value"] if col in meta.columns]
    if cost_cols:
        meta.rename(columns={cost_cols[0]: "cost"}, inplace=True)

    keep_cols = [col for col in ["player_id", "position", "position_id", "cost"] if col in meta.columns]
    meta = meta[keep_cols]

    return df.merge(meta, on="player_id", how="left")


def _normalize_predictions(
    predictions_df: pd.DataFrame, name_to_id: dict, id_to_name: dict
) -> pd.DataFrame:
    """Ensure predictions carry ``player_id`` and ``name`` columns keyed to reference tables."""

    df = predictions_df.copy()

    for candidate in ["player_id", "id", "element"]:
        if candidate in df.columns:
            df.rename(columns={candidate: "player_id"}, inplace=True)
            break

    if "player_id" not in df.columns:
        name_col = next(
            (c for c in df.columns if c.lower() in {"name", "player", "player_name", "web_name"}),
            None,
        )
        if name_col is None:
            raise KeyError("Predictions must include a player id or name column to align with user team.")
        df["player_id"] = df[name_col].astype(str).str.strip().str.lower().map(name_to_id)

    df = df.dropna(subset=["player_id"]).copy()
    df["player_id"] = df["player_id"].astype(int)

    if "name" not in df.columns:
        df["name"] = df["player_id"].map(id_to_name)

    if "ict_prediction" not in df.columns:
        alt_col = next((c for c in df.columns if c.lower() == "predicted_points"), None)
        if alt_col:
            df.rename(columns={alt_col: "ict_prediction"}, inplace=True)
        else:
            raise KeyError("Predictions must include an 'ict_prediction' column for scoring decisions.")

    return df


def load_user_team(
    user_team_path: Optional[Path] = None,
    season: str = DEFAULT_SEASON,
    base_path: Optional[Path] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, float]:
    """
    Read the user's squad from Excel and align it to the master id list.

    The function accepts teams keyed either by ``player_id`` or by player name
    (matching against ``cleaned_players``/``player_idlist``). It also reads an
    optional bank/budget column to constrain transfer affordability.
    """

    user_team_path = Path(user_team_path or "user_team.xlsx")
    if not user_team_path.exists():
        raise FileNotFoundError(
            f"User team file not found at {user_team_path}. Provide a valid Excel file with your squad."
        )

    player_lookup, name_to_id = _load_lookup_tables(season=season, base_path=base_path)
    id_to_name = player_lookup.set_index("player_id")["full_name"].to_dict()

    user_team = pd.read_excel(user_team_path)
    if "player_id" not in user_team.columns:
        name_col = next(
            (c for c in user_team.columns if c.lower() in {"player", "name", "player_name", "web_name"}),
            None,
        )
        if name_col is None:
            raise KeyError("user_team.xlsx must contain either a 'player_id' or name column (e.g. 'Player').")
        user_team["player_id"] = (
            user_team[name_col].astype(str).str.strip().str.lower().map(name_to_id)
        )

    bank_value = 0.0
    for candidate in ["bank", "budget", "available_funds", "bank_value"]:
        if candidate in user_team.columns:
            try:
                bank_value = float(user_team[candidate].iloc[0])
            except Exception:
                bank_value = 0.0
            break

    user_team = user_team.dropna(subset=["player_id"]).copy()
    user_team["player_id"] = user_team["player_id"].astype(int)
    user_team["name"] = user_team["player_id"].map(id_to_name)

    user_team = _enrich_with_metadata(user_team, player_lookup)

    return user_team, player_lookup, bank_value


def make_decisions(
    predictions_df: pd.DataFrame,
    user_team_path: Optional[Path] = None,
    season: str = DEFAULT_SEASON,
    base_path: Optional[Path] = None,
) -> dict:
    """
    Recommend trades and captaincy based on the user's current squad.

    Trade-outs are limited to players present in ``user_team_path``; trade-ins
    are drawn from the remaining player pool to maximize predicted points
    (``ict_prediction``) while keeping position and budget constraints.
    """

    user_team, player_lookup, bank_value = load_user_team(
        user_team_path=user_team_path, season=season, base_path=base_path
    )
    name_to_id = build_name_to_id_map(player_lookup)
    id_to_name = player_lookup.set_index("player_id")["full_name"].to_dict()

    normalized_predictions = _normalize_predictions(predictions_df, name_to_id, id_to_name)
    normalized_predictions = _enrich_with_metadata(normalized_predictions, player_lookup)

    owned_ids = set(user_team["player_id"].dropna().astype(int))
    owned_predictions = normalized_predictions[
        normalized_predictions["player_id"].isin(owned_ids)
    ]
    available_predictions = normalized_predictions[
        ~normalized_predictions["player_id"].isin(owned_ids)
    ]

    def _cost_to_millions(series: pd.Series) -> pd.Series:
        return series.fillna(0).apply(lambda v: float(v) / 10 if v > 20 else float(v))

    if "cost" in owned_predictions.columns:
        owned_predictions["cost_m"] = _cost_to_millions(owned_predictions["cost"])
    else:
        owned_predictions["cost_m"] = 0.0

    if "cost" in available_predictions.columns:
        available_predictions["cost_m"] = _cost_to_millions(available_predictions["cost"])
    else:
        available_predictions["cost_m"] = 0.0

    trade_out_names = []
    trade_in_names = []
    remaining_bank = _cost_to_millions(pd.Series([bank_value])).iloc[0]

    for _, owned_row in owned_predictions.sort_values("ict_prediction").iterrows():
        position = owned_row.get("position")
        if pd.isna(position):
            continue

        current_points = owned_row["ict_prediction"]
        current_cost = owned_row.get("cost_m", 0.0)

        same_position_pool = available_predictions[available_predictions["position"] == position]
        affordable_pool = same_position_pool[
            same_position_pool["cost_m"] <= (remaining_bank + current_cost)
        ]
        improvement_pool = affordable_pool[affordable_pool["ict_prediction"] > current_points]

        if improvement_pool.empty:
            continue

        replacement = improvement_pool.copy()
        replacement["gain"] = replacement["ict_prediction"] - current_points
        replacement = replacement.sort_values(["gain", "ict_prediction"], ascending=False).iloc[0]

        trade_out_names.append(owned_row["name"])
        trade_in_names.append(replacement["name"])

        spent = replacement.get("cost_m", 0.0) - current_cost
        remaining_bank -= max(spent, 0)

        available_predictions = available_predictions[
            available_predictions["player_id"] != replacement["player_id"]
        ]

    captain_row = owned_predictions.nlargest(1, "ict_prediction")
    vice_row = owned_predictions.nlargest(2, "ict_prediction")

    decisions = {
        "trade_ins": trade_in_names,
        "trade_outs": trade_out_names,
        "captain": captain_row["name"].iloc[0] if not captain_row.empty else None,
        "vice_captain": vice_row["name"].iloc[1] if len(vice_row) > 1 else None,
        "bank_remaining": remaining_bank,
    }

    return decisions


__all__ = ["make_decisions", "load_user_team"]
