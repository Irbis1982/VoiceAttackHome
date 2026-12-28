"""Менеджер настроек (выделено из main.py)."""
import json
import os
import sys

from app_paths import ASSISTANT_NAME, BASE_DIR, SETTINGS_FILE


# ============================================================
# МЕНЕДЖЕР НАСТРОЕК
# ============================================================
class SettingsManager:
    def __init__(self, settings_file=SETTINGS_FILE):
        self.settings_file = str(settings_file)
        self.settings = {
            "autostart": False, "start_minimized": False, "close_to_tray": True,
            "theme": "dark",
            "autostart_listening": True,
            "barge_in_stop": True,
            "listen_beep": True,
            "confirm_dangerous": True,
            "tts_voice": "kseniya", "tts_engine": "silero", "tts_piper_model": "",
            "tts_xtts_speaker": "",
            "assistant_name": ASSISTANT_NAME, "name_variants": "",
            "llm_enabled": False,
            "llm_backend": "ollama",
            "llm_url": "",
            "llm_api_key": "",
            "llm_model": "qwen2.5:7b",
            "llm_confidence": 0.6,
            "llm_timeout": 30,
            "llm_auto_fallback": True,
            "llm_fallback_backend": "opencode,ollama",
            "llm_fallback_model": "qwen2.5:7b",
            "llm_fallback_api_key": "",
            "llm_opencode_path": "",
            "llm_opencode_timeout": 300,
            "llm_opencode_auto": False,
            "ollama_autostart": True,
            "dialog_mode_enabled": True, "dialog_timeout": 30,
        }
        self.load_settings()

    def load_settings(self):
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    self.settings.update(loaded)
            except Exception as e:
                print(f"Ошибка загрузки настроек: {e}")

    def save_settings(self):
        try:
            with open(self.settings_file, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"Ошибка сохранения настроек: {e}")

    def get(self, key, default=None):
        return self.settings.get(key, default)

    def set(self, key, value):
        self.settings[key] = value
        self.save_settings()

    def toggle_autostart(self, enabled):
        self.set("autostart", enabled)
        try:
            from platform_utils import set_autostart
            if getattr(sys, "frozen", False):
                target, args = sys.executable, ""
            else:
                target, args = sys.executable, str(BASE_DIR / "main.py")
            ok, message = set_autostart(enabled, target, args, str(BASE_DIR))
            print(f"Автозапуск ({'вкл' if enabled else 'выкл'}): {message} -> {ok}")
        except Exception as e:
            print(f"Ошибка настройки автозапуска: {e}")

