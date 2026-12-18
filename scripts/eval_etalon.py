import csv
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import db
import model
import search

ETALON_PATH = os.path.join(ROOT, "data", "etalon.csv")
CARDS_PATH = os.path.join(ROOT, "data", "cards.csv")
QUESTIONS_PATH = os.path.join(ROOT, "src", "Данные_нормативка", "questions.csv")


def load_etalon(path):
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def load_verified():
    with tempfile.TemporaryDirectory() as folder:
        db_path = os.path.join(folder, "eval.sqlite")
        db.init_db(db_path, CARDS_PATH, QUESTIONS_PATH)
        return db.get_cards(db_path, verified_only=True)


def is_own(row):
    return row["свой"].strip().lower() == "да"


def outcome(row, found):
    expected = row["карточка"].strip()
    ids = []
    for card in found:
        ids.append(card["card_id"])
    if len(ids) == 0:
        if is_own(row):
            return "пусто"
        return "отказ"
    if is_own(row) and ids == [expected]:
        return "нужная"
    return "чужая"


def clause_ok(row, found):
    if outcome(row, found) != "нужная":
        return False
    expected = row["пункт"].strip()
    return found[0]["clause_ref"].strip() == expected


def count_rows(rows, cards, finder):
    numbers = {
        "нужная": 0,
        "чужая": 0,
        "отказ": 0,
        "пункт": 0,
        "пусто": 0,
    }
    for row in rows:
        found = finder(row, cards)
        name = outcome(row, found)
        numbers[name] = numbers[name] + 1
        if clause_ok(row, found):
            numbers["пункт"] = numbers["пункт"] + 1
    return numbers


def word_finder(row, cards):
    return search.lookup(cards, row["вопрос"])[0]


def print_numbers(title, numbers):
    print(title)
    print("Нужная карточка: " + str(numbers["нужная"]))
    print("Чужая карточка: " + str(numbers["чужая"]))
    print("Честный отказ: " + str(numbers["отказ"]))
    print("Верный пункт: " + str(numbers["пункт"]))
    print("Своя тема, карточки нет: " + str(numbers["пусто"]))


def model_finder(path, cache):
    def finder(row, cards):
        found, effective = search.lookup(cards, row["вопрос"])
        if len(found) > 0:
            return found
        choice = model.choose_card(path, effective, cards, cache)
        if choice["card_id"] == "":
            return []
        chosen = []
        for card in cards:
            if card["card_id"] == choice["card_id"]:
                chosen.append(card)
        return chosen

    return finder


def main():
    rows = load_etalon(ETALON_PATH)
    cards = load_verified()
    print_numbers("Поиск по словам", count_rows(rows, cards, word_finder))

    # Подсказка не равна правильному ответу. Считаем её отдельно.
    missing = [row for row in rows if not word_finder(row, cards)]
    hints = [(row, search.suggestions(cards, search.correct_query(cards, row["вопрос"]))) for row in missing]
    own = [row for row, _ in hints if is_own(row)]
    hit = sum(is_own(row) and any(c["card_id"] == row["карточка"] for c in items)
              for row, items in hints)
    other = sum(bool(items) for row, items in hints if not is_own(row))
    print(f"Нужная карточка среди подсказок после пропуска: {hit} из {len(own)}")
    print(f"Подсказки вне охвата: {other} из {len(hints) - len(own)}")

    path = model.default_path(ROOT)
    if not model.enabled(path):
        print("Смысловой поиск выключен, второй подсчёт пропущен.")
        return 0

    print_numbers(
        "После модели на пустых вопросах",
        count_rows(rows, cards, model_finder(path, model.empty_cache())),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
