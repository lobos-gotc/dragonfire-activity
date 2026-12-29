"""Nightly run: MuMu -> 6 Lobos Tablet -> Dragonfire -> Alliance -> Member List -> snapshot -> site."""

import json
import re
import subprocess
import time
from datetime import datetime
from typing import Optional

from .device import Device, Ocr
from .roster import LOCAL, ROOT, capture, clean_power, save_snapshot, scroll_to_top

MUMUTOOL = "/Applications/MuMuPlayer Pro.app/Contents/MacOS/mumutool"
GAME = "com.wb.goog.hotd.socialstrategy"
TEMPLATES = ROOT / "capture" / "templates"
ALLIANCE_BTN = (2910, 2030)    # 3 flags, left of the market stall, home screen bottom bar
MEMBERS_TAB = (387, 894)       # helmet tab on the left of Alliance Details
TITLE_REGION = (1500, 280, 900, 160)
COUNT_REGION = (2140, 1160, 380, 140)  # "50/50" on Alliance Details
CLOSE_X = (3336, 302)
FAILURES = LOCAL / "failures"


def _mumu(*args, timeout=60) -> dict:
    out = subprocess.run([MUMUTOOL, *map(str, args)], capture_output=True, text=True, timeout=timeout).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {}


def open_instance(index: int, log=print, timeout: float = 240) -> int:
    """Start the MuMu app and the instance if needed; return the instance's adb port."""
    end = time.time() + timeout
    if _mumu("info", index).get("errcode") != 0:
        log("starting MuMuPlayer Pro")
        subprocess.run(["open", "-a", "MuMuPlayer Pro"])
        while _mumu("info", index).get("errcode") != 0:
            if time.time() > end:
                raise RuntimeError("MuMuPlayer Pro did not start")
            time.sleep(3)
    info = _mumu("info", index)["return"]
    if info.get("state") != "running":
        log(f"opening instance {index} ({info.get('name')})")
        _mumu("open", index)
    while not (info := _mumu("info", index).get("return", {})).get("adb_port") or info.get("state") != "running":
        if time.time() > end:
            raise RuntimeError(f"instance {index} did not start")
        time.sleep(3)
    return int(info["adb_port"])


def _find(img, name: str, threshold: float = 0.8):
    import cv2
    import numpy as np
    tpl = cv2.imread(str(TEMPLATES / name))
    res = cv2.matchTemplate(cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR), tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(res)
    return (x + tpl.shape[1] // 2, y + tpl.shape[0] // 2) if score >= threshold else None


def wait_for_home(device, log=print, timeout: float = 180, step: float = 4):
    """Wait for the alliance button, closing any popup X that shows up on the way."""
    end = time.time() + timeout
    while time.time() < end:
        img = device.screenshot()
        if _find(img, "alliance_btn.png"):
            return img
        x = _find(img, "close_x.png")
        if x:
            log(f"closing a popup at {x}")
            device.tap(*x)
        time.sleep(step)
    raise RuntimeError("the home screen (alliance button) never showed up")


def open_member_list(device, ocr, log=print) -> Optional[int]:
    """Open Alliance Details -> Member List; return the member count shown on Details."""
    expected = None
    for attempt in range(3):
        # A tile or info popup left open on the map eats the first tap, so tap until Details shows its count.
        if attempt:
            wait_for_home(device, log)
        device.tap(*ALLIANCE_BTN)
        time.sleep(3)
        text = " ".join(h.text for h in ocr.read_text(device.screenshot(), COUNT_REGION))
        m = re.search(r"(\S+)\s*/\s*\S+", text)
        expected = clean_power(m.group(1)) if m else None
        if expected:
            break
    log(f"alliance has {expected if expected else 'an unreadable number of'} members ({text!r})")
    for _ in range(3):
        device.tap(*MEMBERS_TAB)
        time.sleep(3)
        title = " ".join(h.text for h in ocr.read_text(device.screenshot(), TITLE_REGION)).upper()
        if "MEMBER" in title:
            log("Member List is open")
            return expected
    raise RuntimeError(f"Member List did not open (title read: {title!r})")


def nightly(index: int, alliance: str, notes: str = "", close_after: bool = False, log=print) -> dict:
    was_running = _mumu("info", index).get("return", {}).get("state") == "running"
    port = open_instance(index, log)
    device = Device(port)
    for _ in range(60):
        if device.connect() and device.shell("getprop sys.boot_completed").strip() == "1":
            break
        time.sleep(3)
    else:
        raise RuntimeError("Android did not finish booting")
    ocr = Ocr()
    try:
        device.screenshot()                # learns the screen size
        if GAME not in device.shell("dumpsys activity activities | grep -m1 topResumedActivity"):
            log("launching Dragonfire")
            device.shell(f"monkey -p {GAME} -c android.intent.category.LAUNCHER 1")
            time.sleep(10)
        else:
            device.tap(*CLOSE_X)           # back out of whatever window is open
            time.sleep(2)
        wait_for_home(device, log)
        expected = open_member_list(device, ocr, log)
        rows = capture(device, ocr, log=log)
        if expected and len(rows) < expected:
            # Login times tick between passes, so the second pass only adds names not yet seen.
            log(f"read {len(rows)} of {expected} - reading the list again")
            scroll_to_top(device)
            names = {r.name for r in rows}
            rows += [r for r in capture(device, ocr, log=log) if r.name not in names]
        if expected and len(rows) != expected:
            log(f"warning: {len(rows)} members read, Alliance Details says {expected}")
        snap = save_snapshot(rows, alliance, notes=notes)
        log(f"saved {snap['date']}: {len(rows)} members")
        device.tap(*CLOSE_X)
        return snap
    except Exception:
        FAILURES.mkdir(parents=True, exist_ok=True)
        shot = FAILURES / f"{datetime.now():%Y%m%d-%H%M%S}.png"
        device.screenshot().save(shot)
        log(f"failed - screenshot saved to {shot}")
        raise
    finally:
        if close_after and not was_running:
            log(f"closing instance {index}")
            _mumu("close", index)
