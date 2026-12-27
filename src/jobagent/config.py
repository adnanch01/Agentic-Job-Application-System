"""Paths and config loading."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("JOBAGENT_HOME", Path(__file__).resolve().parents[2]))
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "jobs.db"
CHROME_PROFILE = DATA_DIR / "chrome-profile"
SCREENS_DIR = DATA_DIR / "screens"
LOG_DIR = DATA_DIR / "logs"


def ensure_dirs() -> None:
    for d in (DATA_DIR, SCREENS_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_searches() -> dict:
    return yaml.safe_load((CONFIG_DIR / "searches.yaml").read_text(encoding="utf-8"))


def load_profile() -> dict:
    path = CONFIG_DIR / "profile.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Fill in the Profile page of the dashboard, or copy "
            "config/profile.example.yaml to config/profile.yaml and edit it."
        )
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def profile_or_empty() -> dict:
    try:
        return load_profile()
    except FileNotFoundError:
        return {}


def save_profile(profile: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_DIR / "profile.yaml.tmp"
    tmp.write_text(
        "# Your details for auto-fill. Edit here or on the dashboard's Profile page.\n"
        + yaml.safe_dump(profile, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    tmp.replace(CONFIG_DIR / "profile.yaml")  # atomic: a crash never leaves a half-written profile
