from __future__ import annotations

from dataclasses import dataclass
import json
import os
from typing import Any


@dataclass(slots=True)
class BotState:
    last_seen_candle_ts: str | None = None
    last_traded_candle_ts: str | None = None


def load_state(path: str) -> BotState:
    if not os.path.exists(path):
        return BotState()
    with open(path, "r", encoding="utf-8") as f:
        data: Any = json.load(f)
    legacy = data.get("last_processed_candle_ts")
    last_seen = data.get("last_seen_candle_ts", legacy)
    last_traded = data.get("last_traded_candle_ts", legacy)
    return BotState(last_seen_candle_ts=last_seen, last_traded_candle_ts=last_traded)


def save_state(path: str, state: BotState) -> None:
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "last_seen_candle_ts": state.last_seen_candle_ts,
                "last_traded_candle_ts": state.last_traded_candle_ts,
                "last_processed_candle_ts": state.last_seen_candle_ts,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    os.replace(tmp_path, path)

