import os
from threading import Lock

import search

FILE_NAME = "Vikhr-Qwen-2.5-1.5b-Instruct-Q4_K_M.gguf"


def default_path(root):
    env = os.environ.get("MODEL_PATH", "").strip()
    if env != "":
        return env
    return os.path.join(root, "models", FILE_NAME)


def empty_cache():
    return {
        "lock": Lock(),
        "loaded": False,
        "embedder_failed": False,
        "llm": None,
        "embedder": None,
        "vectors": None,
        "vector_key": "",
    }


def clip(text):
    text = text.replace("\n", " ").strip()
    if len(text) <= 160:
        return text
    return text[:160]


def build_prompt(question, cards):
    lines = []
    lines.append("Вопрос сотрудника:")
    lines.append(question.strip())
    lines.append("")
    lines.append("Карточки:")
    for card in cards:
        line = card["card_id"]
        line = line + " | " + card["clause_ref"]
        line = line + " | " + card["question"]
        line = line + " | " + clip(card["answer_text"])
        lines.append(line)
    lines.append("")
    lines.append("Напиши только id карточки из списка или слово ОТКАЗ.")
    return "\n".join(lines)


def card_fits(query, card):
    words = search.content_words(query)
    if len(words) == 0:
        return False
    text = card["question"] + " " + card["category"] + " " + card["keywords"] + " " + card["answer_text"]
    haystack = search.normalize(text)
    for word in words:
        if word in haystack:
            return True
    return False


def pick_card_id(answer, cards):
    if answer is None:
        return ""
    upper = answer.upper().replace("Ё", "Е")
    if "ОТКАЗ" in upper:
        return ""
    found = ""
    for card in cards:
        token = card["card_id"].upper()
        if token in upper:
            if found != "" and found != card["card_id"]:
                return ""
            found = card["card_id"]
    return found


def open_model(path):
    from llama_cpp import Llama

    return Llama(model_path=path, n_ctx=8192, verbose=False)


def ask_text(llm, question, cards):
    prompt = build_prompt(question, cards)
    result = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": "Ты выбираешь одну карточку справочника. Не придумывай новый пункт.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        max_tokens=24,
    )
    return result["choices"][0]["message"]["content"]


MEANING_MIN = 0.87
EMBED_NAME = "intfloat/multilingual-e5-small"


def card_text(card):
    return card["question"] + " " + card["keywords"]


def open_embedder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBED_NAME, local_files_only=True)


def remember_cards(cards, cache):
    if cache["embedder"] is None:
        cache["embedder"] = open_embedder()
    key = tuple((card["card_id"], card_text(card)) for card in cards)
    if cache["vector_key"] == key:
        return
    lines = []
    for card in cards:
        lines.append("passage: " + card_text(card))
    cache["vectors"] = cache["embedder"].encode(lines, normalize_embeddings=True)
    cache["vector_key"] = key


def best_meaning(question, cards, cache):
    remember_cards(cards, cache)
    encoded = cache["embedder"].encode(
        ["query: " + question],
        normalize_embeddings=True,
    )
    vector = encoded[0]
    best_score = -1
    best = None
    index = 0
    while index < len(cards):
        score = float(cache["vectors"][index] @ vector)
        if score > best_score:
            best_score = score
            best = cards[index]
        index = index + 1
    if best is None or best_score < MEANING_MIN:
        return ""
    if not card_fits(question, best):
        return ""
    return best["card_id"]


def enabled(path):
    return os.environ.get("VEGA_E5") == "1" or os.path.isfile(path)


def choose_card(path, question, cards, cache):
    missed = {"asked": False, "card_id": ""}
    if not question.strip() or not cards or not enabled(path):
        return missed
    # Категории меняют набор векторов. Защищаем выбор и обновление
    # одним замком, чтобы параллельный запрос не подменил индекс.
    with cache["lock"]:
        if not cache["embedder_failed"]:
            try:
                card_id = best_meaning(question, cards, cache)
                return {"asked": True, "card_id": card_id}
            except Exception as error:
                cache["embedder_failed"] = True
                print("Не удалось запустить поиск E5:", type(error).__name__)
        if not os.path.isfile(path):
            return missed
        return choose_with_gguf(path, question, cards, cache)


def choose_with_gguf(path, question, cards, cache):
    missed = {"asked": False, "card_id": ""}
    if not cache["loaded"]:
        cache["loaded"] = True
        try:
            cache["llm"] = open_model(path)
        except Exception as error:
            print("Модель не открылась: " + str(error))
            cache["llm"] = None
    if cache["llm"] is None:
        return missed
    try:
        answer = ask_text(cache["llm"], question, cards)
    except Exception as error:
        print("Модель не ответила: " + str(error))
        return {"asked": True, "card_id": ""}
    card_id = pick_card_id(answer, cards)
    if card_id == "":
        return {"asked": True, "card_id": ""}
    for card in cards:
        if card["card_id"] == card_id and card_fits(question, card):
            return {"asked": True, "card_id": card_id}
    return {"asked": True, "card_id": ""}
