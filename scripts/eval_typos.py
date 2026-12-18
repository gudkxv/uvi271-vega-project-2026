"""Воспроизводимый тест на опечатки по карточкам без доступа к эталону."""

import re
from collections import Counter

from eval_etalon import load_verified, search


def cases(question):
    # Берём самое длинное значимое слово. Меняем букву в середине,
    # не затрагивая номера документов, коды и сокращения.
    words = [m for m in re.finditer(r"\b[а-яё]{6,}\b", question, re.I)
             if search.normalize(m.group()) not in search.FILLER]
    if not words:
        return
    match = max(words, key=lambda m: len(m.group()))
    word = match.group()
    i = len(word) // 2
    while i > 0 and word[i] == word[i+1]:
        i -= 1
    for name, typo in (
        ("пропуск", word[:i] + word[i+1:]),
        ("повтор", word[:i+1] + word[i:]),
        ("перестановка", word[:i] + word[i:i+2][::-1] + word[i+2:]),
        ("замена", word[:i] + ("ф" if word[i] != "ф" else "ж") + word[i+1:]),
    ):
        if typo != word:
            yield name, question[:match.start()] + typo + question[match.end():]


def main():
    cards = load_verified()
    total, before, after = Counter(), Counter(), Counter()
    unexpected = 0
    for card in cards:
        for name, query in cases(card["question"]):
            total[name] += 1
            original = search.find_cards(cards, query)
            found, _ = search.lookup(cards, query)
            expected = card["card_id"]
            before[name] += any(c["card_id"] == expected for c in original)
            hit = any(c["card_id"] == expected for c in found)
            after[name] += hit
            unexpected += bool(found) and not hit
    print("Нужная карточка в выдаче без исправления и с исправлением")
    for name in total:
        print(f"{name}: {before[name]} → {after[name]} из {total[name]}")
    print(f"Всего: {sum(before.values())} → {sum(after.values())} из {sum(total.values())}")
    print(f"Выдач только с чужими карточками после обработки: {unexpected}")


if __name__ == "__main__":
    main()
