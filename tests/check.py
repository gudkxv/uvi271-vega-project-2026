# Проверки справочника. Запуск из корня проекта: python3 tests/check.py

import csv
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import app as site
import db
import model
import norms
import search

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import baseline
import metrics


def check(condition, message):
    if not condition:
        raise SystemExit("Не прошла проверка: " + message)


def write_csv(path, fieldnames, rows):
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def make_card(card_id, question_id, answer, status, keywords, clause):
    return {
        "card_id": card_id,
        "question_id": question_id,
        "document_title": "Тестовый документ",
        "act_number": "тест",
        "edition": "не сверена",
        "source_url": "https://example.com/doc",
        "clause_ref": clause,
        "answer_text": answer,
        "applicability": "СЕКРЕТ_УСЛОВИЕ",
        "keywords": keywords,
        "status": status,
        "checked_at": "",
        "checked_by": "",
    }


def make_question(question_id, category, question):
    return {
        "question_id": question_id,
        "category": category,
        "question": question,
    }


def build_client(folder, cards, questions):
    cards_path = os.path.join(folder, "cards.csv")
    questions_path = os.path.join(folder, "questions.csv")
    db_path = os.path.join(folder, "helper.sqlite")
    write_csv(cards_path, db.CARD_FIELDS, cards)
    write_csv(questions_path, ["question_id", "category", "question"], questions)
    application = site.create_app(cards_path, questions_path, db_path)
    return application.test_client(), cards_path


def check_baseline():
    log_path = os.path.join(ROOT, "src", "Данные_нормативка", "requests_log.csv")
    questions_path = os.path.join(ROOT, "src", "Данные_нормативка", "questions.csv")
    summary = baseline.summarize(log_path, questions_path)
    check(summary["requests"] == 14000, "всего обращений")
    check(summary["minutes"] == 994054, "всего минут")
    check(summary["top_requests"] == 7032, "обращения топ-10")
    check(summary["top_minutes"] == 505516, "минуты топ-10")
    check(summary["top_lawyer"] == 1634, "обращения топ-10 с юристом")

    ids = []
    for item in summary["top"]:
        ids.append(item["question_id"])
    check(
        ids == ["Q057", "Q011", "Q039", "Q041", "Q036", "Q012", "Q025", "Q028", "Q003", "Q017"],
        "порядок десяти вопросов",
    )

    cards = db.read_csv(os.path.join(ROOT, "data", "cards.csv"))
    card_ids = []
    for card in cards:
        card_ids.append(card["question_id"])
        check(card["status"] == "проверено", "статус " + card["card_id"] + " должен быть проверено")
        check(card["checked_by"] == "Юрист Юристыч", "проверяющий " + card["card_id"])
    check(card_ids[:10] == ids, "первые десять карточек идут как топ-10")
    check(len(card_ids) == 50, "в справочнике пятьдесят карточек")
    next_ids = [
        "Q008", "Q023", "Q015", "Q046", "Q056", "Q007", "Q050", "Q059", "Q048", "Q030",
        "Q040", "Q014", "Q009", "Q062", "Q005", "Q060", "Q013", "Q058", "Q055", "Q029",
        "Q067", "Q047", "Q019", "Q031", "Q020", "Q032", "Q010", "Q037", "Q024", "Q006",
        "Q026", "Q035", "Q001", "Q054", "Q063", "Q004", "Q033", "Q018", "Q016", "Q027",
    ]
    check(card_ids[10:] == next_ids, "следующие сорок карточек идут по времени журнала")
    print("Точка отсчёта совпала с запиской, карточки проверены.")


