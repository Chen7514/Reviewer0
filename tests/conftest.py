"""Shared pytest fixtures isolating Reviewer0 user config across test runs."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_reviewer0_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVIEWER0_CONFIG_DIR", str(tmp_path / "r0_config"))
    monkeypatch.delenv("REVIEWER0_LANG", raising=False)
