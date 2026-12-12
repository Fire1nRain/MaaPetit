"""Shared capture geometry for game recognition and input coordinates.

The reference coordinate system is 1280x720. `GameViewport` describes the content
rectangle inside the raw capture and the residual anisotropic scale left over after
`normalize()` squeezes that rectangle back to 1280x720.

Two independent residual scales exist because the game keeps its UI readable on both
taller-than-16:9 and wider-than-16:9 screens:

* 16:10 fullscreen (Unity MatchWidth, bottom anchored) keeps the UI full width and
  shortens it, so the residual distortion is vertical -> `vertical_scale < 1`.
* 21:9 / 32:9 ultrawide keeps the UI height and pins HUD elements to the screen
  edges, so the residual distortion is horizontal -> `horizontal_scale < 1`.

At most one of the two is below 1 for any real frame, so call sites that only care
about the vertical axis (ROI anchoring, dialogue bubbles) keep using
`vertical_scale` unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

import cv2
import numpy as np

from maapetit.agent.img_types import Frame
from maapetit.agent.client_config import node_action_params
from maapetit.agent.navigation.models import NavigationError


DISPLAY_PROFILE_NODE = "MaaPetit_DisplayProfile"
REFERENCE_SIZE = (1280, 720)
REFERENCE_ASPECT = REFERENCE_SIZE[0] / REFERENCE_SIZE[1]

# Aspect tolerance for the "plain 16:9" and "16:10" families. Wide enough to absorb
# odd window chrome (e.g. 1920x1200), narrow enough to stay unambiguous.
RATIO_TOLERANCE = 0.04
# 16:10 expressed as a deviation from the 16:9 reference aspect.
FULLSCREEN_RATIO_DEV = (16 / 10) / REFERENCE_ASPECT
# A frame is treated as ultrawide once it is clearly wider than 16:9.
ULTRAWIDE_MIN_ASPECT = 1.95
# 32:9 is 3.556; leave headroom for captures that include a little window chrome.
ULTRAWIDE_MAX_ASPECT = 3.9
# A side bar must be at least this wide (in reference pixels) to count as a real bar
# rather than a dark scene edge.
_MIN_SIDE_BAR = 8


class DisplayProfile(StrEnum):
    WINDOWED = "Windowed16x9"
    FULLSCREEN = "Fullscreen16x10"
    ULTRAWIDE = "Ultrawide"


class GameFrameSizeError(NavigationError):
    pass


class _NodeDataContext(Protocol):
    def get_node_data(self, name: str) -> Any: ...


def display_profile(context: _NodeDataContext) -> DisplayProfile:
    value = node_action_params(context, DISPLAY_PROFILE_NODE).get("profile")
    try:
        return DisplayProfile(value)
    except (ValueError, TypeError):
        return DisplayProfile.WINDOWED


@dataclass(frozen=True)
class GameViewport:
    frame_size: tuple[int, int]
    top: int
    height: int
    left: int = 0
    width: int | None = None

    def __post_init__(self) -> None:
        if self.width is None:
            object.__setattr__(self, "width", max(1, self.frame_size[0] - self.left))

    @property
    def content_size(self) -> tuple[int, int]:
        return (int(self.width or 0), int(self.height))

    @property
    def aspect_dev(self) -> float:
        """Content aspect divided by 16:9. >1 is wider than 16:9, <1 is taller."""
        width, height = self.content_size
        if height <= 0 or width <= 0:
            return 1.0
        return (width / height) / REFERENCE_ASPECT

    @property
    def vertical_scale(self) -> float:
        """Residual vertical UI scale after `normalize()`; 1.0 on ultrawide frames."""
        dev = self.aspect_dev
        return dev if dev < 1.0 else 1.0

    @property
    def horizontal_scale(self) -> float:
        """Residual horizontal UI scale after `normalize()`; 1.0 on 16:9 and 16:10."""
        dev = self.aspect_dev
        return 1.0 / dev if dev > 1.0 else 1.0

    @property
    def is_ultrawide(self) -> bool:
        return self.horizontal_scale < 1.0

    def normalize(self, frame: Frame) -> Frame:
        if self == REFERENCE_VIEWPORT:
            return frame
        top, height = self.top, self.height
        left, width = int(self.left), int(self.width or 0)
        content = frame[top:top + height, left:left + width]
        shrink = width >= REFERENCE_SIZE[0] and height >= REFERENCE_SIZE[1]
        return cv2.resize(content, REFERENCE_SIZE, interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)

    def to_capture(self, x: int, y: int) -> tuple[int, int]:
        ref_width, ref_height = REFERENCE_SIZE
        width, height = self.content_size
        x = min(ref_width - 1, max(0, int(x)))
        y = min(ref_height - 1, max(0, int(y)))
        return (self.left + min(width - 1, round(x * width / ref_width)),
                self.top + min(height - 1, round(y * height / ref_height)))

    def to_reference(self, x: int, y: int) -> tuple[int, int]:
        """Inverse of `to_capture`, for mapping raw detections back to 1280x720."""
        ref_width, ref_height = REFERENCE_SIZE
        width, height = self.content_size
        cx = min(max(0, int(x) - self.left), width - 1)
        cy = min(max(0, int(y) - self.top), height - 1)
        return (round(cx * ref_width / width), round(cy * ref_height / height))


REFERENCE_VIEWPORT = GameViewport(REFERENCE_SIZE, 0, REFERENCE_SIZE[1])


def scale_bottom_anchored_roi(
    roi: tuple[int, int, int, int],
    vertical_scale: float,
    *,
    pad_y: int = 0,
) -> tuple[int, int, int, int]:
    """Map a bottom-anchored 1280x720 UI ROI under a non-unit normalized vertical scale."""
    return scale_vertical_roi(roi, vertical_scale, anchor_y=REFERENCE_SIZE[1], pad_y=pad_y)


def scale_vertical_roi(
    roi: tuple[int, int, int, int],
    vertical_scale: float,
    *,
    anchor_y: int,
    pad_y: int = 0,
) -> tuple[int, int, int, int]:
    """Map a 1280x720 UI ROI relative to its vertical anchor in the normalized frame."""
    scale = float(vertical_scale)
    if abs(scale - 1.0) < 1e-6:
        return roi
    scale = max(0.5, min(1.5, scale))
    ref_h = REFERENCE_SIZE[1]
    x, y, w, h = roi
    pad = max(0, int(pad_y))
    y0 = max(0, min(ref_h - 1, round(anchor_y + (y - anchor_y) * scale) - pad))
    y1 = max(y0 + 1, min(ref_h, round(anchor_y + (y + h - anchor_y) * scale) + pad))
    return (x, y0, w, y1 - y0)


def _dark_bar(band: Frame) -> bool:
    height, width = band.shape[:2]
    if height <= 0 or width <= 0:
        return False
    sample = band[::max(1, height // 8), ::max(1, width // 48), :3]
    return np.count_nonzero(np.any(sample > 16, axis=2)) <= sample.shape[0] * sample.shape[1] // 100


def _strip_pillarbox(frame: Frame) -> tuple[int, Frame]:
    """Crop symmetric dark side bars so a 16:9 render inside a wide window still works.

    Returns the left offset and the cropped frame. Only symmetric bars are stripped:
    a one-sided dark region is scene content, not a pillarbox.
    """
    height, width = frame.shape[:2]
    if height <= 0 or width <= 0:
        return 0, frame
    min_px = max(_MIN_SIDE_BAR, round(width * _MIN_SIDE_BAR / REFERENCE_SIZE[0]))
    step = max(1, width // 160)
    limit = width // 2 - min_px
    left = 0
    while left < limit and _dark_bar(frame[:, left:left + step]):
        left += step
    if left < min_px:
        return 0, frame
    while left < limit and _dark_bar(frame[:, left:left + 1]):
        left += 1
    right = width
    while right > width - limit and _dark_bar(frame[:, max(0, right - step):right]):
        right -= step
    if width - right < min_px:
        return 0, frame
    while right > left and _dark_bar(frame[:, right - 1:right]):
        right -= 1
    stripped = right - left
    if stripped < min_px * 4:
        return 0, frame
    # Only accept bars that leave a known UI aspect behind. A night scene, a tunnel or a
    # vignette also darkens both edges, and cropping those would shift every coordinate.
    stripped_dev = (stripped / height) / REFERENCE_ASPECT
    if min(abs(stripped_dev - 1.0), abs(stripped_dev - FULLSCREEN_RATIO_DEV)) > RATIO_TOLERANCE:
        return 0, frame
    return left, frame[:, left:right]


def parse_game_frame(
    frame: Frame | None, profile: DisplayProfile = DisplayProfile.WINDOWED,
) -> tuple[GameViewport, Frame]:
    if frame is None or frame.size == 0:
        raise NavigationError("未获取到游戏画面。")
    if frame.ndim != 3 or frame.shape[2] < 3:
        raise NavigationError("游戏截图的颜色格式无效。")
    height, width = frame.shape[:2]
    if (width, height) == REFERENCE_SIZE:
        return (REFERENCE_VIEWPORT, frame)

    left, frame = _strip_pillarbox(frame)
    height, width = frame.shape[:2]
    size = (width, height)
    if size == REFERENCE_SIZE and left == 0:
        return (REFERENCE_VIEWPORT, frame)
    aspect = width / height
    ratio_dev = aspect / REFERENCE_ASPECT

    if abs(ratio_dev - 1.0) <= RATIO_TOLERANCE:
        return (GameViewport(size, 0, height, left, width), frame)

    if profile == DisplayProfile.FULLSCREEN and abs(ratio_dev - FULLSCREEN_RATIO_DEV) <= RATIO_TOLERANCE:
        inner_height = round(width * 9 / 16)
        top = (height - inner_height) // 2
        bottom = top + inner_height
        if top >= 2 and bottom + 1 < height and _dark_bar(frame[:top - 1]) and _dark_bar(frame[bottom + 1:]):
            return (GameViewport(size, top, inner_height, left, width), frame)
        return (GameViewport(size, 0, height, left, width), frame)

    if profile == DisplayProfile.ULTRAWIDE and ULTRAWIDE_MIN_ASPECT <= aspect <= ULTRAWIDE_MAX_ASPECT:
        return (GameViewport(size, 0, height, left, width), frame)

    if ULTRAWIDE_MIN_ASPECT <= aspect <= ULTRAWIDE_MAX_ASPECT:
        hint = (
            "请在 MaaPetit 的设置 → 任务设置 → 运行行为 → 游戏画面配置中选择「21:9 / 32:9 超宽屏」，"
            "或把游戏画面改回 16:9。"
        )
    elif abs(ratio_dev - FULLSCREEN_RATIO_DEV) <= RATIO_TOLERANCE:
        hint = "请在 MaaPetit 的设置 → 任务设置 → 运行行为 → 游戏画面配置中选择「16:10 全屏」。"
    elif profile == DisplayProfile.ULTRAWIDE:
        hint = "请将游戏设为 21:9 或 32:9 超宽屏画面（例如 2560×1080 或 3440×1440）。"
    elif profile == DisplayProfile.FULLSCREEN:
        hint = "请将游戏分辨率设为 16:10（例如 2560×1600）并选择全屏。"
    else:
        hint = "请将游戏设为 16:9 窗口模式（推荐 1920×1080 或 1280×720）。"
    raise GameFrameSizeError(f"当前游戏截图为 {width}×{height}，与所选画面配置不符。{hint}")


def require_game_frame(
    frame: Frame | None, profile: DisplayProfile = DisplayProfile.WINDOWED,
) -> GameViewport:
    return parse_game_frame(frame, profile)[0]
