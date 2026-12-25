# main.py - VoiceControl Home v0.3beta: голосовой ассистент "Синтетика"
import os
import sys
import json
import time
import queue
import random
import threading
import subprocess
import datetime
import re
import hashlib
import ast
import operator
import xml.etree.ElementTree as ET
import shutil
from pathlib import Path

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"

import numpy as np
import sounddevice as sd
import customtkinter as ctk
import pyautogui
import pyperclip
import pygetwindow as gw
import pystray
from PIL import Image, ImageDraw
import tkinter.filedialog as filedialog
import requests
import torch
import ctypes

torch.set_num_threads(2)
torch.set_num_interop_threads(1)

from vosk import Model, KaldiRecognizer
from managers import (
    VariableManager, EventManager,
    FaceRecognitionManager, VoiceBiometricManager
)
from vad import VADFilter

try:
    from plugins.file_manager.plugin import (
        list_files, read_file, write_file, create_folder
    )
except ImportError:
    list_files = None
    read_file = None
    write_file = None
    create_folder = None

try:
    _original_ctk_combobox_destroy = ctk.CTkComboBox.destroy
    def _patched_ctk_combobox_destroy(self):
        try:
            _original_ctk_combobox_destroy(self)
        except AttributeError:
            pass
    ctk.CTkComboBox.destroy = _patched_ctk_combobox_destroy
except Exception:
    pass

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
APP_VERSION = "0.3beta"  # ещё тестируется, не релиз
VOSK_MODEL_PATH = BASE_DIR / "vosk-model-small-ru-0.22"
ICON_PATH = BASE_DIR / "VCH.ico"

DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "VoiceControlHome"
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

# ============================================================
# ТЕМА ОФОРМЛЕНИЯ (dark | light | system)
# ============================================================
UI_BG = "#0f0f1e"
UI_CARD = "#1a1a2e"
UI_INNER = "#0f0f1e"
UI_MUTED = "#95A5A6"
UI_TEXT = "#e8e8e8"
UI_THEME_EFFECTIVE = "dark"  # фактическая светлая/тёмная палитра


