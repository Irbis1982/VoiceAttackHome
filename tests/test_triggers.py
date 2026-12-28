"""Тесты триггеров команд (primary/secondary, альтернативы, wildcard, optional).
Запуск: py -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trigger_matcher import describe_command_triggers, match_command_triggers, match_pattern


class TestPrimarySecondary(unittest.TestCase):
    CMD = {"name": "Выключение", "action": "text",
           "primary": ["выключи", "выруби"], "secondary": ["комп", "компьютер"]}

    def test_all_combinations(self):
        for phrase in ("выключи комп", "выключи компьютер",
                       "выруби комп", "выруби компьютер", "выруби компы"):
            self.assertIsNotNone(match_command_triggers(self.CMD, phrase), phrase)

    def test_words_with_gap(self):
        self.assertIsNotNone(match_command_triggers(self.CMD, "выключи пожалуйста компьютер"))

    def test_wrong_order_no_match(self):
        self.assertIsNone(match_command_triggers(self.CMD, "компьютер выключи"))

    def test_missing_secondary_no_match(self):
        self.assertIsNone(match_command_triggers(self.CMD, "выключи свет"))

    def test_describe(self):
        self.assertEqual(describe_command_triggers(self.CMD), "выключи/выруби + комп/компьютер")


class TestPatternSyntax(unittest.TestCase):
    def test_alternation(self):
        self.assertIsNotNone(match_pattern("(выключи|выруби) (комп|компьютер)", "выруби комп"))
        self.assertIsNone(match_pattern("(выключи|выруби) (комп|компьютер)", "выруби свет"))

    def test_multiword_alternative(self):
        self.assertIsNotNone(match_pattern("(открой браузер|запусти браузер)", "запусти браузер"))

    def test_wildcard_payload(self):
        self.assertEqual(match_pattern("открой *", "открой мою папку с фото"), "мою папку с фото")
        self.assertIsNotNone(match_pattern("включи * свет", "включи верхний свет"))

    def test_optional(self):
        self.assertIsNotNone(match_pattern("[пожалуйста] включи свет", "включи свет"))
        self.assertIsNotNone(match_pattern("[пожалуйста] включи свет", "пожалуйста включи свет"))

    def test_legacy_substring_fallback(self):
        # простой триггер без спецсимволов по-прежнему матчится подстрокой
        self.assertEqual(match_command_triggers({"triggers": ["комп"]}, "выключи компьютер"), "")
        self.assertIsNotNone(match_command_triggers({"triggers": ["открой браузер"]}, "открой браузер"))

    def test_no_match(self):
        self.assertIsNone(match_pattern("открой браузер", "закрой браузер"))
        self.assertIsNone(match_command_triggers({"triggers": ["привет"]}, "пока"))


if __name__ == "__main__":
    unittest.main()
