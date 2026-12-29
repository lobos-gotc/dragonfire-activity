# Dragonfire activity · Mutineers power rankings

A password-protected dashboard of the Mutineers alliance in Game of Thrones: Dragonfire: power rankings,
daily and overall gains, login activity and roster changes.

Every night at 2:00 AM a launchd job opens the MuMu tablet, starts Dragonfire, reads the alliance
Member List with OCR, saves the day's snapshot and publishes it, encrypted, to GitHub Pages.

## How it fits together

| Part | Where |
|---|---|
| Site (static, GitHub Pages) | `index.html`, `app.js`, `style.css` |
| Published data | `data.json`: the snapshots, AES-256-GCM encrypted. Nothing readable without the password |
| Capture | `capture/`: ADB + OCR (`device.py`), list reading (`roster.py`), nightly flow (`nightly.py`), encrypt + push (`publish.py`) |
| Raw data (never committed) | `local/snapshots.json`, plus `backups/`, `last_run/` page screenshots, `failures/`, `nightly.log` |

The browser decrypts `data.json` with the password (PBKDF2-SHA256, 600,000 iterations, then AES-GCM).
The password is kept in the macOS Keychain, never in the repo.

## Set the password

Run this once. It asks for the password twice and stores it in the Keychain:

```bash
security add-generic-password -a "$USER" -s dragonfire-activity -w
```

To change it, delete the old one first, then run `publish` so `data.json` is re-encrypted:

```bash
security delete-generic-password -s dragonfire-activity
```

## Commands

Uses the Python environment of `gotc-clicker`, which already has EasyOCR, OpenCV and adb-shell.

```bash
PY=~/repos/personal/gotc-clicker/venv/bin/python
$PY -m capture nightly --close-after   # the full nightly run
$PY -m capture read --port 26944 --top # read a Member List that's already open
$PY -m capture publish                 # re-encrypt and push local/snapshots.json
```

## Nightly job

`~/Library/LaunchAgents/com.dragonfire-activity.nightly.plist` runs the nightly command at 2:00 AM and
logs to `local/nightly.log`. If the Mac is asleep at 2:00, it runs when the Mac wakes. The job runs
under `caffeinate -is`, so the Mac stays awake until the capture is pushed (`-s` needs the Mac plugged in).
To wake the Mac before 2:00, run `sudo pmset repeat wakeorpoweron MTWRFSU 01:58:00` once.

```bash
launchctl kickstart gui/$(id -u)/com.dragonfire-activity.nightly   # run it now
```

## Notes

- Screen positions are for the 6 Lobos Tablet (MuMu instance 10, 3840×2160 landscape).
- Rows cut off at the top or bottom of a page are skipped; the scroll overlap reads them on the
  next page. A repeat read of the same member is merged by power and login time.
- Player IDs carry over between nights by name, and a close name or power catches renames.
