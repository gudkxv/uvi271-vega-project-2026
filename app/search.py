"""Локальный поиск по полям проверенных карточек без текста ответа."""

import re
from collections import Counter
from functools import lru_cache
from math import log
from threading import local

import snowballstemmer

FILLER = {
    "какой", "какая", "какие", "какого", "каком", "какую", "какое", "каким", "какими",
    "что", "это", "как", "для", "при", "или", "без", "под", "кто", "где", "когда",
    "сколько", "если", "этот", "эта", "эти", "этой", "этого", "этом", "этих", "этим",
    "такой", "такая", "такое", "такие", "только", "уже", "еще", "чем", "чтобы",
    "про", "может", "могут", "надо", "нужно", "можно", "после", "перед", "через",
    "есть", "она", "они", "все", "между", "также", "тоже", "был", "была", "было",
    "были", "будет", "будут", "который", "которая", "которое", "которые",
    "каких", "какому", "случае", "случаях", "случая",
}


def normalize(text):
    return text.lower().replace("ё", "е")


def content_words(text):
    return [word for word in re.findall(r"[^\W_]{3,}", normalize(text)) if word not in FILLER]


_state = local()


@lru_cache(maxsize=8192)
def stem(word):
    # Стеммер хранит состояние текущего слова, у каждого потока свой экземпляр.
    if not hasattr(_state, "stemmer"):
        _state.stemmer = snowballstemmer.stemmer("russian")
    return _state.stemmer.stemWord(word)


def terms(text):
    return {stem(word) for word in content_words(text)}


@lru_cache(maxsize=512)
def index_fields(question, category, keywords):
    primary = terms(question + " " + keywords)
    return primary, primary | terms(category), normalize(question + " " + category + " " + keywords)


def find_cards(cards, query):
    words = content_words(query)
    wanted = {stem(word) for word in words}
    if not wanted:
        return []
    exact = []
    for card in cards:
        primary, all_terms, text = index_fields(card["question"], card["category"], card["keywords"])
        matched = wanted & all_terms
        # Сохраняем поиск по началу слова, например «переадрес».
        if all(stem(word) in all_terms or word in text for word in words):
            exact.append((len(matched & primary), dict(card, score=len(wanted))))
    exact.sort(key=lambda pair: (-pair[0], pair[1]["rank"]))
    return [card for _, card in exact]


# Близкие формулировки используются только для подсказок.
_GROUPS = (
    "сменить заменить поменять изменить смена замена изменение",
    "переадресовка переадресовать переадресация перенаправить перенаправление",
    "грузополучатель получатель", "грузоотправитель отправитель",
    "оштрафовать штраф", "задержка задержать задерживать",
    "опоздать опоздание просрочка просрочить",
    "отказ отказать откажут отказывать", "сведения данные информация",
    "неправильный неверный ошибочный недостоверный искажение исказить",
    "подтвердить подтверждение подтверждать", "рассчитать подсчитать расчет рассчитывать",
    "взвешивание перевеска взвесить перевесить", "масса вес",
    "платить оплачивать оплата плата заплатить", "пустой порожний",
    "прибытие прибыть приехать", "отправление отправка отправить",
    "доставить доставка", "прикладывать приложить прилагать",
    "простой простоя", "истечение истек закончился",
)
_ALIASES = {stem(word): stem(group.split()[0]) for group in _GROUPS for word in group.split()}


def concepts(tokens):
    return {_ALIASES.get(term, term) for term in tokens}


def one_edit(a, b):
    """Ровно одна вставка, замена, потеря или перестановка соседних букв."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) < len(b):
        a, b = b, a
    i = next((i for i in range(len(b)) if a[i] != b[i]), len(b))
    if len(a) != len(b):
        return a[i+1:] == b[i:]
    return a[i+1:] == b[i+1:] or (a[i:i+2][::-1] == b[i:i+2] and a[i+2:] == b[i+2:])


def correct_query(cards, query):
    """Словарь каждый раз соответствует доступным карточкам выбранной категории."""
    words = set()
    for card in cards:
        words.update(content_words(" ".join(card[k] for k in ("question", "category", "keywords"))))
    known = {stem(word) for word in words}
    candidates = sorted(word for word in words if len(word) >= 5 and word.isalpha())

    def fix(match):
        raw = match.group()
        word = normalize(raw)
        if word in FILLER or stem(word) in known or stem(word) in _ALIASES:
            return raw
        options = [item for item in candidates if one_edit(word, item)]
        # При неоднозначности учитываем остальные слова того же запроса.
        # Без контекста либо при нескольких вариантах ничего не подставляем.
        if len({stem(item) for item in options}) > 1:
            context = terms(query) - {stem(word)}
            if not context:
                return raw
            compatible = set()
            for card in cards:
                _, keys, _ = index_fields(card["question"], card["category"], card["keywords"])
                if context <= keys:
                    compatible.update(keys)
            options = [item for item in options if stem(item) in compatible]
        if not options or len({stem(item) for item in options}) != 1:
            return raw
        replacement = min(options, key=lambda item: abs(len(item) - len(word)))
        return replacement.capitalize() if raw.istitle() else replacement

    return re.sub(r"\b[а-яёА-ЯЁ]{5,35}\b", fix, query)


def lookup(cards, query, autocorrect=True):
    found = find_cards(cards, query)
    if found or not autocorrect:
        return found, query
    corrected = correct_query(cards, query)
    if corrected != query:
        found = find_cards(cards, corrected)
    return found, corrected


def suggestions(cards, query):
    wanted = concepts(terms(query))
    candidates = []
    counts = Counter()
    for card in cards:
        primary, all_terms, _ = index_fields(card["question"], card["category"], card["keywords"])
        keys = concepts(primary)
        counts.update(keys)
        matched = wanted & concepts(all_terms)
        if len(matched & keys) >= 2 and len(matched) * 2 >= len(wanted):
            candidates.append((card, matched, matched & keys))

    ranked = []
    # «Груз» и «вагон» встречаются повсюду. Для подсказки нужны
    # хотя бы два слова, уточняющих предмет вопроса.
    generic = concepts(terms("груз вагон делать срок перевозка перевозчик"))
    for card, matched, primary in candidates:
        if len(primary - generic) < 2 and matched != wanted:
            continue
        if all(counts[t] > max(1, len(cards) / 5) for t in primary):
            continue
        weight = sum((1 + log((len(cards) + 1) / (counts[t] + 1))) *
                     (1 if t in primary else 0.35) for t in sorted(matched))
        ranked.append((weight, card))
    if not ranked:
        return []
    best = max(weight for weight, _ in ranked)
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["rank"]))
    return [card for weight, card in ranked if weight >= 0.8 * best][:3]
