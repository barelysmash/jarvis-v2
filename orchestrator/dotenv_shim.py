"""Shim for python-dotenv's ``load_dotenv``.

Re-exports the real function when python-dotenv is installed, otherwise
provides a no-op fallback with a matching signature so strict type checking
is happy whether or not the package is available.
"""

from __future__ import annotations

from os import PathLike
from typing import IO

try:
    from dotenv import load_dotenv as load_dotenv
except ImportError:  # pragma: no cover - exercised only without python-dotenv
    def load_dotenv(
        dotenv_path: str | PathLike[str] | None = None,
        stream: IO[str] | None = None,
        verbose: bool = False,
        override: bool = False,
        interpolate: bool = True,
        encoding: str | None = "utf-8",
    ) -> bool:
        # Silent no-op if python-dotenv isn't installed.
        # Env vars can still be set in the shell directly.
        return False


__all__ = ["load_dotenv"]
