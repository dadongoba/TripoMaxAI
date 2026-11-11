"""
Internationalization (i18n) module for Tripo3D 3dsMax Bridge.

Usage
-----
    from Tripo3d_3dsMax_Bridge.i18n import tr

    label = tr("btn_open_studio")          # → "Open Tripo Studio" or translated text
    info  = tr("server_port_info", port=8080)  # → "Server running on port: 8080"

Language detection order
------------------------
1. Parse the 3ds Max INI file via **pymxs** (most accurate, works inside Max process).
2. Fall back to ``locale.getlocale()`` (process locale set by 3ds Max /  OS).
3. Default to ``"en"``.

Supported language codes
------------------------
    en, zh_CN, ja, ko, fr, de, pt_BR
"""

from __future__ import annotations

import locale
import configparser
from typing import Optional

from .translations import TRANSLATIONS

# ---------------------------------------------------------------------------
# Internal: locale-string → supported language code
#
# Handles three families of identifiers:
#   • 3ds Max 3-letter codes  : CHS, JPN, KOR, FRA, DEU, PTB, …
#   • POSIX / BCP-47 tags     : zh_CN, ja_JP, ko_KR, fr_FR, de_DE, pt_BR, …
#   • Windows full locale names: "Chinese (Simplified)_China", "Japanese_Japan", …
# ---------------------------------------------------------------------------

_LOCALE_MAP: list[tuple[str, str]] = [
    # --- 3ds Max internal 3-letter language codes (lowercased after normalise) ---
    ("chs",  "zh_CN"),  # Chinese Simplified
    ("cht",  "zh_CN"),  # Chinese Traditional  → fall back to Simplified
    ("jpn",  "ja"),
    ("kor",  "ko"),
    ("fra",  "fr"),
    ("deu",  "de"),
    ("ptb",  "pt_BR"),  # Portuguese (Brazil)
    # --- POSIX / BCP-47 ---
    ("zh_cn",   "zh_CN"),
    ("zh_sg",   "zh_CN"),
    ("zh_hans", "zh_CN"),
    ("zh_hant", "zh_CN"),
    ("zh",      "zh_CN"),
    ("ja",      "ja"),
    ("ko",      "ko"),
    ("fr",      "fr"),
    ("de",      "de"),
    ("pt_br",   "pt_BR"),
    ("pt",      "pt_BR"),
    # --- Windows full locale names (lowercased prefix match) ---
    ("chinese",              "zh_CN"),
    ("japanese",             "ja"),
    ("korean",               "ko"),
    ("french",               "fr"),
    ("german",               "de"),
    ("portuguese (brazil)",  "pt_BR"),
    ("portuguese (brasile",  "pt_BR"),  # variant spelling
]

# Windows LANGID → supported language code
# https://docs.microsoft.com/en-us/openspecs/windows_protocols/ms-lcid
_LANGID_MAP: dict[int, str] = {
    2052: "zh_CN",  # zh-CN
    1028: "zh_CN",  # zh-TW → Simplified fallback
    3076: "zh_CN",  # zh-HK → Simplified fallback
    4100: "zh_CN",  # zh-SG
    1041: "ja",     # ja-JP
    1042: "ko",     # ko-KR
    1036: "fr",     # fr-FR
    2060: "fr",     # fr-BE  (Belgian French)
    1031: "de",     # de-DE
    3079: "de",     # de-AT
    2055: "de",     # de-CH
    1046: "pt_BR",  # pt-BR
}


def _map_locale(locale_str: str) -> str:
    """Map an arbitrary locale / language string to a supported language code."""
    if not locale_str:
        return "en"
    normalised = locale_str.lower().replace("-", "_")
    for prefix, lang_code in _LOCALE_MAP:
        if normalised.startswith(prefix):
            return lang_code
    return "en"


# ---------------------------------------------------------------------------
# Internal: detect the active 3ds Max / OS UI language
# ---------------------------------------------------------------------------

def _detect_language() -> str:
    """
    Detect the UI language using four ordered strategies.

    Returns one of: ``"en"``, ``"zh_CN"``, ``"ja"``, ``"ko"``,
    ``"fr"``, ``"de"``, ``"pt_BR"``.
    """
    # ------------------------------------------------------------------
    # Stage 1: Windows UI LANGID via ctypes
    # 3ds Max sets the process/thread UI language to match its own,
    # so GetUserDefaultUILanguage() is both fast and accurate.
    # ------------------------------------------------------------------
    try:
        import ctypes
        langid: int = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        # LANGID primary language id (lower 10 bits)
        result = _LANGID_MAP.get(langid)
        if result:
            return result
        # Also try stripping the sub-language (upper 6 bits) for a broader match
        primary = langid & 0x3FF
        for lid, code in _LANGID_MAP.items():
            if (lid & 0x3FF) == primary:
                return code
    except Exception:
        pass

    # ------------------------------------------------------------------
    # Stage 2: Read 3ds Max INI file
    # The Language key may be a 3-letter Max code (CHS, JPN, …) or a
    # full locale string depending on the Max version.
    # ------------------------------------------------------------------
    try:
        import pymxs  # noqa: PLC0415
        rt = pymxs.runtime
        ini_path: Optional[str] = rt.getMAXIniFile()
        if ini_path:
            cfg = configparser.ConfigParser()
            cfg.read(ini_path, encoding="utf-8-sig")
            candidates = [
                ("Directories",   "Language"),
                ("Compatibility", "Language"),
                ("MaxScript",     "Language"),
                ("Preferences",   "Language"),
            ]
            for section, key in candidates:
                try:
                    val = cfg.get(section, key).strip()
                    if val:
                        return _map_locale(val)
                except (configparser.NoSectionError, configparser.NoOptionError):
                    pass
    except Exception:
        pass

    # ------------------------------------------------------------------
    # Stage 3: Process locale
    # On Windows, locale.getlocale() returns the full locale name set
    # by 3ds Max for the process, e.g. "Chinese (Simplified)_China".
    # ------------------------------------------------------------------
    try:
        lang, _ = locale.getlocale()
        if lang:
            return _map_locale(lang)
    except Exception:
        pass

    # ------------------------------------------------------------------
    # Stage 4: Hard default
    # ------------------------------------------------------------------
    return "en"


# ---------------------------------------------------------------------------
# Module-level language selection
#
# Temporary: multilingual is disabled. Keep English only for now.
# ---------------------------------------------------------------------------

CURRENT_LANG: str = "en"

# Temporarily force English-only strings.
_STRINGS: dict[str, str] = TRANSLATIONS["en"]

# Previous i18n behavior (kept for quick restore):
# CURRENT_LANG: str = _detect_language()
# _STRINGS: dict[str, str] = {**TRANSLATIONS["en"], **TRANSLATIONS.get(CURRENT_LANG, {})}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def tr(key: str, **kwargs) -> str:
    """
    Return the translated string for *key* in the active language.

    Any ``**kwargs`` are passed to ``str.format()`` for placeholder
    substitution, e.g.::

        tr("server_port_info", port=8080)
        # → "Server running on port: 8080"  (en)
        # → "服务器运行中，端口：8080"       (zh_CN)

    If *key* is unknown, the key name itself is returned so the UI
    degrades gracefully rather than raising an exception.
    """
    template = _STRINGS.get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError):
            return template
    return template