def _system_is_dark():
    """Тёмная тема Windows по реестру (Personalize/AppsUseLightTheme)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return int(value) == 0
    except Exception:
        return True


def _apply_theme_palette(theme):
    """Выставить глобальные цвета UI под тему; вернуть режим для CustomTkinter."""
    global UI_BG, UI_CARD, UI_INNER, UI_MUTED, UI_TEXT, UI_THEME_EFFECTIVE
    if theme == "light":
        UI_THEME_EFFECTIVE = "light"
    elif theme == "system":
        UI_THEME_EFFECTIVE = "dark" if _system_is_dark() else "light"
    else:
        UI_THEME_EFFECTIVE = "dark"
    if UI_THEME_EFFECTIVE == "light":
        UI_BG, UI_CARD, UI_INNER = "#eceff3", "#ffffff", "#f5f7fa"
        UI_MUTED, UI_TEXT = "#5b6572", "#1a1a2e"
    else:
        UI_BG, UI_CARD, UI_INNER = "#0f0f1e", "#1a1a2e", "#0f0f1e"
        UI_MUTED, UI_TEXT = "#95A5A6", "#e8e8e8"
    return {"dark": "Dark", "light": "Light", "system": "System"}.get(theme, "Dark")

# ============================================================
# МИГРАЦИЯ старых данных из папки программы в APPDATA
# ============================================================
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

if _migrate_old_data():
    print("📦 Данные перенесены в папку пользователя (APPDATA)")

SAMPLE_RATE = 16000
LEARNING_THRESHOLD = 3
ASSISTANT_NAME = "Синтетика"


# ============================================================
# НОРМАЛИЗАЦИЯ ТЕКСТА ДЛЯ TTS
# ============================================================
def _number_to_words_ru(num):
    if num < 0:
        return "минус " + _number_to_words_ru(-num)
    if num == 0:
        return 'ноль'
    units_m = ['', 'один', 'два', 'три', 'четыре', 'пять',
               'шесть', 'семь', 'восемь', 'девять']
    units_f = ['', 'одна', 'две', 'три', 'четыре', 'пять',
               'шесть', 'семь', 'восемь', 'девять']
    teens = ['десять', 'одиннадцать', 'двенадцать', 'тринадцать',
             'четырнадцать', 'пятнадцать', 'шестнадцать',
             'семнадцать', 'восемнадцать', 'девятнадцать']
    tens = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят',
            'шестьдесят', 'семьдесят', 'восемьдесят', 'девяносто']
    hundreds = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот',
                'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']

    def _plural_form(n, forms):
        n = abs(n) % 100
        if 10 < n < 20:
            return forms[2]
        n = n % 10
        if n == 1:
            return forms[0]
        if 2 <= n <= 4:
            return forms[1]
        return forms[2]

    def _process_group(n, is_thousands=False):
        if n == 0:
            return []
        words = []
        units = units_f if is_thousands else units_m
        if n >= 100:
            words.append(hundreds[n // 100])
            n %= 100
        if 10 <= n < 20:
            words.append(teens[n - 10])
            n = 0
        elif n >= 20:
            words.append(tens[n // 10])
            n %= 10
        if n > 0:
            words.append(units[n])
        return words

    groups = []
    n = num
    while n > 0:
        groups.append(n % 1000)
        n //= 1000
    scale_names = [
        None,
        ('тысяча', 'тысячи', 'тысяч'),
        ('миллион', 'миллиона', 'миллионов'),
        ('миллиард', 'миллиарда', 'миллиардов'),
    ]
    result = []
    for i in range(len(groups) - 1, -1, -1):
        group = groups[i]
        if group == 0:
            continue
        is_thousands = (i == 1)
        words = _process_group(group, is_thousands)
        result.extend(words)
        if 0 < i < len(scale_names):
            result.append(_plural_form(group, scale_names[i]))
    return ' '.join(result)


def normalize_for_tts(text):
    if not text:
        return text
    tech_dict = {
        'wi-fi': 'вай фай', 'wifi': 'вай фай', 'email': 'имейл',
        'password': 'пароль', 'login': 'логин', 'username': 'юзернейм',
        'http': 'аш тэ тэ пэ', 'https': 'аш тэ тэ пэ эс',
        'url': 'ю ар эл', 'ip': 'ай пи', 'api': 'а пи ай',
        'usb': 'ю эс би', 'ssd': 'эс эс ди', 'hdd': 'аш ди ди',
        'cpu': 'си пи ю', 'gpu': 'джи пи ю', 'ram': 'рам',
        'os': 'о эс', 'pc': 'пи си', 'mac': 'мак',
        'linux': 'линукс', 'windows': 'виндоус',
        'chrome': 'хром', 'firefox': 'файрфокс',
        'spotify': 'спотифай', 'telegram': 'телеграм',
        'whatsapp': 'ватсап', 'viber': 'вайбер',
        'skype': 'скайп', 'zoom': 'зум', 'discord': 'дискорд',
        'ollama': 'оллама', 'deepface': 'дипфейс',
        'vosk': 'воск', 'pyinstaller': 'пи инсталлер',
        'github': 'гитхаб', 'json': 'джейсон',
        'groq': 'грок', 'strata': 'страта',
    }
    text_lower = text.lower()
    for eng, rus in tech_dict.items():
        text_lower = text_lower.replace(eng, rus)

    def replace_email(match):
        return f"{match.group(1)} собака {match.group(2)} точка {match.group(3)}"
    text_lower = re.sub(r'([a-z0-9._%+-]+)@([a-z0-9.-]+)\.([a-z]{2,})', replace_email, text_lower)

    def replace_time(match):
        h = int(match.group(1))
        m = int(match.group(2))
        return f"{_number_to_words_ru(h)} {_number_to_words_ru(m)}"
    text_lower = re.sub(r'(\d{1,2}):(\d{2})', replace_time, text_lower)

    def replace_url(match):
        return f"{match.group(1)} двойная косая черта {match.group(2)}"
    text_lower = re.sub(r'(https?://)([a-z0-9.-]+)', replace_url, text_lower)

    def replace_decimal(match):
        int_part = int(match.group(1))
        dec_part = match.group(2)
        int_words = _number_to_words_ru(int_part)
        digits_map = {'0': 'ноль', '1': 'один', '2': 'два', '3': 'три',
                      '4': 'четыре', '5': 'пять', '6': 'шесть', '7': 'семь',
                      '8': 'восемь', '9': 'девять'}
        dec_words = [digits_map.get(d, d) for d in dec_part]
        length = len(dec_part)
        if length == 1:
            ending = "десятых"
        elif length == 2:
            ending = "сотых"
        else:
            ending = "долей"
        return f"{int_words} целых {' '.join(dec_words)} {ending}"
    text_lower = re.sub(r'(\d+)\.(\d+)', replace_decimal, text_lower)

    def replace_integer(match):
        return _number_to_words_ru(int(match.group(0)))
    text_lower = re.sub(r'\b\d+\b', replace_integer, text_lower)

    translit_map = {
        'a': 'а', 'b': 'б', 'c': 'к', 'd': 'д', 'e': 'е', 'f': 'ф',
        'g': 'г', 'h': 'х', 'i': 'и', 'j': 'й', 'k': 'к', 'l': 'л',
        'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'q': 'к', 'r': 'р',
        's': 'с', 't': 'т', 'u': 'у', 'v': 'в', 'w': 'в', 'x': 'кс',
        'y': 'и', 'z': 'з',
    }
    def transliterate_word(match):
        word = match.group(0)
        result = []
        for char in word.lower():
            result.append(translit_map.get(char, char))
        return ''.join(result)
    text_lower = re.sub(r'[a-zA-Z]+', transliterate_word, text_lower)

    text_lower = text_lower.replace('°c', 'градусов').replace('°', 'градусов')
    text_lower = text_lower.replace('%', 'процентов').replace('℃', 'градусов')
    text_lower = text_lower.replace('+', 'плюс').replace('-', 'минус')
    text_lower = text_lower.replace('=', 'равно')
    text_lower = text_lower.replace('\\', 'обратная косая черта')
    text_lower = text_lower.replace('@', 'собака')
    text_lower = text_lower.replace('#', 'решётка')
    text_lower = text_lower.replace('$', 'доллар')
    text_lower = text_lower.replace('&', 'амперсанд')
    text_lower = text_lower.replace('*', 'звёздочка')

    units = {
        'м/с': 'метров в секунду',
        'км/ч': 'километров в час',
        'мм рт ст': 'миллиметров ртутного столба',
    }
    for old, new in units.items():
        text_lower = text_lower.replace(old, new)

    return text_lower


def _split_text_for_tts(text, max_len=900):
    if len(text) <= max_len:
        return [text]
    parts = []
    current = ""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > max_len:
            if current:
                parts.append(current)
            current = ""
            sub = ""
            for word in sent.split():
                if len(sub) + len(word) + 1 <= max_len:
                    sub = (sub + " " + word).strip()
                else:
                    if sub:
                        parts.append(sub)
                    sub = word
            if sub:
                parts.append(sub)
            continue
        if len(current) + len(sent) + 1 <= max_len:
            current = (current + " " + sent).strip()
        else:
            if current:
                parts.append(current)
            current = sent
    if current:
        parts.append(current)
    return parts


def _generate_name_variants(name):
    name_lower = name.lower().strip()
    variants = {name_lower}
    spaced = " ".join(name_lower)
    variants.add(spaced)
    if len(name_lower) >= 3:
        for i in range(1, len(name_lower)):
            variants.add(name_lower[:i] + " " + name_lower[i:])
    variants.add(" ".join(name_lower))
    for punct in [",", ".", "!", "?", " "]:
        variants.add(name_lower + punct)
        variants.add(punct + " " + name_lower)
    return variants


def _levenshtein_distance(s1, s2):
    if len(s1) < len(s2):
        return _levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row
    return prev_row[-1]


def _fuzzy_contains(text, name):
    text_lower = text.lower().strip()
    name_lower = name.lower().strip()
    variants = _generate_name_variants(name_lower)
    for variant in variants:
        if variant in text_lower:
            return True, variant
    if len(name_lower) <= 6:
        words = re.split(r'[\s,.!?;:]+', text_lower)
        words = [w for w in words if w]
        for word in words:
            dist = _levenshtein_distance(word, name_lower)
            max_dist = max(1, len(name_lower) // 3)
            if dist <= max_dist:
                return True, word
        for i in range(len(words) - 1):
            pair = words[i] + words[i + 1]
            dist = _levenshtein_distance(pair, name_lower)
            max_dist = max(1, len(name_lower) // 3)
            if dist <= max_dist:
                return True, pair
    return False, None


def get_open_windows_titles():
    try:
        windows = gw.getAllWindows()
        titles = []
        seen = set()
        for w in windows:
            if w.title and w.title.strip() and w.title not in seen:
                if len(w.title.strip()) > 1:
                    titles.append(w.title.strip())
                seen.add(w.title)
        titles.sort()
        return titles
    except Exception:
        return []


# ============================================================
# МЕНЕДЖЕР ПАМЯТИ
# ============================================================
class MemoryManager:
    DEFAULT_PROFILE = {"name": "", "preferences": {}, "facts": []}

    def __init__(self, memory_dir=MEMORY_DIR, log_callback=None):
        self.memory_dir = Path(memory_dir)
        self.facts_file = self.memory_dir / "facts.json"
        self.profile_file = self.memory_dir / "profile.json"
        self.log = log_callback or (lambda m, l="info": print(m))
        self._ensure_dirs()

    def _ensure_dirs(self):
        self.memory_dir.mkdir(exist_ok=True)
        if not self.facts_file.exists():
            self._save_json(self.facts_file, [])
        if not self.profile_file.exists():
            self._save_json(self.profile_file, self.DEFAULT_PROFILE.copy())

    def _save_json(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    def _load_json(self, path, default=None):
        if not path.exists():
            return default if default is not None else []
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default if default is not None else []

    def add_fact(self, question, answer, source="explicit", confidence=1.0):
        facts = self._load_json(self.facts_file, [])
        fact = {
            "id": len(facts) + 1,
            "question": question,
            "answer": answer,
            "source": source,
            "confidence": confidence,
            "timestamp": datetime.datetime.now().isoformat(),
        }
        facts.append(fact)
        self._save_json(self.facts_file, facts)
        self.log(f"💾 Запомнила: {question} → {answer}", "info")
        return fact

    def get_facts(self, query=""):
        facts = self._load_json(self.facts_file, [])
        if not query:
            return facts
        query_lower = query.lower()
        query_words = set(re.findall(r'\w+', query_lower))
        scored = []
        for fact in facts:
            text = f"{fact.get('question', '')} {fact.get('answer', '')}".lower()
            fact_words = set(re.findall(r'\w+', text))
            overlap = len(query_words & fact_words)
            if overlap > 0:
                scored.append((overlap, fact))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [f for _, f in scored]

    def delete_fact(self, fact_id):
        facts = self._load_json(self.facts_file, [])
        facts = [f for f in facts if f.get("id") != fact_id]
        self._save_json(self.facts_file, facts)
        self.log(f"🗑️ Факт #{fact_id} удалён", "info")

    def get_all_facts(self):
        return self._load_json(self.facts_file, [])

    def clear_facts(self):
        self._save_json(self.facts_file, [])
        self.log("🗑️ Все факты удалены", "info")

    def get_profile(self):
        return self._load_json(self.profile_file, self.DEFAULT_PROFILE.copy())

    def update_profile(self, key, value):
        profile = self.get_profile()
        profile[key] = value
        self._save_json(self.profile_file, profile)
        self.log(f"👤 Профиль обновлён: {key} = {value}", "info")

    def add_profile_fact(self, fact):
        profile = self.get_profile()
        if "facts" not in profile:
            profile["facts"] = []
        profile["facts"].append(fact)
        self._save_json(self.profile_file, profile)
        self.log(f"👤 Добавлено в профиль: {fact}", "info")

    def search_memory(self, query):
        results = {"facts": self.get_facts(query), "profile": []}
        profile = self.get_profile()
        query_lower = query.lower()
        query_words = set(re.findall(r'\w+', query_lower))
        for fact in profile.get("facts", []):
            fact_lower = fact.lower()
            fact_words = set(re.findall(r'\w+', fact_lower))
            overlap = len(query_words & fact_words)
            if overlap > 0:
                results["profile"].append(fact)
        return results


# ============================================================
# МЕНЕДЖЕР КЭША
# ============================================================
class CacheManager:
    def __init__(self, cache_dir=CACHE_DIR, ttl_seconds=600, log_callback=None):
        self.cache_dir = Path(cache_dir)
        self.cache_file = self.cache_dir / "cache.json"
        self.ttl_seconds = ttl_seconds
        self.log = log_callback or (lambda m, l="info": print(m))
        self._ensure_dirs()

    def _ensure_dirs(self):
        self.cache_dir.mkdir(exist_ok=True)
        if not self.cache_file.exists():
            self._save({})

    def _save(self, data):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    def _load(self):
        if not self.cache_file.exists():
            return {}
        try:
            with open(self.cache_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @staticmethod
    def _make_key(*args):
        raw = "|".join(str(a) for a in args)
        return hashlib.md5(raw.encode()).hexdigest()

    def get(self, *args):
        key = self._make_key(*args)
        cache = self._load()
        entry = cache.get(key)
        if not entry:
            return None
        try:
            ts = datetime.datetime.fromisoformat(entry["timestamp"])
            age = (datetime.datetime.now() - ts).total_seconds()
            if age < self.ttl_seconds:
                return entry["data"]
            else:
                del cache[key]
                self._save(cache)
                return None
        except Exception:
            return None

    def set(self, *args, data):
        key = self._make_key(*args)
        cache = self._load()
        cache[key] = {
            "data": data,
            "timestamp": datetime.datetime.now().isoformat(),
            "ttl_seconds": self.ttl_seconds,
        }
        self._save(cache)

    def clear(self):
        self._save({})
        self.log("🗑️ Кэш очищен", "info")

    def stats(self):
        cache = self._load()
        now = datetime.datetime.now()
        alive = 0
        expired = 0
        for entry in cache.values():
            try:
                ts = datetime.datetime.fromisoformat(entry["timestamp"])
                age = (now - ts).total_seconds()
                if age < self.ttl_seconds:
                    alive += 1
                else:
                    expired += 1
            except Exception:
                expired += 1
        return {"total": len(cache), "alive": alive, "expired": expired}


# ============================================================
# МЕНЕДЖЕР ИНСТРУМЕНТОВ
# ============================================================
class ToolManager:
    def __init__(self, memory_mgr=None, cache_mgr=None, log_callback=None, app=None):
        self.memory_mgr = memory_mgr
        self.cache_mgr = cache_mgr
        self._app = app
        self.log = log_callback or (lambda m, l="info": print(m))
        self.plugin_tools = []
        self.safe_ops = {
            ast.Add: operator.add, ast.Sub: operator.sub,
            ast.Mult: operator.mul, ast.Div: operator.truediv,
            ast.Pow: operator.pow, ast.BitXor: operator.xor,
            ast.USub: operator.neg, ast.UAdd: operator.pos,
            ast.Mod: operator.mod,
        }

    def get_tools_schema(self):
        builtin = [
            {"type": "function", "function": {"name": "calculator",
                "description": "Вычислить математическое выражение.",
                "parameters": {"type": "object", "properties": {
                    "expression": {"type": "string", "description": "Математическое выражение"}},
                "required": ["expression"]}}},
            {"type": "function", "function": {"name": "get_datetime",
                "description": "Получить текущую дату и/или время.",
                "parameters": {"type": "object", "properties": {
                    "format": {"type": "string", "enum": ["date", "time", "datetime", "weekday"]}},
                "required": ["format"]}}},
            {"type": "function", "function": {"name": "get_facts",
                "description": "Найти заметки или факты в памяти.",
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос"}},
                "required": ["query"]}}},
            {"type": "function", "function": {"name": "add_fact",
                "description": "Запомнить новый факт или заметку.",
                "parameters": {"type": "object", "properties": {
                    "question": {"type": "string", "description": "Ключ или вопрос"},
                    "answer": {"type": "string", "description": "Ответ или значение"}},
                "required": ["question", "answer"]}}},
            {"type": "function", "function": {"name": "delete_fact",
                "description": "Удалить факт из памяти по ID.",
                "parameters": {"type": "object", "properties": {
                    "fact_id": {"type": "integer", "description": "ID факта"}},
                "required": ["fact_id"]}}},
            {"type": "function", "function": {"name": "get_profile",
                "description": "Получить информацию из профиля пользователя.",
                "parameters": {"type": "object", "properties": {
                    "key": {"type": "string", "description": "Ключ профиля"}},
                "required": ["key"]}}},
            {"type": "function", "function": {"name": "update_profile",
                "description": "Обновить профиль пользователя.",
                "parameters": {"type": "object", "properties": {
                    "key": {"type": "string", "description": "Ключ профиля"},
                    "value": {"type": "string", "description": "Новое значение"}},
                "required": ["key", "value"]}}},
            {"type": "function", "function": {"name": "search_memory",
                "description": "Искать в памяти (факты и профиль).",
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос"}},
                "required": ["query"]}}},
            {"type": "function", "function": {"name": "get_weather",
                "description": "Узнать текущую погоду в городе.",
                "parameters": {"type": "object", "properties": {
                    "city": {"type": "string", "description": "Название города"}},
                "required": ["city"]}}},
            {"type": "function", "function": {"name": "get_currency_rate",
                "description": "Узнать курс валюты к рублю (ЦБ РФ).",
                "parameters": {"type": "object", "properties": {
                    "currency": {"type": "string", "description": "Код валюты: USD, EUR, CNY"}},
                "required": ["currency"]}}},
            {"type": "function", "function": {"name": "wikipedia_search",
                "description": "Найти краткую справку в русской Википедии.",
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос"}},
                "required": ["query"]}}},
            {"type": "function", "function": {"name": "web_search",
                "description": "Найти информацию в интернете.",
                "parameters": {"type": "object", "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос"}},
                "required": ["query"]}}},
        ]
        plugin_tools = [t["schema"] for t in self.plugin_tools]
        return builtin + plugin_tools

    def execute_tool(self, tool_name, arguments):
        try:
            handlers = {
                "calculator": lambda: self._calculator(arguments.get("expression", "")),
                "get_datetime": lambda: self._get_datetime(arguments.get("format", "datetime")),
                "get_facts": lambda: self._get_facts(arguments.get("query", "")),
                "add_fact": lambda: self._add_fact(
                    arguments.get("question", ""), arguments.get("answer", "")),
                "delete_fact": lambda: self._delete_fact(arguments.get("fact_id", 0)),
                "get_profile": lambda: self._get_profile(arguments.get("key", "")),
                "update_profile": lambda: self._update_profile(
                    arguments.get("key", ""), arguments.get("value", "")),
                "search_memory": lambda: self._search_memory(arguments.get("query", "")),
                "get_weather": lambda: self._get_weather(arguments.get("city", "")),
                "get_currency_rate": lambda: self._get_currency_rate(
                    arguments.get("currency", "")),
                "wikipedia_search": lambda: self._wikipedia_search(arguments.get("query", "")),
                "web_search": lambda: self._web_search(arguments.get("query", "")),
            }
            if list_files is not None:
                plugin = self._get_plugin("Менеджер файлов")
                handlers["list_files"] = lambda: list_files(arguments.get("path"), plugin=plugin)
                handlers["read_file"] = lambda: read_file(arguments.get("path"), plugin=plugin)
                handlers["write_file"] = lambda: write_file(
                    arguments.get("path"), arguments.get("content"), plugin=plugin)
                handlers["create_folder"] = lambda: create_folder(
                    arguments.get("path"), plugin=plugin)

            # Инструменты плагинов: обработчик регистрирует сам плагин
            # (см. BasePlugin.get_tool_handlers), правок здесь не требуется.
            for entry in self.plugin_tools:
                schema_name = entry.get("schema", {}).get("function", {}).get("name")
                handler = entry.get("handler")
                if schema_name == tool_name and callable(handler):
                    return handler(arguments)

            if tool_name in handlers:
                return handlers[tool_name]()
            return {"error": f"Неизвестный инструмент: {tool_name}"}
        except Exception as e:
            self.log(f"❌ Ошибка инструмента {tool_name}: {e}", "error")
            return {"error": str(e)}

    def register_tool(self, tool_schema, plugin_name=None, handler=None):
        entry = {
            "plugin_name": plugin_name or "builtin",
            "schema": tool_schema,
            "handler": handler,
        }
        self.plugin_tools.append(entry)
        tool_name = tool_schema.get("function", {}).get("name", "?")
        self.log(f"🔧 Зарегистрирован инструмент: {tool_name} (плагин: {plugin_name})", "info")

    def unregister_tools(self, plugin_name):
        before = len(self.plugin_tools)
        self.plugin_tools = [t for t in self.plugin_tools if t["plugin_name"] != plugin_name]
        removed = before - len(self.plugin_tools)
        self.log(f"🗑️ Удалено инструментов плагина '{plugin_name}': {removed}", "info")

    def _get_plugin(self, plugin_name):
        if self._app and hasattr(self._app, 'plugin_loader'):
            return self._app.plugin_loader.get_plugin(plugin_name)
        return None

    def _calculator(self, expression):
        try:
            expression = expression.replace("sqrt(", "__import__('math').sqrt(")
            tree = ast.parse(expression, mode='eval')
            result = self._eval_ast(tree.body)
            return {"result": result}
        except Exception as e:
            return {"error": f"Ошибка вычисления: {e}"}

    def _eval_ast(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        elif isinstance(node, ast.BinOp):
            left = self._eval_ast(node.left)
            right = self._eval_ast(node.right)
            op_type = type(node.op)
            if op_type in self.safe_ops:
                return self.safe_ops[op_type](left, right)
            raise ValueError(f"Небезопасная операция: {op_type}")
        elif isinstance(node, ast.UnaryOp):
            operand = self._eval_ast(node.operand)
            op_type = type(node.op)
            if op_type in self.safe_ops:
                return self.safe_ops[op_type](operand)
            raise ValueError(f"Небезопасная унарная операция: {op_type}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr == "sqrt":
                import math
                args = [self._eval_ast(arg) for arg in node.args]
                return math.sqrt(*args)
            raise ValueError("Разрешены только вызовы math.sqrt")
        else:
            raise ValueError(f"Неподдерживаемый узел AST: {type(node)}")

    def _get_datetime(self, fmt):
        now = datetime.datetime.now()
        if fmt == "date":
            return {"datetime": now.strftime("%d.%m.%Y")}
        elif fmt == "time":
            return {"datetime": now.strftime("%H:%M:%S")}
        elif fmt == "datetime":
            return {"datetime": now.strftime("%d.%m.%Y %H:%M:%S")}
        elif fmt == "weekday":
            weekdays = ["понедельник", "вторник", "среда", "четверг",
                        "пятница", "суббота", "воскресенье"]
            return {"datetime": weekdays[now.weekday()]}
        return {"error": f"Неизвестный формат: {fmt}"}

    def _get_facts(self, query):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        facts = self.memory_mgr.get_facts(query)
        if not facts:
            return {"facts": [], "message": "Ничего не найдено"}
        return {"facts": facts[:5]}

    def _add_fact(self, question, answer):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        fact = self.memory_mgr.add_fact(question, answer, source="agent")
        return {"success": True, "fact_id": fact["id"]}

    def _delete_fact(self, fact_id):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        if fact_id <= 0:
            return {"error": "Некорректный ID"}
        self.memory_mgr.delete_fact(fact_id)
        return {"success": True, "deleted_id": fact_id}

    def _get_profile(self, key):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        profile = self.memory_mgr.get_profile()
        if key and key in profile:
            return {"key": key, "value": profile[key]}
        return {"profile": profile}

    def _update_profile(self, key, value):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        if not key:
            return {"error": "Не указан ключ"}
        self.memory_mgr.update_profile(key, value)
        return {"success": True, "key": key, "value": value}

    def _search_memory(self, query):
        if not self.memory_mgr:
            return {"error": "Менеджер памяти не инициализирован"}
        return self.memory_mgr.search_memory(query)

    def _get_weather(self, city):
        if not city:
            return {"error": "Не указан город"}
        cached = self.cache_mgr.get("weather", city)
        if cached:
            self.log(f"🌤️ Погода из кэша: {city}", "info")
            return cached
        try:
            geo_url = "https://geocoding-api.open-meteo.com/v1/search"
            geo_params = {"name": city, "count": 1, "language": "ru", "format": "json"}
            geo_resp = requests.get(geo_url, params=geo_params, timeout=10)
            geo_resp.raise_for_status()
            geo_data = geo_resp.json()
            results = geo_data.get("results", [])
            if not results:
                return {"error": f"Город '{city}' не найден"}
            location = results[0]
            lat, lon = location["latitude"], location["longitude"]
            resolved_name = location.get("name", city)
            country = location.get("country", "")
            weather_url = "https://api.open-meteo.com/v1/forecast"
            weather_params = {"latitude": lat, "longitude": lon,
                              "current_weather": True, "timezone": "auto"}
            weather_resp = requests.get(weather_url, params=weather_params, timeout=10)
            weather_resp.raise_for_status()
            weather_data = weather_resp.json()
            current = weather_data.get("current_weather", {})
            result = {
                "city": resolved_name, "country": country,
                "temperature": current.get("temperature", "?"),
                "windspeed": current.get("windspeed", "?"),
                "description": self._decode_weather_code(current.get("weathercode", 0)),
            }
            self.cache_mgr.set("weather", city, data=result)
            self.log(f"🌤️ Погода получена: {resolved_name}, {result['temperature']}°C", "info")
            return result
        except requests.exceptions.Timeout:
            return {"error": "Таймаут запроса к Open-Meteo"}
        except Exception as e:
            return {"error": f"Ошибка получения погоды: {e}"}

    def _decode_weather_code(self, code):
        codes = {
            0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность",
            3: "пасмурно", 45: "туман", 48: "туман с инеем",
            51: "лёгкая морось", 53: "умеренная морось", 55: "сильная морось",
            61: "небольшой дождь", 63: "умеренный дождь", 65: "сильный дождь",
            71: "небольшой снег", 73: "умеренный снег", 75: "сильный снег",
            80: "небольшой ливень", 81: "умеренный ливень", 82: "сильный ливень",
            95: "гроза", 96: "гроза с градом", 99: "гроза с сильным градом",
        }
        return codes.get(code, "неизвестно")

    def _get_currency_rate(self, currency):
        if not currency:
            return {"error": "Не указана валюта"}
        currency = currency.upper().strip()
        cached = self.cache_mgr.get("currency", currency)
        if cached:
            self.log(f"💱 Курс из кэша: {currency}", "info")
            return cached
        try:
            url = "http://www.cbr.ru/scripts/XML_daily.asp"
            resp = requests.get(url, timeout=10)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            date = root.get("Date", "неизвестно")
            for valute in root.findall("Valute"):
                char_code = valute.find("CharCode")
                if char_code is not None and char_code.text == currency:
                    name = valute.find("Name").text
                    nominal = float(valute.find("Nominal").text.replace(",", "."))
                    value = float(valute.find("Value").text.replace(",", "."))
                    rate = value / nominal
                    result = {"currency": currency, "name": name,
                              "rate": round(rate, 4), "nominal": nominal, "date": date}
                    self.cache_mgr.set("currency", currency, data=result)
                    self.log(f"💱 Курс получен: {currency} = {rate} руб.", "info")
                    return result
            return {"error": f"Валюта '{currency}' не найдена в списке ЦБ РФ"}
        except requests.exceptions.Timeout:
            return {"error": "Таймаут запроса к ЦБ РФ"}
        except Exception as e:
            return {"error": f"Ошибка получения курса: {e}"}

    def _wikipedia_search(self, query):
        if not query:
            return {"error": "Не указан запрос"}
        cached = self.cache_mgr.get("wiki", query)
        if cached:
            self.log(f"📚 Википедия из кэша: {query}", "info")
            return cached
        try:
            url = f"https://ru.wikipedia.org/api/rest_v1/page/summary/{requests.utils.quote(query)}"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return {"error": f"Статья '{query}' не найдена в Википедии"}
            resp.raise_for_status()
            data = resp.json()
            extract = data.get("extract", "")
            if not extract:
                return {"error": f"По запросу '{query}' нет краткого описания"}
            result = {
                "title": data.get("title", query),
                "description": data.get("description", ""),
                "extract": extract[:500],
                "url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
            }
            self.cache_mgr.set("wiki", query, data=result)
            self.log(f"📚 Википедия: {result['title']}", "info")
            return result
        except requests.exceptions.Timeout:
            return {"error": "Таймаут запроса к Википедии"}
        except Exception as e:
            return {"error": f"Ошибка поиска в Википедии: {e}"}

    def _web_search(self, query):
        if not query:
            return {"error": "Не указан запрос"}
        cached = self.cache_mgr.get("search", query)
        if cached:
            self.log(f"🔍 Поиск из кэша: {query}", "info")
            return cached
        try:
            from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                results = list(ddgs.text(query, region="ru-ru", max_results=5))
            if not results:
                return {"error": f"По запросу '{query}' ничего не найдено"}
            formatted = []
            for r in results[:3]:
                formatted.append({"title": r.get("title", ""),
                                  "snippet": r.get("body", ""),
                                  "url": r.get("href", "")})
            result = {"query": query, "results": formatted, "total": len(results)}
            self.cache_mgr.set("search", query, data=result)
            self.log(f"🔍 Поиск: найдено {len(results)} результатов", "info")
            return result
        except ImportError:
            return {"error": "Библиотека duckduckgo-search не установлена"}
        except Exception as e:
            return {"error": f"Ошибка поиска: {e}"}
        # ============================================================
# МЕНЕДЖЕР САМООБУЧЕНИЯ
# ============================================================
class LearningManager:
    def __init__(self, unknown_file=UNKNOWN_FILE, threshold=LEARNING_THRESHOLD):
        self.unknown_file = str(unknown_file)
        self.threshold = threshold

    def _normalize_phrase(self, phrase):
        phrase = phrase.lower().strip()
        phrase = phrase.rstrip(".,!?;:—-")
        phrase = re.sub(r'\s+', ' ', phrase)
        return phrase

    def get_frequent_phrases(self):
        if not os.path.exists(self.unknown_file):
            return []
        try:
            with open(self.unknown_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return []
        groups = {}
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            text = entry.get("text", "")
            if not text:
                continue
            normalized = self._normalize_phrase(text)
            if not normalized:
                continue
            if normalized not in groups:
                groups[normalized] = {"count": 0, "last_timestamp": entry.get("timestamp", ""),
                                      "variants": set()}
            groups[normalized]["count"] += 1
            groups[normalized]["variants"].add(text)
            ts = entry.get("timestamp", "")
            if ts > groups[normalized]["last_timestamp"]:
                groups[normalized]["last_timestamp"] = ts
        frequent = []
        for phrase, data in groups.items():
            if data["count"] >= self.threshold:
                frequent.append((phrase, data["count"], data["last_timestamp"], data["variants"]))
        frequent.sort(key=lambda x: x[1], reverse=True)
        return frequent

    def clear_phrase(self, phrase):
        if not os.path.exists(self.unknown_file):
            return
        try:
            with open(self.unknown_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return
        normalized = self._normalize_phrase(phrase)
        filtered = [e for e in raw if not (
            isinstance(e, dict) and self._normalize_phrase(e.get("text", "")) == normalized)]
        with open(self.unknown_file, "w", encoding="utf-8") as f:
            json.dump(filtered, f, ensure_ascii=False, indent=4)

    def clear_all(self):
        if os.path.exists(self.unknown_file):
            with open(self.unknown_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=4)

    def get_stats(self):
        if not os.path.exists(self.unknown_file):
            return {"total": 0, "unique": 0, "frequent": 0}
        try:
            with open(self.unknown_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return {"total": 0, "unique": 0, "frequent": 0}
        total = len(raw)
        unique_phrases = set()
        for entry in raw:
            if isinstance(entry, dict) and entry.get("text", ""):
                unique_phrases.add(self._normalize_phrase(entry["text"]))
        frequent = len(self.get_frequent_phrases())
        return {"total": total, "unique": len(unique_phrases), "frequent": frequent}


# ============================================================
# МЕНЕДЖЕР НАСТРОЕК
# ============================================================
class SettingsManager:
    def __init__(self, settings_file=SETTINGS_FILE):
        self.settings_file = str(settings_file)
        self.settings = {
            "autostart": False, "start_minimized": False, "close_to_tray": True,
            "theme": "dark",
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
        startup_folder = os.path.join(
            os.getenv("APPDATA"), r"Microsoft\Windows\Start Menu\Programs\Startup")
        link_path = os.path.join(startup_folder, "VoiceControlHome.lnk")
        try:
            if enabled:
                if getattr(sys, "frozen", False):
                    target = sys.executable
                    args = ""
                else:
                    target = sys.executable
                    args = str(BASE_DIR / "main.py")
                script = (
                    f'$ws = New-Object -ComObject WScript.Shell; '
                    f'$s = $ws.CreateShortcut("{link_path}"); '
                    f'$s.TargetPath = "{target}"; '
                    f'$s.Arguments = "{args}"; '
                    f'$s.WorkingDirectory = "{BASE_DIR}"; '
                    f'$s.Save()')
                subprocess.run(["powershell", "-Command", script], capture_output=True)
            else:
                if os.path.exists(link_path):
                    os.remove(link_path)
        except Exception as e:
            print(f"Ошибка настройки автозапуска: {e}")


# ============================================================
# TTS МЕНЕДЖЕР (Silero)
# ============================================================
class TTSManager(threading.Thread):
    AVAILABLE_VOICES = {
        "kseniya": "Ксения (женский, чёткий)", "baya": "Бая (женский, тёплый)",
        "xenia": "Ксения-2 (женский, спокойный)", "aidar": "Айдар (мужской)",
        "eugene": "Евгений (мужской, низкий)", "random": "🎲 Случайный голос",
    }
    SAMPLE_RATE = 48000

    ENGINES = ("silero", "piper", "xtts")
    XTTS_MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"

    def __init__(self, initial_voice="kseniya", engine="silero", piper_model="",
                 xtts_speaker=""):
        super().__init__()
        self.q = queue.Queue()
        self.daemon = True
        self._model = None
        self._piper_voice = None
        self._xtts = None
        self._xtts_speaker_path = None
        self._current_voice = initial_voice
        self._engine = engine if engine in self.ENGINES else "silero"
        self._piper_model = piper_model or ""
        self._xtts_speaker = xtts_speaker or ""
        self._started_event = threading.Event()
        self._finished_event = threading.Event()
        self.start()

    def _is_loaded(self):
        return self._model is not None or self._piper_voice is not None or self._xtts is not None

    def set_engine(self, engine, piper_model=None, xtts_speaker=None):
        """Переключить TTS-движок (silero|piper|xtts). Загрузка — лениво, в потоке озвучки."""
        if engine not in self.ENGINES:
            return False
        if piper_model is not None:
            self._piper_model = piper_model or ""
        if xtts_speaker is not None:
            self._xtts_speaker = xtts_speaker or ""
        if engine == self._engine and self._is_loaded():
            return True
        self._engine = engine
        self._model = None
        self._piper_voice = None
        self._xtts = None
        self._xtts_speaker_path = None
        print(f"TTS-движок переключён на {engine} (загрузится при следующей фразе)")
        return True

    def get_engine(self):
        return self._engine

    def _resolve_piper_model(self):
        candidates = []
        if self._piper_model:
            raw = str(self._piper_model).strip()
            p = Path(os.path.expandvars(os.path.expanduser(raw)))
            if not p.is_absolute():
                p = BASE_DIR / p
            candidates.append(p)
        piper_dir = BASE_DIR / "piper"
        if piper_dir.is_dir():
            candidates.extend(sorted(piper_dir.glob("*.onnx")))
        for p in candidates:
            if p.is_file():
                return p
        return None

    def _load_piper(self):
        try:
            try:
                from piper_tts import PiperVoice
            except ImportError:
                from piper import PiperVoice  # имя до версии 2.0
        except ImportError:
            print("Piper не найден. Установка: pip install piper-tts")
            return False
        model_path = self._resolve_piper_model()
        if model_path is None:
            print("Не найден голос Piper (.onnx). Положите голос в папку piper/ рядом с main.py "
                  "или укажите путь в настройках (tts_piper_model).")
            return False
        config_path = Path(str(model_path) + ".json")
        if not config_path.is_file():
            alt = model_path.with_suffix(".onnx.json")
            config_path = alt if alt.is_file() else config_path
        try:
            print(f"Загружаю Piper: {model_path.name}...")
            try:
                self._piper_voice = PiperVoice.load(
                    str(model_path),
                    config_path=str(config_path) if config_path.is_file() else None)
            except TypeError:
                self._piper_voice = PiperVoice.load(str(model_path))
            print(f"Piper загружен (голос: {model_path.stem})")
            return True
        except Exception as e:
            print(f"Ошибка загрузки Piper: {e}")
            self._piper_voice = None
            return False

    def _synth_piper_chunk(self, text):
        """Синтез одного куска Piper в (float32 np.ndarray, sample_rate).

        Поддерживает оба API: новый piper-tts/piper_tts (synthesize(text)
        возвращает чанки с audio_float_array) и старый (synthesize(text, wav)).
        """
        voice = self._piper_voice
        # Новый API
        try:
            result = voice.synthesize(text)
        except TypeError:
            result = None
        if result is not None:
            parts = []
            sample_rate = voice.config.sample_rate
            for chunk in result:
                arr = getattr(chunk, "audio_float_array", None)
                if arr is None:
                    arr = getattr(chunk, "audio", None)
                if arr is not None:
                    parts.append(np.asarray(arr, dtype=np.float32).flatten())
                    sample_rate = getattr(chunk, "sample_rate", sample_rate) or sample_rate
            if parts:
                return np.concatenate(parts), sample_rate
        # Старый API: запись в wav
        import io
        import wave as wavemod
        buf = io.BytesIO()
        with wavemod.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(voice.config.sample_rate)
            voice.synthesize(text, wf)
        buf.seek(0)
        with wavemod.open(buf, "rb") as rf:
            frames = rf.readframes(rf.getnframes())
            sample_rate = rf.getframerate()
        audio_np = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        return audio_np, sample_rate

    def _resolve_xtts_speaker(self):
        """Путь к образцу голоса для клонирования XTTS."""
        candidates = []
        if self._xtts_speaker:
            p = Path(os.path.expandvars(os.path.expanduser(str(self._xtts_speaker).strip())))
            if not p.is_absolute():
                p = BASE_DIR / p
            candidates.append(p)
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        candidates.append(Path(appdata) / "VoiceControlHome" / "tts_voices" / "default.wav")
        candidates.append(BASE_DIR / "voice_sample.wav")
        for p in candidates:
            if p.is_file():
                return p
        return None

    def _load_xtts(self):
        """Загрузить XTTS-v2 (Coqui). Модель (~2 ГБ) скачивается при первом запуске.
        GPU (CUDA) сильно ускоряет синтез; на CPU работает, но заметно медленнее."""
        try:
            from TTS.api import TTS as CoquiTTS
        except Exception as e:
            print(f"Пакет Coqui TTS не найден (pip install coqui-tts): {e}")
            return False
        speaker = self._resolve_xtts_speaker()
        if speaker is None:
            print("Не найден образец голоса для XTTS (.wav, 3-10 сек чистой речи). "
                  "Укажите файл в Настройках -> Голос или положите в "
                  "%APPDATA%/VoiceControlHome/tts_voices/default.wav")
            return False
        try:
            device = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"Загружаю XTTS ({device})... первый запуск качает модель (~2 ГБ)")
            model = CoquiTTS(self.XTTS_MODEL)
            try:
                model = model.to(device)
            except Exception:
                pass
            self._xtts = model
            self._xtts_speaker_path = str(speaker)
            self._patch_xtts_audio_loader()
            print(f"XTTS загружен, образец голоса: {speaker.name}")
            return True
        except Exception as e:
            print(f"Ошибка загрузки XTTS: {e}")
            self._xtts = None
            return False

    @staticmethod
    def _patch_xtts_audio_loader():
        """Замена загрузки образца в XTTS: torchaudio.load в новых версиях
        требует FFmpeg shared (torchcodec), которого может не быть.
        Читаем образец через soundfile + librosa-resample — без FFmpeg."""
        try:
            import librosa
            import soundfile as sf
            import torch as _torch
            import TTS.tts.models.xtts as xtts_mod

            def _load_audio(audiopath, sampling_rate):
                audio, sr = sf.read(str(audiopath), dtype="float32")
                audio = np.asarray(audio, dtype=np.float32)
                if audio.ndim > 1:
                    audio = audio.mean(axis=1)
                if sr != sampling_rate:
                    audio = librosa.resample(audio, orig_sr=sr, target_sr=sampling_rate)
                tensor = _torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
                tensor.clip_(-1, 1)
                return tensor

            xtts_mod.load_audio = _load_audio
            return True
        except Exception as e:
            print(f"Не удалось подменить загрузку аудио XTTS (работаем через torchaudio): {e}")
            return False

    def _synth_xtts_chunk(self, text):
        """Синтез одного куска XTTS с клонированием голоса образца."""
        wav = self._xtts.tts(text=text, speaker_wav=self._xtts_speaker_path, language="ru")
        audio_np = np.asarray(wav, dtype=np.float32).flatten()
        sample_rate = 24000
        try:
            sample_rate = int(self._xtts.synthesizer.output_sample_rate)
        except Exception:
            pass
        return audio_np, sample_rate

    def _load_model(self):
        """Загрузить активный движок с откатом по цепочке xtts -> piper -> silero."""
        chains = {"xtts": ("xtts", "piper", "silero"),
                  "piper": ("piper", "silero"),
                  "silero": ("silero",)}
        for engine in chains.get(self._engine, ("silero",)):
            if engine == "xtts":
                ok = self._load_xtts()
            elif engine == "piper":
                ok = self._load_piper()
            else:
                ok = self._load_silero()
            if ok:
                self._engine = engine
                return True
            print(f"TTS-движок {engine} недоступен, пробую следующий...")
        return False

    def _load_silero(self):
        if self._model is not None:
            return True
        try:
            import torch
            print("⏳ Загружаю модель Silero TTS (первый раз 1-2 минуты)...")
            model, _ = torch.hub.load(
                repo_or_dir="snakers4/silero-models", model="silero_tts",
                language="ru", speaker="v3_1_ru", trust_repo=True)
            self._model = model
            print(f"✅ Silero TTS загружен. Активный голос: {self._current_voice}")
            return True
        except Exception as e:
            print(f"❌ Ошибка загрузки Silero: {e}")
            return False

    def set_voice(self, voice_name):
        if voice_name in self.AVAILABLE_VOICES:
            self._current_voice = voice_name
            return True
        return False

    def get_current_voice(self):
        return self._current_voice

    def run(self):
        self._load_model()
        while True:
            try:
                text = self.q.get(timeout=1.0)
            except queue.Empty:
                continue
            if text is None:
                break
            if not self._is_loaded():
                if not self._load_model():
                    continue
            try:
                self._started_event.clear()
                self._finished_event.clear()
                voice = self._current_voice
                if voice == "random":
                    voices = [v for v in self.AVAILABLE_VOICES if v != "random"]
                    voice = random.choice(voices)
                text = normalize_for_tts(text)
                chunks = _split_text_for_tts(text, max_len=900)
                self._started_event.set()
                print(f"🔊 TTS НАЧИНАЕТ ГОВОРИТЬ ({len(chunks)} частей, движок {self._engine})")
                for chunk in chunks:
                    if self._engine == "xtts" and self._xtts is not None:
                        audio_np, sample_rate = self._synth_xtts_chunk(chunk)
                    elif self._engine == "piper" and self._piper_voice is not None:
                        audio_np, sample_rate = self._synth_piper_chunk(chunk)
                    else:
                        audio_tensor = self._model.apply_tts(
                            text=chunk, speaker=voice, sample_rate=self.SAMPLE_RATE)
                        audio_np = audio_tensor.numpy().astype(np.float32)
                        sample_rate = self.SAMPLE_RATE
                    sd.play(audio_np, sample_rate, blocking=True)
                    time.sleep(0.5)
                time.sleep(1.0)
                self._finished_event.set()
                print(f"🔊 TTS ЗАКОНЧИЛА ГОВОРИТЬ")
            except Exception as e:
                print(f"❌ TTS ошибка: {e}")
                self._started_event.set()
                self._finished_event.set()

    def say(self, text):
        if text is not None:
            self._started_event.clear()
            self._finished_event.clear()
        self.q.put(text)

    def wait_until_done(self, timeout=180):
        started = self._started_event.wait(timeout=10.0)
        if not started:
            print("⚠️ TTS не начала говорить за 10 секунд, продолжаем")
            return
        finished = self._finished_event.wait(timeout=timeout)
        if not finished:
            print("⚠️ TTS не закончила говорить вовремя")
        time.sleep(3.0)


# ============================================================
# ГОЛОСОВОЙ ДВИЖОК (Vosk + VAD)
# ============================================================
class VoiceEngine(threading.Thread):
    def __init__(self, model_path, callback, log_callback=None, tts_manager=None):
        super().__init__()
        self.model_path = model_path
        self.callback = callback
        self.log = log_callback or (lambda m, l="info": print(m))
        self.running = False
        self.paused = False
        self.model = None
        self.recognizer = None
        self.daemon = True
        self.tts_manager = tts_manager
        self.vad = None
        self.audio_queue = queue.Queue(maxsize=100)
        self._hangover = 0

    def run(self):
        try:
            self.model = Model(self.model_path)
            self.recognizer = KaldiRecognizer(self.model, SAMPLE_RATE)
            self.vad = VADFilter(threshold=0.45, sample_rate=SAMPLE_RATE)
            self.running = True
            self.log("🎙️ Голосовой движок запущен (с VAD)", "success")
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                blocksize=1024,
                callback=self._audio_callback)
            with stream:
                self._process_loop()
        except Exception as e:
            self.log(f"❌ Ошибка голосового движка: {e}", "error")

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            print(status)
        if self.paused:
            return
        try:
            self.audio_queue.put_nowait(indata.copy())
        except queue.Full:
            pass

    def _process_loop(self):
        while self.running:
            try:
                data = self.audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            tts_speaking = False
            if self.tts_manager:
                started = self.tts_manager._started_event.is_set()
                finished = self.tts_manager._finished_event.is_set()
                tts_speaking = started and not finished
            if self.tts_manager and self.tts_manager._started_event.is_set():
                if self.vad.threshold != 0.70:
                    self.vad.set_threshold(0.70)
            else:
                if self.vad.threshold != 0.45:
                    self.vad.set_threshold(0.45)
            speech = self.vad.process(data[:, 0])
            if speech:
                self._hangover = 6
            elif self._hangover > 0:
                self._hangover -= 1
                speech = True
            if speech:
                if self.recognizer.AcceptWaveform(data.tobytes()):
                    result = json.loads(self.recognizer.Result())
                    text = result.get("text", "").strip()
                    if text:
                        self.callback(text)

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False
        if self.vad:
            self.vad.reset()
        self._hangover = 0

    def stop(self):
        self.running = False


# ============================================================
# РАЗДЕЛИТЕЛЬ МЕЖДУ ПАНЕЛЯМИ
# ============================================================
class ResizableSplitter(ctk.CTkFrame):
    def __init__(self, parent, left_panel, right_panel, **kwargs):
        super().__init__(parent, width=6, fg_color="#2a2a3e", **kwargs)
        self.left_panel = left_panel
        self.right_panel = right_panel
        self._dragging = False
        self.bind("<Enter>", lambda e: self.configure(cursor="sb_h_double_arrow"))
        self.bind("<Leave>", lambda e: self.configure(cursor=""))
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double_click)

    def _on_press(self, event):
        self._dragging = True
        self.configure(fg_color="#4A9EFF")

    def _on_drag(self, event):
        if not self._dragging:
            return
        new_width = event.x_root - self.winfo_toplevel().winfo_rootx()
        min_w, max_w = 200, self.winfo_toplevel().winfo_width() - 200
        new_width = max(min_w, min(new_width, max_w))
        self.left_panel.configure(width=new_width)

    def _on_release(self, event):
        self._dragging = False
        self.configure(fg_color="#2a2a3e")

    def _on_double_click(self, event):
        self.left_panel.configure(width=400)


# ============================================================
# МЕНЕДЖЕР КОМАНД
# ============================================================
class CommandManager:
    def __init__(self, log_callback=None, tts=None, var_manager=None, face_manager=None,
                 voice_bio=None, app=None, settings_manager=None, llm_mgr=None,
                 tool_mgr=None, memory_mgr=None):
        self.log = log_callback or (lambda m, l="info": print(m))
        self.tts = tts
        self.var_manager = var_manager
        self.face_manager = face_manager
        self.voice_bio = voice_bio
        self.app = app
        self.settings_manager = settings_manager
        self.llm_mgr = llm_mgr
        self.tool_mgr = tool_mgr
        self.memory_mgr = memory_mgr
        self.commands = []
        self._pause_depth = 0
        self._dialog_active = False
        self._dialog_timer = None
        self._dialog_timeout = int(self.settings_manager.get("dialog_timeout", 30))
        self._security_mode = False
        self._last_spoken_text = ""
        self.load_commands()

    def load_commands(self):
        if os.path.exists(COMMANDS_FILE):
            try:
                with open(COMMANDS_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                normalized = []
                for item in raw:
                    if isinstance(item, dict):
                        normalized.append(item)
                    elif isinstance(item, str):
                        normalized.append({"name": item, "triggers": [item],
                                           "action": "text", "text": ""})
                self.commands = normalized
            except Exception:
                self.commands = []

    def save_commands(self):
        with open(COMMANDS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.commands, f, ensure_ascii=False, indent=4)

    def add_command(self, cmd):
        self.commands.append(cmd)
        self.save_commands()

    def update_command(self, index, cmd):
        if 0 <= index < len(self.commands):
            self.commands[index] = cmd
            self.save_commands()
            return True
        return False

    def delete_command(self, index):
        if 0 <= index < len(self.commands):
            self.commands.pop(index)
            self.save_commands()
            return True
        return False

    def _log_unknown_phrase(self, phrase):
        try:
            phrases = []
            if os.path.exists(UNKNOWN_FILE):
                with open(UNKNOWN_FILE, "r", encoding="utf-8") as f:
                    phrases = json.load(f)
            phrases.append({"text": phrase,
                            "timestamp": datetime.datetime.now().isoformat()})
            phrases = phrases[-500:]
            with open(UNKNOWN_FILE, "w", encoding="utf-8") as f:
                json.dump(phrases, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"Ошибка логирования фразы: {e}")

    def _get_all_name_variants(self):
        name = self.settings_manager.get("assistant_name", ASSISTANT_NAME)
        variants = [name]
        custom_variants = self.settings_manager.get("name_variants", "")
        if custom_variants:
            for v in custom_variants.split(","):
                v = v.strip()
                if v:
                    variants.append(v)
        return variants

    def pause_listening(self):
        if self.app and self.app.engine:
            self.app.engine.pause()
            self._pause_depth += 1
            self.log("🔇 Микрофон на паузе", "info")

    def resume_listening(self):
        if self._pause_depth > 0:
            self._pause_depth -= 1
            if self._pause_depth == 0 and self.app and self.app.engine:
                self.app.engine.resume()
                self.log("🎙️ Микрофон активен", "info")

    def say_and_wait(self, text, wait_seconds=3):
        if not text:
            return
        self._last_spoken_text = text.lower().strip()[:200]
        self.pause_listening()
        try:
            if self.tts:
                self.tts.say(text)
                self.tts.wait_until_done(timeout=180)
        finally:
            time.sleep(2.0)
            self.resume_listening()

    def _start_dialog_mode(self):
        if not self.settings_manager.get("dialog_mode_enabled", True):
            return
        self._dialog_active = True
        self._dialog_timeout = int(self.settings_manager.get("dialog_timeout", 30))
        self.log(f"💬 Режим диалога активен ({self._dialog_timeout} сек)", "info")
        self._reset_dialog_timer()

    def _reset_dialog_timer(self):
        if self._dialog_timer:
            self._dialog_timer.cancel()
        def _expire():
            if self._dialog_active:
                self._dialog_active = False
                self.log("💬 Режим диалога завершён (таймаут)", "info")
        self._dialog_timer = threading.Timer(self._dialog_timeout, _expire)
        self._dialog_timer.daemon = True
        self._dialog_timer.start()

    def _is_dialog_mode(self):
        return self._dialog_active

    def _stop_dialog_mode(self):
        self._dialog_active = False
        if self._dialog_timer:
            self._dialog_timer.cancel()

    def _lock_computer(self):
        import ctypes
        self.log("🔒 Блокирую компьютер...", "warning")
        try:
            ctypes.windll.user32.LockWorkStation()
        except Exception as e:
            self.log(f"❌ Ошибка блокировки: {e}", "error")
            self.say_and_wait("Не удалось заблокировать компьютер.", wait_seconds=2)

    def _enable_security_mode(self):
        self._security_mode = True
        self.log("🛡️ Режим охраны активирован", "warning")
        self.say_and_wait("Режим охраны активирован. Для выполнения команд подтверди личность.",
                          wait_seconds=3)

    def _disable_security_mode(self):
        self._security_mode = False
        self.log("🛡️ Режим охраны деактивирован", "info")
        self.say_and_wait("Личность подтверждена. Режим охраны отключён.", wait_seconds=2)

    def process(self, text):
        text_lower = text.lower().strip()
        self.log(f"👂 Услышано: '{text}'", "info")
        if self._last_spoken_text and len(text) > 30:
            heard = text.lower().strip()
            if heard[:80] in self._last_spoken_text or self._last_spoken_text[:80] in heard:
                self.log("🔇 Эхо (повтор своей речи), игнорирую", "info")
                return
        name_variants = self._get_all_name_variants()
        found_name = None
        matched_variant = None
        for name in name_variants:
            found, variant = _fuzzy_contains(text_lower, name)
            if found:
                found_name = name
                matched_variant = variant
                break
        if not found_name:
            if self._is_dialog_mode():
                self.log(f"👂 (диалог) Услышано: '{text}'", "info")
                command_text = text_lower.strip(" ,.!?:;-")
                self._reset_dialog_timer()
            else:
                self.log("⚠️ Имя ассистента не обнаружено, игнорирую", "info")
                self._log_unknown_phrase(text)
                return
        else:
            self.log(f"✅ Обнаружено имя '{found_name}' (вариант: '{matched_variant}')", "info")
            self._start_dialog_mode()
            command_text = text_lower
            if matched_variant:
                command_text = command_text.replace(matched_variant, "", 1)
            for name in name_variants:
                command_text = command_text.replace(name.lower(), "", 1)
            command_text = command_text.strip(" ,.!?:;-")

        if command_text in ("стоп", "остановись", "хватит", "молчи", "тихо",
                            "замолчи", "отключись", "всё", "пока"):
            self.log("⏸️ Остановка распознавания", "warning")
            self._stop_dialog_mode()
            self.say_and_wait("Хорошо, замолкаю.", wait_seconds=2)
            if self.app:
                self.app.stop_listening()
            return

        if not command_text or command_text in ("да", "тут", "здесь", "я здесь",
                                                "слушаю", "внимание"):
            self.log(f"👋 Отклик на имя '{found_name}'", "info")
            self.say_and_wait("Да?", wait_seconds=1)
            return

        if command_text in ("заблокируй компьютер", "заблокируй пк", "заблокируй систему",
                            "заблокируй комп", "заблокируй винду"):
            self.log("🔒 Блокировка компьютера", "warning")
            self.say_and_wait("Блокирую компьютер.", wait_seconds=2)
            threading.Thread(target=self._lock_computer, daemon=True).start()
            return

        if command_text in ("заблокируйся", "включи охрану", "режим охраны", "включи режим охраны"):
            self._enable_security_mode()
            return

        if command_text in ("разблокируйся", "выключи охрану", "отключи охрану",
                            "сними охрану", "выход из охраны"):
            if self.voice_bio and self.voice_bio.is_enrolled():
                self.log("🔐 Проверка личности...", "warning")
                self.say_and_wait("Подтверди личность.", wait_seconds=2)
                if self.app and self.app.engine:
                    ok, info = self.voice_bio.verify_with_challenge(
                        self.app.engine.model, seconds=8)
                    if ok:
                        self._disable_security_mode()
                    else:
                        self.log("❌ Личность не подтверждена", "error")
                        self.say_and_wait("Личность не подтверждена. Охрана активна.",
                                          wait_seconds=3)
            else:
                self.say_and_wait("Голос не зарегистрирован.", wait_seconds=2)
            return

        if command_text in ("какой режим", "статус охраны", "охрана включена"):
            if self._security_mode:
                self.say_and_wait("Режим охраны активен.", wait_seconds=2)
            else:
                self.say_and_wait("Охрана отключена.", wait_seconds=2)
            return

        if self.memory_mgr:
            if command_text.startswith("запомни") or command_text.startswith("запиши"):
                self._handle_memory_command(command_text)
                return
            elif command_text.startswith("что ты помнишь") or command_text.startswith("что ты знаешь"):
                self._handle_memory_query(command_text)
                return
            elif command_text.startswith("забудь") or command_text.startswith("удали из памяти"):
                self._handle_memory_delete(command_text)
                return

        for cmd in self.commands:
            if not isinstance(cmd, dict):
                continue
            triggers = cmd.get("triggers", [])
            for trigger in triggers:
                if trigger.lower() in command_text:
                    self._execute_command(cmd)
                    return

        if self.settings_manager.get("llm_enabled", False) and self.llm_mgr:
            self.log("🧠 Триггеры не сработали, отправляю в агента...", "info")
            self.say_and_wait("Секунду, думаю...", wait_seconds=2)
            threading.Thread(target=self._try_agent_interpretation,
                             args=(command_text,), daemon=True).start()
            return

        self.log(f"⚠️ Команда не найдена для: '{command_text}'", "warning")
        self._log_unknown_phrase(command_text)
        self.say_and_wait("Не поняла команду.", wait_seconds=2)

    def _handle_memory_command(self, text):
        parts = text.split(":", 1) if ":" in text else text.split("—", 1)
        if len(parts) == 2:
            key = parts[0].replace("запомни", "").replace("запиши", "").strip()
            value = parts[1].strip()
        else:
            key = text.replace("запомни", "").replace("запиши", "").strip()
            value = key
        if key and value:
            self.memory_mgr.add_fact(key, value, source="voice")
            self.say_and_wait(f"Запомнила: {key} — {value}", wait_seconds=3)
        else:
            self.say_and_wait("Что именно запомнить?", wait_seconds=2)

    def _handle_memory_query(self, text):
        query = text.replace("что ты помнишь", "").replace("что ты знаешь", "").strip()
        if not query:
            query = "всё"
        results = self.memory_mgr.search_memory(query)
        facts = results.get("facts", [])
        profile_facts = results.get("profile", [])
        if facts or profile_facts:
            response = "Вот что я помню: "
            for fact in facts[:3]:
                response += f"{fact.get('question', '')} — {fact.get('answer', '')}. "
            for fact in profile_facts[:2]:
                response += f"{fact}. "
            self.say_and_wait(response, wait_seconds=5)
        else:
            self.say_and_wait("Ничего не помню по этому запросу.", wait_seconds=2)

    def _handle_memory_delete(self, text):
        query = text.replace("забудь", "").replace("удали из памяти", "").strip()
        if not query:
            self.say_and_wait("Что именно забыть?", wait_seconds=2)
            return
        facts = self.memory_mgr.get_facts(query)
        if facts:
            fact = facts[0]
            self.memory_mgr.delete_fact(fact["id"])
            self.say_and_wait(f"Забыла: {fact.get('question', '')}", wait_seconds=3)
        else:
            self.say_and_wait("Не нашла такого факта в памяти.", wait_seconds=2)

    def _try_agent_interpretation(self, phrase):
        self.pause_listening()
        try:
            result = self.llm_mgr.agent_query(
                phrase,
                tools_schema=self.tool_mgr.get_tools_schema(),
                tool_executor=self.tool_mgr.execute_tool,
            )
            if result is None:
                self.log("❌ Агент не вернул результат", "error")
                self._log_unknown_phrase(phrase)
                self.say_and_wait("Не удалось обработать.", wait_seconds=2)
                return
            if result.get("type") == "text_response":
                response_text = result.get("text", "")
                self.log(f"🧠 Агент ответил: {response_text}", "info")
                self.say_and_wait(response_text, wait_seconds=5)
                return
            if result.get("type") == "tool_calls":
                tool_results = result.get("tool_results", [])
                final_response = result.get("final_response", "")
                self.log(f"🧠 Агент вызвал {len(tool_results)} инструментов", "info")
                for tool_result in tool_results:
                    if tool_result.get("result") and isinstance(tool_result["result"], dict):
                        if tool_result["result"].get("action"):
                            self._execute_tool_action(tool_result["result"])
                if final_response:
                    self.say_and_wait(final_response, wait_seconds=5)
                else:
                    self.say_and_wait("Готово.", wait_seconds=1)
                return
            self.log(f"⚠️ Агент не понял: {phrase}", "warning")
            self._log_unknown_phrase(phrase)
            self.say_and_wait("Не поняла, что ты хочешь.", wait_seconds=2)
        finally:
            time.sleep(2.0)
            self.resume_listening()

    def _execute_tool_action(self, tool_result):
        action = tool_result.get("action")
        param = tool_result.get("param", "")
        if not action:
            return
        cmd = {"name": f"Агент: {action}", "triggers": [], "action": action}
        if action == "text":
            cmd["text"] = param
        elif action == "hotkey":
            cmd["keys"] = param
        elif action == "program":
            cmd["path"] = param
        elif action in ("window_close", "window_focus"):
            cmd["title"] = param
        self._execute_command(cmd)

    def _execute_command(self, cmd):
        if self._security_mode:
            self.log("🛡️ Режим охраны: команда заблокирована", "warning")
            self.say_and_wait("Сначала подтверди личность.", wait_seconds=2)
            return
        action = cmd.get("action", "text")
        require_face = cmd.get("require_face", False)
        require_voice = cmd.get("require_voice", False)
        if require_face and self.face_manager:
            self.log("🔐 Требуется распознавание лица...", "warning")
            recognized, conf = self.face_manager.recognize_owner(timeout=8)
            if not recognized:
                self.log("❌ Лицо не распознано. Команда отменена.", "error")
                self.say_and_wait("Лицо не распознано. Команда отменена.", wait_seconds=3)
                return
            self.log(f"✅ Лицо распознано (уверенность {conf:.2%})", "success")
        if require_voice and self.voice_bio:
            self.log("🔐 Требуется подтверждение голосом...", "warning")
            if self.app and self.app.engine:
                ok, info = self.voice_bio.verify_with_challenge(
                    self.app.engine.model, seconds=8)
                if not ok:
                    self.log("❌ Голосовая проверка не пройдена.", "error")
                    self.say_and_wait("Голосовая проверка не пройдена.", wait_seconds=3)
                    return
                self.log(f"✅ Голос подтверждён ({info.get('score')})", "success")
        self.log(f"▶️ Выполняю: {cmd.get('name', 'команда')}", "success")
        try:
            if action == "text":
                pyperclip.copy(cmd.get("text", ""))
                pyautogui.hotkey("ctrl", "v")
            elif action == "hotkey":
                keys = cmd.get("keys", "").split("+")
                pyautogui.hotkey(*[k.strip() for k in keys])
            elif action == "program":
                path = cmd.get("path", "")
                if path:
                    subprocess.Popen(path, shell=True)
            elif action == "window_close":
                from managers import WindowManager
                WindowManager.close_window(cmd.get("title", ""))
            elif action == "window_focus":
                from managers import WindowManager
                WindowManager.focus_window(cmd.get("title", ""))
            elif action == "variable_set":
                self.var_manager.set(cmd.get("variable", ""), cmd.get("value", ""))
            elif action == "variable_increment":
                self.var_manager.increment(cmd.get("variable", ""), 1)
        except Exception as e:
            self.log(f"❌ Ошибка выполнения: {e}", "error")


# ============================================================
# МЕНЕДЖЕР ТРЕЯ
# ============================================================
class TrayManager:
    def __init__(self, app):
        self.app = app
        self.tray_icon = None
        self.running = False

    def start(self):
        try:
            if ICON_PATH.exists():
                image = Image.open(str(ICON_PATH))
            else:
                image = Image.new("RGB", (64, 64), color=(74, 158, 255))
                dc = ImageDraw.Draw(image)
                dc.text((10, 20), "VCH", fill=(255, 255, 255))
            menu = pystray.Menu(
                pystray.MenuItem("🏠 VoiceControl Home", self._show_app, default=True),
                pystray.MenuItem("▶️ Запустить распознавание", self._start_listening),
                pystray.MenuItem("⏸️ Остановить распознавание", self._stop_listening),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("📝 Команды", self._open_commands),
                pystray.MenuItem("🧠 Обучение", self._open_learning),
                pystray.MenuItem("⚙️ Настройки", self._open_settings),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("❌ Выход", self._quit),
            )
            self.tray_icon = pystray.Icon("VoiceControlHome", image, "VoiceControl Home", menu)
            self.running = True
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        except Exception as e:
            print(f"⚠️ Трей недоступен: {e}")

    def _show_app(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.deiconify)
            self.app.after(0, self.app.lift)
            self.app.after(0, self.app.focus_force)

    def _start_listening(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.start_listening)

    def _stop_listening(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.stop_listening)

    def _open_commands(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.open_commands)

    def _open_learning(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.open_learning)

    def _open_settings(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.open_settings)

    def _quit(self, icon=None, item=None):
        if self.app:
            self.app.after(0, self.app.quit_app)

    def stop(self):
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.running = False


# ============================================================
# МЕНЕДЖЕР НЕЙРОСЕТИ (Универсальный OpenAI-совместимый клиент)
# ============================================================
class LLMManager:
    SYSTEM_PROMPT = (
        "Ты — Синтетика, голосовой ассистент. Отвечай на русском языке. "
        "Стиль: по делу, но дружелюбно. Не выдумывай факты — если не знаешь, так и скажи.\n\n"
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
        # ============================================================
# ГЛАВНОЕ ПРИЛОЖЕНИЕ
# ============================================================
class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Скрываем консоль только в собранной версии
        if getattr(sys, "frozen", False):
            try:
                kernel32 = ctypes.windll.kernel32
                user32 = ctypes.windll.user32
                console_window = kernel32.GetConsoleWindow()
                if console_window:
                    user32.ShowWindow(console_window, 0)
            except Exception:
                pass

        self.title(f"VoiceControl Home v{APP_VERSION}")
        self.geometry("980x640")
        self.minsize(880, 540)
        self.configure(fg_color=UI_BG)
        if ICON_PATH.exists():
            try:
                self.iconbitmap(str(ICON_PATH))
            except Exception:
                pass

        self.settings_manager = SettingsManager()
        self._apply_theme(self.settings_manager.get("theme", "dark"))
        self.tts_enabled = True
        self.tts = TTSManager(initial_voice=self.settings_manager.get("tts_voice", "kseniya"),
                              engine=self.settings_manager.get("tts_engine", "silero"),
                              piper_model=self.settings_manager.get("tts_piper_model", ""),
                              xtts_speaker=self.settings_manager.get("tts_xtts_speaker", ""))
        self.var_manager = VariableManager()
        self.face_manager = FaceRecognitionManager(app=self, log_callback=self.log)
        self.voice_bio = VoiceBiometricManager(log_callback=self.log)
        self.memory_mgr = MemoryManager(log_callback=self.log)
        self.cache_mgr = CacheManager(log_callback=self.log)
        self.tool_mgr = ToolManager(memory_mgr=self.memory_mgr,
                                    cache_mgr=self.cache_mgr, log_callback=self.log, app=self)
        # УНИВЕРСАЛЬНЫЙ LLM-клиент с выбором бэкенда
        self.llm_mgr = LLMManager(
            backend=self.settings_manager.get("llm_backend", "ollama"),
            url=self.settings_manager.get("llm_url", ""),
            api_key=self.settings_manager.get("llm_api_key", ""),
            model=self.settings_manager.get("llm_model", "qwen2.5:7b"),
            timeout=int(self.settings_manager.get("llm_timeout", 30)),
            log_callback=self.log,
            auto_fallback=self.settings_manager.get("llm_auto_fallback", True),
            fallback_backend=self.settings_manager.get("llm_fallback_backend", "ollama"),
            fallback_model=self.settings_manager.get("llm_fallback_model", ""),
            fallback_api_key=self.settings_manager.get("llm_fallback_api_key", ""),
            opencode_path=self.settings_manager.get("llm_opencode_path", ""),
            opencode_timeout=self.settings_manager.get("llm_opencode_timeout", 300),
            opencode_auto=self.settings_manager.get("llm_opencode_auto", False),
        )
        self.cmd_mgr = CommandManager(
            log_callback=self.log, tts=self.tts, var_manager=self.var_manager,
            face_manager=self.face_manager, voice_bio=self.voice_bio, app=self,
            settings_manager=self.settings_manager, llm_mgr=self.llm_mgr,
            tool_mgr=self.tool_mgr, memory_mgr=self.memory_mgr,
        )
        self.learning_mgr = LearningManager()
        self.event_manager = EventManager(self._on_event)
        self.engine = None
        self.tray_manager = TrayManager(self)
        self.plugin_loader = None
        try:
            from plugins.loader import PluginLoader
            self.plugin_loader = PluginLoader(self)
            self.plugin_loader.load_all_plugins()
        except Exception as e:
            self.log(f"⚠️ Система плагинов недоступна: {e}", "warning")
        self._build_ui()
        self.tray_manager.start()
        self.event_manager.start()
        if self.settings_manager.get("ollama_autostart", True):
            threading.Thread(target=self._autostart_llm, daemon=True).start()
        self.after(1000, self._greet)

    def _autostart_llm(self):
        """Автозапуск локального бэкенда (только для ollama/strata/lm_studio),
        а при включённом фолбэке — и запасного локального (Ollama/Qwen)."""
        cfg = LLMManager.BACKENDS.get(self.llm_mgr.backend, {})
        if cfg.get("local"):
            if self.llm_mgr.start_local_backend():
                if self.settings_manager.get("llm_enabled", False):
                    self.llm_mgr.warmup()
        for fallback in self.llm_mgr._fallback_endpoints():
            if fallback.get("local") and fallback.get("backend") != "opencode":
                if self.llm_mgr.start_local_backend(fallback):
                    if self.settings_manager.get("llm_enabled", False):
                        self.llm_mgr.warmup(fallback)

    def _apply_theme(self, theme):
        """Применить тему оформления (dark/light/system) к окнам приложения."""
        if theme not in ("dark", "light", "system"):
            theme = "dark"
        mode = _apply_theme_palette(theme)
        try:
            ctk.set_appearance_mode(mode)
        except Exception:
            pass
        try:
            self.configure(fg_color=UI_BG)
        except Exception:
            pass
        for attr in ("_header_frame", "_left_panel", "_right_panel"):
            widget = getattr(self, attr, None)
            if widget is not None:
                try:
                    widget.configure(fg_color=UI_CARD)
                except Exception:
                    pass
        if hasattr(self, "status_label"):
            try:
                if str(self.status_label.cget("text")).startswith("⏹"):
                    self.status_label.configure(text_color=UI_MUTED)
            except Exception:
                pass
        self._style_cmd_tree()

    def _build_ui(self):
        # --- Шапка: название + статус слева, управление справа ---
        header = ctk.CTkFrame(self, fg_color=UI_CARD, height=64, corner_radius=0)
        self._header_frame = header
        header.pack(fill="x")
        header.pack_propagate(False)
        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.pack(side="left", padx=20, pady=6)
        ctk.CTkLabel(title_frame, text="🏠 VoiceControl Home",
                     font=("Arial", 19, "bold"), anchor="w").pack(anchor="w")
        ctk.CTkLabel(title_frame, text="голосовой ассистент «Синтетика»",
                     font=("Arial", 10), text_color=UI_MUTED, anchor="w").pack(anchor="w")
        self.status_label = ctk.CTkLabel(
            header, text="⏹ Остановлено", font=("Arial", 12, "bold"),
            text_color=UI_MUTED)
        self.status_label.pack(side="left", padx=25)
        btn_frame = ctk.CTkFrame(header, fg_color="transparent")
        btn_frame.pack(side="right", padx=20)
        self.start_btn = ctk.CTkButton(
            btn_frame, text="▶️ СТАРТ", command=self.start_listening,
            fg_color="#2CC985", hover_color="#1fa86d", width=120)
        self.start_btn.pack(side="left", padx=5)
        self.stop_btn = ctk.CTkButton(
            btn_frame, text="⏸️ СТОП", command=self.stop_listening,
            fg_color="#E03E3E", hover_color="#b83232", state="disabled", width=120)
        self.stop_btn.pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="⚙️ Настройки", command=self.open_settings,
                      width=110, fg_color="#6B4E9E").pack(side="left", padx=5)
        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=20, pady=10)
        left_panel = ctk.CTkFrame(main_frame, fg_color=UI_CARD, corner_radius=10, width=400)
        self._left_panel = left_panel
        left_panel.pack(side="left", fill="both", expand=False, padx=(0, 5))
        left_panel.pack_propagate(False)
        ctk.CTkLabel(left_panel, text="📝 Команды по группам",
                     font=("Arial", 14, "bold")).pack(pady=(15, 5))
        ctk.CTkLabel(left_panel, text="Двойной клик по команде — изменить",
                     font=("Arial", 10), text_color=UI_MUTED).pack(pady=(0, 8))
        from tkinter.ttk import Treeview
        self.cmd_tree = Treeview(
            left_panel, columns=("name",), show="tree headings",
            selectmode="browse", style="VCH.Treeview")
        self.cmd_tree.heading("#0", text="Группа")
        self.cmd_tree.column("#0", width=110, minwidth=80)
        self.cmd_tree.heading("name", text="Команда — триггеры")
        self.cmd_tree.column("name", width=230, minwidth=140)
        self.cmd_tree.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.cmd_tree.bind("<<TreeviewSelect>>", self._on_cmd_tree_select)
        self.cmd_tree.bind("<Double-1>", lambda _e: self.edit_selected_command())
        self._style_cmd_tree()
        self._refresh_cmd_list()
        cmd_buttons = ctk.CTkFrame(left_panel, fg_color="transparent")
        cmd_buttons.pack(fill="x", padx=10, pady=(0, 5))
        ctk.CTkButton(cmd_buttons, text="➕ Добавить", command=self.open_commands,
                      fg_color="#1F6AA5", width=110).pack(side="left", padx=(0, 3))
        self.learning_btn = ctk.CTkButton(
            cmd_buttons, text="🧠 Обучение", command=self.open_learning,
            fg_color="#A6953E", hover_color="#8a7a30", width=110)
        self.learning_btn.pack(side="left", padx=3)
        edit_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        edit_frame.pack(fill="x", padx=10, pady=(5, 15))
        ctk.CTkLabel(edit_frame, text="№:", font=("Arial", 11)).pack(side="left", padx=(0, 3))
        self.edit_cmd_num = ctk.CTkEntry(edit_frame, width=50)
        self.edit_cmd_num.pack(side="left", padx=(0, 3))
        ctk.CTkButton(edit_frame, text="✏️ Изменить", command=self.edit_selected_command,
                      fg_color="#A6953E", hover_color="#8a7a30", width=100).pack(side="left", padx=2)
        ctk.CTkButton(edit_frame, text="🗑️ Удалить", command=self.delete_selected_command,
                      fg_color="#E03E3E", hover_color="#b83232", width=90).pack(side="left", padx=2)
        right_panel = ctk.CTkFrame(main_frame, fg_color=UI_CARD, corner_radius=10)
        self._right_panel = right_panel
        splitter = ResizableSplitter(main_frame, left_panel, right_panel)
        splitter.pack(side="left", fill="y")
        right_panel.pack(side="left", fill="both", expand=True)
        ctk.CTkLabel(right_panel, text="📋 Лог событий",
                     font=("Arial", 14, "bold")).pack(pady=(15, 10))
        self.log_box = ctk.CTkTextbox(right_panel, font=("Consolas", 11))
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # Группы дерева команд: явное поле group у команды или по типу действия
    _CMD_GROUPS = {
        "text": "💬 Реплики",
        "program": "🚀 Программы",
        "hotkey": "⌨️ Горячие клавиши",
        "window_close": "🪟 Окна",
        "window_focus": "🪟 Окна",
        "variable_set": "🔧 Переменные",
        "variable_increment": "🔧 Переменные",
    }

    @classmethod
    def _command_group(cls, cmd):
        explicit = str(cmd.get("group") or cmd.get("category") or "").strip()
        if explicit:
            return explicit
        return cls._CMD_GROUPS.get(str(cmd.get("action", "")), "📁 Прочее")

    def _style_cmd_tree(self):
        tree = getattr(self, "cmd_tree", None)
        if tree is None:
            return
        try:
            from tkinter.ttk import Style
            style = Style(tree)
            try:
                style.theme_use("clam")
            except Exception:
                pass
            style.configure("VCH.Treeview", background=UI_INNER, fieldbackground=UI_INNER,
                            foreground=UI_TEXT, rowheight=26, borderwidth=0, font=("Arial", 10))
            style.configure("VCH.Treeview.Heading", background=UI_CARD,
                            foreground=UI_MUTED, font=("Arial", 10, "bold"), relief="flat")
            style.map("VCH.Treeview", background=[("selected", "#2F6FED")],
                      foreground=[("selected", "#ffffff")])
            style.map("VCH.Treeview.Heading", background=[("active", UI_CARD)])
        except Exception:
            pass

    def _on_cmd_tree_select(self, _event=None):
        tree = getattr(self, "cmd_tree", None)
        if tree is None:
            return
        selection = tree.selection()
        if not selection:
            return
        item_id = str(selection[0])
        if item_id.startswith("cmd_"):
            num = int(item_id[4:]) + 1
            self.edit_cmd_num.delete(0, "end")
            self.edit_cmd_num.insert(0, str(num))

    def _refresh_cmd_list(self):
        tree = getattr(self, "cmd_tree", None)
        if tree is None:
            return
        for item in tree.get_children():
            tree.delete(item)
        groups = {}
        order = []
        for idx, cmd in enumerate(self.cmd_mgr.commands):
            if not isinstance(cmd, dict):
                continue
            group = self._command_group(cmd)
            if group not in groups:
                groups[group] = []
                order.append(group)
            groups[group].append((idx, cmd))
        for group in order:
            items = groups[group]
            group_id = f"grp_{order.index(group)}"
            tree.insert("", "end", iid=group_id,
                        text=f"{group} ({len(items)})", open=True)
            for idx, cmd in items:
                triggers = ", ".join(cmd.get("triggers", []))
                name = cmd.get("name", f"Команда {idx + 1}")
                label = f"{idx + 1}. {name}"
                if triggers:
                    label += f"  —  {triggers}"
                tree.insert(group_id, "end", iid=f"cmd_{idx}", text="", values=(label,))

    def edit_selected_command(self):
        num_str = self.edit_cmd_num.get().strip()
        if not num_str:
            self.log("⚠️ Введи номер команды в поле '№'", "warning")
            return
        try:
            num = int(num_str)
        except ValueError:
            self.log("⚠️ Номер должен быть числом", "warning")
            return
        if num < 1 or num > len(self.cmd_mgr.commands):
            self.log(f"⚠️ Нет команды с номером {num}", "warning")
            return
        cmd = self.cmd_mgr.commands[num - 1]
        self._open_edit_command(num - 1, cmd)

    def delete_selected_command(self):
        num_str = self.edit_cmd_num.get().strip()
        if not num_str:
            self.log("⚠️ Введи номер команды в поле '№'", "warning")
            return
        try:
            num = int(num_str)
        except ValueError:
            self.log("⚠️ Номер должен быть числом", "warning")
            return
        if num < 1 or num > len(self.cmd_mgr.commands):
            self.log(f"⚠️ Нет команды с номером {num}", "warning")
            return
        cmd = self.cmd_mgr.commands[num - 1]
        name = cmd.get("name", f"Команда {num}")
        import tkinter.messagebox as mb
        if mb.askyesno("Удаление команды", f"Удалить команду '{name}'?"):
            self.cmd_mgr.delete_command(num - 1)
            self._refresh_cmd_list()
            self.log(f"🗑️ Команда '{name}' удалена", "info")
            self.edit_cmd_num.delete(0, "end")

    def _open_edit_command(self, index, cmd):
        win = ctk.CTkToplevel(self)
        win.title(f"✏️ Редактировать команду #{index + 1}")
        win.geometry("600x550")
        win.transient(self)
        ctk.CTkLabel(win, text="✏️ Редактировать команду",
                     font=("Arial", 16, "bold")).pack(pady=(20, 5))
        ctk.CTkLabel(win, text=f"Редактирование команды #{index + 1}",
                     font=("Arial", 11), text_color="#4A9EFF").pack(pady=(0, 15))
        default_phrase = ", ".join(cmd.get("triggers", []))
        default_action = cmd.get("action", "text")
        form = self._build_smart_command_form(
            win, default_phrase=default_phrase, default_action=default_action)
        form["name_var"].set(cmd.get("name", ""))
        if "group_var" in form:
            form["group_var"].set(str(cmd.get("group", "") or ""))
        action = cmd.get("action", "text")
        if action == "text":
            form["param_var"].set(cmd.get("text", ""))
        elif action == "hotkey":
            form["param_var"].set(cmd.get("keys", ""))
        elif action == "program":
            form["param_var"].set(cmd.get("path", ""))
        elif action in ("window_close", "window_focus"):
            form["window_var"].set(cmd.get("title", ""))
        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(pady=20)
        def save():
            new_cmd = form["save_cmd"]()
            if not new_cmd.get("name") or not new_cmd.get("triggers"):
                self.log("⚠️ Заполни название и триггеры", "warning")
                return
            self.cmd_mgr.update_command(index, new_cmd)
            self._refresh_cmd_list()
            self.log(f"✅ Команда '{new_cmd['name']}' обновлена", "success")
            win.destroy()
        ctk.CTkButton(btn_frame, text="💾 Сохранить", command=save,
                      fg_color="#2CC985", width=150).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="❌ Отменить", command=win.destroy,
                      fg_color="#E03E3E", width=120).pack(side="left", padx=5)

    def log(self, msg, level="info"):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        if hasattr(self, "log_box"):
            self.log_box.insert("end", line)
            self.log_box.see("end")
        print(line.strip())

    def _greet(self):
        assistant_name = self.settings_manager.get("assistant_name", ASSISTANT_NAME)
        llm_on = self.settings_manager.get("llm_enabled", False)
        llm_ok = llm_on and self.llm_mgr.is_any_available()
        if self.tts_enabled:
            if llm_ok:
                self.tts.say(f"Система активна. Я {assistant_name}. Мозг подключён.")
            else:
                self.tts.say(f"Система активна. Я {assistant_name}. Готова к работе.")
        self.log(f"👋 {assistant_name} активна", "success")
        if llm_on:
            if llm_ok:
                self.log(f"🧠 LLM активна: {self.llm_mgr.model} ({self.llm_mgr.backend})", "success")
            else:
                self.log("⚠️ LLM включена, но бэкенд недоступен", "warning")
        facts_count = len(self.memory_mgr.get_all_facts())
        cache_stats = self.cache_mgr.stats()
        self.log(f"💾 Память: {facts_count} фактов | Кэш: {cache_stats['alive']} живых записей", "info")
        stats = self.learning_mgr.get_stats()
        if stats["frequent"] > 0:
            self.log(f"🧠 Есть {stats['frequent']} фраз для изучения. Нажми '🧠 Обучение'.", "info")
        if self.cmd_mgr._security_mode:
            self.log("🛡️ Режим охраны активен", "warning")
        if self.plugin_loader:
            plugin_count = len(self.plugin_loader.loaded_plugins)
            if plugin_count > 0:
                self.log(f"🧩 Загружено плагинов: {plugin_count}", "info")

    def start_listening(self):
        if self.engine and self.engine.is_alive():
            return
        self.engine = VoiceEngine(
            str(VOSK_MODEL_PATH),
            callback=self.cmd_mgr.process,
            log_callback=self.log,
            tts_manager=self.tts
        )
        self.engine.start()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        if hasattr(self, "status_label"):
            self.status_label.configure(text="🎙️ Слушаю…", text_color="#2CC985")
        self.log("🎙️ Распознавание запущено", "success")

    def stop_listening(self):
        if self.engine:
            self.engine.stop()
            self.engine = None
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if hasattr(self, "status_label"):
            self.status_label.configure(text="⏹ Остановлено", text_color=UI_MUTED)
        self.log("⏸️ Распознавание остановлено", "warning")

    def _build_smart_command_form(self, win, default_phrase="", default_action="text"):
        name_var = ctk.StringVar(value=default_phrase.capitalize() if default_phrase else "")
        ctk.CTkLabel(win, text="Название:", font=("Arial", 11)).pack(anchor="w", padx=30)
        ctk.CTkEntry(win, textvariable=name_var, width=400).pack(pady=5)
        triggers_var = ctk.StringVar(value=default_phrase)
        ctk.CTkLabel(win, text="Триггеры (через запятую):",
                     font=("Arial", 11)).pack(anchor="w", padx=30)
        ctk.CTkEntry(win, textvariable=triggers_var, width=400).pack(pady=5)
        group_var = ctk.StringVar()
        ctk.CTkLabel(win, text="Группа в дереве (необязательно):",
                     font=("Arial", 11)).pack(anchor="w", padx=30)
        ctk.CTkEntry(win, textvariable=group_var, width=400,
                     placeholder_text="Пусто — группа по типу действия").pack(pady=5)
        action_var = ctk.StringVar(value=default_action)
        ctk.CTkLabel(win, text="Действие:", font=("Arial", 11)).pack(anchor="w", padx=30)
        action_combo = ctk.CTkComboBox(
            win, variable=action_var,
            values=["text", "hotkey", "program", "window_close", "window_focus"], width=400)
        action_combo.pack(pady=5)
        param_var = ctk.StringVar()
        ctk.CTkLabel(win, text="Параметр:", font=("Arial", 11)).pack(anchor="w", padx=30)
        param_frame = ctk.CTkFrame(win, fg_color="transparent")
        param_frame.pack(fill="x", padx=30, pady=5)
        param_entry = ctk.CTkEntry(
            param_frame, textvariable=param_var, width=300,
            placeholder_text="Зависит от действия")
        param_entry.pack(side="left", padx=(0, 5))
        browse_btn = ctk.CTkButton(param_frame, text="📁 Обзор", width=90, fg_color="#6B4E9E")
        browse_btn.pack(side="left")
        hint_label = ctk.CTkLabel(
            win, text="💡 Выбери действие — подсказка изменится",
            font=("Arial", 10), text_color=UI_MUTED)
        hint_label.pack(anchor="w", padx=30, pady=(0, 10))
        window_titles = get_open_windows_titles()
        window_var = ctk.StringVar()
        ctk.CTkLabel(win, text="Или выбери окно:",
                     font=("Arial", 11)).pack(anchor="w", padx=30)
        window_combo = ctk.CTkComboBox(
            win, variable=window_var, values=window_titles, width=400)
        window_combo.pack(pady=5)
        def update_hint(event=None):
            action = action_var.get()
            if action == "text":
                hint_label.configure(text="💡 Текст, который будет вставлен через Ctrl+V")
                param_entry.configure(placeholder_text="Текст для вставки")
            elif action == "hotkey":
                hint_label.configure(text="💡 Клавиши через '+': ctrl+shift+esc, alt+f4, F5...")
                param_entry.configure(placeholder_text="Например: ctrl+shift+esc")
            elif action == "program":
                hint_label.configure(text="💡 Нажми '📁 Обзор' чтобы выбрать .exe файл")
                param_entry.configure(placeholder_text="Путь к программе (.exe)")
            elif action == "window_close":
                hint_label.configure(text="💡 Выбери окно из списка выше, которое нужно закрыть")
                param_entry.configure(placeholder_text="(используется список окон)")
            elif action == "window_focus":
                hint_label.configure(text="💡 Выбери окно из списка выше, которое нужно развернуть")
                param_entry.configure(placeholder_text="(используется список окон)")
        action_combo.configure(command=update_hint)
        update_hint()
        def on_browse():
            try:
                path = filedialog.askopenfilename(
                    title="Выберите программу",
                    filetypes=[("Исполняемые файлы", "*.exe"), ("Все файлы", "*.*")],
                    initialdir=os.path.expanduser("~"), parent=self)
                if path:
                    param_var.set(path)
            except Exception as e:
                print(f"Ошибка filedialog: {e}")
        browse_btn.configure(command=on_browse)
        def save_cmd():
            cmd = {"name": name_var.get(),
                   "triggers": [t.strip() for t in triggers_var.get().split(",") if t.strip()],
                   "action": action_var.get()}
            if group_var.get().strip():
                cmd["group"] = group_var.get().strip()
            action = action_var.get()
            if action == "text":
                cmd["text"] = param_var.get()
            elif action == "hotkey":
                cmd["keys"] = param_var.get()
            elif action == "program":
                cmd["path"] = param_var.get()
            elif action in ("window_close", "window_focus"):
                window_title = window_var.get()
                cmd["title"] = window_title if window_title else param_var.get()
            return cmd
        return {"name_var": name_var, "triggers_var": triggers_var, "action_var": action_var,
                "param_var": param_var, "window_var": window_var, "group_var": group_var,
                "save_cmd": save_cmd}

    def open_learning(self):
        win = ctk.CTkToplevel(self)
        win.title("🧠 Обучение Синтетики")
        win.geometry("700x600")
        win.transient(self)
        ctk.CTkLabel(win, text="🧠 Обучение Синтетики",
                     font=("Arial", 16, "bold")).pack(pady=(20, 5))
        ctk.CTkLabel(
            win,
            text=f"Фразы, которые ты повторяешь, но для которых нет команд.\n"
                 f"Порог: {LEARNING_THRESHOLD}+ повторений",
            font=("Arial", 10), text_color=UI_MUTED).pack(pady=(0, 10))
        stats = self.learning_mgr.get_stats()
        stats_frame = ctk.CTkFrame(win, fg_color=UI_CARD, corner_radius=10)
        stats_frame.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(
            stats_frame,
            text=f"📊 Всего: {stats['total']} | Уникальных: {stats['unique']} | "
                 f"Готовы: {stats['frequent']}",
            font=("Arial", 11)).pack(pady=10)
        list_frame = ctk.CTkFrame(win, fg_color=UI_CARD, corner_radius=10)
        list_frame.pack(fill="both", expand=True, padx=20, pady=10)
        ctk.CTkLabel(list_frame, text="📌 Частые фразы:",
                     font=("Arial", 12, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        scroll = ctk.CTkScrollableFrame(list_frame, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        frequent = self.learning_mgr.get_frequent_phrases()
        if not frequent:
            ctk.CTkLabel(
                scroll,
                text="Пока нет фраз, повторявшихся 3+ раза.\nГовори с Синтетикой.",
                font=("Arial", 11), text_color=UI_MUTED).pack(pady=30)
        else:
            for phrase, count, last_ts, variants in frequent:
                row = ctk.CTkFrame(scroll, fg_color=UI_INNER, corner_radius=8)
                row.pack(fill="x", pady=5)
                info_frame = ctk.CTkFrame(row, fg_color="transparent")
                info_frame.pack(side="left", fill="both", expand=True, padx=10, pady=8)
                ctk.CTkLabel(info_frame, text=f"💬 \"{phrase}\"",
                             font=("Arial", 12, "bold"), anchor="w").pack(anchor="w")
                ctk.CTkLabel(
                    info_frame,
                    text=f"Повторений: {count} | Последний: {last_ts[:16] if last_ts else '?'}",
                    font=("Arial", 10), text_color=UI_MUTED, anchor="w").pack(anchor="w")
                btn_frame = ctk.CTkFrame(row, fg_color="transparent")
                btn_frame.pack(side="right", padx=10, pady=8)
                def make_create(p):
                    def _c():
                        self._create_command_from_phrase(win, p)
                    return _c
                def make_delete(p):
                    def _d():
                        self.learning_mgr.clear_phrase(p)
                        self.log(f"🗑️ Фраза удалена: '{p}'", "info")
                        win.destroy()
                        self.open_learning()
                    return _d
                ctk.CTkButton(btn_frame, text="✅ Создать", command=make_create(phrase),
                              fg_color="#2CC985", width=120).pack(side="left", padx=2)
                ctk.CTkButton(btn_frame, text="❌ Удалить", command=make_delete(phrase),
                              fg_color="#E03E3E", width=90).pack(side="left", padx=2)
        bottom_btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        bottom_btn_frame.pack(pady=(10, 15))
        ctk.CTkButton(
            bottom_btn_frame, text="🗑️ Очистить журнал",
            command=lambda: self._clear_all_learning(win),
            fg_color="#6B4E9E", width=180).pack(side="left", padx=5)
        ctk.CTkButton(bottom_btn_frame, text="❌ Закрыть", command=win.destroy,
                      fg_color="#E03E3E", width=120).pack(side="left", padx=5)

    def _create_command_from_phrase(self, parent_win, phrase):
        parent_win.destroy()
        win = ctk.CTkToplevel(self)
        win.title("➕ Новая команда из обучения")
        win.geometry("600x550")
        win.transient(self)
        ctk.CTkLabel(win, text="➕ Создать команду",
                     font=("Arial", 16, "bold")).pack(pady=(20, 5))
        ctk.CTkLabel(win, text=f"На основе фразы: \"{phrase}\"",
                     font=("Arial", 11), text_color="#4A9EFF").pack(pady=(0, 15))
        form = self._build_smart_command_form(
            win, default_phrase=phrase, default_action="program")
        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(pady=20)
        def save():
            cmd = form["save_cmd"]()
            if not cmd.get("name") or not cmd.get("triggers"):
                self.log("⚠️ Заполни название и триггеры", "warning")
                return
            self.cmd_mgr.add_command(cmd)
            self.learning_mgr.clear_phrase(phrase)
            self._refresh_cmd_list()
            self.log(f"✅ Команда '{cmd['name']}' создана из обучения", "success")
            win.destroy()
        ctk.CTkButton(btn_frame, text="💾 Сохранить", command=save,
                      fg_color="#2CC985", width=150).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="❌ Отменить", command=win.destroy,
                      fg_color="#E03E3E", width=120).pack(side="left", padx=5)

    def _clear_all_learning(self, win):
        import tkinter.messagebox as mb
        if mb.askyesno("Очистка журнала", "Удалить ВСЕ записи обучения?"):
            self.learning_mgr.clear_all()
            self.log("🗑️ Журнал обучения очищен", "info")
            win.destroy()
            self.open_learning()

    def open_commands(self):
        win = ctk.CTkToplevel(self)
        win.title("➕ Новая команда")
        win.geometry("600x550")
        win.transient(self)
        ctk.CTkLabel(win, text="➕ Новая команда",
                     font=("Arial", 16, "bold")).pack(pady=(20, 10))
        form = self._build_smart_command_form(win, default_phrase="", default_action="text")
        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(pady=20)
        def save_cmd():
            cmd = form["save_cmd"]()
            if not cmd.get("name") or not cmd.get("triggers"):
                self.log("⚠️ Заполни название и триггеры", "warning")
                return
            self.cmd_mgr.add_command(cmd)
            self._refresh_cmd_list()
            self.log(f"✅ Команда '{cmd['name']}' добавлена", "success")
            win.destroy()
        ctk.CTkButton(btn_frame, text="💾 Сохранить", command=save_cmd,
                      fg_color="#2CC985", width=150).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="❌ Отменить", command=win.destroy,
                      fg_color="#E03E3E", width=120).pack(side="left", padx=5)

    # ============================================================
    # НАСТРОЙКИ С ПОЛНЫМ GUI ВЫБОРА БЭКЕНДА
    # ============================================================
    def open_settings(self):
        win = ctk.CTkToplevel(self)
        win.title("Настройки")
        win.geometry("760x780")
        win.minsize(680, 560)
        win.transient(self)
        ctk.CTkLabel(win, text="⚙️ Настройки",
                     font=("Arial", 16, "bold")).pack(pady=(12, 5))
        # Вкладки вместо одной длинной страницы: секции ниже по ходу кода
        # переключают переменную scroll на нужный контейнер вкладки.
        tabview = ctk.CTkTabview(win)
        tabview.pack(fill="both", expand=True, padx=10, pady=5)
        _tab_names = ["Основные", "LLM", "Голос", "Плагины", "Данные", "Лог"]
        _tab_frames = {name: tabview.add(name) for name in _tab_names}
        scrolls = {}
        for _name, _tab in _tab_frames.items():
            if _name == "Лог":
                scrolls[_name] = _tab
            else:
                _sf = ctk.CTkScrollableFrame(_tab, fg_color="transparent")
                _sf.pack(fill="both", expand=True)
                scrolls[_name] = _sf
        scroll = scrolls["Основные"]

        # === ОБЩИЕ ===
        general_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        general_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(general_frame, text="🔧 Общие",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        theme_names = {"dark": "Тёмная", "light": "Светлая", "system": "Системная"}
        theme_keys = {v: k for k, v in theme_names.items()}
        theme_var = ctk.StringVar(
            value=theme_names.get(str(self.settings_manager.get("theme", "dark")), "Тёмная"))
        theme_row = ctk.CTkFrame(general_frame, fg_color="transparent")
        theme_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(theme_row, text="Тема оформления:", font=("Arial", 11)).pack(side="left", padx=5)

        def _on_theme_changed(choice):
            key = theme_keys.get(choice, "dark")
            self.settings_manager.set("theme", key)
            self._apply_theme(key)
            # Перестроить открытое окно настроек с новой палитрой карточек
            for widget in self.winfo_children():
                if isinstance(widget, ctk.CTkToplevel):
                    widget.destroy()
            self.open_settings()

        ctk.CTkComboBox(theme_row, variable=theme_var,
                        values=list(theme_names.values()), width=160,
                        command=_on_theme_changed).pack(side="left", padx=5)
        autostart_var = ctk.BooleanVar(value=self.settings_manager.get("autostart", False))
        ctk.CTkCheckBox(general_frame, text="Запускать при входе в систему",
                        variable=autostart_var,
                        command=lambda: self.settings_manager.toggle_autostart(autostart_var.get())).pack(
            anchor="w", padx=15, pady=3)
        minimized_var = ctk.BooleanVar(value=self.settings_manager.get("start_minimized", False))
        ctk.CTkCheckBox(general_frame, text="Запускать свёрнутым в трей",
                        variable=minimized_var,
                        command=lambda: self.settings_manager.set("start_minimized", minimized_var.get())).pack(
            anchor="w", padx=15, pady=3)
        tray_var = ctk.BooleanVar(value=self.settings_manager.get("close_to_tray", True))
        ctk.CTkCheckBox(general_frame, text="Сворачивать в трей при закрытии",
                        variable=tray_var,
                        command=lambda: self.settings_manager.set("close_to_tray", tray_var.get())).pack(
            anchor="w", padx=15, pady=(3, 10))

        # === ИМЯ АССИСТЕНТА ===
        name_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        name_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(name_frame, text="🤖 Имя ассистента",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        name_row = ctk.CTkFrame(name_frame, fg_color="transparent")
        name_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(name_row, text="Имя:", font=("Arial", 11)).pack(side="left", padx=5)
        assistant_name_var = ctk.StringVar(
            value=self.settings_manager.get("assistant_name", ASSISTANT_NAME))
        ctk.CTkEntry(name_row, textvariable=assistant_name_var, width=150).pack(side="left", padx=5)
        variants_row = ctk.CTkFrame(name_frame, fg_color="transparent")
        variants_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(variants_row, text="Варианты:", font=("Arial", 11)).pack(side="left", padx=5)
        variants_var = ctk.StringVar(value=self.settings_manager.get("name_variants", ""))
        ctk.CTkEntry(variants_row, textvariable=variants_var, width=300,
                     placeholder_text="синтетика, синта (через запятую)").pack(side="left", padx=5)
        def save_name():
            new_name = assistant_name_var.get().strip()
            if new_name:
                self.settings_manager.set("assistant_name", new_name)
                self.settings_manager.set("name_variants", variants_var.get().strip())
                self.settings_log_msg(f"✅ Имя: '{new_name}'")
                self.tts.say(f"Принято. Теперь я {new_name}.")
        ctk.CTkButton(name_frame, text="💾 Сохранить имя", command=save_name,
                      width=150, fg_color="#2CC985").pack(anchor="w", padx=15, pady=(10, 10))

        scroll = scrolls["LLM"]
        # === ДВИЖОК LLM (НОВЫЙ БЛОК) ===
        llm_backend_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        llm_backend_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(llm_backend_frame, text="🧠 Движок LLM",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))

        backend_names = [b["name"] for b in LLMManager.BACKENDS.values()]
        current_backend = self.settings_manager.get("llm_backend", "ollama")
        current_backend_name = LLMManager.BACKENDS.get(
            current_backend, LLMManager.BACKENDS["ollama"])["name"]
        backend_var = ctk.StringVar(value=current_backend)

        backend_row = ctk.CTkFrame(llm_backend_frame, fg_color="transparent")
        backend_row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(backend_row, text="Бэкенд:", font=("Arial", 11)).pack(side="left", padx=5)
        backend_combo = ctk.CTkComboBox(backend_row, values=backend_names, width=300)
        backend_combo.set(current_backend_name)
        backend_combo.pack(side="left", padx=5)

        url_row = ctk.CTkFrame(llm_backend_frame, fg_color="transparent")
        url_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(url_row, text="URL:", font=("Arial", 11)).pack(side="left", padx=5)
        url_var = ctk.StringVar(value=self.settings_manager.get("llm_url", ""))
        url_entry = ctk.CTkEntry(url_row, textvariable=url_var, width=300)
        url_entry.pack(side="left", padx=5)

        api_key_row = ctk.CTkFrame(llm_backend_frame, fg_color="transparent")
        api_key_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(api_key_row, text="API Key:", font=("Arial", 11)).pack(side="left", padx=5)
        api_key_var = ctk.StringVar(value=self.settings_manager.get("llm_api_key", ""))
        api_key_entry = ctk.CTkEntry(api_key_row, textvariable=api_key_var, width=220)
        api_key_entry.pack(side="left", padx=5)
        paste_btn = ctk.CTkButton(
            api_key_row, text="📋 Вставить", width=80, fg_color="#6B4E9E",
            command=lambda: api_key_var.set(pyperclip.paste()))
        paste_btn.pack(side="left", padx=5)

        status_label = ctk.CTkLabel(llm_backend_frame, text="Статус: неизвестно",
                                    font=("Arial", 11))
        status_label.pack(anchor="w", padx=15, pady=5)

        fallback_var = ctk.BooleanVar(
            value=bool(self.settings_manager.get("llm_auto_fallback", True)))
        ctk.CTkCheckBox(
            llm_backend_frame,
            text="Авто-фолбэк: если основной движок недоступен (нет интернета) — использовать локальную Ollama (Qwen)",
            variable=fallback_var).pack(anchor="w", padx=15, pady=3)

        def check_connection():
            if self.llm_mgr.is_available():
                status_label.configure(text="✅ Подключено", text_color="#2CC985")
            else:
                status_label.configure(text="❌ Не подключено", text_color="#E03E3E")

        ctk.CTkButton(llm_backend_frame, text="🔍 Проверить подключение",
                      command=check_connection, width=200, fg_color="#1F6AA5").pack(
            anchor="w", padx=15, pady=(5, 10))

        def on_backend_changed(choice):
            backend_key = None
            for k, v in LLMManager.BACKENDS.items():
                if v["name"] == choice:
                    backend_key = k
                    break
            if not backend_key:
                return
            backend_var.set(backend_key)
            cfg = LLMManager.BACKENDS[backend_key]
            if backend_key == "custom":
                url_entry.configure(state="normal")
                api_key_entry.configure(state="normal")
            elif backend_key in ("groq", "gemini"):
                url_entry.configure(state="disabled")
                api_key_entry.configure(state="normal")
            else:
                url_entry.configure(state="disabled")
                api_key_entry.configure(state="disabled")
            # Пересобираем клиент под новый бэкенд
            self.llm_mgr = LLMManager(
                backend=backend_key,
                url=url_var.get() if backend_key == "custom" else cfg["url"],
                api_key=api_key_var.get(),
                model=cfg["default_model"],
                timeout=int(self.settings_manager.get("llm_timeout", 30)),
                log_callback=self.log)
            new_models = self.llm_mgr.list_models() or [cfg["default_model"]]
            model_combo.configure(values=new_models)
            model_var.set(cfg["default_model"])
            self.settings_log_msg(f"🔁 Бэкенд: {choice}")
            check_connection()
        backend_combo.configure(command=on_backend_changed)

        # === НАСТРОЙКИ АГЕНТА ===
        llm_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        llm_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(llm_frame, text="⚙️ Настройки агента",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        llm_enabled_var = ctk.BooleanVar(value=self.settings_manager.get("llm_enabled", False))
        ctk.CTkCheckBox(llm_frame, text="Включить агента", variable=llm_enabled_var,
                        command=lambda: self._on_llm_toggle(llm_enabled_var.get())).pack(
            anchor="w", padx=15, pady=5)

        model_row = ctk.CTkFrame(llm_frame, fg_color="transparent")
        model_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(model_row, text="Модель:", font=("Arial", 11)).pack(side="left", padx=5)
        model_var = ctk.StringVar(value=self.settings_manager.get("llm_model", "qwen2.5:7b"))
        available_models = self.llm_mgr.list_models() or [self.settings_manager.get("llm_model", "qwen2.5:7b")]
        def on_model_changed(choice):
            # МГНОВЕННОЕ применение выбора модели
            self.llm_mgr.model = choice
            self.settings_manager.set("llm_model", choice)
            self.llm_mgr._warmup_done = False
            self.settings_log_msg(f"🧠 Модель: {choice}")
        model_combo = ctk.CTkComboBox(model_row, variable=model_var,
                                      values=available_models, width=320,
                                      command=on_model_changed)
        model_combo.pack(side="left", padx=5)

        conf_row = ctk.CTkFrame(llm_frame, fg_color="transparent")
        conf_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(conf_row, text="Мин. уверенность:", font=("Arial", 11)).pack(side="left", padx=5)
        conf_var = ctk.DoubleVar(value=float(self.settings_manager.get("llm_confidence", 0.6)))
        conf_slider = ctk.CTkSlider(conf_row, from_=0.0, to=1.0, number_of_steps=20,
                                    variable=conf_var, width=200)
        conf_slider.pack(side="left", padx=5)
        conf_label = ctk.CTkLabel(conf_row, text=f"{conf_var.get():.2f}", font=("Arial", 11))
        conf_label.pack(side="left", padx=5)
        conf_slider.configure(command=lambda v: conf_label.configure(text=f"{v:.2f}"))

        def save_llm():
            self.settings_manager.set("llm_backend", backend_var.get())
            self.settings_manager.set("llm_url", url_var.get())
            self.settings_manager.set("llm_api_key", api_key_var.get())
            self.settings_manager.set("llm_model", model_var.get())
            self.settings_manager.set("llm_confidence", conf_var.get())
            self.settings_manager.set("llm_auto_fallback", fallback_var.get())
            # Обновляем РЕАЛЬНЫЕ атрибуты клиента
            self.llm_mgr.backend = backend_var.get()
            self.llm_mgr.base_url = url_var.get() or LLMManager.BACKENDS.get(
                backend_var.get(), {}).get("url", "")
            self.llm_mgr.api_key = api_key_var.get()
            self.llm_mgr.model = model_var.get()
            self.llm_mgr.auto_fallback = fallback_var.get()
            self.llm_mgr._warmup_done = False
            self.settings_log_msg(
                f"✅ LLM сохранён: бэкенд={backend_var.get()}, модель={model_var.get()}")
            check_connection()
        ctk.CTkButton(llm_frame, text="💾 Сохранить LLM", command=save_llm,
                      width=150, fg_color="#2CC985").pack(anchor="w", padx=15, pady=(10, 5))
        ctk.CTkButton(llm_frame, text="🧪 Тест агента", command=self.test_agent,
                      width=150, fg_color="#A6953E").pack(anchor="w", padx=15, pady=(0, 10))

        dialog_frame = ctk.CTkFrame(llm_frame, fg_color="transparent")
        dialog_frame.pack(fill="x", padx=15, pady=(10, 5))
        dialog_enabled_var = ctk.BooleanVar(
            value=self.settings_manager.get("dialog_mode_enabled", True))
        ctk.CTkCheckBox(dialog_frame,
                        text="💬 Контекстный диалог (без имени после wake word)",
                        variable=dialog_enabled_var,
                        command=lambda: self.settings_manager.set(
                            "dialog_mode_enabled", dialog_enabled_var.get())).pack(anchor="w")
        timeout_row = ctk.CTkFrame(llm_frame, fg_color="transparent")
        timeout_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(timeout_row, text="Таймаут диалога (сек):", font=("Arial", 11)).pack(side="left", padx=5)
        timeout_var = ctk.IntVar(value=int(self.settings_manager.get("dialog_timeout", 30)))
        timeout_slider = ctk.CTkSlider(timeout_row, from_=10, to=120, number_of_steps=11,
                                       variable=timeout_var, width=200)
        timeout_slider.pack(side="left", padx=5)
        timeout_label = ctk.CTkLabel(timeout_row, text=f"{timeout_var.get()}", font=("Arial", 11))
        timeout_label.pack(side="left", padx=5)
        timeout_slider.configure(command=lambda v: (
            timeout_label.configure(text=f"{int(v)}"),
            self.settings_manager.set("dialog_timeout", int(v)),
            setattr(self.cmd_mgr, '_dialog_timeout', int(v))))

        scroll = scrolls["Данные"]
        # === ПАМЯТЬ И КЭШ ===
        memory_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        memory_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(memory_frame, text="💾 Память и кэш",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        facts_count = len(self.memory_mgr.get_all_facts())
        cache_stats = self.cache_mgr.stats()
        ctk.CTkLabel(memory_frame,
                     text=f"Фактов: {facts_count} | Кэш: {cache_stats['alive']} живых / "
                          f"{cache_stats['expired']} устаревших",
                     font=("Arial", 11)).pack(anchor="w", padx=15, pady=5)
        mem_btn_row = ctk.CTkFrame(memory_frame, fg_color="transparent")
        mem_btn_row.pack(fill="x", padx=15, pady=(5, 10))
        ctk.CTkButton(mem_btn_row, text="🗑️ Очистить кэш",
                      command=lambda: (self.cache_mgr.clear(),
                                       self.settings_log_msg("🗑️ Кэш очищен")),
                      width=150, fg_color="#6B4E9E").pack(side="left", padx=2)

        scroll = scrolls["Голос"]
        # === TTS ===
        tts_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        tts_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(tts_frame, text="🔊 Голос (TTS)",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        engine_select_frame = ctk.CTkFrame(tts_frame, fg_color="transparent")
        engine_select_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(engine_select_frame, text="Движок TTS:", font=("Arial", 11)).pack(side="left", padx=5)
        current_engine = self.settings_manager.get("tts_engine", "silero")
        engine_display = {"silero": "Silero", "piper": "Piper"}.get(current_engine, "Silero")
        engine_var = ctk.StringVar(value=engine_display)
        ctk.CTkComboBox(engine_select_frame, variable=engine_var,
                        values=["Silero", "Piper"], width=200).pack(side="left", padx=5)
        piper_row = ctk.CTkFrame(tts_frame, fg_color="transparent")
        piper_row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(piper_row, text="Piper голос (.onnx):", font=("Arial", 11)).pack(side="left", padx=5)
        piper_model_var = ctk.StringVar(
            value=str(self.settings_manager.get("tts_piper_model", "")))
        ctk.CTkEntry(piper_row, textvariable=piper_model_var, width=300).pack(side="left", padx=5)
        ctk.CTkLabel(tts_frame,
                     text="Пусто — голос ищется в папке piper/ рядом с программой (ru_RU-*.onnx). Piper ставится: pip install piper-tts",
                     font=("Arial", 10), text_color=UI_MUTED).pack(anchor="w", padx=15, pady=(0, 3))
        def save_tts_engine():
            engine_key = "piper" if engine_var.get() == "Piper" else "silero"
            self.settings_manager.set("tts_engine", engine_key)
            self.settings_manager.set("tts_piper_model", piper_model_var.get().strip())
            self.tts.set_engine(engine_key, piper_model=piper_model_var.get().strip())
            self.settings_log_msg(f"✅ TTS-движок: {engine_var.get()}")

        ctk.CTkButton(tts_frame, text="💾 Сохранить движок TTS", command=save_tts_engine,
                      width=220, fg_color="#2CC985").pack(anchor="w", padx=15, pady=(3, 5))
        voice_select_frame = ctk.CTkFrame(tts_frame, fg_color="transparent")
        voice_select_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(voice_select_frame, text="Голос:", font=("Arial", 11)).pack(side="left", padx=5)
        current_voice = self.settings_manager.get("tts_voice", "kseniya")
        self.voice_var = ctk.StringVar(value=current_voice)
        voice_combo = ctk.CTkComboBox(voice_select_frame, variable=self.voice_var,
                                      values=list(TTSManager.AVAILABLE_VOICES.values()),
                                      width=300, command=self.on_voice_changed)
        voice_combo.set(TTSManager.AVAILABLE_VOICES.get(current_voice, "Ксения (женский, чёткий)"))
        voice_combo.pack(side="left", padx=5)
        ctk.CTkButton(tts_frame, text="▶️ Тест голоса", command=self.test_tts,
                      width=250, fg_color="#2CC985", hover_color="#1fa86d").pack(
            anchor="w", padx=15, pady=(5, 10))

        # === РАСПОЗНАВАНИЕ ЛИЦА ===
        face_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        face_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(face_frame, text="📷 Распознавание лица",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        face_reg = self.face_manager.is_owner_registered()
        ctk.CTkLabel(face_frame,
                     text=f"Статус: {'✅ Зарегистрировано' if face_reg else '❌ Не зарегистрировано'}",
                     text_color="#2CC985" if face_reg else "#E03E3E").pack(anchor="w", padx=15)
        btn_row = ctk.CTkFrame(face_frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=15, pady=(5, 10))
        ctk.CTkButton(btn_row, text="📷 Зарегистрировать", command=self.register_owner_dialog,
                      width=150, fg_color="#6B4E9E").pack(side="left", padx=(0, 5))
        ctk.CTkButton(btn_row, text="▶️ Тест", command=self.test_face_recognition,
                      width=120, fg_color="#1F6AA5").pack(side="left")

        # === ГОЛОСОВАЯ БИОМЕТРИЯ ===
        voice_bio_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        voice_bio_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(voice_bio_frame, text="🎤 Голосовая биометрия",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        voice_reg = self.voice_bio.is_enrolled()
        ctk.CTkLabel(voice_bio_frame,
                     text=f"Статус: {'✅ Зарегистрировано' if voice_reg else '❌ Не зарегистрировано'}",
                     text_color="#2CC985" if voice_reg else "#E03E3E").pack(anchor="w", padx=15)
        btn_row2 = ctk.CTkFrame(voice_bio_frame, fg_color="transparent")
        btn_row2.pack(fill="x", padx=15, pady=(5, 10))
        ctk.CTkButton(btn_row2, text="🎤 Зарегистрировать", command=self.register_voice,
                      width=150, fg_color="#6B4E9E").pack(side="left", padx=(0, 5))
        ctk.CTkButton(btn_row2, text="▶️ Тест", command=self.test_voice_biometric,
                      width=120, fg_color="#1F6AA5").pack(side="left")
        ctk.CTkButton(btn_row2, text="🔐 Challenge", command=self.test_challenge_response,
                      width=120, fg_color="#A6953E").pack(side="left", padx=(5, 0))

        scroll = scrolls["Плагины"]
        # === ПЛАГИНЫ ===
        plugins_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        plugins_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(plugins_frame, text="🧩 Плагины",
                     font=("Arial", 13, "bold"), text_color="#4A9EFF").pack(
            anchor="w", padx=15, pady=(10, 5))
        install_btn_frame = ctk.CTkFrame(plugins_frame, fg_color="transparent")
        install_btn_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(install_btn_frame, text="📦 Установить плагин из ZIP",
                      command=self._install_plugin_from_zip,
                      fg_color="#2CC985", width=220).pack(side="left", padx=5)
        plugins_list_frame = ctk.CTkFrame(plugins_frame, fg_color="transparent")
        plugins_list_frame.pack(fill="x", padx=15, pady=(5, 10))
        if self.plugin_loader and self.plugin_loader.loaded_plugins:
            for plugin_name, plugin in self.plugin_loader.loaded_plugins.items():
                row = ctk.CTkFrame(plugins_list_frame, fg_color=UI_INNER, corner_radius=8)
                row.pack(fill="x", pady=3)
                info = ctk.CTkFrame(row, fg_color="transparent")
                info.pack(side="left", fill="both", expand=True, padx=10, pady=8)
                ctk.CTkLabel(info, text=f"🧩 {plugin.name} v{plugin.version}",
                             font=("Arial", 12, "bold"), anchor="w").pack(anchor="w")
                ctk.CTkLabel(info, text=f"{plugin.description} (автор: {plugin.author})",
                             font=("Arial", 10), text_color=UI_MUTED, anchor="w").pack(anchor="w")
                btns = ctk.CTkFrame(row, fg_color="transparent")
                btns.pack(side="right", padx=10, pady=8)
                # Кнопки «Изменить»/«Удалить» — у КАЖДОГО плагина без условий:
                # список строится циклом по loaded_plugins, поэтому будущие
                # плагины получают их автоматически.
                def make_settings(pn=plugin_name):
                    def _open():
                        self._open_plugin_settings(pn)
                    return _open
                ctk.CTkButton(btns, text="✏️ Изменить", command=make_settings(),
                              width=90, fg_color="#A6953E").pack(side="left", padx=2)
                def make_delete(pn=plugin_name):
                    def _del():
                        self._uninstall_plugin(pn)
                    return _del
                ctk.CTkButton(btns, text="🗑️ Удалить", command=make_delete(),
                              width=90, fg_color="#E03E3E").pack(side="left", padx=2)
        else:
            ctk.CTkLabel(plugins_list_frame,
                         text="Плагины не установлены. Нажми '📦 Установить плагин из ZIP'.",
                         font=("Arial", 11), text_color=UI_MUTED).pack(pady=10)

        # === КАТАЛОГ ПЛАГИНОВ НА GITHUB ===
        catalog_header = ctk.CTkFrame(plugins_frame, fg_color="transparent")
        catalog_header.pack(fill="x", padx=15, pady=(10, 5))
        ctk.CTkLabel(catalog_header, text="🌐 Каталог на GitHub",
                     font=("Arial", 12, "bold"), text_color="#4A9EFF").pack(side="left")
        ctk.CTkButton(catalog_header, text="🔄 Обновить каталог",
                      command=self._plugin_catalog_refresh,
                      fg_color="#1F6AA5", width=180).pack(side="right", padx=2)
        self.plugin_catalog_frame = ctk.CTkFrame(plugins_frame, fg_color="transparent")
        self.plugin_catalog_frame.pack(fill="x", padx=15, pady=(0, 10))
        self._render_plugin_catalog(self._load_cached_catalog())

        scroll = scrolls["Лог"]
        # === ЛОГ ===
        log_frame = ctk.CTkFrame(scroll, fg_color=UI_CARD, corner_radius=10)
        log_frame.pack(fill="both", expand=True, padx=20, pady=10)
        ctk.CTkLabel(log_frame, text="📋 Лог:", font=("Arial", 12, "bold")).pack(
            anchor="w", padx=15, pady=(10, 5))
        self.settings_log = ctk.CTkTextbox(log_frame, font=("Consolas", 11), height=150)
        self.settings_log.pack(fill="both", expand=True, padx=15, pady=(0, 10))
        self.settings_log.insert("end", "Готово.\n")
        check_connection()

    def _on_llm_toggle(self, enabled):
        self.settings_manager.set("llm_enabled", enabled)
        if enabled:
            if self.llm_mgr.is_available():
                self.settings_log_msg("✅ LLM доступен, прогреваю модель...")
                threading.Thread(target=self.llm_mgr.warmup, daemon=True).start()
            else:
                self.settings_log_msg("⚠️ LLM недоступен! Проверь настройки бэкенда.")
        else:
            self.settings_log_msg("🧠 Агент выключен")

    def test_agent(self):
        if not self.llm_mgr.is_available():
            self.settings_log_msg("❌ LLM недоступен. Проверь настройки бэкенда.")
            return
        test_phrases = [
            "сколько будет 234 умножить на 567",
            "какая сегодня погода в Москве",
            "курс доллара",
            "кто такой Пушкин",
            "найди рецепт борща",
        ]
        for phrase in test_phrases:
            self.settings_log_msg(f"🧪 Тест: '{phrase}'")
        def _run():
            for i, phrase in enumerate(test_phrases):
                if i > 0:
                    # Задержка между тестами, чтобы не упереться в rate limit
                    time.sleep(15)
                result = self.llm_mgr.agent_query(
                    phrase,
                    tools_schema=self.tool_mgr.get_tools_schema(),
                    tool_executor=self.tool_mgr.execute_tool)
                if result:
                    if result["type"] == "text_response":
                        self.settings_log_msg(f"  ✅ Ответ: {result['text']}")
                    elif result["type"] == "tool_calls":
                        tools_called = [tr["tool"] for tr in result["tool_results"]]
                        self.settings_log_msg(f"  ✅ Вызваны инструменты: {tools_called}")
                        self.settings_log_msg(f"  📝 Ответ: {result['final_response']}")
                else:
                    self.settings_log_msg("  ❌ Ошибка (возможно, rate limit)")
        threading.Thread(target=_run, daemon=True).start()

    def settings_log_msg(self, msg):
        """Потокобезопасный вывод в лог настроек."""
        if not hasattr(self, "settings_log"):
            return
        try:
            # Проверяем, что виджет ещё существует
            if not self.settings_log.winfo_exists():
                return
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            # Используем after() для потокобезопасного обновления
            self.after(0, lambda: self._insert_log(ts, msg))
        except Exception:
            pass

    def _insert_log(self, ts, msg):
        """Вставка текста в лог (вызывается через after)."""
        try:
            if hasattr(self, "settings_log") and self.settings_log.winfo_exists():
                self.settings_log.insert("end", f"[{ts}] {msg}\n")
                self.settings_log.see("end")
        except Exception:
            pass

    def on_voice_changed(self, choice):
        voice_key = None
        for key, value in TTSManager.AVAILABLE_VOICES.items():
            if value == choice:
                voice_key = key
                break
        if voice_key:
            self.settings_manager.set("tts_voice", voice_key)
            self.tts.set_voice(voice_key)
            self.settings_log_msg(f"🎤 Голос: {choice}")
            self.tts.say("Привет! Это тест нового голоса.")

    def test_tts(self):
        self.settings_log_msg("🔊 Тестирую TTS...")
        if self.tts_enabled:
            self.tts.say("Привет! Это тест голосовой озвучки.")

    def test_face_recognition(self):
        if not self.face_manager.is_owner_registered():
            self.settings_log_msg("❌ Лицо не зарегистрировано.")
            return
        self.settings_log_msg("📷 Тестирую распознавание лица...")
        threading.Thread(target=self._test_face_thread, daemon=True).start()

    def _test_face_thread(self):
        recognized, conf = self.face_manager.recognize_owner(timeout=10)
        if recognized:
            self.settings_log_msg(f"✅ Лицо распознано! Уверенность: {conf:.2%}")
        else:
            self.settings_log_msg("❌ Лицо не распознано.")

    def test_voice_biometric(self):
        if not self.voice_bio.is_enrolled():
            self.settings_log_msg("❌ Голос не зарегистрирован.")
            return
        self.settings_log_msg("🎤 Тестирую голосовой отпечаток...")
        was_paused = False
        if self.engine and self.engine.is_alive():
            self.engine.pause()
            was_paused = True
        try:
            recognized, score = self.voice_bio.verify(seconds=4)
            if recognized:
                self.settings_log_msg(f"✅ Это ваш голос! Совпадение: {score:.3f}")
            else:
                self.settings_log_msg(f"❌ Голос не совпал: {score:.3f}")
        finally:
            if was_paused:
                self.engine.resume()

    def test_challenge_response(self):
        if not self.voice_bio.is_enrolled():
            self.settings_log_msg("❌ Голос не зарегистрирован.")
            return
        if not self.engine or not self.engine.is_alive():
            self.settings_log_msg("⚠️ Сначала нажмите СТАРТ.")
            return
        self.settings_log_msg("🔐 Тестирую challenge-response...")
        threading.Thread(target=self._test_challenge_thread, daemon=True).start()

    def _test_challenge_thread(self):
        self.engine.pause()
        try:
            ok, info = self.voice_bio.verify_with_challenge(self.engine.model, seconds=8)
            if ok:
                self.settings_log_msg(f"✅ Проверка пройдена! score={info['score']}")
            else:
                self.settings_log_msg(f"❌ Проверка не пройдена: {info}")
        except Exception as e:
            self.settings_log_msg(f"❌ Ошибка: {e}")
        finally:
            self.engine.resume()

    def register_owner_dialog(self):
        import tkinter.messagebox as mb
        if mb.askyesno(
            "Регистрация лица",
            "Откроется окно камеры.\n\nПРОБЕЛ = снимок (нужно 5)\nQ = отмена\n\nНачать?"):
            self.log("🎥 Запускаю регистрацию лица...", "info")
            threading.Thread(target=self._register_owner_thread, daemon=True).start()

    def _register_owner_thread(self):
        success = self.face_manager.register_owner(num_samples=5)
        if success:
            self.log("✅ Лицо зарегистрировано!", "success")
        else:
            self.log("❌ Регистрация лица не удалась.", "error")

    def register_voice(self):
        self.log("🎤 Запускаю регистрацию голоса...", "info")
        threading.Thread(target=self._register_voice_thread, daemon=True).start()

    def _register_voice_thread(self):
        success = self.voice_bio.enroll(num_samples=5, seconds=4)
        if success:
            self.log("✅ Голос зарегистрирован!", "success")
        else:
            self.log("❌ Регистрация голоса не удалась.", "error")

    def _on_event(self, event_type, data):
        self.log(f"📡 Событие: {event_type} - {data.get('title', data.get('process', ''))}", "info")

    # ---------- Каталог плагинов на GitHub ----------

    def _load_cached_catalog(self):
        try:
            if PLUGIN_CATALOG_CACHE.exists():
                data = json.loads(PLUGIN_CATALOG_CACHE.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("plugins"), list):
                    return data
        except Exception:
            pass
        return None

    def _fetch_plugin_catalog(self):
        resp = requests.get(PLUGIN_CATALOG_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
            raise ValueError("Неверный формат каталога плагинов")
        PLUGIN_CATALOG_CACHE.parent.mkdir(parents=True, exist_ok=True)
        PLUGIN_CATALOG_CACHE.write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data

    def _plugin_catalog_refresh(self):
        import tkinter.messagebox as mb
        try:
            data = self._fetch_plugin_catalog()
        except Exception as e:
            self.settings_log_msg(f"❌ Не удалось обновить каталог плагинов: {e}")
            mb.showerror("Каталог плагинов", f"Не удалось загрузить каталог с GitHub:\n{e}")
            return
        self.settings_log_msg(f"✅ Каталог плагинов обновлён: {len(data['plugins'])} шт.")
        self._render_plugin_catalog(data)

    def _installed_plugins_by_folder(self):
        result = {}
        if self.plugin_loader:
            for plugin in self.plugin_loader.loaded_plugins.values():
                folder = getattr(plugin, "plugin_dir", None)
                if folder is not None:
                    result[Path(folder).name] = plugin
        return result

    def _render_plugin_catalog(self, data):
        frame = getattr(self, "plugin_catalog_frame", None)
        if frame is None:
            return
        for widget in frame.winfo_children():
            widget.destroy()
        if not data or not data.get("plugins"):
            ctk.CTkLabel(frame,
                         text="Каталог ещё не загружен. Нажми «🔄 Обновить каталог».",
                         font=("Arial", 11), text_color=UI_MUTED).pack(pady=8)
            return
        installed = self._installed_plugins_by_folder()
        for entry in data["plugins"]:
            folder = str(entry.get("folder") or entry.get("id") or "")
            local = installed.get(folder)
            row = ctk.CTkFrame(frame, fg_color=UI_INNER, corner_radius=8)
            row.pack(fill="x", pady=3)
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, padx=10, pady=8)
            ctk.CTkLabel(info, text=f"🧩 {entry.get('name', folder)} v{entry.get('version', '?')}",
                         font=("Arial", 12, "bold"), anchor="w").pack(anchor="w")
            ctk.CTkLabel(info, text=str(entry.get("description", "")),
                         font=("Arial", 10), text_color=UI_MUTED, anchor="w").pack(anchor="w")
            if local is None:
                def make_install(e=entry):
                    return lambda: self._install_plugin_from_catalog(e)
                ctk.CTkButton(row, text="⬇️ Установить", command=make_install(),
                              width=120, fg_color="#2CC985").pack(side="right", padx=10, pady=8)
            elif str(getattr(local, "version", "")) != str(entry.get("version", "")):
                def make_update(e=entry):
                    return lambda: self._install_plugin_from_catalog(e)
                ctk.CTkButton(row, text="🔄 Обновить", command=make_update(),
                              width=120, fg_color="#E08A2C").pack(side="right", padx=10, pady=8)
            else:
                ctk.CTkLabel(row, text="✅ Установлен", font=("Arial", 11),
                             text_color="#2CC985").pack(side="right", padx=10, pady=8)

    def _install_plugin_from_catalog(self, entry):
        import hashlib
        import tkinter.messagebox as mb
        if not self.plugin_loader:
            mb.showerror("Ошибка", "Система плагинов недоступна")
            return
        name = entry.get("name") or entry.get("id") or "плагин"
        folder = str(entry.get("folder") or entry.get("id") or "")
        url = str(entry.get("download_url") or "")
        if not folder or not url:
            mb.showerror("Ошибка", "В каталоге нет ссылки для этого плагина")
            return
        installed = self._installed_plugins_by_folder().get(folder)
        action_word = "Обновить" if installed else "Установить"
        if not mb.askyesno(f"{action_word} плагин",
                           f"{action_word} плагин '{name}' v{entry.get('version', '?')} "
                           f"из каталога GitHub?\n\nПлагин выполнится с вашими правами "
                           f"и сможет менять файлы на компьютере."):
            return
        try:
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            payload = resp.content
        except Exception as e:
            self.settings_log_msg(f"❌ Скачивание плагина не удалось: {e}")
            mb.showerror("Ошибка", f"Не удалось скачать плагин:\n{e}")
            return
        if len(payload) > 5 * 1024 * 1024:
            mb.showerror("Ошибка", "Файл плагина слишком большой (>5 МБ)")
            return
        expected_sha = str(entry.get("sha256") or "")
        if expected_sha:
            actual_sha = hashlib.sha256(payload).hexdigest()
            if actual_sha.lower() != expected_sha.lower():
                self.settings_log_msg("❌ Контрольная сумма плагина не совпала, установка отменена")
                mb.showerror("Ошибка", "Контрольная сумма (SHA-256) не совпала. Установка отменена.")
                return
        zip_path = DATA_DIR / "plugin_download.zip"
        try:
            zip_path.parent.mkdir(parents=True, exist_ok=True)
            zip_path.write_bytes(payload)
        except Exception as e:
            mb.showerror("Ошибка", f"Не удалось сохранить файл плагина:\n{e}")
            return
        if installed is not None:
            if not self.plugin_loader.uninstall_plugin(installed.name):
                mb.showerror("Ошибка", "Не удалось удалить старую версию плагина")
                return
        success = self.plugin_loader.install_plugin_from_zip(str(zip_path))
        if success:
            self.settings_log_msg(f"✅ Плагин '{name}' установлен из каталога")
            for widget in self.winfo_children():
                if isinstance(widget, ctk.CTkToplevel):
                    widget.destroy()
            self.open_settings()
        else:
            self.settings_log_msg(f"❌ Ошибка установки плагина '{name}'")
            mb.showerror("Ошибка", "Не удалось установить плагин. См. лог.")

    def _install_plugin_from_zip(self):
        import tkinter.messagebox as mb
        if not self.plugin_loader:
            mb.showerror("Ошибка", "Система плагинов недоступна")
            return
        zip_path = filedialog.askopenfilename(
            title="Выберите ZIP-архив плагина",
            filetypes=[("ZIP архивы", "*.zip"), ("Все файлы", "*.*")],
            parent=self)
        if not zip_path:
            return
        if mb.askyesno("Установка плагина",
                       f"Установить плагин из:\n{zip_path}\n\n"
                       f"Плагин будет распакован в папку plugins/"):
            success = self.plugin_loader.install_plugin_from_zip(zip_path)
            if success:
                self.settings_log_msg("✅ Плагин установлен. Перезагрузите настройки.")
                mb.showinfo("Успех", "Плагин установлен! Закройте и откройте настройки.")
            else:
                self.settings_log_msg("❌ Ошибка установки плагина")
                mb.showerror("Ошибка", "Не удалось установить плагин. См. лог.")

    def _uninstall_plugin(self, plugin_name):
        import tkinter.messagebox as mb
        if not self.plugin_loader:
            return
        if mb.askyesno("Удаление плагина",
                       f"Удалить плагин '{plugin_name}'?\n\n"
                       f"Все файлы плагина будут удалены безвозвратно."):
            success = self.plugin_loader.uninstall_plugin(plugin_name)
            if success:
                self.settings_log_msg(f"🗑️ Плагин '{plugin_name}' удалён")
                for widget in self.winfo_children():
                    if isinstance(widget, ctk.CTkToplevel):
                        widget.destroy()
                self.open_settings()
            else:
                self.settings_log_msg(f"❌ Ошибка удаления плагина '{plugin_name}'")

    def _open_plugin_settings(self, plugin_name):
        if not self.plugin_loader:
            return
        plugin = self.plugin_loader.get_plugin(plugin_name)
        if not plugin:
            return
        if not plugin.get_config_schema():
            import tkinter.messagebox as mb
            mb.showinfo("Настройки плагина",
                        f"У плагина '{plugin.name}' нет настраиваемых параметров.")
            return
        win = ctk.CTkToplevel(self)
        win.title(f"⚙️ Настройки: {plugin.name}")
        win.geometry("500x400")
        win.transient(self)
        ctk.CTkLabel(win, text=f"⚙️ Настройки плагина '{plugin.name}'",
                     font=("Arial", 14, "bold")).pack(pady=(20, 10))
        schema = plugin.get_config_schema()
        vars_dict = {}
        for key, spec in schema.items():
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=5)
            ctk.CTkLabel(row, text=f"{spec.get('label', key)}:",
                         font=("Arial", 11)).pack(side="left", padx=5)
            value = plugin.config.get(key, spec.get("default", ""))
            var_type = spec.get("type", "string")
            if var_type == "boolean":
                var = ctk.BooleanVar(value=bool(value))
                ctk.CTkCheckBox(row, text="", variable=var).pack(side="left", padx=5)
            elif var_type == "number":
                var = ctk.DoubleVar(value=float(value) if value else 0.0)
                ctk.CTkEntry(row, textvariable=var, width=150).pack(side="left", padx=5)
            else:
                var = ctk.StringVar(value=str(value))
                ctk.CTkEntry(row, textvariable=var, width=300).pack(side="left", padx=5)
            vars_dict[key] = (var, var_type)
        def save():
            for key, (var, var_type) in vars_dict.items():
                if var_type == "boolean":
                    plugin.config[key] = var.get()
                elif var_type == "number":
                    plugin.config[key] = var.get()
                else:
                    plugin.config[key] = var.get()
            plugin._save_config()
            self.settings_log_msg(f"✅ Настройки плагина '{plugin.name}' сохранены")
            win.destroy()
        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(pady=20)
        ctk.CTkButton(btn_frame, text="💾 Сохранить", command=save,
                      fg_color="#2CC985", width=150).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="❌ Отмена", command=win.destroy,
                      fg_color="#E03E3E", width=120).pack(side="left", padx=5)

    def _on_close(self):
        if self.settings_manager.get("close_to_tray", True):
            self.withdraw()
        else:
            self.quit_app()

    def quit_app(self):
        self.log("👋 Завершение работы...", "system")
        if self.engine and self.engine.is_alive():
            self.engine.stop()
        if self.event_manager:
            self.event_manager.stop()
        if self.tray_manager:
            self.tray_manager.stop()
        if self.tts:
            self.tts.say(None)
        self.llm_mgr.stop_local_backend()
        self.quit()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = App()
    app.mainloop()
