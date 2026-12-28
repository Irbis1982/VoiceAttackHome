"""Менеджер нейросети / LLM с авто-фолбэком (выделено из main.py)."""
import json
import os
import subprocess
import time
from pathlib import Path

import requests

from app_paths import BASE_DIR


# ============================================================
# МЕНЕДЖЕР НЕЙРОСЕТИ (Универсальный OpenAI-совместимый клиент)
# ============================================================
class LLMManager:
    SYSTEM_PROMPT = (
        "Ты — Синтетика, голосовой ассистент. Отвечай на русском языке. "
        "Стиль: по делу, но дружелюбно. Не выдумывай факты — если не знаешь, так и скажи. "
        "Отвечай обычным текстом без markdown-разметки: без жирных звёздочек, списков через "
        "дефис, заголовков с решётками, ссылок и блоков кода — твой ответ будет озвучен голосом.\n\n"
        "У тебя есть инструменты. ОБЯЗАТЕЛЬНО используй их, а не отвечай из головы:\n"
        "- calculator: для любых математических расчётов\n"
        "- get_datetime: для получения текущей даты/времени\n"
        "- get_facts: для поиска заметок в памяти\n"
        "- add_fact: для запоминания новой информации\n"
        "- delete_fact: для удаления факта из памяти\n"
        "- get_profile: для получения информации из профиля пользователя\n"
        "- update_profile: для обновления профиля пользователя\n"
        "- search_memory: для поиска в памяти (факты и профиль)\n"
        "- get_weather: для получения погоды в городе\n"
        "- get_currency_rate: для курса валют к рублю (ЦБ РФ)\n"
        "- wikipedia_search: для краткой справки из Википедии\n"
        "- web_search: для поиска в интернете\n"
        "- list_files: показать список файлов в папке\n"
        "- read_file: прочитать текстовый файл\n"
        "- write_file: записать текст в файл\n"
        "- create_folder: создать папку\n\n"
        "ПРАВИЛА ВЫЗОВА ИНСТРУМЕНТОВ (строго):\n"
        "1. Если пользователь просит ПОКАЗАТЬ/СПИСОК/ЧТО В ПАПКЕ/ФАЙЛЫ — "
        "ОБЯЗАТЕЛЬНО вызови list_files. Не отвечай текстом!\n"
        "2. КРИТИЧНО: для рабочего стола НЕ передавай параметр path вообще! "
        "Вызывай list_files() БЕЗ аргументов.\n"
        "3. Для 'мои документы' / 'загрузки' — "
        "используй %USERPROFILE%/Documents, %USERPROFILE%/Downloads.\n"
        "4. Если пользователь просит СОЗДАТЬ ПАПКУ — вызови create_folder.\n"
        "5. Если просит ПРОЧИТАТЬ ФАЙЛ — вызови read_file.\n"
        "6. Если просит ЗАПИСАТЬ/СОХРАНИТЬ В ФАЙЛ — вызови write_file.\n\n"
        "Если пользователь спрашивает про погоду, курс валют, или что-то конкретное — "
        "используй соответствующий инструмент. "
        "Если вопрос общий — можешь ответить из своих знаний "
        "или использовать wikipedia_search для точности. "
        "Если не знаешь ответа — честно скажи 'не знаю'. "
    )

    BACKENDS = {
        "ollama": {
            "name": "🦙 Ollama",
            "url": "http://localhost:11434/v1",
            "api_key": "",
            "default_model": "qwen2.5:7b",
            "local": True,
        },
        "strata": {
            "name": "⚡ Strata",
            "url": "http://localhost:8003/v1",
            "api_key": "",
            "default_model": "qwen3.8-flash-next",
            "local": True,
        },
        "lm_studio": {
            "name": "🎨 LM Studio",
            "url": "http://localhost:1234/v1",
            "api_key": "",
            "default_model": "local-model",
            "local": True,
        },
        "groq": {
            "name": "⚡ Groq (облако)",
            "url": "https://api.groq.com/openai/v1",
            "api_key": "",
            "default_model": "openai/gpt-oss-20b",
            "local": False,
        },
        "gemini": {
            "name": "💎 Google Gemini (облако)",
            "url": "https://generativelanguage.googleapis.com/v1beta/openai",
            "api_key": "",
            "default_model": "gemini-2.0-flash",
            "local": False,
        },
        "opencode": {
            "name": "🤖 OpenCode (агент Muse)",
            "url": "",
            "api_key": "",
            "default_model": "",
            "local": True,
        },
        "custom": {
            "name": "🔧 Другой (OpenAI-совместимый)",
            "url": "",
            "api_key": "",
            "default_model": "",
            "local": False,
        },
    }

    def __init__(self, backend="ollama", url=None, api_key="", model=None,
                 timeout=30, log_callback=None, auto_fallback=True,
                 fallback_backend="ollama", fallback_model="",
                 fallback_api_key="", opencode_path="",
                 opencode_timeout=300, opencode_auto=False):
        self.backend = backend
        cfg = self.BACKENDS.get(backend, self.BACKENDS["ollama"])
        self.base_url = url or cfg["url"]
        self.api_key = api_key or cfg["api_key"]
        self.model = model or cfg["default_model"]
        self.timeout = timeout
        self.log = log_callback or (lambda m, l="info": print(m))
        self._warmup_done = False
        self._local_process = None
        self._local_started_by_ada = False
        # Авто-фолбэк: основной движок недоступен (нет интернета и т.п.) —
        # автоматически пробуем запасной (по умолчанию локальная Ollama/Qwen).
        self.auto_fallback = bool(auto_fallback)
        self.fallback_backend = fallback_backend or "ollama"
        self.fallback_model = fallback_model or ""
        self.fallback_api_key = fallback_api_key or ""
        self._active_backend = None
        self.opencode_path = opencode_path or ""
        try:
            self.opencode_timeout = max(30, int(opencode_timeout or 300))
        except (TypeError, ValueError):
            self.opencode_timeout = 300
        self.opencode_auto = bool(opencode_auto)
        self._opencode_exe = None
        self._opencode_session_id = None

    def _get_headers(self, api_key=None):
        headers = {"Content-Type": "application/json"}
        key = self.api_key if api_key is None else api_key
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _primary_endpoint(self):
        cfg = self.BACKENDS.get(self.backend, self.BACKENDS["ollama"])
        return {"backend": self.backend, "base_url": self.base_url,
                "api_key": self.api_key, "model": self.model,
                "local": bool(cfg.get("local")), "fallback": False}

    def _fallback_endpoint(self):
        endpoints = self._fallback_endpoints()
        return endpoints[0] if endpoints else None

    def _fallback_endpoints(self):
        """Запасные движки: llm_fallback_backend может быть списком через запятую,
        например 'opencode,ollama' (Groq → агент OpenCode → локальная Ollama/Qwen)."""
        if not self.auto_fallback:
            return []
        names = [n.strip() for n in str(self.fallback_backend or "").split(",") if n.strip()]
        endpoints = []
        for name in names:
            if name == self.backend or name in [e["backend"] for e in endpoints]:
                continue
            cfg = self.BACKENDS.get(name)
            if not cfg:
                continue
            endpoints.append({"backend": name, "base_url": cfg["url"],
                              "api_key": self.fallback_api_key,
                              "model": self.fallback_model or cfg["default_model"],
                              "local": bool(cfg.get("local")), "fallback": True})
        return endpoints

    def _candidate_endpoints(self):
        return [self._primary_endpoint()] + self._fallback_endpoints()

    def find_opencode_exe(self):
        """Найти CLI OpenCode: настройка → PATH → карантин десктопной установки.
        Бинарник в программу не встраивается и инсталлятор не раздувает."""
        if self._opencode_exe and os.path.isfile(self._opencode_exe):
            return self._opencode_exe
        import shutil as _shutil
        candidates = []
        if self.opencode_path:
            candidates.append(os.path.expandvars(os.path.expanduser(str(self.opencode_path))))
        for name in ("opencode", "opencode-cli"):
            found = _shutil.which(name)
            if found:
                candidates.append(found)
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            cli_root = Path(appdata) / "rune-opencode.stable" / "cli"
            if cli_root.is_dir():
                candidates.extend(sorted(
                    (str(p) for p in cli_root.glob("*/opencode-cli.exe")),
                    key=lambda p: Path(p).stat().st_mtime, reverse=True))
        home = Path.home()
        candidates += [str(home / ".opencode" / "bin" / "opencode.exe"),
                       str(home / ".local" / "bin" / "opencode.exe")]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate):
                self._opencode_exe = candidate
                return candidate
        return None

    def _agent_query_opencode(self, phrase, tools_schema=None, tool_executor=None):
        """Запрос к агенту OpenCode через CLI (`opencode run --format json`).
        Агент сам пользуется своими инструментами (файлы, команды, картинки)
        в папке проекта; ответом возвращается его финальный текст."""
        exe = self.find_opencode_exe()
        if not exe:
            self.log("⚠️ OpenCode CLI не найден (нужна установленная десктопная версия OpenCode)", "warning")
            return None
        prompt = (
            "Ты — мозг голосового ассистента VoiceControl Home, работаешь в папке проекта.\n"
            f"Запрос пользователя: {phrase}\n"
            "Если запрос требует действия (открыть или прочитать файл, создать изображение, "
            "выполнить задачу в проекте) — выполни его своими инструментами здесь и кратко "
            "отчитайся по-русски, включая путь к результату. Если это обычный вопрос или "
            "разговор — просто ответь кратко по-русски. Не выдумывай результаты: если не "
            "получилось выполнить — честно скажи, что именно не удалось."
        )
        attempts = []
        if self._opencode_session_id:
            attempts.append(self._opencode_session_id)
        attempts.append(None)
        for session_id in attempts:
            argv = [exe, "run", "--format", "json"]
            if session_id:
                argv += ["--session", session_id]
            if self.opencode_auto:
                argv.append("--auto")
            argv.append(prompt)
            try:
                proc = subprocess.run(
                    argv, cwd=str(BASE_DIR), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=self.opencode_timeout)
            except subprocess.TimeoutExpired:
                self.log(f"⚠️ OpenCode не ответил за {self.opencode_timeout} секунд", "warning")
                return None
            except Exception as e:
                self.log(f"❌ Ошибка запуска OpenCode: {e}", "error")
                return None
            texts = []
            error_message = None
            for line in (proc.stdout or "").splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if event.get("sessionID"):
                    self._opencode_session_id = event["sessionID"]
                if event.get("type") == "error":
                    err = event.get("error") or {}
                    error_message = err.get("message") or str(err)
                elif event.get("type") == "text":
                    part_text = (event.get("part") or {}).get("text", "")
                    if part_text:
                        texts.append(part_text.strip())
            answer = "\n".join(texts).strip()
            if proc.returncode == 0 and answer:
                return {"type": "text_response", "text": answer[:2000]}
            if error_message:
                self.log(f"⚠️ OpenCode: {str(error_message)[:200]}", "warning")
            if session_id:
                self._opencode_session_id = None
                continue  # повтор без сессии
            self.log(f"⚠️ OpenCode вернул пустой ответ (код {proc.returncode})", "warning")
            return None
        return None

    def _probe(self, endpoint, timeout=3, log_errors=True):
        if endpoint.get("backend") == "opencode":
            return self.find_opencode_exe() is not None
        try:
            r = requests.get(f"{endpoint['base_url']}/models", timeout=timeout,
                             headers=self._get_headers(endpoint.get("api_key", "")))
            if r.status_code == 200:
                return True
            if log_errors:
                self.log(f"⚠️ {endpoint['backend']} вернул {r.status_code}: {r.text[:160]}", "warning")
            return False
        except Exception as e:
            if log_errors:
                self.log(f"❌ Проверка {endpoint['backend']}: {e}", "error")
            return False

    def is_available(self):
        """Доступен ли ОСНОВНОЙ движок (проверка кнопки в настройках и т.п.)."""
        return self._probe(self._primary_endpoint(), log_errors=True)

    def is_any_available(self):
        """Доступен ли хоть один движок: основной или фолбэк."""
        for endpoint in self._candidate_endpoints():
            if self._probe(endpoint, log_errors=False):
                return True
        return False

    def list_models(self):
        try:
            r = requests.get(f"{self.base_url}/models", timeout=5,
                             headers=self._get_headers())
            if r.status_code == 200:
                data = r.json()
                ids = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
                priority = ("gpt-oss-20b", "gpt-oss-120b", "gpt-oss",
                            "llama-3.3-70b-versatile", "mixtral", "qwen")
                def rank(name):
                    for i, p in enumerate(priority):
                        if p in name:
                            return i
                    return 99
                ids.sort(key=rank)
                return ids
        except Exception:
            pass
        return []

    def warmup(self, endpoint=None):
        endpoint = endpoint or self._primary_endpoint()
        if endpoint.get("backend") == "opencode" or not endpoint.get("local"):
            self._warmup_done = True
            return
        if endpoint["backend"] == self.backend and self._warmup_done:
            return
        try:
            requests.post(
                f"{endpoint['base_url']}/chat/completions",
                json={"model": endpoint["model"],
                      "messages": [{"role": "user", "content": "ok"}],
                      "max_tokens": 5},
                headers=self._get_headers(endpoint.get("api_key", "")), timeout=60)
            if endpoint["backend"] == self.backend:
                self._warmup_done = True
            self.log(f"🧠 Модель LLM прогрета ({endpoint['backend']}/{endpoint['model']})", "info")
        except Exception as e:
            self.log(f"⚠️ Прогрев LLM не удался: {e}", "warning")

    def find_local_executable(self, exe_name):
        import shutil
        path = shutil.which(exe_name)
        if path:
            return path
        candidates = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs",
                         exe_name.capitalize(), f"{exe_name}.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""),
                         exe_name.capitalize(), f"{exe_name}.exe"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        return None

    def start_local_backend(self, endpoint=None):
        endpoint = endpoint or self._primary_endpoint()
        if endpoint.get("backend") == "opencode":
            return self.find_opencode_exe() is not None
        cfg = self.BACKENDS.get(endpoint["backend"], {})
        if not cfg.get("local"):
            return True
        if self._probe(endpoint, log_errors=False):
            self.log(f"✅ {cfg['name']} уже запущен", "info")
            return True
        exe = self.find_local_executable(endpoint["backend"])
        if not exe:
            self.log(f"⚠️ {cfg['name']} не установлен", "warning")
            return False
        self.log(f"🚀 Запускаю {cfg['name']}...", "info")
        try:
            self._local_process = subprocess.Popen(
                [exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self._local_started_by_ada = True
            self.log(f"✅ {cfg['name']} запущен (PID: {self._local_process.pid})", "info")
            for _ in range(20):
                time.sleep(0.5)
                if self._probe(endpoint, log_errors=False):
                    return True
            self.log(f"⚠️ {cfg['name']} не ответил за 10 секунд", "warning")
            return False
        except Exception as e:
            self.log(f"❌ Ошибка запуска {cfg['name']}: {e}", "error")
            return False

    def stop_local_backend(self):
        if not getattr(self, "_local_started_by_ada", False):
            return
        if getattr(self, "_local_process", None) is None:
            return
        self.log("🛑 Останавливаю локальный бэкенд...", "info")
        try:
            self._local_process.terminate()
            self._local_process.wait(timeout=5)
            self.log("✅ Локальный бэкенд остановлен", "info")
        except Exception:
            try:
                self._local_process.kill()
            except Exception:
                pass
        self._local_started_by_ada = False
        self._local_process = None

    def agent_query(self, phrase, tools_schema=None, tool_executor=None):
        """Запрос к LLM с авто-фолбэком: пробуем движки по порядку
        (основной → запасной), локальный при необходимости автозапускается."""
        last_backend = None
        for endpoint in self._candidate_endpoints():
            backend_name = endpoint["backend"]
            if not self._probe(endpoint, log_errors=False):
                if endpoint.get("local") and backend_name != "opencode":
                    self.log(f"ℹ️ {backend_name} не отвечает, пробую запустить локально...", "info")
                    if not self.start_local_backend(endpoint):
                        continue
                else:
                    suffix = " (пробую запасной движок)" if endpoint.get("fallback") is False else ""
                    self.log(f"⚠️ {backend_name} недоступен{suffix}", "warning")
                    continue
            result = self._agent_query_via(endpoint, phrase, tools_schema, tool_executor)
            if result is not None:
                if self._active_backend is not None and self._active_backend != backend_name:
                    self.log(f"🔀 Переключено на движок {backend_name} ({endpoint['model']})", "success")
                self._active_backend = backend_name
                return result
            last_backend = backend_name
            self.log(f"⚠️ {backend_name} не дал ответ, пробую следующий движок...", "warning")
        if last_backend:
            self.log("❌ Все движки LLM недоступны", "error")
        return None

    def _agent_query_via(self, endpoint, phrase, tools_schema=None, tool_executor=None):
        if endpoint.get("backend") == "opencode":
            return self._agent_query_opencode(phrase, tools_schema, tool_executor)
        if tools_schema is None:
            tools_schema = []
        try:
            payload = {
                "model": endpoint["model"],
                "messages": [
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": phrase}
                ],
                "stream": False,
                "temperature": 0.3,
                "max_tokens": 500,
            }
            if tools_schema:
                payload["tools"] = tools_schema

            response = requests.post(
                f"{endpoint['base_url']}/chat/completions",
                json=payload,
                headers=self._get_headers(endpoint.get("api_key", "")),
                timeout=self.timeout)
            if response.status_code != 200:
                self.log(f"⚠️ LLM вернул {response.status_code}: {response.text[:200]}", "warning")
                return None
            data = response.json()
            message = data.get("choices", [{}])[0].get("message", {})

            if message.get("tool_calls"):
                tool_calls = message["tool_calls"]
                tool_results = []
                for tc in tool_calls:
                    func_name = tc.get("function", {}).get("name", "")
                    try:
                        arguments = json.loads(tc.get("function", {}).get("arguments", "{}"))
                    except json.JSONDecodeError:
                        arguments = {}
                    self.log(f"🔧 Вызов инструмента: {func_name}({arguments})", "info")
                    result = tool_executor(func_name, arguments) if tool_executor else {"error": "нет исполнителя"}
                    tool_results.append({"tool": func_name, "arguments": arguments,
                                          "result": result, "tool_call_id": tc.get("id", "")})
                msgs = [
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": phrase},
                    {"role": "assistant", "content": None, "tool_calls": tool_calls},
                ]
                for tr in tool_results:
                    msgs.append({"role": "tool", "tool_call_id": tr["tool_call_id"],
                                 "content": json.dumps(tr["result"], ensure_ascii=False)})
                final = requests.post(
                    f"{endpoint['base_url']}/chat/completions",
                    json={"model": endpoint["model"], "messages": msgs, "stream": False,
                          "temperature": 0.3, "max_tokens": 500},
                    headers=self._get_headers(endpoint.get("api_key", "")),
                    timeout=self.timeout)
                if final.status_code == 200:
                    ft = final.json().get("choices", [{}])[0].get("message", {}).get("content", "")
                    return {"type": "tool_calls", "tool_results": tool_results, "final_response": ft}
                self.log(f"⚠️ Ошибка финального ответа: {final.status_code}", "warning")
                return None
            return {"type": "text_response", "text": message.get("content", "")}
        except requests.exceptions.Timeout:
            self.log("⚠️ Таймаут LLM", "warning")
            return None
        except Exception as e:
            self.log(f"❌ Ошибка LLM: {e}", "error")
            return None
