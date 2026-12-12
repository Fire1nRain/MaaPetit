"""Display-profile labels shared with the client-side auto-detection.

The app detects the game window's frame size when it connects and at the start of
each automation flow, stores the result as the ``GameDisplayProfile`` option, and
passes it to the agent through the pipeline override. The agent therefore only
*reads* the configured profile (see :func:`maapetit.agent.game_view.display_profile`);
it never rewrites MXU's config from inside a recognition step.

This module keeps the human-readable labels in one place so logs and diagnostics
describe a profile the same way the settings UI does.
"""
from __future__ import annotations

from maapetit.agent.game_view import DisplayProfile, GameViewport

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
