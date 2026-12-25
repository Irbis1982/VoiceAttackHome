# plugins/file_manager/plugin.py
"""Плагин для работы с файлами и папками."""

import os
from pathlib import Path
from plugins.base_plugin import BasePlugin


def _resolve_path(path):
    """Раскрывает ~ и переменные окружения в пути."""
    if not path:
        return None
    path = str(path).strip()
    path = os.path.expandvars(path)
    path = os.path.expanduser(path)
    return path


def _default_desktop():
    """Возвращает путь к рабочему столу, даже если он перемещён."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
        desktop, _ = winreg.QueryValueEx(key, "Desktop")
        winreg.CloseKey(key)
        return _resolve_path(desktop)
    except Exception:
        return os.path.join(os.path.expanduser("~"), "Desktop")


class FileManagerPlugin(BasePlugin):
    name = "Менеджер файлов"
    version = "1.1"
    author = "VoiceControl Home"
    description = "Управление файлами и папками на компьютере"

    def get_tools(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_files",
                    "description": (
                        "Показать список файлов и папок в директории. "
                        "Если путь не указан - показывает рабочий стол. "
                        "Путь можно задать как: ~, %USERPROFILE%, "
                        "%USERPROFILE%/Desktop, %APPDATA%, %TEMP% "
                        "или абсолютный путь C:\\..."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Путь к папке (опционально). "
                                    "Примеры: ~, %USERPROFILE%/Desktop, "
                                    "%APPDATA%, C:\\Projects"
                                )
                            }
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": (
                        "Прочитать содержимое текстового файла. "
                        "Путь можно задать через %USERPROFILE% или ~."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Путь к файлу. "
                                    "Пример: %USERPROFILE%/Desktop/заметки.txt"
                                )
                            }
                        },
                        "required": ["path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "write_file",
                    "description": (
                        "Записать текст в файл. Создаёт папку, если её нет. "
                        "Путь можно задать через %USERPROFILE% или ~."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Путь к файлу. "
                                    "Пример: %USERPROFILE%/Desktop/заметка.txt"
                                )
                            },
                            "content": {
                                "type": "string",
                                "description": "Текст для записи"
                            }
                        },
                        "required": ["path", "content"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "create_folder",
                    "description": (
                        "Создать новую папку. "
                        "Путь можно задать через %USERPROFILE% или ~."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": (
                                    "Путь к новой папке. "
                                    "Пример: %USERPROFILE%/Desktop/Проекты"
                                )
                            }
                        },
                        "required": ["path"]
                    }
                }
            },
        ]

    def get_tool_handlers(self):
        return {
            "list_files": lambda a: list_files(a.get("path"), plugin=self),
            "read_file": lambda a: read_file(a.get("path"), plugin=self),
            "write_file": lambda a: write_file(a.get("path"), a.get("content"), plugin=self),
            "create_folder": lambda a: create_folder(a.get("path"), plugin=self),
        }

    def get_config_schema(self):
        return {
            "default_path": {
                "type": "string",
                "label": "Папка по умолчанию (для list_files без path)",
                "default": "%USERPROFILE%/Desktop"
            }
        }

    def on_load(self):
        self.app.log("📁 Плагин 'Менеджер файлов' загружен", "success")

    def on_unload(self):
        self.app.log("📁 Плагин 'Менеджер файлов' выгружен", "info")


# ============================================================
# РЕАЛИЗАЦИЯ ИНСТРУМЕНТОВ
# ============================================================

def list_files(path=None, plugin=None):
    """Показать содержимое папки."""
    if not path:
        if plugin and plugin.config.get("default_path"):
            path = plugin.config["default_path"]
        else:
            path = _default_desktop()

    path = _resolve_path(path)
    if not path:
        return {"error": "Не указан путь"}

    try:
        p = Path(path)
        if not p.exists():
            return {"error": f"Папка не найдена: {path}"}
        if not p.is_dir():
            return {"error": f"Это не папка: {path}"}

        items = []
        for item in sorted(p.iterdir()):
            try:
                item_type = "📁" if item.is_dir() else "📄"
                items.append(f"{item_type} {item.name}")
            except PermissionError:
                items.append(f"🔒 {item.name} (нет доступа)")

        return {
            "path": str(p),
            "items": items[:15],
            "count": len(items),
            "hidden": max(0, len(items) - 15),
            "truncated": len(items) > 15
        }
    except Exception as e:
        return {"error": f"Ошибка: {e}"}


def read_file(path, plugin=None):
    """Прочитать текстовый файл."""
    path = _resolve_path(path)
    if not path:
        return {"error": "Не указан путь"}

    try:
        p = Path(path)
        if not p.exists():
            return {"error": f"Файл не найден: {path}"}
        if not p.is_file():
            return {"error": f"Это не файл: {path}"}

        if p.stat().st_size > 100 * 1024:
            return {"error": "Файл слишком большой (макс. 100 КБ)"}

        content = p.read_text(encoding="utf-8", errors="replace")
        return {
            "path": str(p),
            "content": content[:5000],
            "truncated": len(content) > 5000
        }
    except Exception as e:
        return {"error": f"Ошибка: {e}"}


def write_file(path, content, plugin=None):
    """Записать текст в файл."""
    path = _resolve_path(path)
    if not path:
        return {"error": "Не указан путь"}

    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"success": True, "path": str(p), "size": len(content)}
    except Exception as e:
        return {"error": f"Ошибка: {e}"}


def create_folder(path, plugin=None):
    """Создать папку."""
    path = _resolve_path(path)
    if not path:
        return {"error": "Не указан путь"}

    try:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        return {"success": True, "path": str(p)}
    except Exception as e:
        return {"error": f"Ошибка: {e}"}