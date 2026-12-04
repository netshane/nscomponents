"""Helpers for importing dependencies that ship as optional extras."""

from __future__ import annotations

import importlib
from types import ModuleType

_REPO = "git+https://github.com/netshane/nscomponents"


def require(module: str, extra: str, feature: str) -> ModuleType:
    """Import ``module`` or raise an ImportError naming the extra to install.

    Only a missing ``module`` (or one of its parent packages) is reported as a
    missing extra. Errors raised from inside an installed package propagate
    unchanged, so real import bugs aren't hidden.
    """
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as e:
        # Only the requested module or one of its parent packages counts as
        # missing; anything else is a broken install and should surface as-is.
        if e.name is None or not (module == e.name or module.startswith(e.name + ".")):
            raise
        raise ImportError(
            f"{feature} requires the '{extra}' extra: "
            f"uv add 'nscomponents[{extra}] @ {_REPO}'"
        ) from e
