"""Read the Dragonfire Member List page by page and keep one snapshot per day.

The member list must already be open and scrolled to the top. Each page is OCR'd, rows are
rebuilt from the text positions, then the list is swiped up until a page adds nobody new.

Snapshots live in local/snapshots.json (never committed) as a list ordered by date:
    {date, alliance, captured_at, notes, players: [{id, name, power, login}]}
Player ids survive renames: a new name is matched to an unclaimed previous id when the name is
close or the power is within a few percent.
"""

import difflib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "local"
SNAPSHOTS = LOCAL / "snapshots.json"

REF_RES = (3840, 2160)
LIST_REGION = (850, 650, 1720, 1510)  # name + power + last login columns, x y w h
POWER_X = 1600                        # text left of this is a name
LOGIN_X = 2100                        # text right of this is a login time
SWIPE = (1300, 1800, 1300, 1100)      # over the names, away from the action buttons
ROW_GAP = 60
EDGE = 90                             # half a row: rows centred closer than this to the list's
                                      # top or bottom are cut off, and are read on another page
MIN_POWER_WITHOUT_LOGIN = 100_000
LAST_RUN = LOCAL / "last_run"

_DIGIT_FIX = str.maketrans({"l": "1", "I": "1", "i": "1", "|": "1", "O": "0", "o": "0",
                            "Z": "2", "z": "2", "S": "5", "B": "8", "G": "6", "U": "0", "/": "7"})
_LOGIN_RE = re.compile(r"^(?:\d+[dhms])(?: \d+[dhms])?$")


def clean_login(text: str) -> Optional[str]:
    """'lh 44m' -> '1h 44m', 'Sh 54m' -> '5h 54m'. Unit letters stay, everything else must be digits."""
    t = re.sub(r"([dhms])(?=[^\s])", r"\1 ", text.strip())
    if t.lower() in ("online", "now"):
        return "online"
    parts = []
    for part in t.split():
        if len(part) < 2:
            return None
        num, unit = part[:-1].translate(_DIGIT_FIX), part[-1].lower()
        parts.append(num + unit)
    out = " ".join(parts)
    return out if _LOGIN_RE.match(out) else None


def clean_power(text: str) -> Optional[int]:
    digits = re.sub(r"[^\d]", "", text.translate(_DIGIT_FIX))
    return int(digits) if digits else None


@dataclass
class Row:
    name: str
    power: int
    login: Optional[str]
    alts: tuple = ()


def _scale(res):
    sx, sy = res[0] / REF_RES[0], res[1] / REF_RES[1]
    region = tuple(round(v * s) for v, s in zip(LIST_REGION, (sx, sy, sx, sy)))
    return sx, sy, region


def parse_page(hits, res=REF_RES) -> List[Row]:
    """Group OCR hits into rows by height, then split each row into columns by x."""
    sx, sy, (_, top, _, height) = _scale(res)
    lo, hi = top + EDGE * sy, top + height - EDGE * sy
    groups: List[list] = []
    for h in sorted((h for h in hits if lo <= h.center[1] <= hi), key=lambda h: h.center[1]):
        if groups and h.center[1] - groups[-1][0].center[1] < ROW_GAP * sx:
            groups[-1].append(h)
        else:
            groups.append([h])
    rows = []
    for g in groups:
        cols: Dict[str, List[str]] = {"name": [], "power": [], "login": []}
        for h in sorted(g, key=lambda h: h.center[0]):
            x = h.center[0]
            cols["name" if x < POWER_X * sx else "power" if x < LOGIN_X * sx else "login"].append(h.text)
        name, power = " ".join(cols["name"]).strip(), clean_power(" ".join(cols["power"]))
        login = clean_login(" ".join(cols["login"]))
        # Chat lines and banners drawn over the list read as rows with a tiny "power" and no login.
        if name and power and (login or power >= MIN_POWER_WITHOUT_LOGIN):
            rows.append(Row(name, power, login))
    return rows


def _same_member(a: Row, b: Row) -> bool:
    """Same power, and the logins agree, one is missing, or the names match (a digit of the
    login misread on one page). Two members with the exact same power are told apart by name
    and login."""
    if a.power != b.power:
        return False
    if a.login == b.login or not a.login or not b.login:
        return True
    return difflib.SequenceMatcher(None, a.name.lower(), b.name.lower()).ratio() >= 0.8