def check_search():
    cards = [
        {
            "rank": 1,
            "question": "С какого момента приём груза",
            "category": "Сроки",
            "keywords": "штемпель",
            "answer_text": "этот текст не ищем",
        },
        {
            "rank": 2,
            "question": "С какого момента прием вагона",
            "category": "Сроки",
            "keywords": "",
            "answer_text": "аварийная карточка только в ответе",
        },
        {
            "rank": 3,
            "question": "Штраф за накладную",
            "category": "Штрафы",
            "keywords": "общийтермин",
            "answer_text": "",
        },
    ]
    cards[0]["keywords"] = "штемпель общийтермин"

    both = search.find_cards(cards, "общийтермин")
    check(len(both) == 2, "одинаковый счёт показывает обе карточки")
    check(both[0]["rank"] == 1 and both[1]["rank"] == 3, "ничья сортируется по порядку тем")

    one = search.find_cards(cards, "штемпель")
    check(len(one) == 1, "лучший счёт оставляет одну карточку")
    check(one[0]["score"] == 1, "счёт равен числу найденных слов")

    yo = search.find_cards(cards, "прием груза")
    check(len(yo) == 1 and yo[0]["rank"] == 1, "буква ё не мешает поиску")

    check(len(search.find_cards(cards, "и в на")) == 0, "короткие слова не ищутся")
    check(len(search.find_cards(cards, "аварийная")) == 0, "текст ответа в поиск не входит")
    print("Поиск работает.")


def check_pages():
    folder = tempfile.mkdtemp()
    cards = [
        make_card("c-ok", "Q1", "ГОТОВЫЙ_ОТВЕТ", "проверено", "доставка штемпель", "статья 33"),
        make_card("c-draft", "Q2", "СКРЫТЫЙ_ОТВЕТ", "черновик", "черновикслово", "пункт 9"),
        make_card("c-old", "Q3", "СТАРЫЙ_ОТВЕТ", "устарело", "устарелослово", "пункт 8"),
    ]
    questions = [
        make_question("Q1", "Сроки", "Когда начинается доставка груза"),
        make_question("Q2", "Акты", "Что такое скрытый черновик темы"),
        make_question("Q3", "Акты", "Старая норма про вагон"),
    ]
    client, cards_path = build_client(folder, cards, questions)

    home = client.get("/").get_data(as_text=True)
    check("Когда начинается доставка груза" in home, "проверенная тема видна на главной")
    check("СКРЫТЫЙ_ОТВЕТ" not in home, "черновик не виден на главной")
    check("Что такое скрытый черновик темы" not in home, "вопрос черновика не виден на главной")

    found = client.get("/?q=доставка").get_data(as_text=True)
    check("ГОТОВЫЙ_ОТВЕТ" not in found, "в списке поиска нет текста ответа")
    check("Когда начинается доставка груза" in found, "поиск находит проверенную карточку")
    check("Совпало слов" in found, "поиск показывает счёт")

    missed = client.get("/?q=подводная+лодка").get_data(as_text=True)
    check("Подходящей проверенной карточки нет" in missed, "пустой поиск говорит, что карточки нет")
    check("ГОТОВЫЙ_ОТВЕТ" not in missed, "пустой поиск не подставляет ответ")

    hidden = client.get("/card/c-draft").get_data(as_text=True)
    check("СКРЫТЫЙ_ОТВЕТ" not in hidden, "страница черновика не показывает ответ")
    check("Карточка не подтверждена" in hidden, "черновик объясняет, что ответа нет")

    old = client.get("/card/c-old").get_data(as_text=True)
    check("СТАРЫЙ_ОТВЕТ" not in old, "устаревшая карточка не показывает ответ")
    check("Карточка устарела" in old, "устаревшая карточка это говорит")

    ready = client.get("/card/c-ok").get_data(as_text=True)
    check("ГОТОВЫЙ_ОТВЕТ" in ready, "проверенная карточка показывает ответ")
    check("статья 33" in ready, "проверенная карточка показывает пункт")

    edit = client.get("/edit/c-draft").get_data(as_text=True)
    check("СКРЫТЫЙ_ОТВЕТ" in edit, "правка показывает черновик")
    check("только для этого компьютера" in edit, "правка предупреждает, что пароля нет")

    g0 = client.get("/g0").get_data(as_text=True)
    check("ГОТОВЫЙ_ОТВЕТ" not in g0, "Г0 не показывает ответ")
    check("СЕКРЕТ_УСЛОВИЕ" not in g0, "Г0 не показывает условия")
    check("статья 33" in g0, "Г0 показывает пункт")
    check("Тестовый документ" in g0, "Г0 показывает документ")

    missing = client.get("/card/нет-такой")
    check(missing.status_code == 404, "неизвестная карточка — это 404")

    bad = client.post(
        "/edit/c-draft",
        data={
            "answer_text": "СКРЫТЫЙ_ОТВЕТ",
            "applicability": "СЕКРЕТ_УСЛОВИЕ",
            "keywords": "черновикслово",
            "status": "готово",
            "checked_by": "",
        },
    )
    check(bad.status_code == 400, "чужой статус не сохраняется")

    saved = client.post(
        "/edit/c-draft",
        data={
            "answer_text": "СКРЫТЫЙ_ОТВЕТ стал ответом",
            "applicability": "СЕКРЕТ_УСЛОВИЕ",
            "keywords": "черновикслово",
            "status": "проверено",
            "checked_by": "Иванов",
        },
        follow_redirects=True,
    )
    saved_text = saved.get_data(as_text=True)
    check("Сохранено" in saved_text, "сохранение подтверждается")
    home_after = client.get("/").get_data(as_text=True)
    check("Что такое скрытый черновик темы" in home_after, "после проверки тема видна сотруднику")
    card_after = client.get("/card/c-draft").get_data(as_text=True)
    check("СКРЫТЫЙ_ОТВЕТ стал ответом" in card_after, "после проверки ответ открыт")
    check("Иванов" in card_after, "на карточке есть, кто проверил")

    rows = db.read_csv(cards_path)
    for row in rows:
        if row["card_id"] == "c-draft":
            row["clause_ref"] = "ПУНКТ-ПРОВЕРКА-99"
    write_csv(cards_path, db.CARD_FIELDS, rows)
    client.post("/edit/reload")
    g0_after = client.get("/g0").get_data(as_text=True)
    check("ПУНКТ-ПРОВЕРКА-99" in g0_after, "перечитать CSV подхватывает пункт")

    page = client.get("/").get_data(as_text=True)
    check("Поиск по словам" in page, "блок статистики на странице")
    check("Поиск модели по смыслу" in page, "блок статистики: модель")
    check("Поиск модели в RAG" in page, "блок статистики: RAG")
    check("Честный отказ" in page, "блок статистики: отказ")
    check("Сбросить" in page, "под статистикой есть сброс")
    counts = client.get("/stats").get_json()
    check(counts["words"] == 1, "поиск по словам посчитан один раз")
    check(counts["refuse"] == 1, "пустой поиск посчитан как отказ")
    check(counts["model"] == 0, "поиск по словам не считается моделью")
    check(counts["rag"] == 0, "поиск по словам не считается RAG")
    home_again = client.get("/stats").get_json()
    check(home_again["words"] == 1, "страница статистики сама счёт не увеличивает")
    cleared = client.post("/stats/reset").get_json()
    check(cleared["words"] == 0, "сброс обнуляет поиск по словам")
    check(cleared["model"] == 0, "сброс обнуляет модель")
    check(cleared["rag"] == 0, "сброс обнуляет RAG")
    check(cleared["refuse"] == 0, "сброс обнуляет отказ")

    shutil.rmtree(folder)
    print("Страницы скрывают черновик, Г0 без ответа, правка меняет статус.")


