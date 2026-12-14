import csv
import os
import sys

os.environ["ANONYMIZED_TELEMETRY"] = "False"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import norms

ETALON_PATH = os.path.join(ROOT, "data", "etalon.csv")


def questions_from_etalon(path):
    found = []
    with open(path, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            mark = row["свой"].strip().lower()
            if mark == "нет":
                found.append(row["вопрос"])
    found.append("футбол")
    return found


def print_question(question, rows):
    print(question)
    if len(rows) == 0:
        print("Статей нет")
        print("")
        return
    for row in rows:
        line = row["clause_ref"] + "    " + norms.show_score(row["score"])
        if row["score"] < norms.MIN_SCORE:
            line = line + "    ниже порога"
        print(line)
        print(row["source_url"])
        print(norms.clip(row["text"]))
        print("")


def main():
    if len(sys.argv) > 1:
        questions = [" ".join(sys.argv[1:])]
    else:
        questions = questions_from_etalon(ETALON_PATH)

    path = norms.default_path(ROOT)
    if not norms.ready(path):
        print("Базы ещё нет. Сначала: python3 scripts/build_norms.py")
        return 1
    cache = norms.empty_cache()
    for question in questions:
        rows = norms.nearest(path, question, cache)
        print_question(question, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
