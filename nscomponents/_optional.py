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
        root = module.split(".")[0]
        if e.name is None or e.name.split(".")[0] != root:
            raise
        raise ImportError(
            f"{feature} requires the '{extra}' extra: "
            f"uv add 'nscomponents[{extra}] @ {_REPO}'"
        ) from e
