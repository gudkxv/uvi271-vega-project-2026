# Локальный справочник. Запуск: python3 app/app.py

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import db
import model
import norms
import search
import stats
from flask import Flask, jsonify, redirect, render_template, request, url_for


def create_app(cards_path, questions_path, db_path):
    application = Flask(__name__)
    application.config["CARDS_PATH"] = cards_path
    application.config["QUESTIONS_PATH"] = questions_path
    application.config["DB_PATH"] = db_path
    application.config["MODEL_PATH"] = model.default_path(ROOT)
    application.config["MODEL_CACHE"] = model.empty_cache()
    application.config["NORMS_PATH"] = norms.default_path(ROOT)
    application.config["NORMS_CACHE"] = norms.empty_cache()
    db.init_db(db_path, cards_path, questions_path)
    stats.init_stats(db_path)

    @application.context_processor
    def inject_stats():
        counts = stats.read_counts(application.config["DB_PATH"])
        return {"stats": counts}

    @application.get("/stats")
    def branch_stats():
        response = jsonify(stats.read_counts(application.config["DB_PATH"]))
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.route("/stats/reset", methods=["GET", "POST"])
    def reset_stats():
        stats.reset_counts(application.config["DB_PATH"])
        if request.method == "POST":
            response = jsonify(stats.read_counts(application.config["DB_PATH"]))
            response.headers["Cache-Control"] = "no-store"
            return response
        return redirect(url_for("home"))

    @application.get("/")
    def home():
        query = request.args.get("q", "").strip()
        verified = db.get_cards(application.config["DB_PATH"], verified_only=True)
        model_asked = False
        articles = []
        if query == "":
            found = verified
            mode = "list"
            if len(found) == 0:
                mode = "empty"
        else:
            found = search.find_cards(verified, query)
            if len(found) == 0:
                choice = model.choose_card(
                    application.config["MODEL_PATH"],
                    query,
                    verified,
                    application.config["MODEL_CACHE"],
                )
                model_asked = choice["asked"]
                chosen = None
                for card in verified:
                    if card["card_id"] == choice["card_id"]:
                        chosen = card
                if chosen is None:
                    articles = norms.find_articles(
                        application.config["NORMS_PATH"],
                        query,
                        application.config["NORMS_CACHE"],
                    )
                    if len(articles) == 0:
                        mode = "miss"
                        found = []
                    else:
                        mode = "norms"
                        found = []
                else:
                    mode = "model"
                    found = [chosen]
            else:
                mode = "found"
        if query != "":
            if mode == "found":
                stats.add_hit(application.config["DB_PATH"], "words")
            elif mode == "model":
                stats.add_hit(application.config["DB_PATH"], "model")
            elif mode == "norms":
                stats.add_hit(application.config["DB_PATH"], "rag")
            elif mode == "miss":
                stats.add_hit(application.config["DB_PATH"], "refuse")
        return render_template(
            "index.html",
            title="Поиск",
            query=query,
            cards=found,
            articles=articles,
            mode=mode,
            model_asked=model_asked,
        )

    @application.get("/card/<card_id>")
    def card_page(card_id):
        card = db.get_card(application.config["DB_PATH"], card_id)
        if card is None:
            return render_template("missing.html", title="Нет карточки"), 404
        if card["status"] != "проверено":
            return render_template("hidden.html", title="Карточка не подтверждена", card=card)
        return render_template("card.html", title="Карточка", card=card)

    @application.get("/g0")
    def g0_page():
        cards = db.get_cards(application.config["DB_PATH"], verified_only=False)
        return render_template("g0.html", title="Каталог Г0", cards=cards)

    @application.get("/edit")
    def edit_list():
        cards = db.get_cards(application.config["DB_PATH"], verified_only=False)
        return render_template("edit_list.html", title="Правка карточек", cards=cards)

    @application.post("/edit/reload")
    def reload_cards():
        db.init_db(
            application.config["DB_PATH"],
            application.config["CARDS_PATH"],
            application.config["QUESTIONS_PATH"],
        )
        return redirect(url_for("edit_list"))

    @application.route("/edit/<card_id>", methods=["GET", "POST"])
    def edit_card(card_id):
        card = db.get_card(application.config["DB_PATH"], card_id)
        if card is None:
            return render_template("missing.html", title="Нет карточки"), 404

        error = ""
        status_code = 200
        if request.method == "POST":
            answer_text = request.form.get("answer_text", "")
            applicability = request.form.get("applicability", "")
            keywords = request.form.get("keywords", "")
            status = request.form.get("status", "").strip()
            checked_by = request.form.get("checked_by", "").strip()
            saved = db.update_card(
                application.config["DB_PATH"],
                application.config["CARDS_PATH"],
                card_id,
                answer_text,
                applicability,
                keywords,
                status,
                checked_by,
            )
            if not saved:
                error = "Такого статуса нет. Оставьте черновик, проверено или устарело."
                status_code = 400
                card["answer_text"] = answer_text
                card["applicability"] = applicability
                card["keywords"] = keywords
                card["status"] = status
                card["checked_by"] = checked_by
            else:
                return redirect(url_for("edit_card", card_id=card_id, saved=1))

        saved_flag = request.args.get("saved") == "1"
        return render_template(
            "edit_form.html",
            title="Правка карточки",
            card=card,
            statuses=db.STATUSES,
            error=error,
            saved=saved_flag,
        ), status_code

    return application


def default_paths():
    cards_path = os.path.join(ROOT, "data", "cards.csv")
    questions_path = os.path.join(ROOT, "src", "Данные_нормативка", "questions.csv")
    db_path = os.path.join(ROOT, "data", "helper.sqlite")
    return cards_path, questions_path, db_path


if __name__ == "__main__":
    cards_path, questions_path, db_path = default_paths()
    application = create_app(cards_path, questions_path, db_path)
    application.run(host="127.0.0.1", port=5000)
