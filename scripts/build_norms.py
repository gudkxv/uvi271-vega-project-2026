import csv
import os
import re

os.environ["ANONYMIZED_TELEMETRY"] = "False"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_PATH = os.path.join(ROOT, "data", "norms", "18-fz.txt")
CHUNKS_PATH = os.path.join(ROOT, "data", "norms", "chunks.csv")
CHROMA_PATH = os.path.join(ROOT, "data", "norms", "chroma")

DOCUMENT_TITLE = "Устав железнодорожного транспорта РФ"
ACT_NUMBER = "Федеральный закон от 10.01.2003 № 18-ФЗ"
SOURCE_URL = "http://pravo.gov.ru/proxy/ips/?docbody=&nd=102079676"
MODEL_NAME = "intfloat/multilingual-e5-small"
COLLECTION = "ustav"

HEADING = re.compile(r"(?m)^(Статья\s+\d+(?:\s+\d+)?\.)")


def one_line(text):
    return " ".join(text.split())


def numbers_in(heading):
    found = []
    current = ""
    for char in heading:
        if char.isdigit():
            current = current + char
        else:
            if current != "":
                found.append(current)
                current = ""
    if current != "":
        found.append(current)
    return found


def clause_ref(heading):
    numbers = numbers_in(heading)
    if len(numbers) >= 2:
        return "статья " + numbers[0] + "." + numbers[1]
    return "статья " + numbers[0]


def chunk_id(clause):
    number = clause.replace("статья ", "")
    return "ustav-" + number


def split_articles(text):
    matches = list(HEADING.finditer(text))
    articles = []
    index = 0
    while index < len(matches):
        start = matches[index].start()
        if index + 1 < len(matches):
            end = matches[index + 1].start()
        else:
            end = len(text)
        heading = matches[index].group(1)
        clause = clause_ref(heading)
        articles.append({
            "chunk_id": chunk_id(clause),
            "clause_ref": clause,
            "document_title": DOCUMENT_TITLE,
            "act_number": ACT_NUMBER,
            "source_url": SOURCE_URL,
            "text": one_line(text[start:end]),
        })
        index = index + 1
    return articles


def write_chunks(path, articles):
    fields = [
        "chunk_id",
        "clause_ref",
        "document_title",
        "act_number",
        "source_url",
        "text",
    ]
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for article in articles:
            writer.writerow(article)


def open_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def vectors_of(model, articles):
    lines = []
    for article in articles:
        lines.append("passage: " + article["text"])
    encoded = model.encode(lines, normalize_embeddings=True)
    vectors = []
    for vector in encoded:
        vectors.append(vector.tolist())
    return vectors


def write_chroma(path, articles, vectors):
    import chromadb

    os.makedirs(path, exist_ok=True)
    client = chromadb.PersistentClient(path=path)
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    collection = client.create_collection(
        name=COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    ids = []
    documents = []
    metadatas = []
    for article in articles:
        ids.append(article["chunk_id"])
        documents.append(article["text"])
        metadatas.append({
            "clause_ref": article["clause_ref"],
            "document_title": article["document_title"],
            "act_number": article["act_number"],
            "source_url": article["source_url"],
        })
    collection.add(
        ids=ids,
        documents=documents,
        metadatas=metadatas,
        embeddings=vectors,
    )
    return collection.count()


def main():
    with open(TEXT_PATH, encoding="utf-8") as file:
        text = file.read()
    articles = split_articles(text)
    if len(articles) == 0:
        print("Статей не нашёл: " + TEXT_PATH)
        return 1
    write_chunks(CHUNKS_PATH, articles)
    print("Статей: " + str(len(articles)))
    print("Список: " + CHUNKS_PATH)
    print("Считаю векторы...")
    model = open_model()
    vectors = vectors_of(model, articles)
    count = write_chroma(CHROMA_PATH, articles, vectors)
    print("В базе: " + str(count))
    print("База: " + CHROMA_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
