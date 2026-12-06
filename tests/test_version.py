"""The version comes from the installed metadata (git tag); the package must expose exactly that."""

from __future__ import annotations

from importlib.metadata import version

from packaging.version import Version

import netlicensing


def test_package_version_is_the_distribution_version() -> None:
    assert netlicensing.__version__ == version("netlicensing-client")
    Version(netlicensing.__version__)  # a valid PEP 440 version
