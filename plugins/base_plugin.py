# plugins/base_plugin.py
"""Базовый класс для всех плагинов VoiceControl Home."""

import json
from pathlib import Path


class BasePlugin:
    """Базовый класс для всех плагинов."""
    
    name = "Базовый плагин"
    version = "1.0"
    author = "Неизвестно"
    description = "Описание плагина"
    
    def __init__(self, app, plugin_dir=None):
        """
        Инициализация плагина.
        
        Args:
            app: Ссылка на главное приложение App
            plugin_dir: Путь к папке плагина (для доступа к config.json)
        """
        self.app = app
        self.plugin_dir = Path(plugin_dir) if plugin_dir else None
        self.config = {}
        
        # Загружаем настройки, если есть
        if self.plugin_dir:
            self._load_config()
    
    def _load_config(self):
        """Загружает настройки из config.json."""
        config_file = self.plugin_dir / "config.json"
        if config_file.exists():
            try:
                with open(config_file, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
            except Exception as e:
                self.app.log(f"⚠️ Ошибка загрузки настроек плагина {self.name}: {e}", "warning")
    
    def _save_config(self):
        """Сохраняет настройки в config.json."""
        if self.plugin_dir:
            config_file = self.plugin_dir / "config.json"
            try:
                with open(config_file, "w", encoding="utf-8") as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=4)
            except Exception as e:
                self.app.log(f"⚠️ Ошибка сохранения настроек плагина {self.name}: {e}", "warning")
    
    def get_tools(self):
        """
        Возвращает список инструментов плагина.

        Returns:
            list: Список словарей в формате OpenAI function calling
        """
        return []

    def get_tool_handlers(self):
        """
        Возвращает обработчики инструментов: {имя_инструмента: callable}.

        Обработчик получает один аргумент — словарь аргументов от LLM —
        и возвращает dict с результатом. Загрузчик сам передаёт обработчик
        в ToolManager, поэтому правки в main.py для новых плагинов не нужны.
        """
        return {}

    def get_config_schema(self):
        """
        Возвращает схему настроек плагина для GUI.
        
        Returns:
            dict: Словарь вида {
                "ключ": {
                    "type": "string|number|boolean",
                    "label": "Название поля",
                    "default": значение_по_умолчанию
                }
            }
        """
        return {}
    
    def on_load(self):
        """Вызывается при загрузке плагина."""
        pass
    
    def on_unload(self):
        """Вызывается при выгрузке плагина."""
        pass
    
    def get_info(self):
        """Возвращает информацию о плагине для GUI."""
        return {
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "description": self.description,
        }