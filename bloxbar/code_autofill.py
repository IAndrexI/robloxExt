"""Detects Roblox in-game Code TextBox + Redeem button pairs and auto-fills codes reliably."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

import cv2
import mss
import numpy as np

from . import win32_input

REDEEM_KEYWORDS = (
    "redeem",
    "submit",
    "claim",
    "confirm",
    "apply",
    "enter code",
)
# Exact / strong button text labels (preferred)
REDEEM_BUTTON_RE = re.compile(r"^\s*(redeem|submit|claim|confirm|apply|use|enter|ok|go)\s*!?\s*$", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(
    r"(enter\s*(a\s*)?code|type\s*(a\s*)?code|code\s*here|insert\s*code|put\s*code|input\s*code|codes?\s*\.\.\.)",
    re.IGNORECASE,
)


@dataclass
class DetectedCodeUI:
    textbox_xy: tuple[int, int]  # physical screen (x, y) center of code input box
    redeem_xy: tuple[int, int]  # physical screen (x, y) center of Redeem button
    redeem_label: str
    detection_method: str  # "ocr_pair" or "ocr_plus_rect"
    confidence: float = 0.0


@dataclass
class _OcrBox:
    text: str
    score: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) * 0.5

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) * 0.5

    @property
    def w(self) -> float:
        return max(1.0, self.x2 - self.x1)

    @property
    def h(self) -> float:
        return max(1.0, self.y2 - self.y1)


class CodeAutoFiller:
    """Finds (TextBox + Redeem) UI pairs inside Roblox and fills/redeems codes safely."""

    def __init__(self) -> None:
        self._ocr = None
        self._ocr_lock = threading.Lock()

        # Background Auto-Fill Watch state
        self._watching = False
        self._stop_event = threading.Event()
        self._watch_thread: threading.Thread | None = None

    @property
    def is_watching(self) -> bool:
        return self._watching

    def _get_ocr(self):
        with self._ocr_lock:
            if self._ocr is None:
                from rapidocr import RapidOCR

                self._ocr = RapidOCR()
            return self._ocr

    def _run_ocr(self, img_bgr: np.ndarray) -> list[_OcrBox]:
        ocr = self._get_ocr()
        res = ocr(img_bgr)
        boxes: list[_OcrBox] = []
        if res is None:
            return boxes

        # RapidOCR 3.x returns a RapidOCROutput object with .boxes, .txts, .scores
        raw_boxes = getattr(res, "boxes", None)
        raw_txts = getattr(res, "txts", None)
        raw_scores = getattr(res, "scores", None)
        if raw_boxes is not None and raw_txts is not None:
            scores = raw_scores if raw_scores is not None else [1.0] * len(raw_txts)
            for poly, txt, sc in zip(raw_boxes, raw_txts, scores):
                if not txt:
                    continue
                pts = np.asarray(poly, dtype=np.float32)
                boxes.append(
                    _OcrBox(
                        text=str(txt).strip(),
                        score=float(sc),
                        x1=float(pts[:, 0].min()),
                        y1=float(pts[:, 1].min()),
                        x2=float(pts[:, 0].max()),
                        y2=float(pts[:, 1].max()),
                    )
                )
        return boxes

    def _find_adjacent_rect_textbox(
        self,
        img_bgr: np.ndarray,
        redeem_box: _OcrBox,
    ) -> tuple[float, float] | None:
        """Detect an empty horizontal TextBox rectangle immediately left or above a Redeem button."""
        h_img, w_img = img_bgr.shape[:2]

        # Search neighborhood around the Redeem button (left, above, right, below)
        pad_left = int(min(w_img * 0.42, max(240, redeem_box.w * 5.0)))
        pad_right = int(min(w_img * 0.35, max(180, redeem_box.w * 3.5)))
        pad_up = int(min(h_img * 0.22, max(120, redeem_box.h * 5.0)))
        pad_down = int(min(h_img * 0.16, max(90, redeem_box.h * 3.5)))

        rx1 = max(0, int(redeem_box.x1) - pad_left)
        ry1 = max(0, int(redeem_box.y1) - pad_up)
        rx2 = min(w_img, int(redeem_box.x2) + pad_right)
        ry2 = min(h_img, int(redeem_box.y2) + pad_down)

        roi = img_bgr[ry1:ry2, rx1:rx2]
        if roi.size == 0:
            return None

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        edges = cv2.Canny(blurred, 45, 130)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        edges = cv2.dilate(edges, kernel, iterations=1)

        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

        best_candidate: tuple[float, tuple[float, float]] | None = None
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            # Input box geometry: wide horizontal rectangle, not tiny and not the whole popup
            if w < max(75, redeem_box.w * 0.8) or w > w_img * 0.55:
                continue
            if h < max(16, redeem_box.h * 0.55) or h > max(95, redeem_box.h * 3.4):
                continue
            aspect = w / float(h)
            if aspect < 2.2 or aspect > 16.0:
                continue

            gx1 = rx1 + x
            gy1 = ry1 + y
            gx2 = gx1 + w
            gy2 = gy1 + h
            gcx = (gx1 + gx2) * 0.5
            gcy = (gy1 + gy2) * 0.5

            # Must NOT overlap the Redeem button itself
            if not (gx2 < redeem_box.x1 + 12 or gx1 > redeem_box.x2 - 12 or gy2 < redeem_box.y1 + 8 or gy1 > redeem_box.y2 - 8):
                continue

            # Check spatial alignment: either side-by-side (left/right) or stacked directly above
            same_row = abs(gcy - redeem_box.cy) <= max(36.0, redeem_box.h * 1.8)
            is_left = same_row and (gx2 <= redeem_box.x1 + 25) and (redeem_box.x1 - gx2) <= max(90.0, redeem_box.w * 2.0)
            is_right = same_row and (gx1 >= redeem_box.x2 - 25) and (gx1 - redeem_box.x2) <= max(80.0, redeem_box.w * 1.5)
            same_col = (min(gx2, redeem_box.x2) - max(gx1, redeem_box.x1)) >= -40
            is_above = same_col and (gy2 <= redeem_box.y1 + 18) and (redeem_box.y1 - gy2) <= max(95.0, redeem_box.h * 3.2)

            if not (is_left or is_above or is_right):
                continue

            # Interior uniformity check: text input boxes have relatively clean/flat interiors
            interior = gray[y + 3 : max(y + 4, y + h - 3), x + 4 : max(x + 5, x + w - 4)]
            if interior.size == 0:
                continue
            std_val = float(interior.std())
            if std_val > 72.0:
                continue

            # Prefer boxes directly left or directly above the Redeem button
            dist = abs(gcx - redeem_box.cx) + abs(gcy - redeem_box.cy) * 1.5
            priority = dist - (60.0 if is_left else (45.0 if is_above else 0.0))
            if best_candidate is None or priority < best_candidate[0]:
                best_candidate = (priority, (gcx, gcy))

        return best_candidate[1] if best_candidate else None

    def detect_code_ui_in_image(
        self,
        img_bgr: np.ndarray,
        origin_x: int = 0,
        origin_y: int = 0,
        scale_x: float = 1.0,
        scale_y: float = 1.0,
    ) -> DetectedCodeUI | None:
        """Locate a (TextBox + Redeem button) pair in an image and map to screen coordinates."""
        ocr_boxes = self._run_ocr(img_bgr)
        if not ocr_boxes:
            return None

        h_img, w_img = img_bgr.shape[:2]

        # 1. Find Redeem/Submit button candidates
        redeem_candidates: list[_OcrBox] = []
        placeholder_candidates: list[_OcrBox] = []

        for b in ocr_boxes:
            if b.score < 0.45:
                continue
            txt_low = b.text.lower().strip()
            # Ignore ProtuBlox's own top bar (top 45px of window)
            if b.cy < 45:
                continue
            if PLACEHOLDER_RE.search(txt_low):
                placeholder_candidates.append(b)
                continue
            if REDEEM_BUTTON_RE.match(txt_low) or (
                "redeem" in txt_low and len(txt_low) <= 18 and "how to" not in txt_low
            ):
                redeem_candidates.append(b)

        if not redeem_candidates:
            return None

        # Rank exact "Redeem" buttons highest
        def _redeem_rank(b: _OcrBox) -> tuple[int, float]:
            t = b.text.lower().strip()
            exact = 3 if t == "redeem" else (2 if "redeem" in t else 1)
            return (exact, b.score)

        redeem_candidates.sort(key=_redeem_rank, reverse=True)

        # 2. Try OCR-to-OCR pairing first (Placeholder TextBox next to Redeem button)
        for rb in redeem_candidates:
            for pb in placeholder_candidates:
                same_row = abs(pb.cy - rb.cy) <= max(45.0, rb.h * 2.4)
                near_x = abs(pb.cx - rb.cx) <= w_img * 0.45
                same_col = abs(pb.cx - rb.cx) <= max(160.0, w_img * 0.22)
                near_y = abs(pb.cy - rb.cy) <= max(130.0, h_img * 0.24)
                if (same_row and near_x) or (same_col and near_y):
                    tb_sx = int(round(origin_x + pb.cx * scale_x))
                    tb_sy = int(round(origin_y + pb.cy * scale_y))
                    rd_sx = int(round(origin_x + rb.cx * scale_x))
                    rd_sy = int(round(origin_y + rb.cy * scale_y))
                    return DetectedCodeUI(
                        textbox_xy=(tb_sx, tb_sy),
                        redeem_xy=(rd_sx, rd_sy),
                        redeem_label=rb.text,
                        detection_method="ocr_pair",
                        confidence=min(rb.score, pb.score),
                    )

        # 3. Fallback: OCR Redeem button + OpenCV adjacent empty TextBox rectangle
        for rb in redeem_candidates:
            rect_center = self._find_adjacent_rect_textbox(img_bgr, rb)
            if rect_center is not None:
                tb_sx = int(round(origin_x + rect_center[0] * scale_x))
                tb_sy = int(round(origin_y + rect_center[1] * scale_y))
                rd_sx = int(round(origin_x + rb.cx * scale_x))
                rd_sy = int(round(origin_y + rb.cy * scale_y))
                return DetectedCodeUI(
                    textbox_xy=(tb_sx, tb_sy),
                    redeem_xy=(rd_sx, rd_sy),
                    redeem_label=rb.text,
                    detection_method="ocr_plus_rect",
                    confidence=rb.score,
                )

        return None

    def scan_roblox_for_code_ui(self) -> DetectedCodeUI | None:
        """Capture the visible Roblox client and check for a TextBox + Redeem button pair."""
        win = win32_input.find_roblox_window()
        if not win or win.width < 200 or win.height < 150:
            return None

        region = {
            "left": max(0, win.left),
            "top": max(0, win.top),
            "width": win.width,
            "height": win.height,
        }
        with mss.mss() as sct:
            raw = sct.grab(region)
            img_bgra = np.asarray(raw, dtype=np.uint8)
            img_bgr = cv2.cvtColor(img_bgra, cv2.COLOR_BGRA2BGR)

        orig_h, orig_w = img_bgr.shape[:2]
        max_w = 1280
        scale_x = 1.0
        scale_y = 1.0
        if orig_w > max_w:
            new_w = max_w
            new_h = int(round(orig_h * (max_w / float(orig_w))))
            scale_x = orig_w / float(new_w)
            scale_y = orig_h / float(new_h)
            img_bgr = cv2.resize(img_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)

        return self.detect_code_ui_in_image(
            img_bgr,
            origin_x=region["left"],
            origin_y=region["top"],
            scale_x=scale_x,
            scale_y=scale_y,
        )

    def fill_and_redeem_code(
        self,
        code: str,
        detected: DetectedCodeUI,
        delay_sec: float = 0.025,
        press_enter: bool = True,
    ) -> bool:
        """Click the detected Roblox TextBox, clear it, type the code, and click Redeem."""
        win32_input.focus_roblox_window()
        time.sleep(0.14)

        # Click inside the code TextBox so Roblox focuses it
        win32_input.mouse_click("left", detected.textbox_xy[0], detected.textbox_xy[1])
        time.sleep(0.10)
        # Second click helps ensure focus on some Roblox GUI frames
        win32_input.mouse_click("left", detected.textbox_xy[0], detected.textbox_xy[1])
        time.sleep(0.08)

        # Select all + clear any previous text
        win32_input.key_down("ctrl")
        time.sleep(0.02)
        win32_input.tap_key("a", 0.03)
        time.sleep(0.02)
        win32_input.key_up("ctrl")
        time.sleep(0.03)
        win32_input.tap_key("backspace", 0.03)
        time.sleep(0.06)

        # Type exact code via Unicode SendInput
        win32_input.type_text(code, delay_sec=delay_sec, press_enter=False)
        time.sleep(0.10)

        # Click the Redeem button next to the TextBox
        win32_input.mouse_click("left", detected.redeem_xy[0], detected.redeem_xy[1])
        if press_enter:
            time.sleep(0.06)
            win32_input.tap_key("enter", 0.04)
        return True

    def start_watch(
        self,
        get_next_unused_code: Callable[[], str | None],
        on_code_filled: Callable[[str], None],
        on_status: Callable[[str], None],
        on_watch_stopped: Callable[[], None],
        delay_sec: float = 0.025,
        press_enter: bool = True,
    ) -> None:
        """Continuously watch Roblox for a TextBox + Redeem pair and auto-fill unused codes."""
        if self._watching:
            return
        self._watching = True
        self._stop_event.clear()

        def _worker() -> None:
            on_status("Auto-Fill Watch active — open the game's Codes box (TextBox + Redeem)...")
            try:
                while not self._stop_event.is_set():
                    next_code = get_next_unused_code()
                    if not next_code:
                        on_status("All found codes are already marked Used.")
                        break

                    if not win32_input.is_roblox_foreground():
                        self._stop_event.wait(0.45)
                        continue

                    try:
                        ui = self.scan_roblox_for_code_ui()
                    except Exception as exc:
                        on_status(f"Auto-Fill scan error: {exc}")
                        self._stop_event.wait(1.5)
                        continue

                    if self._stop_event.is_set():
                        break

                    if ui is None:
                        self._stop_event.wait(1.1)
                        continue

                    # Re-check Roblox focus and next code right before clicking
                    if not win32_input.is_roblox_foreground():
                        continue
                    next_code = get_next_unused_code()
                    if not next_code:
                        break

                    on_status(f"Detected TextBox + '{ui.redeem_label}' — auto-filling {next_code}...")
                    self.fill_and_redeem_code(
                        next_code,
                        ui,
                        delay_sec=delay_sec,
                        press_enter=press_enter,
                    )
                    on_code_filled(next_code)
                    # Wait briefly for game to process redemption before next code
                    self._stop_event.wait(0.95)
            finally:
                self._watching = False
                on_watch_stopped()

        self._watch_thread = threading.Thread(target=_worker, name="CodeAutoFillWatch", daemon=True)
        self._watch_thread.start()

    def stop_watch(self) -> None:
        if not self._watching:
            return
        self._stop_event.set()
        if self._watch_thread and self._watch_thread.is_alive():
            self._watch_thread.join(timeout=2.0)
        self._watching = False
