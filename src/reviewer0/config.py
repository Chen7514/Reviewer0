"""Persistent global user configuration for Reviewer0 (language preference)."""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

GlobalLang = Literal["auto", "en", "zh"]
VALID_LANGS: set[str] = {"auto", "en", "zh"}
VALID_PROFILES: set[str] = {"auto", "academic", "business", "general"}


@dataclass(slots=True)
class ProjectConfig:
    disabled_rules: set[str] = field(default_factory=set)
    profile: str | None = None
    lang: str | None = None
    strict: bool | None = None
    verify_citations: bool | None = None
    config_path: Path | None = None


def load_project_config(start_path: str | Path | None = None) -> ProjectConfig:
    """Discover and load .reviewer0.toml, reviewer0.toml, or pyproject.toml [tool.reviewer0]."""
    if start_path is None:
        cur = Path.cwd().resolve()
    else:
        p = Path(start_path).resolve()
        cur = p.parent if p.is_file() or p.suffix else p

    for _ in range(5):
        for fname in (".reviewer0.toml", "reviewer0.toml"):
            cand = cur / fname
            if cand.exists() and cand.is_file():
                try:
                    data = tomllib.loads(cand.read_text(encoding="utf-8-sig"))
                    return _parse_project_toml(data, cand)
                except (OSError, tomllib.TOMLDecodeError):
                    return ProjectConfig(config_path=cand)
        pyproj = cur / "pyproject.toml"
        if pyproj.exists() and pyproj.is_file():
            try:
                data = tomllib.loads(pyproj.read_text(encoding="utf-8-sig"))
                tool_sec = data.get("tool", {}) if isinstance(data, dict) else {}
                r0_sec = tool_sec.get("reviewer0") if isinstance(tool_sec, dict) else None
                if isinstance(r0_sec, dict):
                    return _parse_project_toml(r0_sec, pyproj)
            except (OSError, tomllib.TOMLDecodeError):
                pass
        if cur.parent == cur:
            break
        cur = cur.parent
    return ProjectConfig()


def _parse_project_toml(data: dict, cfg_path: Path) -> ProjectConfig:
    disabled: set[str] = set()
    raw_dis = data.get("disable")
    if isinstance(raw_dis, list):
        disabled = {str(x).strip().upper() for x in raw_dis if str(x).strip()}
    raw_prof = str(data.get("profile", "")).strip().lower()
    profile = raw_prof if raw_prof in VALID_PROFILES else None
    raw_lang = str(data.get("lang", "")).strip().lower()
    lang = raw_lang if raw_lang in VALID_LANGS else None
    strict = data.get("strict") if isinstance(data.get("strict"), bool) else None
    verify = data.get("verify_citations") if isinstance(data.get("verify_citations"), bool) else None
    return ProjectConfig(
        disabled_rules=disabled,
        profile=profile,
        lang=lang,
        strict=strict,
        verify_citations=verify,
        config_path=cfg_path,
    )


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
