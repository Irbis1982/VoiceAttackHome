# Разработка плагинов

Плагин — папка `plugins/<имя>/` с файлом `plugin.py`. Загрузчик
(`plugins/loader.py`) сам находит её, импортирует класс-наследник
`BasePlugin`, регистрирует инструменты в `ToolManager` и передаёт
обработчики — **править `main.py` для нового плагина не нужно**.

## Минимальный плагин

```python
from plugins.base_plugin import BasePlugin

class MyPlugin(BasePlugin):
    name = "Мой плагин"
    version = "1.0"
    author = "Вы"
    description = "Что делает"

    def get_tools(self):
        return [{
            "type": "function",
            "function": {
                "name": "my_tool",
                "description": "Когда LLM должна вызывать этот инструмент",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Текст"},
                    },
                    "required": ["text"],
                },
            },
        }]

    def get_tool_handlers(self):
        return {"my_tool": lambda args: {"echo": args.get("text", "")}}

    def on_load(self):
        self.app.log("✅ Мой плагин загружен", "success")
```

## Контракт

- **Обработчик** получает словарь аргументов от LLM и возвращает `dict`
  (результат или `{"error": "..."}`).
- `self.app` — главное приложение: `app.log(msg, level)`, `app.tts.say(...)`.
- Настройки: необязательный `config.json` рядом с `plugin.py` (`self.config`),
  схему полей для GUI описывает `get_config_schema()`.
- Только стандартная библиотека + зависимости из `requirements.txt`.
  Опасные действия (питание, удаление) — только с явным подтверждением.
- После добавления плагина не забудьте:
  - записать его в `hiddenimports` в `VoiceControlHome.spec` (для сборки exe);
  - проверить на живом запуске, что инструменты видны LLM и вызываются.

## Готовые плагины

| Плагин | Инструменты |
|---|---|
| `file_manager` | `list_files`, `read_file`, `write_file`, `create_folder` |
| `pc_control` | `pc_volume`, `pc_lock`, `pc_screenshot`, `pc_open_app`, `pc_open_url`, `pc_system_info`, `pc_clipboard`, `pc_power` |
| `macros` | `macro_hotkey`, `macro_press`, `macro_type_text`, `macro_click`, `macro_scroll`, `macro_list`, `macro_run` |
| `media_control` | `media_play_pause`, `media_next`, `media_prev`, `media_stop`, `media_volume`, `media_youtube_search`, `media_browser_new_tab`, `media_browser_close_tab`, `media_browser_next_tab`, `media_browser_prev_tab`, `media_browser_reload` |
| `app_catalog` | `apps_scan`, `apps_find`, `apps_launch`, `apps_list` (каталог: `%APPDATA%\VoiceControlHome\app_catalog.json`) |
| `reminders` | `time_now`, `timer_set`, `timer_list`, `timer_cancel`, `reminder_add`, `reminder_list`, `reminder_done`, `reminder_delete`, `note_add`, `note_list`, `note_find`, `note_delete` (данные: `%APPDATA%\VoiceControlHome\reminders_data.json`) |
| `window_manager` | `windows_list`, `windows_focus`, `windows_minimize`, `windows_close`, `windows_maximize`, `windows_move`, `windows_snap` |
| `morning_brief` | `brief_now` (погода/курсы через встроенные инструменты, напоминания и заметки из плагина reminders) |
