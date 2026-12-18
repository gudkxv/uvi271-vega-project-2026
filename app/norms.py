import os

os.environ["ANONYMIZED_TELEMETRY"] = "False"

MIN_SCORE = 0.87
MODEL_NAME = "intfloat/multilingual-e5-small"
COLLECTION = "ustav"
KEEP = 3


def default_path(root):
    env = os.environ.get("NORMS_PATH", "").strip()
    if env != "":
        return env
    return os.path.join(root, "data", "norms", "chroma")


def empty_cache():
    return {"loaded": False, "model": None, "collection": None}


def ready(path):
    return path != "" and os.path.isdir(path)


def clip(text):
    text = text.replace("\n", " ").strip()
    if len(text) <= 180:
        return text
    return text[:180]


def show_score(score):
    return str(round(score, 3))


def open_collection(path):
    import chromadb

    client = chromadb.PersistentClient(path=path)
    return client.get_collection(COLLECTION)


def open_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME, local_files_only=True)


def load(path, cache):
    if cache["loaded"]:
        return
    cache["loaded"] = True
    try:
        cache["model"] = open_model()
        cache["collection"] = open_collection(path)
    except Exception as error:
        print("База статей не открылась: " + str(error))
        cache["model"] = None
        cache["collection"] = None


def rows_of(found):
    rows = []
    ids = found["ids"][0]
    index = 0
    while index < len(ids):
        distance = found["distances"][0][index]
        meta = found["metadatas"][0][index]
        rows.append({
            "clause_ref": meta["clause_ref"],
            "source_url": meta["source_url"],
            "text": found["documents"][0][index],
            "score": 1 - distance,
        })
        index = index + 1
    return rows


def nearest(path, question, cache):
    if question.strip() == "" or not ready(path):
        return []
    load(path, cache)
    if cache["model"] is None or cache["collection"] is None:
        return []
    try:
        encoded = cache["model"].encode(
            ["query: " + question],
            normalize_embeddings=True,
        )
        vector = encoded[0].tolist()
        found = cache["collection"].query(
            query_embeddings=[vector],
            n_results=KEEP,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as error:
        print("База статей не ответила: " + str(error))
        return []
    return rows_of(found)


def find_articles(path, question, cache):
    kept = []
    for row in nearest(path, question, cache):
        if row["score"] >= MIN_SCORE:
            copy = dict(row)
            copy["text"] = clip(row["text"])
            copy["score_text"] = show_score(row["score"])
            kept.append(copy)
    return kept
