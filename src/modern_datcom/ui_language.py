"""Localize authored display text before formatting project values into it."""
from functools import lru_cache
from importlib.resources import files
import json
import os

from PySide6.QtCore import QSettings


def settings():
    return QSettings("ModernDATCOM", "ModernDATCOM")


def preferred_language():
    value = settings().value("appearance/language", "ja")
    return value if value in ("ja", "en") else "ja"


def save_language(code):
    if code not in ("ja", "en"):
        raise ValueError(code)
    store = settings()
    store.setValue("appearance/language", code)
    store.sync()
    return store.status() == QSettings.Status.NoError


# A single language per window/session keeps active editors and run results intact.
LANGUAGE = os.environ.get("MODERN_DATCOM_LANGUAGE") or preferred_language()


@lru_cache(maxsize=1)
def english_catalog():
    return json.loads(files("modern_datcom").joinpath("locale/en.json").read_text("utf-8"))


def tr(source):
    """Only known application strings are translated. Arguments remain untouched."""
    return english_catalog().get(source, source) if LANGUAGE == "en" else source


def translated_guide(data):
    if isinstance(data, dict):
        return {k: translated_guide(v) for k, v in data.items()}
    if isinstance(data, list):
        return [translated_guide(v) for v in data]
    return tr(data) if isinstance(data, str) else data
