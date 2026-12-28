"""Нормализация и гуманизация текста для TTS (выделено из main.py)."""
import re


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


def _humanize_for_tts(text):
    """Подготовить текст к озвучке по-человечески: убрать markdown и служебные
    символы контекстно (звёздочка не произносится, косая черта в пути — пауза,
    дефис в слове остаётся дефисом, а минус — только у чисел и т.п.)."""
    if not text:
        return text
    # Блоки кода не озвучиваем
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    # Ссылки и картинки: остаётся только видимый текст
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)

    def _bare_url(match):
        domain = match.group(2)
        for known, spoken in ((".com", " "), (".ru", " "), (".org", " ")):
            domain = domain.replace(known, spoken)
        return " " + domain.replace("-", " ").replace(".", " ") + " "

    text = re.sub(r"(https?://)([a-zA-Z0-9.\-]+)", _bare_url, text)
    # Построчно: заголовки, цитаты, списки, таблицы, разделители
    cleaned_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.fullmatch(r"[-*_]{3,}", stripped):
            continue
        if "|" in line and stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if cells and all(set(c) <= set("-: ") for c in cells if c):
                continue
            cleaned_lines.append(", ".join(c for c in cells if c))
            continue
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"^\s*>\s?", "", line)
        line = re.sub(r"^\s*(?:[-*+•]\s+)", "", line)
        line = re.sub(r"^\s*\d+[.)]\s+", "", line)
        cleaned_lines.append(line)
    text = "\n".join(cleaned_lines)
    # Инлайн-разметка: жирное/курсив/код одной фразой
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    text = text.replace("*", "")  # оставшиеся звёздочки вслух не называются
    # Единицы измерения — до обработки слэша
    for old, new in (("м/с", "метров в секунду"), ("км/ч", "километров в час"),
                     ("мм рт. ст.", "миллиметров ртутного столба")):
        text = text.replace(old, new)
    # Числа и диапазоны: «10-20» читается как «от 10 до 20», минус — только у чисел
    text = re.sub(r"(\d+)\s*[-–—]\s*(\d+)", r"от \1 до \2", text)
    text = re.sub(r"(?<![\w\d])-(\d+)", r"минус \1", text)
    # Тире с пробелами — пауза-запятая, а не «минус»
    text = re.sub(r"\s[-–—]\s", ", ", text)
    # Слэш контекстно: «и/или» -> «или», пути и слова — пауза
    text = text.replace("и/или", "или")
    text = re.sub(r"\s*/\s*", " ", text)
    text = text.replace("\\", " ")
    text = text.replace("_", " ")
    # Эмодзи и служебные символы не озвучиваем
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = re.sub(r"[~^|<>{}\[\]§•·→←↑↓↔»«]", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def normalize_for_tts(text):
    if not text:
        return text
    text = _humanize_for_tts(text)
    tech_dict = {
        'wi-fi': 'вай фай', 'wifi': 'вай фай', 'email': 'имейл',
        'password': 'пароль', 'login': 'логин', 'username': 'юзернейм',
        'http': 'аш тэ тэ пэ', 'https': 'аш тэ тэ пэ эс',
        'url': 'ю ар эл', 'ip': 'ай пи', 'api': 'а пи ай',
        'usb': 'ю эс би', 'ssd': 'эс эс ди', 'hdd': 'аш ди ди',
        'cpu': 'си пи ю', 'gpu': 'джи пи ю', 'ram': 'рам',
        'os': 'о эс', 'pc': 'пи си', 'mac': 'мак',
        'linux': 'линукс', 'windows': 'виндоус',
        'c#': 'си шарп', 'f#': 'эф шарп', '.net': 'точка нет',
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

    text_lower = text_lower.replace('°c', ' градусов').replace('°', ' градусов')
    text_lower = text_lower.replace('℃', ' градусов')
    # Процент — только после числа/слова; плюс — только как знак перед числом/словом.
    # Дефис внутри слов не трогаем (минус/диапазоны обработаны в _humanize_for_tts).
    text_lower = re.sub(r"(?<=\w)%", " процентов", text_lower).replace("%", "")
    text_lower = re.sub(r"\+\s*(?=\w)", "плюс ", text_lower).replace("+", " ")
    text_lower = text_lower.replace("=", " равно ")
    text_lower = text_lower.replace("\\", " ")
    text_lower = text_lower.replace("@", " ")  # адреса уже раскрыты выше в «собака … точка …»
    text_lower = text_lower.replace("#", " ")
    text_lower = text_lower.replace("$", "доллар")
    text_lower = text_lower.replace("&", " и ")
    text_lower = text_lower.replace("*", "")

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



