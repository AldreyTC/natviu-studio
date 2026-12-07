"""Interface language: English and Portuguese.

Messages are written in English in the code, wrapped in `_()`. The Portuguese text lives in
`studio/locales/pt.json`, keyed by the English text. A message without a translation is shown
in English.

Language choice, first match wins: the `STUDIO_LANG` environment variable (`en` or `pt`), the
`language` field in `<data>/settings.json`, the computer's language.
"""
import json
import locale
import os
import subprocess
import sys
from pathlib import Path

LANGUAGES = ("en", "pt")
_LOCALES = Path(__file__).resolve().parent / "locales"
_catalog = None
_lang = None


def _system_language() -> str:
    names = [os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG")]
    if sys.platform == "darwin":
        try:
            names.append(subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True,
                                        text=True, timeout=2).stdout)
        except Exception:
            pass
    try:
        names.append(locale.getlocale()[0] or "")
    except ValueError:
        pass
    # Windows names the language "Portuguese_Brazil" instead of "pt_BR".
    return "pt" if any(n.lower().startswith(("pt", "portuguese")) for n in names) else "en"


def language() -> str:
    global _lang
    if _lang is None:
        from .paths import DATA
        choice = os.environ.get("STUDIO_LANG", "")
        if not choice and (DATA / "settings.json").exists():
            try:
                choice = json.loads((DATA / "settings.json").read_text(encoding="utf-8")).get("language", "")
            except ValueError:
                choice = ""
        _lang = choice if choice in LANGUAGES else _system_language()
    return _lang


def set_language(lang: str) -> None:
    global _lang, _catalog
    if lang not in LANGUAGES:
        raise ValueError(lang)
    _lang, _catalog = lang, None


def catalog() -> dict:
    global _catalog
    if _catalog is None:
        f = _LOCALES / f"{language()}.json"
        _catalog = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return _catalog


def _(msg: str, **values) -> str:
    """Translate `msg` and fill in `{name}` placeholders."""
    text = catalog().get(msg, msg)
    return text.format(**values) if values else text
