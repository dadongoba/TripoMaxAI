"""
Version compatibility for 3ds Max.

Build numbers (maxVersion()[0]):
  24000=2022, 25000=2023, 26000=2024, 27000=2025, 28000=2026, 29000=2027

CUI = Customize User Interface (Max's native menu framework).
  2022–2024 → menuMan    2025+ → CuiMenuMgr / #cuiRegisterMenus
  2022–2024 → PySide2    2025+ → PySide6
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

MAX_BUILD_2025 = 27000  # CUI menus + PySide6
MAX_BUILD_2026 = 28000  # CreateMacroScriptAction
MACRO_ACTION_TABLE_ID = 647394  # Cui CreateAction table id (Max 2025)

_max_build_cached: int | None = None


def runtime() -> Any:
    """pymxs.runtime — import deferred so this module loads outside Max."""
    import pymxs
    return pymxs.runtime


def max_build() -> int:
    """Max build major, e.g. 27000 for 2025. 0 if unknown.

    Only a successful probe is cached, so an early pymxs miss cannot pin 0.
    """
    global _max_build_cached
    if _max_build_cached is not None:
        return _max_build_cached
    try:
        build = int(runtime().maxVersion()[0])
        if build > 0:
            _max_build_cached = build
            return build
    except Exception:
        pass
    return 0


def max_year() -> int:
    build = max_build()
    return 2000 + (build // 1000) - 2 if build > 0 else 0


def use_cui_menus() -> bool:
    """True on Max 2025+ (CUI menus); False → legacy menuMan.

    Build unknown (``max_build() == 0``) → prefer CUI: menuMan on 2025+ is a
    silent stub, so a wrong legacy install is worse than a retryable CUI
    attempt. ``_setup_menu`` still falls back to menuMan if that CUI try fails.
    """
    build = max_build()
    return build >= MAX_BUILD_2025 or build == 0


def use_legacy_menuman() -> bool:
    return not use_cui_menus()


def prefer_cui_macroscript_action() -> bool:
    """True on Max 2026+; callers still fall back to CreateAction."""
    return max_build() >= MAX_BUILD_2026


@lru_cache(maxsize=1)
def has_pyside6() -> bool:
    try:
        import PySide6  # noqa: F401
        return True
    except ImportError:
        return False


@lru_cache(maxsize=1)
def has_pyside2() -> bool:
    try:
        import PySide2  # noqa: F401
        return True
    except ImportError:
        return False


def describe() -> str:
    return (
        f"Max build={max_build()} (~{max_year()}), "
        f"USE_CUI_MENUS={use_cui_menus()}, "
        f"USE_LEGACY_MENUMAN={use_legacy_menuman()}, "
        f"PREFER_CUI_MACROSCRIPT_ACTION={prefer_cui_macroscript_action()}, "
        f"PySide6={has_pyside6()}, PySide2={has_pyside2()}"
    )


USE_CUI_MENUS = use_cui_menus
USE_LEGACY_MENUMAN = use_legacy_menuman
PREFER_CUI_MACROSCRIPT_ACTION = prefer_cui_macroscript_action
HAS_PYSIDE6 = has_pyside6
HAS_PYSIDE2 = has_pyside2
