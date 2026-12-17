"""Resolve bundled RD income tool logic and add it to sys.path."""

from __future__ import annotations

import sys
from pathlib import Path

_ANGULAR_ROOT = Path(__file__).resolve().parents[2]
_BUNDLED_TOOL_ROOT = _ANGULAR_ROOT / "backend" / "tool_logic"


def _legacy_tool_roots() -> list[Path]:
    parent = _ANGULAR_ROOT.parent
    return [parent / "RD_Income_Limit_Tool"]


def _is_tool_root(path: Path) -> bool:
    return (path / "rd_income_tool" / "__init__.py").is_file()


def resolve_tool_root() -> Path:
    """Bundled copy first, then legacy sibling folder for local dev."""
    if _BUNDLED_TOOL_ROOT.is_dir() and _is_tool_root(_BUNDLED_TOOL_ROOT):
        return _BUNDLED_TOOL_ROOT.resolve()
    for candidate in _legacy_tool_roots():
        if candidate.is_dir() and _is_tool_root(candidate):
            return candidate.resolve()
    return _BUNDLED_TOOL_ROOT.resolve()


TOOL_LOGIC_ROOT = resolve_tool_root()
# Back-compat alias used by branding route.
RD_DESKTOP_ROOT = TOOL_LOGIC_ROOT


def ensure_tool_on_path() -> Path:
    root = TOOL_LOGIC_ROOT
    if not _is_tool_root(root):
        raise RuntimeError(
            "RD income tool logic not found. Expected backend/tool_logic/rd_income_tool "
            f"(or sibling RD_Income_Limit_Tool). Missing: {root}"
        )
    s = str(root)
    if s not in sys.path:
        sys.path.insert(0, s)
    return root