def check_real_site():
    folder = tempfile.mkdtemp()
    cards_path = os.path.join(folder, "cards.csv")
    shutil.copy(os.path.join(ROOT, "data", "cards.csv"), cards_path)
    questions_path = os.path.join(ROOT, "src", "Данные_нормативка", "questions.csv")
    db_path = os.path.join(folder, "helper.sqlite")
    application = site.create_app(cards_path, questions_path, db_path)
    client = application.test_client()

    home = client.get("/").get_data(as_text=True)
    check("Проверенных карточек пока нет" not in home, "проверенные темы видны на главной")
    check("В каких случаях перевозчик может отказать в переадресовке?" in home, "карточка переадресовки на главной")

    found = client.get("/?q=переадресовка").get_data(as_text=True)
    check("В каких случаях перевозчик может отказать в переадресовке?" in found, "поиск находит проверенную карточку")
    check("Подходящей проверенной карточки нет" not in found, "проверенная карточка не прячется")

    missed = client.get("/?q=подводная+лодка").get_data(as_text=True)
    check("Подходящей проверенной карточки нет" in missed, "чужой вопрос без модели остаётся отказом")
    check("Этот вопрос не найден" not in missed, "без файла модели отказ не ссылается на неё")

    g0 = client.get("/g0").get_data(as_text=True)
    check("пункт 26" in g0, "Г0 показывает пункт по переадресовке")
    check("Каталог Г0" in g0, "страница Г0 подписана")

    edit = client.get("/edit/C057").get_data(as_text=True)
    check("Юрист Юристыч" in edit, "правка показывает учебную отметку")
    check("проверено" in edit, "правка показывает статус проверено")

    shutil.rmtree(folder)
    print("Настоящие карточки: проверенные видны в поиске, Г0 показывает пункт.")


