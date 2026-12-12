"""Auto-detect the game's display profile and keep the option in sync.

`parse_game_frame` resolves the geometry from the captured frame, so a stale
`GameDisplayProfile` option can never break a task. This module closes the loop the
other way round: once a frame has been classified, the detected profile is written back
into MXU's option file so the dropdown the user sees matches the window they are
actually playing in.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from maapetit.agent.game_view import DisplayProfile, GameViewport

CONFIG_RELATIVE_PATH = Path("config") / "mxu-MaaPetit.json"
OPTION_NAME = "GameDisplayProfile"

PROFILE_LABELS = {
    DisplayProfile.WINDOWED: "16:9 窗口",
    DisplayProfile.FULLSCREEN: "16:10 全屏",
    DisplayProfile.ULTRAWIDE: "21:9 超宽屏",
}


def profile_label(profile: DisplayProfile) -> str:
    return PROFILE_LABELS.get(profile, str(profile))


def describe_viewport(viewport: GameViewport) -> str:
    width, height = viewport.frame_size
    return f"{width}×{height}（{profile_label(viewport.detected_profile)}）"


def _read_option_value(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    option = (data.get("globalOptionValues") or {}).get(OPTION_NAME) if isinstance(data, dict) else None
    if isinstance(option, dict):
        value = option.get("caseName")
        return value if isinstance(value, str) else None
    return None


def remember_display_profile(root: Path, profile: DisplayProfile) -> bool:
    """Persist `profile` as the selected display option. Returns True when written.

    Best effort by design: the agent must never fail a task because MXU's config file is
    locked, missing, or hand-edited. The file is rewritten atomically and only the one
    option key is touched.
    """
    path = Path(root) / CONFIG_RELATIVE_PATH
    if not path.is_file():
        return False
    if _read_option_value(path) == str(profile):
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return False
        values = data.get("globalOptionValues")
        if not isinstance(values, dict):
            values = {}
            data["globalOptionValues"] = values
        current = values.get(OPTION_NAME)
        entry = dict(current) if isinstance(current, dict) else {}
        entry.setdefault("type", "select")
        entry["caseName"] = str(profile)
        values[OPTION_NAME] = entry
        handle, temp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temp_name, path)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise
        return True
    except (OSError, ValueError, TypeError):
        return False
