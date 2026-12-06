"""The version is written in two places for packaging reasons; keep them equal."""

from __future__ import annotations

import tomllib
from pathlib import Path

import netlicensing

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_pyproject_version_matches_package_version() -> None:
    version = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
    assert version == netlicensing.__version__
