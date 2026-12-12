from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from maapetit.agent.daily.exploration import ARROW_ROI, DialogueDetector, Exploration, QUOTE_ROI
from maapetit.agent.daily.runtime import Runtime
from maapetit.agent import fishing_vision as fv_mod
from maapetit.agent.game_view import (
    DisplayProfile,
    GameFrameSizeError,
    parse_game_frame,
    require_game_frame,
    scale_bottom_anchored_roi,
)
from maapetit.agent.jump_vision import has_jump_prompt
from maapetit.agent.vision import anisotropic_scale, prepared_template

ROOT = Path(__file__).resolve().parents[1]


class TestDisplayProfiles(unittest.TestCase):
    def setUp(self):
        manifest = json.loads((ROOT / "options" / "Runtime.json").read_text(encoding="utf-8"))
        self.option = manifest["option"]["GameDisplayProfile"]
        self.assertIn("GameDisplayProfile", manifest["global_option"])

    def make_context(self, capture, profile):
        job = Mock(succeeded=True)
        job.wait.return_value = job
        controller = SimpleNamespace(
            post_screencap=Mock(return_value=job),
            cached_image=capture,
            post_click=Mock(return_value=job),
        )
        if profile is None:
            nodes = {}
        else:
            case = next(item for item in self.option["cases"] if item["name"] == profile)
            nodes = {
                name: {"action": {"type": "Custom", "param": override}}
                for name, override in case["pipeline_override"].items()
            }
        return SimpleNamespace(
            get_node_data=nodes.get,
            tasker=SimpleNamespace(controller=controller, stopping=False),
        )

    def test_default_keeps_reference_and_rejects_16x10(self):
        self.assertEqual(self.option["default_case"], DisplayProfile.WINDOWED)
        frame = np.full((720, 1280, 3), 60, dtype=np.uint8)
        runtime = Runtime(self.make_context(frame, profile=None))
        self.assertIs(runtime.capture(), frame)
        runtime.click(640, 620, post_delay=0)
        runtime.controller.post_click.assert_called_once_with(640, 620)

        runtime.controller.cached_image = np.full((720, 1152, 3), 60, dtype=np.uint8)
        with self.assertRaisesRegex(GameFrameSizeError, "16:10 全屏"):
            runtime.capture()

    def test_fullscreen_normalizes_native_capture_and_inverse_maps_click(self):
        capture = np.full((720, 1152, 3), 60, dtype=np.uint8)
        runtime = Runtime(self.make_context(capture, profile=DisplayProfile.FULLSCREEN))
        self.assertEqual(runtime.capture().shape, (720, 1280, 3))
        self.assertAlmostEqual(runtime.capture_vertical_scale, 0.9)
        runtime.click(640, 620, post_delay=0)
        runtime.controller.post_click.assert_called_once_with(576, 620)

    def test_fullscreen_letterbox_resident_click_keeps_content_offset(self):
        capture = np.zeros((800, 1280, 3), dtype=np.uint8)
        capture[40:760] = 60
        assist = Exploration(self.make_context(capture, profile=DisplayProfile.FULLSCREEN))
        frame = assist._capture_assist()
        self.assertIsNotNone(frame)
        self.assertTrue(np.all(frame == 60))
        self.assertEqual(assist.capture_vertical_scale, 1)
        adapter = SimpleNamespace(click_window_pos=Mock(return_value=True))
        self.assertTrue(assist._click_point(adapter, (640, 620), foreground=False))
        adapter.click_window_pos.assert_called_once_with(
            640, 660, assist._assist_pause, seconds=0.05, ref_size=(1280, 800),
        )

    def test_fullscreen_accepts_reference_capture_and_rejects_unrelated_aspect(self):
        reference_frame = np.full((720, 1280, 3), 60, dtype=np.uint8)
        self.assertIs(require_game_frame(reference_frame, DisplayProfile.FULLSCREEN).normalize(reference_frame),
                      reference_frame)
        with self.assertRaises(GameFrameSizeError):
            require_game_frame(np.zeros((720, 960, 3), dtype=np.uint8), DisplayProfile.FULLSCREEN)

    def test_jump_prompt_near_bottom_of_fullscreen_search_region(self):
        frame = np.full((720, 1280, 3), (46, 92, 117), dtype=np.uint8)
        cv2.circle(frame, (1220, 502), 27, (51, 191, 242), -1)
        self.assertTrue(has_jump_prompt(frame))
        capture = cv2.warpAffine(
            frame, np.float32([[2, 0, 0], [0, 2, 160]]), (2560, 1600),
            borderMode=cv2.BORDER_REPLICATE,
        )
        viewport = require_game_frame(capture, DisplayProfile.FULLSCREEN)
        self.assertTrue(has_jump_prompt(viewport.normalize(capture), vertical_scale=viewport.vertical_scale))
        frame[:] = (46, 92, 117)
        self.assertFalse(has_jump_prompt(frame, vertical_scale=viewport.vertical_scale))

    @staticmethod
    def _compose_dialogue_16x9(
        detector: DialogueDetector,
        *,
        arrow_name: str | None = None,
        waiting_dots: bool = False,
        choice_pill: bool = False,
    ) -> np.ndarray:
        frame = np.full((720, 1280, 3), (60, 90, 70), dtype=np.uint8)
        frame[520:685, 350:938] = (212, 234, 236)
        frame[570:595, 420:760] = (55, 65, 80)

        def _paste(tpl: tuple[str, np.ndarray, np.ndarray], x: int, y: int) -> None:
            _, bgr, alpha = tpl
            th, tw = bgr.shape[:2]
            af = (alpha.astype(np.float32) / 255.0)[:, :, None]
            dst = frame[y : y + th, x : x + tw].astype(np.float32)
            frame[y : y + th, x : x + tw] = np.clip(bgr.astype(np.float32) * af + dst * (1.0 - af), 0, 255).astype(np.uint8)

        assert detector._quote_template is not None
        qx, qy, _, _ = QUOTE_ROI
        _paste(detector._quote_template, qx + 16, qy + 10)
        if arrow_name is not None:
            tpl = next(item for item in detector._arrow_templates if item[0] == arrow_name)
            ax, ay, _, _ = ARROW_ROI
            _paste(tpl, ax + 14, ay + 11)
        if waiting_dots:
            for dx in (616, 636, 656):
                frame[672:682, dx : dx + 10] = (90, 190, 235)
        if choice_pill:
            # 32px tall charcoal choice pill shrinks to ~29px in 16:10 native (0.9x).
            frame[320:352, 920:1120] = (42, 46, 53)
            frame[330:342, 950:1030] = (235, 235, 235)
        return frame

    @staticmethod
    def _to_native_16x10_capture(frame_16x9: np.ndarray) -> np.ndarray:
        """Simulate Unity MatchWidth (0.9x) bottom-anchored UI inside native 1152x720."""
        ui_h = round(frame_16x9.shape[0] * 0.9)
        ui = cv2.resize(frame_16x9, (1152, ui_h), interpolation=cv2.INTER_AREA)
        raw = np.full((720, 1152, 3), (60, 90, 70), dtype=np.uint8)
        raw[720 - ui_h : 720, :] = ui
        return raw

    def test_dialogue_detector_handles_native_16x10_fullscreen_states(self):
        detector_base = DialogueDetector()
        if not detector_base.ready or detector_base._quote_template is None:
            self.skipTest("dialogue templates missing")

        # Typing (new-fish bubble), teardrop (cream & gold), waiting dots, and choice pill.
        cases = [
            ("typing", dict()),
            ("teardrop", dict(arrow_name="continue_cream.png")),
            ("teardrop", dict(arrow_name="continue_gold.png")),
            ("waiting", dict(waiting_dots=True)),
            ("choice", dict(choice_pill=True)),
        ]
        for expected_kind, kwargs in cases:
            frame_16x9 = self._compose_dialogue_16x9(detector_base, **kwargs)
            raw_16x10 = self._to_native_16x10_capture(frame_16x9)
            runtime = Runtime(self.make_context(raw_16x10, profile=DisplayProfile.FULLSCREEN))
            norm_16x10 = runtime.capture()
            self.assertAlmostEqual(runtime.capture_vertical_scale, 0.9)

            detector = DialogueDetector(vertical_scale_fn=lambda: runtime.capture_vertical_scale)
            hit = detector.detect(norm_16x10, include_waiting=True)
            self.assertIsNotNone(hit, f"expected {expected_kind} hit in native 16:10")
            assert hit is not None
            self.assertEqual(hit.kind, expected_kind)
            if expected_kind == "waiting":
                self.assertIsNone(detector.detect(norm_16x10, include_waiting=False))

    def test_ultrawide_viewport_reports_horizontal_squeeze_only(self):
        self.assertIn("Ultrawide", [case["name"] for case in self.option["cases"]])
        for size, expected in (
            ((3440, 1440), 1280 / 3440 * 1440 / 720),
            ((2560, 1080), 1280 / 2560 * 1080 / 720),
            ((3840, 1080), 0.5),
        ):
            viewport = require_game_frame(
                np.full((size[1], size[0], 3), 60, dtype=np.uint8), DisplayProfile.ULTRAWIDE,
            )
            self.assertAlmostEqual(viewport.horizontal_scale, expected, places=3)
            self.assertAlmostEqual(viewport.vertical_scale, 1.0, places=6)
            self.assertTrue(viewport.is_ultrawide)

    def test_ultrawide_normalizes_and_keeps_edge_and_center_clicks(self):
        capture = np.full((1440, 3440, 3), 60, dtype=np.uint8)
        runtime = Runtime(self.make_context(capture, profile=DisplayProfile.ULTRAWIDE))
        self.assertEqual(runtime.capture().shape, (720, 1280, 3))
        self.assertAlmostEqual(runtime.capture_horizontal_scale, 1280 / 3440 * 1440 / 720, places=3)
        # Left edge, center and right edge all map onto the full ultrawide frame.
        runtime.click(4, 360, post_delay=0)
        runtime.click(640, 360, post_delay=0)
        runtime.click(1275, 360, post_delay=0)
        clicks = [call.args for call in runtime.controller.post_click.call_args_list]
        self.assertEqual(clicks[0], (11, 720))
        self.assertEqual(clicks[1], (1720, 720))
        self.assertEqual(clicks[2], (3427, 720))

    def test_ultrawide_round_trips_reference_coordinates(self):
        viewport = require_game_frame(
            np.full((1440, 3440, 3), 60, dtype=np.uint8), DisplayProfile.ULTRAWIDE,
        )
        for point in ((0, 0), (640, 360), (1279, 719), (1150, 24)):
            self.assertEqual(viewport.to_reference(*viewport.to_capture(*point)), point)

    def test_pillarboxed_16x9_inside_wide_window_is_cropped(self):
        capture = np.zeros((1440, 3440, 3), dtype=np.uint8)
        capture[:, 440:3000] = 60
        for profile in (DisplayProfile.WINDOWED, DisplayProfile.ULTRAWIDE):
            viewport, content = parse_game_frame(capture, profile)
            self.assertEqual(viewport.content_size, (2560, 1440))
            self.assertEqual(viewport.left, 440)
            self.assertAlmostEqual(viewport.horizontal_scale, 1.0, places=6)
            self.assertEqual(content.shape[1], 2560)

    def test_dark_scene_edges_are_not_mistaken_for_pillarbox(self):
        for bar in (500, 760):
            capture = np.full((1440, 3440, 3), 60, dtype=np.uint8)
            capture[:, :bar] = 0
            capture[:, 3440 - bar:] = 0
            viewport, _ = parse_game_frame(capture, DisplayProfile.ULTRAWIDE)
            self.assertEqual(viewport.left, 0)
            self.assertEqual(viewport.content_size, (3440, 1440))

    def test_one_sided_dark_region_is_scene_content_not_pillarbox(self):
        capture = np.full((1440, 3440, 3), 60, dtype=np.uint8)
        capture[:, :600] = 0
        viewport, _ = parse_game_frame(capture, DisplayProfile.ULTRAWIDE)
        self.assertEqual(viewport.left, 0)
        self.assertEqual(viewport.content_size, (3440, 1440))

    def test_ultrawide_is_rejected_with_a_profile_hint_under_windowed(self):
        with self.assertRaisesRegex(GameFrameSizeError, "超宽屏"):
            require_game_frame(np.full((1440, 3440, 3), 60, dtype=np.uint8), DisplayProfile.WINDOWED)

    def test_anisotropic_scale_squeezes_only_width(self):
        image = np.zeros((40, 60, 3), dtype=np.uint8)
        squashed = anisotropic_scale(image, 1.0, 0.7442)
        self.assertEqual(squashed.shape[:2], (40, round(60 * 0.7442)))
        self.assertIs(anisotropic_scale(image), image)

    def test_template_scale_x_recovers_horizontally_squashed_glyph(self):
        glyph = np.zeros((40, 60, 3), dtype=np.uint8)
        glyph[:, :] = (30, 30, 30)
        cv2.rectangle(glyph, (4, 4), (55, 35), (240, 240, 240), -1)
        cv2.circle(glyph, (30, 20), 9, (30, 30, 30), -1)
        squashed = cv2.resize(glyph, (round(60 * 0.7442), 40), interpolation=cv2.INTER_AREA)
        frame = np.full((720, 1280, 3), 20, dtype=np.uint8)
        frame[300:340, 1100:1100 + squashed.shape[1]] = squashed
        crop = frame[290:350, 1090:1160]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "glyph.png"
            self.assertTrue(cv2.imwrite(str(path), glyph))
            exact = prepared_template(path).image
            shrunk = prepared_template(path, scale_x=0.7442).image
            self.assertEqual(shrunk.shape[1], round(60 * 0.7442))
            score_exact = float(cv2.matchTemplate(crop, exact, cv2.TM_CCOEFF_NORMED).max())
            score_shrunk = float(cv2.matchTemplate(crop, shrunk, cv2.TM_CCOEFF_NORMED).max())
        self.assertGreater(score_shrunk, 0.9)
        self.assertGreater(score_shrunk, score_exact + 0.05)

    def test_recognize_catch_info_scales_dialogue_roi_only_for_non_unit_vertical_scale(self):
        seen_rois: list[tuple[int, int, int, int]] = []
        dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        def _fake_ocr(*, roi, frame=None):
            seen_rois.append(tuple(roi))
            return [SimpleNamespace(text="第一次钓到了薄荷炫彩灯鱼。", box=(400, 580, 300, 24), score=0.95)]

        rt_16x9 = SimpleNamespace(capture_vertical_scale=1.0, ocr=_fake_ocr)
        info_16x9 = fv_mod.recognize_catch_info(rt_16x9, dialogue_frame=dummy_frame, live_fallback=False)
        self.assertEqual(info_16x9.name, "薄荷炫彩灯鱼")
        self.assertEqual(seen_rois[-1], fv_mod.DIALOGUE_TEXT_ROI)

        rt_16x10 = SimpleNamespace(capture_vertical_scale=0.9, ocr=_fake_ocr)
        info_16x10 = fv_mod.recognize_catch_info(rt_16x10, dialogue_frame=dummy_frame, live_fallback=False)
        self.assertEqual(info_16x10.name, "薄荷炫彩灯鱼")
        self.assertEqual(seen_rois[-1], scale_bottom_anchored_roi(fv_mod.DIALOGUE_TEXT_ROI, 0.9, pad_y=4))
        self.assertGreater(seen_rois[-1][1], fv_mod.DIALOGUE_TEXT_ROI[1])


if __name__ == "__main__":
    unittest.main()
