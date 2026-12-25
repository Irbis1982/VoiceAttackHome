# VoiceControl Home («Синтетика»)

**Версия:** 0.3beta — ещё тестируется, не релиз.

Голосовой ассистент для Windows: распознавание русской речи (Vosk), голосовые
команды, биометрическая проверка владельца (лицо/голос), диалоговый режим с LLM
(Groq или локальный Ollama), плагины и управление окнами.

## Запуск из исходников

Требуется Windows и Python 3.11.

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Модель Vosk (`vosk-model-small-ru-0.22`) скачивается отдельно с
[alphacephei.com/vosk/models](https://alphacephei.com/vosk/models) и кладётся
рядом с `main.py` — в репозиторий она не входит.

Скопируйте `settings.example.json` в `settings.json` и вставьте свой API-ключ
LLM (`llm_api_key`). Локальный `settings.json` в репозиторий не попадает
(см. `.gitignore`). Рабочие данные программы хранятся в
`%APPDATA%\VoiceControlHome`.

```powershell
py main.py
```

## Сборка

```powershell
py build.py        # PyInstaller, спецификации: build.spec / VoiceControlHome.spec
```

Альтернативный сценарий — `build.bat` / `build_pi.py`, установщик собирается
Inno Setup из `installer.iss`. Готовые сборки, venv и бинарники в репозиторий
не коммитятся.

### Внешние компоненты (скачиваются отдельно, в git не входят)

| Компонент | Зачем нужен | Куда положить |
|---|---|---|
| `vosk-model-small-ru-0.22/` | Распознавание русской речи | Рядом с `main.py`; `build_pi.py` копирует её в `dist\` рядом с exe |
| `OllamaSetup.exe` | Установщик Ollama — локального LLM-бэкенда (`http://localhost:11434/v1`, альтернатива Groq) | Рядом с `installer.iss` перед сборкой установщика |
| Голос Piper (`piper/*.onnx`) | Альтернативный движок голоса (Piper TTS) — Настройки → Голос → Движок TTS; без голоса откат на Silero | Папка `piper/` рядом с `main.py` или настройка `tts_piper_model` |

- Модель Vosk: [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models).
- Ollama: [ollama.com/download](https://ollama.com/download).
- Голоса Piper (русские — `ru/ru_RU/<имя>/medium/`): [huggingface.co/rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/ru).

`OllamaSetup.exe` (1,9 ГБ) не хранится в репозитории: это чужой бинарник,
превышающий лимит GitHub 100 МБ на файл. При сборке установщика он включается
в него (`installer.iss`, раздел `[Files]`). При установке мастер сначала
спрашивает движок LLM: «Локально (Ollama)» или «Облако (Groq)» — при выборе
облака открывается страница ввода API-ключа Groq, а Ollama не устанавливается;
выбранный движок записывается в `settings.json` (существующий файл не
затирается) вместе с цепочкой авто-фолбэка «Groq → OpenCode (агент, если
установлен) → локальная Ollama/Qwen» — при недоступности облака ассистент
сам переключается на следующее звено. Задача «Установить Ollama» при этом по умолчанию отмечена и
пропускается, если Ollama уже стоит. Если Ollama не нужна и выбран Groq,
файл можно не скачивать — сборка exe от этого не зависит.

## Структура

- `main.py` — точка входа, UI (CustomTkinter), команды, LLM-диалог
- `managers.py` — менеджеры: переменные, события, лицо (DeepFace), голос
- `vad.py` — фильтр голосовой активности
- `editor.py` — редактор команд
- `plugins/` — плагины (`file_manager` и др.); каталог плагинов отдельно:
  [VoiceControlHome-Plugins](https://github.com/Irbis1982/VoiceControlHome-Plugins)
  (в приложении: Настройки → Плагины → «🔄 Обновить каталог»)
- `rust_bridge/` — Rust-модуль на PyO3 (мониторинг окон)
- `commands.json` — команды по умолчанию

## Примечание по безопасности

API-ключи, биометрические данные владельца (`owner_*.dat`) и локальные
настройки в репозиторий не входят.
