import csv
import os
import sys

os.environ["ANONYMIZED_TELEMETRY"] = "False"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_PATH = os.path.join(ROOT, "data", "norms", "chroma")
ETALON_PATH = os.path.join(ROOT, "data", "etalon.csv")
MODEL_NAME = "intfloat/multilingual-e5-small"
COLLECTION = "ustav"


def clip(text):
    text = text.replace("\n", " ").strip()
    if len(text) <= 180:
        return text
    return text[:180]


def questions_from_etalon(path):
    found = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            mark = row["свой"].strip().lower()
            if mark == "нет":
                found.append(row["вопрос"])
    found.append("футбол")
    return found


def open_collection(path):
    import chromadb

    if not os.path.isdir(path):
        print("Базы ещё нет. Сначала: python3 scripts/build_norms.py")
        return None
    client = chromadb.PersistentClient(path=path)
    return client.get_collection(COLLECTION)


def open_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def search(collection, model, question):
    encoded = model.encode(["query: " + question], normalize_embeddings=True)
    vector = encoded[0].tolist()
    found = collection.query(
        query_embeddings=[vector],
        n_results=3,
        include=["documents", "metadatas", "distances"],
    )
    rows = []
    index = 0
    ids = found["ids"][0]
    while index < len(ids):
        distance = found["distances"][0][index]
        score = 1 - distance
        meta = found["metadatas"][0][index]
        rows.append({
            "clause_ref": meta["clause_ref"],
            "source_url": meta["source_url"],
            "text": found["documents"][0][index],
            "score": score,
        })
        index = index + 1
    return rows


def show_score(score):
    return str(round(score, 3))


def print_question(question, rows):
    print(question)
    for row in rows:
        print(row["clause_ref"] + "    " + show_score(row["score"]))
        print(row["source_url"])
        print(clip(row["text"]))
        print("")


def main():
    if len(sys.argv) > 1:
        questions = [" ".join(sys.argv[1:])]
    else:
        questions = questions_from_etalon(ETALON_PATH)

    collection = open_collection(CHROMA_PATH)
    if collection is None:
        return 1
    model = open_model()
    for question in questions:
        rows = search(collection, model, question)
        print_question(question, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