def check_metrics():
    code, lines = metrics.check_file(os.path.join(ROOT, "data", "protocol.csv"))
    check(code == 0, "протокол проекта читается")

    empty_folder = tempfile.mkdtemp()
    empty_path = os.path.join(empty_folder, "protocol.csv")
    write_csv(empty_path, metrics.COLUMNS, [])
    code, lines = metrics.check_file(empty_path)
    text = "\n".join(lines)
    check(code == 0, "пустой протокол не считается ошибкой")
    check("Протокол пустой" in text, "пустой протокол об этом пишет")
    shutil.rmtree(empty_folder)

    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "protocol.csv")
    rows = [
        {
            "номер": "1",
            "вариант": "G0",
            "секунды": "100",
            "карточка": "",
            "ответ": "а",
            "пункт": "а",
            "верно": "да",
            "причина": "",
        },
        {
            "номер": "2",
            "вариант": "Г0",
            "секунды": "200",
            "карточка": "",
            "ответ": "б",
            "пункт": "б",
            "верно": "нет",
            "причина": "",
        },
        {
            "номер": "1",
            "вариант": "Г1",
            "секунды": "40",
            "карточка": "C003",
            "ответ": "в",
            "пункт": "в",
            "верно": "да",
            "причина": "",
        },
        {
            "номер": "2",
            "вариант": "Г1",
            "секунды": "80",
            "карточка": "C003",
            "ответ": "г",
            "пункт": "г",
            "верно": "нет",
            "причина": "неверный пункт",
        },
    ]
    write_csv(path, metrics.COLUMNS, rows)
    code, lines = metrics.check_file(path)
    text = "\n".join(lines)
    check(code == 0, "заполненный протокол читается")
    check("Г0: верных 1 из 2. Неверных пунктов: 0." in text, "счёт Г0")
    check("Г1: верных 1 из 2. Неверных пунктов: 1." in text, "счёт Г1 и плохого пункта")
    check("Среднее время успешного ответа: 100.0 с." in text, "среднее Г0")
    check("Среднее время успешного ответа: 40.0 с." in text, "среднее Г1")
    check("Г1 быстрее Г0 на 60.0%" in text, "сравнение времени")
    shutil.rmtree(folder)
    print("Метрики считаются, пустой протокол не ломает запуск.")


def check_card_fits():
    card = {
        "question": "В каких случаях перевозчик может отказать в переадресовке?",
        "category": "Переадресовка",
        "keywords": "переадресовка отказ",
        "answer_text": "Перевозчик может отказать, если нет возможности.",
    }
    check(model.card_fits("футбол", card) == False, "чужое слово не открывает карточку")
    check(model.card_fits("переадресовка груза", card) == True, "слово карточки оставляет карточку")
    print("Чужое слово не проходит к карточке.")


