"""Матчер голосовых триггеров в духе VoxCommando.

Синтаксис паттерна триггера (токены — слова, порядок важен, между токенами
допустимы другие слова):

    выключи комп                  — обычная фраза
    (выключи|выруби) (комп|компьютер)
                                  — группы альтернатив: срабатывает любая комбинация
    [пожалуйста] включи свет      — необязательное слово в квадратных скобках
    открой *                      — wildcard: всё после «открой» — payload
                                    (доступен команде как cmd["_payload"])

Поля команды primary/secondary: списки первичных и вторичных слов;
паттерн генерируется как «(primary...) (secondary...)» и матчится так же.

Старое поведение сохранено как фолбэк: простой триггер без спецсимволов
дополнительно проверяется подстрокой (например, «комп» найдётся в «компьютер»).
"""

import re

_WORD_RE = re.compile(r"[0-9a-zа-яё]+", re.IGNORECASE)
_SPECIAL_CHARS = set("()|*[]")


def tokenize(text):
    return _WORD_RE.findall((text or "").lower())


def _token_matches(token, word):
    """Токен совпадает со словом паттерна с учётом разговорных форм:
    «комп» матчится в «компы» и «компьютер», «компьютер» — в «комп»."""
    if token == word:
        return True
    short, long = (word, token) if len(word) <= len(token) else (token, word)
    return len(short) >= 4 and long.startswith(short)


# ---------- парсинг паттерна ----------

def _parse_seq(text, pos=0, stop=""):
    """Разобрать последовательность элементов до stop-символа. -> (elements, pos)."""
    elements = []
    n = len(text)
    while pos < n:
        ch = text[pos]
        if ch in stop:
            break
        if ch in " \t,\n-":
            pos += 1
            continue
        if ch == "(":
            alternatives = []
            pos += 1
            while pos < n and text[pos] != ")":
                alt, pos = _parse_seq(text, pos, stop=")|")
                alternatives.append(alt)
                if pos < n and text[pos] == "|":
                    pos += 1
                else:
                    break
            pos += 1  # закрывающая ')'
            elements.append(("alt", alternatives))
            continue
        if ch == "[":
            sub, pos = _parse_seq(text, pos + 1, stop="]")
            pos += 1  # ']'
            elements.append(("opt", sub))
            continue
        if ch == "*":
            elements.append(("wild",))
            pos += 1
            continue
        if ch == "|":
            break
        word_match = _WORD_RE.match(text, pos)
        if word_match:
            elements.append(("word", word_match.group(0).lower()))
            pos = word_match.end()
        else:
            pos += 1
    return elements, pos


def parse_pattern(pattern):
    elements, _ = _parse_seq(pattern or "")
    return elements


# ---------- матчинг (подпоследовательность с возвратом) ----------

def _match_elements(elements, tokens, ei=0, ti=0):
    """Сопоставить элементы с ti. -> (payload_tokens, end_ti) или None."""
    if ei >= len(elements):
        return [], ti
    element = elements[ei]
    kind = element[0]

    if kind == "wild":
        # wildcard пробует все длины (длинную раньше: хвостовой * забирает остаток,
        # срединный * откатывается, пока остаток паттерна не совпадёт)
        for end in range(len(tokens), ti - 1, -1):
            rest = _match_elements(elements, tokens, ei + 1, end)
            if rest is not None:
                return tokens[ti:end] + rest[0], rest[1]
        return None

    if kind == "opt":
        sub = _match_elements(element[1], tokens, 0, ti)
        if sub is not None:
            rest = _match_elements(elements, tokens, ei + 1, sub[1])
            if rest is not None:
                return sub[0] + rest[0], rest[1]
        return _match_elements(elements, tokens, ei + 1, ti)

    if kind == "word":
        word = element[1]
        for j in range(ti, len(tokens)):
            if _token_matches(tokens[j], word):
                rest = _match_elements(elements, tokens, ei + 1, j + 1)
                if rest is not None:
                    return rest
        return None

    if kind == "alt":
        for alternative in element[1]:
            sub = _match_elements(alternative, tokens, 0, ti)
            if sub is not None:
                rest = _match_elements(elements, tokens, ei + 1, sub[1])
                if rest is not None:
                    return sub[0] + rest[0], rest[1]
        return None

    return None


def match_pattern(pattern, text):
    """Сопоставить один паттерн с текстом. -> payload (строка, может быть пустой) или None."""
    elements = parse_pattern(pattern)
    if not elements:
        return None
    tokens = tokenize(text)
    if not tokens:
        return None
    result = _match_elements(elements, tokens)
    if result is None:
        return None
    return " ".join(result[0])


# ---------- триггеры команды ----------

def _generated_patterns(cmd):
    primary = [str(p).strip() for p in (cmd.get("primary") or []) if str(p).strip()]
    secondary = [str(s).strip() for s in (cmd.get("secondary") or []) if str(s).strip()]
    patterns = []
    if primary and secondary:
        patterns.append(f"({'|'.join(primary)}) ({'|'.join(secondary)})")
    elif primary:
        patterns.append(f"({'|'.join(primary)})")
    elif secondary:
        patterns.append(f"({'|'.join(secondary)})")
    return patterns


def match_command_triggers(cmd, text):
    """Проверить команду по всем её триггерам.

    -> payload (строка, возможно пустая) при совпадении, иначе None.
    Поля cmd: triggers (список паттернов), primary/secondary (списки слов).
    """
    if not isinstance(cmd, dict):
        return None
    text_lower = (text or "").lower()
    patterns = _generated_patterns(cmd) + [str(t) for t in (cmd.get("triggers") or [])]
    for pattern in patterns:
        if not pattern.strip():
            continue
        payload = match_pattern(pattern, text)
        if payload is not None:
            return payload
        # Фолбэк старой подстрочной логики для простых триггеров без спецсинтаксиса
        if not any(c in _SPECIAL_CHARS for c in pattern):
            if pattern.strip().lower() in text_lower:
                return ""
    return None


def describe_command_triggers(cmd):
    """Человекочитаемое описание триггеров команды для дерева/UI."""
    primary = [str(p).strip() for p in (cmd.get("primary") or []) if str(p).strip()]
    secondary = [str(s).strip() for s in (cmd.get("secondary") or []) if str(s).strip()]
    if primary or secondary:
        left = "/".join(primary) if primary else "…"
        right = "/".join(secondary) if secondary else "…"
        return f"{left} + {right}"
    return ", ".join(str(t) for t in (cmd.get("triggers") or []))
