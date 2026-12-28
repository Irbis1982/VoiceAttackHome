"""Юнит-тесты ядра: гуманизатор TTS, фолбэк LLM, подтверждения опасных операций.
Запуск: py -m unittest discover -s tests -v   (из корня проекта)
"""
import queue
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main as M


class TestHumanize(unittest.TestCase):
    def test_markdown_and_symbols(self):
        sample = ("**Привет!** Температура -5°, ветер 10-15 м/с.\n"
                  "- пункт один\n"
                  "```\nsecret_code()\n```\n"
                  "Ссылка [текст](https://example.com/page), язык C# и режим и/или тест.")
        out = M.normalize_for_tts(sample)
        self.assertNotIn("*", out)
        self.assertIn("минус пять градусов", out)
        self.assertIn("от десять до пятнадцать", out)
        self.assertIn("метров в секунду", out)
        self.assertIn("си шарп", out)
        self.assertNotIn("secret_code", out)
        self.assertEqual(out.count("минус"), 1)

    def test_plain_text_unchanged_words(self):
        self.assertIn("привет", M.normalize_for_tts("Привет, как дела?"))


class _Resp:
    def __init__(self, status=200, data=None, text=""):
        self.status_code = status
        self._data = data or {}
        self.text = text

    def json(self):
        return self._data


def _chat_ok(text):
    return _Resp(200, {"choices": [{"message": {"content": text}}]})


class TestLLMFallback(unittest.TestCase):
    def setUp(self):
        self._orig_get = M.requests.get
        self._orig_post = M.requests.post
        self.calls = []
        self.mode = {"groq_probe": "fail", "groq_chat": 200}

    def tearDown(self):
        M.requests.get = self._orig_get
        M.requests.post = self._orig_post

    def _install_fakes(self):
        mode, calls = self.mode, self.calls

        def fake_get(url, timeout=None, headers=None):
            if "api.groq.com" in url:
                if mode["groq_probe"] == "fail":
                    raise ConnectionError("offline mock")
                return _Resp(200, {"data": []})
            return _Resp(200, {"data": [{"id": "qwen2.5:7b"}]})

        def fake_post(url, json=None, headers=None, timeout=None):
            calls.append((url, (json or {}).get("model")))
            if "api.groq.com" in url:
                return _chat_ok("cloud") if mode["groq_chat"] == 200 else _Resp(mode["groq_chat"], {}, "err")
            return _chat_ok("local")

        M.requests.get = fake_get
        M.requests.post = fake_post

    def _mgr(self):
        return M.LLMManager(backend="groq", api_key="k", model="llama-3.3-70b-versatile",
                            log_callback=lambda *a: None, auto_fallback=True,
                            fallback_backend="ollama", fallback_model="qwen2.5:7b")

    def test_fallback_when_cloud_down(self):
        self._install_fakes()
        res = self._mgr().agent_query("привет")
        self.assertEqual(res["text"], "local")
        self.assertIn("localhost:11434", self.calls[0][0])
        self.assertEqual(self.calls[0][1], "qwen2.5:7b")

    def test_primary_when_cloud_ok(self):
        self.mode.update(groq_probe="ok", groq_chat=200)
        self._install_fakes()
        res = self._mgr().agent_query("привет")
        self.assertEqual(res["text"], "cloud")

    def test_fallback_on_chat_error(self):
        self.mode.update(groq_probe="ok", groq_chat=500)
        self._install_fakes()
        res = self._mgr().agent_query("привет")
        self.assertEqual(res["text"], "local")
        self.assertEqual(len(self.calls), 2)


class TestConfirmation(unittest.TestCase):
    def _fake_cm(self):
        cm = object.__new__(M.CommandManager)

        class FakeSettings:
            def get(self, key, default=None):
                return {"confirm_dangerous": True, "dialog_mode_enabled": False}.get(key, default)

        cm.settings_manager = FakeSettings()
        cm._pending_confirmation = None
        cm.log = lambda msg, level="info": None
        cm.say_and_wait = lambda text, wait_seconds=3: None
        cm._start_dialog_mode = lambda: None
        return cm

    def test_confirm_executes(self):
        cm = self._fake_cm()
        done = []
        self.assertFalse(cm.request_confirmation("выключить ПК", lambda: done.append(1)))
        self.assertEqual(done, [])
        self.assertTrue(cm._handle_pending_confirmation("подтверждаю"))
        self.assertEqual(done, [1])

    def test_cancel_and_expiry(self):
        cm = self._fake_cm()
        done = []
        cm.request_confirmation("x", lambda: done.append(1))
        self.assertTrue(cm._handle_pending_confirmation("отмена"))
        cm.request_confirmation("x", lambda: done.append(1))
        cm._pending_confirmation["expires"] = 0
        self.assertTrue(cm._handle_pending_confirmation("да"))
        self.assertEqual(done, [])


class TestTTSStop(unittest.TestCase):
    def test_stop_speaking_drains_queue(self):
        tts = object.__new__(M.TTSManager)
        tts.q = queue.Queue()
        tts._interrupted = False
        tts._started_event = threading.Event()
        tts._finished_event = threading.Event()
        tts._started_event.set()
        tts.q.put("a")
        tts.q.put("b")
        orig = M.sd.stop
        M.sd.stop = lambda: None
        try:
            tts.stop_speaking()
        finally:
            M.sd.stop = orig
        self.assertTrue(tts._interrupted)
        self.assertTrue(tts.q.empty())
        self.assertFalse(tts.is_speaking())


if __name__ == "__main__":
    unittest.main()
