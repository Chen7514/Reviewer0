"""Persistent global user configuration for Reviewer0 (language preference)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

GlobalLang = Literal["auto", "en", "zh"]
VALID_LANGS: set[str] = {"auto", "en", "zh"}


def get_config_path() -> Path:
    """Return path to Reviewer0's user config JSON file."""
    override_dir = os.environ.get("REVIEWER0_CONFIG_DIR", "").strip()
    base = Path(override_dir) if override_dir else (Path.home() / ".config" / "reviewer0")
    return base / "config.json"


def load_global_lang() -> GlobalLang:
    """Load global language preference (env REVIEWER0_LANG > config.json > 'auto')."""
    env_lang = os.environ.get("REVIEWER0_LANG", "").strip().lower()
    if env_lang in VALID_LANGS:
        return env_lang  # type: ignore[return-value]

    cfg_path = get_config_path()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        val = str(data.get("lang", "auto")).strip().lower() if isinstance(data, dict) else "auto"
        if val in VALID_LANGS:
            return val  # type: ignore[return-value]
    except (OSError, json.JSONDecodeError, ValueError):
        return "auto"
    return "auto"


def save_global_lang(lang: str) -> Path:
    """Persist global language preference to config.json."""
    norm = lang.strip().lower()
    if norm not in VALID_LANGS:
        raise ValueError(f"Invalid language '{lang}'. Choose from: auto, en, zh.")
    cfg_path = get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps({"lang": norm}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def resolve_cli_lang(explicit_lang: str | None) -> GlobalLang:
    """Resolve effective language: explicit CLI arg > global config > 'auto'."""
    if explicit_lang in {"en", "zh"}:
        return explicit_lang  # type: ignore[return-value]
    if explicit_lang == "auto":
        return "auto"
    return load_global_lang()


def detect_ui_lang(explicit_lang: str | None = None) -> Literal["en", "zh"]:
    """Resolve strict binary UI language ('en' or 'zh')."""
    return "zh" if resolve_cli_lang(explicit_lang) == "zh" else "en"
