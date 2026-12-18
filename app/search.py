# Поиск без модели: карточка находится, только если в вопросе,
# категории и ключевых словах есть каждое значимое слово запроса.
# «срок» находится и внутри «сроки». Слова короче трёх букв пропускаем.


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


def words_of(text):
    found = []
    current = ""
    for char in normalize(text):
        if char.isalpha() or char.isdigit():
            current = current + char
        else:
            if len(current) > 2:
                found.append(current)
            current = ""
    if len(current) > 2:
        found.append(current)
    return found


def content_words(text):
    found = []
    for word in words_of(text):
        if word not in FILLER:
            found.append(word)
    return found


def score(query, card):
    query_words = content_words(query)
    if len(query_words) == 0:
        return 0

    haystack = normalize(card["question"] + " " + card["category"] + " " + card["keywords"])
    points = 0
    for word in query_words:
        if word in haystack:
            points = points + 1
    if points < len(query_words):
        return 0
    return points


def find_cards(cards, query):
    best = 0
    found = []
    for card in cards:
        points = score(query, card)
        if points > best:
            best = points
            copy = dict(card)
            copy["score"] = points
            found = [copy]
        elif points == best and points > 0:
            copy = dict(card)
            copy["score"] = points
            found.append(copy)

    def by_rank(item):
        return item["rank"]

    found.sort(key=by_rank)
    return found
