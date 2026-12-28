"""Пути приложения, тема и миграция данных (выделено из main.py)."""
import os
import shutil
import sys
from pathlib import Path


# ============================================================
# ОПРЕДЕЛЕНИЕ БАЗОВОЙ ПАПКИ
# ============================================================
if getattr(sys, "frozen", False) or "__compiled__" in globals():
    if hasattr(sys, "_MEIPASS"):
        BASE_DIR = Path(sys.executable).parent
    else:
        BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent

# ============================================================
# РАЗДЕЛЕНИЕ ПУТЕЙ: только чтение vs запись (APPDATA)
# ============================================================
APP_VERSION = "0.3.1"  # ещё тестируется, не релиз
VOSK_MODEL_PATH = BASE_DIR / "vosk-model-small-ru-0.22"
ICON_PATH = BASE_DIR / "VCH.ico"

from platform_utils import get_data_dir

DATA_DIR = get_data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)

SETTINGS_FILE = DATA_DIR / "settings.json"
COMMANDS_FILE = DATA_DIR / "commands.json"
UNKNOWN_FILE = DATA_DIR / "unknown_phrases.json"
MEMORY_DIR = DATA_DIR / "memory"
CACHE_DIR = DATA_DIR / "cache"
FACTS_FILE = MEMORY_DIR / "facts.json"
PROFILE_FILE = MEMORY_DIR / "profile.json"
CACHE_FILE = CACHE_DIR / "cache.json"
PLUGIN_CATALOG_URL = ("https://raw.githubusercontent.com/Irbis1982/"
                      "VoiceControlHome-Plugins/main/index.json")
PLUGIN_CATALOG_CACHE = DATA_DIR / "plugin_catalog_cache.json"


def _migrate_old_data():
    migrated = False
    for old_file in [BASE_DIR / "settings.json", BASE_DIR / "commands.json",
                     BASE_DIR / "unknown_phrases.json"]:
        if old_file.exists() and not (DATA_DIR / old_file.name).exists():
            try:
                shutil.copy2(old_file, DATA_DIR / old_file.name)
                migrated = True
            except Exception:
                pass
    for old_dir_name in ["memory", "cache"]:
        old_dir = BASE_DIR / old_dir_name
        new_dir = DATA_DIR / old_dir_name
        if old_dir.exists() and not new_dir.exists():
            try:
                shutil.copytree(old_dir, new_dir)
                migrated = True
            except Exception:
                pass
    return migrated


SAMPLE_RATE = 16000
LEARNING_THRESHOLD = 3
ASSISTANT_NAME = "Синтетика"


