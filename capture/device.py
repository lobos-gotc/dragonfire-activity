"""The emulator over ADB (adb-shell), and EasyOCR tuned for the game's light-on-dark text."""

import os
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image

Region = Tuple[int, int, int, int]  # x, y, w, h
KEY = Path(os.path.expanduser("~/.dragonfire-activity/adb_key"))


class Device:
    def __init__(self, port: int, host: str = "127.0.0.1"):
        self.host, self.port = host, port
        self._adb = None
        self.resolution: Optional[Tuple[int, int]] = None

    def connect(self, timeout: float = 10.0) -> bool:
        from adb_shell.adb_device import AdbDeviceTcp
        from adb_shell.auth.keygen import keygen
        from adb_shell.auth.sign_pythonrsa import PythonRSASigner
        if not KEY.exists():
            KEY.parent.mkdir(parents=True, exist_ok=True)
            keygen(str(KEY))
        signer = PythonRSASigner(Path(f"{KEY}.pub").read_text(), KEY.read_text())
        try:
            self._adb = AdbDeviceTcp(self.host, self.port, default_transport_timeout_s=timeout)
            self._adb.connect(rsa_keys=[signer], auth_timeout_s=timeout)
            return True
        except Exception:
            self._adb = None
            return False

    def _retry(self, fn, tries: int = 3):
        """MuMu sometimes stalls one transfer while the game is busy loading; a fresh
        connection gets past it."""
        for attempt in range(tries):
            try:
                return fn()
            except Exception:
                if attempt == tries - 1:
                    raise
                time.sleep(2)
                self.connect()

    def shell(self, cmd: str) -> str:
        return self._retry(lambda: self._adb.shell(cmd, timeout_s=30, read_timeout_s=30) or "")

    def screenshot(self) -> Image.Image:
        """Raw `screencap` (RGBA pixels): much faster than PNG for a 4K screen."""
        raw = self._retry(lambda: self._adb.shell("screencap", decode=False, timeout_s=30, read_timeout_s=30))
        w, h, _ = struct.unpack("<III", raw[:12])
        img = Image.frombuffer("RGBA", (w, h), raw[len(raw) - w * h * 4:], "raw", "RGBA", 0, 1).convert("RGB")
        self.resolution = img.size
        return img

    def tap(self, x: int, y: int):
        self.shell(f"input tap {x} {y}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 300):
        self.shell(f"input swipe {x1} {y1} {x2} {y2} {ms}")


@dataclass
class TextHit:
    text: str
    confidence: float
    box: Region

    @property
    def center(self) -> Tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2


class Ocr:
    """Light text on a dark panel reads best inverted and contrast-boosted (CLAHE)."""

    def __init__(self):
        self._reader = None

    def read_text(self, img: Image.Image, region: Optional[Region] = None) -> List[TextHit]:
        import cv2
        import easyocr
        if self._reader is None:
            self._reader = easyocr.Reader(["en"], gpu=False, verbose=False, quantize=True)
        ox, oy = 0, 0
        if region:
            ox, oy, w, h = region
            img = img.crop((ox, oy, ox + w, oy + h))
        gray = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
        if gray.mean() < 100:
            gray = cv2.bitwise_not(gray)
        enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        results = self._reader.readtext(cv2.cvtColor(enhanced, cv2.COLOR_GRAY2RGB), paragraph=False,
                                        width_ths=0.7, text_threshold=0.5, low_text=0.3,
                                        decoder="greedy", contrast_ths=0.05)
        hits = []
        for box, text, conf in results:
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            hits.append(TextHit(text, conf, (int(min(xs)) + ox, int(min(ys)) + oy,
                                             int(max(xs) - min(xs)), int(max(ys) - min(ys)))))
        return hits
