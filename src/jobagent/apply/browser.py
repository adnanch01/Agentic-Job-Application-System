"""Your own Chrome, with a dedicated profile, driven over the DevTools protocol.

Chrome runs as its own process, so filled-in tabs stay open after the filler exits,
and logins (LinkedIn, Workday accounts, Google) persist in data/chrome-profile.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from .. import config

CDP_PORT = 9333
_CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    *(str(Path(os.environ[v]) / "Google/Chrome/Application/chrome.exe")
      for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(v)),
]


def _chrome_binary() -> str:
    for c in _CHROME_CANDIDATES:
        if Path(c).exists():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if p := shutil.which(name):
            return p
    raise RuntimeError("Google Chrome not found. Install it, or edit _CHROME_CANDIDATES in apply/browser.py.")


def _launch_chrome() -> None:
    config.CHROME_PROFILE.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(
        [_chrome_binary(), f"--remote-debugging-port={CDP_PORT}",
         f"--user-data-dir={config.CHROME_PROFILE}", "--no-first-run", "--no-default-browser-check"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )


def connect(pw):
    """Connect to the job-agent Chrome, launching it if it isn't running."""
    url = f"http://127.0.0.1:{CDP_PORT}"
    try:
        return pw.chromium.connect_over_cdp(url, timeout=3000)
    except Exception:
        _launch_chrome()
    deadline = time.time() + 20
    while time.time() < deadline:
        time.sleep(0.7)
        try:
            return pw.chromium.connect_over_cdp(url, timeout=3000)
        except Exception:
            continue
    raise RuntimeError("Couldn't connect to Chrome on port %d" % CDP_PORT)