def capture(device, ocr, max_pages: int = 20, settle: float = 1.5, log=print) -> List[Row]:
    """Read every member, scrolling until a page brings no new names."""
    # A row seen on two pages can be read with two spellings ("QUEEN" / "OUEEN" for one name) or, cut off at
    # the screen edge, without its login - see _same_member. The spelling read most often wins.
    sx, sy, region = _scale(device.resolution)
    seen: List[Row] = []
    spellings: Dict[int, Dict[str, int]] = {}
    LAST_RUN.mkdir(parents=True, exist_ok=True)
    for old in LAST_RUN.glob("page_*.png"):
        old.unlink()
    for page in range(max_pages):
        img = device.screenshot()
        img.save(LAST_RUN / f"page_{page + 1}.png")
        rows = parse_page(ocr.read_text(img, region), device.resolution)
        new = 0
        for r in rows:
            match = next((s for s in seen if _same_member(s, r)), None)
            if match is None:
                seen.append(r)
                match, new = r, new + 1
            elif not match.login:
                match.login = r.login
            counts = spellings.setdefault(id(match), {})
            counts[r.name] = counts.get(r.name, 0) + 1
        log(f"page {page + 1}: {len(rows)} rows, {new} new ({len(seen)} total)")
        if page and not new:
            break
        x1, y1, x2, y2 = SWIPE
        device.swipe(round(x1 * sx), round(y1 * sy), round(x2 * sx), round(y2 * sy), 900)
        time.sleep(settle)
    for row in seen:
        ranked = sorted(spellings[id(row)], key=spellings[id(row)].get, reverse=True)
        row.name, row.alts = ranked[0], tuple(ranked[1:])
    return seen


def scroll_to_top(device, swipes: int = 8, settle: float = 0.6):
    sx, sy, _ = _scale(device.resolution)
    x1, y1, x2, y2 = SWIPE
    for _ in range(swipes):
        device.swipe(round(x2 * sx), round(y2 * sy), round(x1 * sx), round(y1 * sy), 300)
        time.sleep(settle)


def load(path: Path = SNAPSHOTS) -> List[dict]:
    return json.loads(path.read_text()) if path.exists() else []


def assign_ids(rows: List[Row], previous: Optional[dict]) -> List[dict]:
    """Keep each player's id across days: exact name first, then a close name or close power."""
    old = {p["name"]: p for p in (previous or {}).get("players", [])}
    taken = set()
    out: List[Optional[dict]] = [None] * len(rows)
    for i, r in enumerate(rows):
        known = next((n for n in (r.name, *r.alts) if n in old and old[n]["id"] not in taken), None)
        if known:
            r.name = known
            out[i] = {"id": old[known]["id"], "matched": "name"}
            taken.add(old[known]["id"])
    free = [p for p in old.values() if p["id"] not in taken]
    for i, r in enumerate(rows):
        if out[i] or not free:
            continue
        def score(p):
            ratio = difflib.SequenceMatcher(None, r.name.lower(), p["name"].lower()).ratio()
            closeness = 1 - min(1, abs(r.power - p["power"]) / max(p["power"], 1) / 0.05)
            return ratio + 0.5 * closeness, ratio, closeness
        best = max(free, key=score)
        total, ratio, closeness = score(best)
        if ratio >= 0.75 or (ratio >= 0.4 and closeness > 0.5):
            out[i] = {"id": best["id"], "matched": f"renamed from {best['name']}"}
            free.remove(best)
    next_id = 1 + max([int(p["id"][1:]) for p in old.values()] or [0])
    players = []
    for r, m in zip(rows, out):
        if not m:
            m = {"id": f"p{next_id}", "matched": "new"}
            next_id += 1
        player = {"id": m["id"], "name": r.name, "power": r.power, "login": r.login or ""}
        if m["matched"].startswith("renamed"):
            player["note"] = m["matched"]
        players.append(player)
    return players


def save_snapshot(rows: List[Row], alliance: str, date: Optional[str] = None, notes: str = "",
                  path: Path = SNAPSHOTS) -> dict:
    """Add (or replace) the snapshot for `date`, matching ids against the latest earlier one."""
    now = datetime.now()
    date = date or now.strftime("%Y-%m-%d")
    snaps = [s for s in load(path) if s["date"] != date]
    previous = max((s for s in snaps if s["date"] < date), key=lambda s: s["date"], default=None)
    rows = sorted(rows, key=lambda r: -r.power)
    snap = {"date": date, "alliance": alliance, "captured_at": now.isoformat(timespec="minutes"),
            "notes": notes, "players": assign_ids(rows, previous)}
    snaps = sorted(snaps + [snap], key=lambda s: s["date"])
    data = json.dumps(snaps, indent=1, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temp file and rename, so a crash mid-write never leaves a half-written history.
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data)
    tmp.replace(path)
    backups = path.parent / "backups"
    backups.mkdir(exist_ok=True)
    (backups / f"{date}.json").write_text(data)
    return snap