def check_model():
    folder = tempfile.mkdtemp()
    cards = [
        make_card("c-ok", "Q1", "ГОТОВЫЙ_ОТВЕТ", "проверено", "доставка штемпель", "статья 33"),
    ]
    questions = [
        make_question("Q1", "Сроки", "Когда начинается доставка груза"),
    ]
    client, cards_path = build_client(folder, cards, questions)
    original = model.choose_card

    def fake(path, question, cards_in, cache):
        if "отказ" in question:
            return {"asked": True, "card_id": ""}
        if "найди" in question:
            return {"asked": True, "card_id": "c-ok"}
        return {"asked": True, "card_id": "нет-такой"}

    model.choose_card = fake
    try:
        refused = client.get("/?q=просьба+отказ").get_data(as_text=True)
        check("Подходящей проверенной карточки нет" in refused, "ответ ОТКАЗ оставляет страницу отказа")
        check("Этот вопрос не найден" in refused, "отказ модели написан на странице")
        check("ГОТОВЫЙ_ОТВЕТ" not in refused, "отказ модели не показывает ответ")

        picked = client.get("/?q=найди+карточку").get_data(as_text=True)
        check("По словам карточка не нашлась" in picked, "известный id показывает выбор модели")
        check("Когда начинается доставка груза" in picked, "модель открывает существующую карточку")

        foreign = client.get("/?q=чужая+тема").get_data(as_text=True)
        check("Подходящей проверенной карточки нет" in foreign, "выдуманный id не открывает карточку")
        check("Этот вопрос не найден" in foreign, "чужой id считается отказом")
        check("ГОТОВЫЙ_ОТВЕТ" not in foreign, "чужой id не показывает чужой ответ")
        counts = client.get("/stats").get_json()
        check(counts["model"] == 1, "выбор модели увеличивает свой счётчик")
        check(counts["refuse"] == 2, "отказ модели увеличивает честный отказ")
        check(counts["rag"] == 0, "отказ без статей не считается RAG")
    finally:
        model.choose_card = original

    shutil.rmtree(folder)
    print("Модель на пустом поиске: отказ, верный id и чужой id.")


def check_norms():
    folder = tempfile.mkdtemp()
    cards = [
        make_card("c-ok", "Q1", "ГОТОВЫЙ_ОТВЕТ", "проверено", "доставка штемпель", "статья 33"),
    ]
    questions = [
        make_question("Q1", "Сроки", "Когда начинается доставка груза"),
    ]
    client = build_client(folder, cards, questions)[0]
    original_find = norms.find_articles
    original_choice = model.choose_card

    def fake_choice(path, question, cards_in, cache):
        return {"asked": True, "card_id": ""}

    def fake_find(path, question, cache):
        if "пусто" in question:
            return []
        return [{
            "clause_ref": "статья 38",
            "source_url": "http://pravo.gov.ru/proxy/ips/?docbody=&nd=102079676",
            "text": "хранятся бесплатно в течение двадцати четырех часов",
            "score_text": "0.876",
        }]

    norms.find_articles = fake_find
    model.choose_card = fake_choice
    try:
        hit = client.get("/?q=хранение+на+станции").get_data(as_text=True)
        check("статья 38" in hit, "список показывает статью")
        check("pravo.gov.ru" in hit, "список показывает ссылку")
        check("Это не проверенная карточка" in hit, "статья не выдаётся за карточку")
        check("ГОТОВЫЙ_ОТВЕТ" not in hit, "список не подставляет ответ карточки")
        check("Этот вопрос не найден" not in hit, "найденная статья не считается отказом")

        empty = client.get("/?q=пусто+совсем").get_data(as_text=True)
        check("Этот вопрос не найден" in empty, "пустой список остаётся отказом")
        check("статья 38" not in empty, "пустой список не показывает статью")
        check("ГОТОВЫЙ_ОТВЕТ" not in empty, "пустой список не подставляет ответ")
        counts = client.get("/stats").get_json()
        check(counts["rag"] == 1, "найденные статьи увеличивают RAG")
        check(counts["refuse"] == 1, "пустой список статей увеличивает отказ")
        check(counts["model"] == 0, "статьи не считаются выбором карточки")
    finally:
        norms.find_articles = original_find
        model.choose_card = original_choice

    shutil.rmtree(folder)
    print("После карточки: список статей или отказ.")


def main():
    os.environ["MODEL_PATH"] = os.path.join(tempfile.gettempdir(), "vega-test-no-model.gguf")
    os.environ["NORMS_PATH"] = os.path.join(tempfile.gettempdir(), "vega-test-no-norms")
    check_baseline()
    check_search()
    check_pages()
    check_real_site()
    check_metrics()
    check_card_fits()
    check_model()
    check_norms()
    print("Все проверки прошли.")


if __name__ == "__main__":
    main()
