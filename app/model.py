import os

import search

FILE_NAME = "Vikhr-Qwen-2.5-1.5b-Instruct-Q4_K_M.gguf"


def default_path(root):
    env = os.environ.get("MODEL_PATH", "").strip()
    if env != "":
        return env
    return os.path.join(root, "models", FILE_NAME)


def empty_cache():
    return {"loaded": False, "llm": None}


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
    words = search.words_of(query)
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

    return Llama(model_path=path, n_ctx=2048, verbose=False)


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


def choose_card(path, question, cards, cache):
    missed = {"asked": False, "card_id": ""}
    if question.strip() == "" or len(cards) == 0:
        return missed
    if path == "" or not os.path.exists(path):
        return missed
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
