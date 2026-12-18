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


def suggestions(cards, query):
    wanted = terms(query)
    candidates = []
    counts = Counter()
    for card in cards:
        primary, all_terms, _ = index_fields(card["question"], card["category"], card["keywords"])
        counts.update(all_terms)
        matched = wanted & all_terms
        if len(matched) >= 2 and len(matched) * 2 >= len(wanted):
            candidates.append((card, matched, matched & primary))

    # Общих слов одной категории мало. Выделяем совпадения по редким
    # словам вопроса и ключевых слов, при близких оценках оставляем выбор.
    ranked = []
    for card, matched, primary in candidates:
        if len(primary) < 2 or all(counts[t] > max(1, len(cards) / 5) for t in primary):
            continue
        weight = sum((1 + log((len(cards) + 1) / (counts[t] + 1))) *
                     (1 if t in primary else 0.35) for t in sorted(matched))
        ranked.append((weight, card))
    if not ranked:
        return []
    best = max(weight for weight, _ in ranked)
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["rank"]))
    return [card for weight, card in ranked if weight >= 0.9 * best][:3]
