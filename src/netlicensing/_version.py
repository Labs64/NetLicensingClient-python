"""Package version: read from the installed distribution metadata, which is derived from the git tag."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("netlicensing-client")
except PackageNotFoundError:  # pragma: no cover - running from a source tree that was never installed
    __version__ = "0+unknown"
