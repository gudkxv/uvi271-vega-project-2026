# Локальный справочник. Запуск: python3 app/app.py

import argparse
import hashlib
import os
import re
import secrets
import sys
from pathlib import Path
from time import perf_counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import db
import model
import norms
import search
import stats
import websearch
from flask import Flask, abort, jsonify, make_response, redirect, render_template, request, url_for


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

    application.config["WEB_ENABLED"] = os.environ.get("VEGA_WEB", "1") != "0"
    application.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    web_token = secrets.token_urlsafe(32)
    feedback_token = secrets.token_urlsafe(32)
    charter = load_charter(Path(ROOT) / "data" / "norms")

    @application.after_request
    def privacy(response):
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.route("/web", methods=["GET", "POST"])
    def web():
        groups = []
        error = ""
        query = ""
        if request.method == "POST":
            if not application.config["WEB_ENABLED"]:
                abort(403)
            if not secrets.compare_digest(request.form.get("token", "").encode(), web_token.encode()):
                abort(403)
            query = " ".join(request.form.get("q", "").split())
            if not 3 <= len(query) <= websearch.MAX_QUERY:
                error = f"Введите от 3 до {websearch.MAX_QUERY} символов."
            else:
                groups = websearch.search(query)
                stats.add_hit(db_path, "web")
        return render_template(
            "web.html", title="Веб-поиск", query=query, groups=groups,
            error=error, token=web_token, max_query=websearch.MAX_QUERY,
        )

    @application.get("/ustav")
    def ustav():
        query = request.args.get("q", "").strip()
        number = article_number(query)
        if query and request.method == "GET":
            stats.add_hit(db_path, "charter")
        if number in charter:
            return redirect(url_for("article", number=number))
        needle = search.normalize(query)
        results = []
        for row in charter.values():
            text = row["text"]
            pos = search.normalize(text).find(needle)
            if pos < 0 or number:
                continue
            start = max(0, pos - 65)
            snippet = ("…" if start else "") + text[start:start + 215]
            if start + 215 < len(text):
                snippet += "…"
            results.append(dict(row, excerpt=snippet))
        return render_template("ustav.html", title="Устав", rows=results, query=query)

    @application.get("/ustav/<number>")
    def article(number):
        if number not in charter:
            abort(404)
        row = charter[number]
        return render_template("article.html", title=row["clause_ref"].capitalize(), row=row)

    @application.context_processor
    def inject_stats():
        counts = stats.read_counts(application.config["DB_PATH"])
        return {"stats": counts, "web_enabled": application.config["WEB_ENABLED"]}

    @application.get("/analytics")
    def analytics():
        period = request.args.get("period", "all")
        if period not in ("7", "30", "all"):
            abort(400)
        return render_template("analytics.html", title="Аналитика", period=period,
                               report=stats.report(db_path, period))

    @application.get("/stats")
    def branch_stats():
        response = jsonify(stats.read_counts(application.config["DB_PATH"]))
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.post("/stats/reset")
    def reset_stats():
        stats.reset_counts(db_path)
        return jsonify(stats.read_counts(db_path))

    @application.get("/")
    def home():
        started = perf_counter()
        query = request.args.get("q", "").strip()
        if len(query) > 300:
            abort(400)
        effective = query
        number = article_number(query)
        if number in charter:
            if request.method == "GET":
                stats.add_hit(db_path, "charter")
            return redirect(url_for("article", number=number))
        if number:
            return redirect(url_for("ustav", q=number))

        verified = db.get_cards(db_path, verified_only=True)
        categories = sorted({card["category"] for card in verified})
        category = request.args.get("category", "")
        if category and category in categories:
            verified = [card for card in verified if card["category"] == category]
        else:
            category = ""

        articles = []
        related = []
        model_asked = False
        found = verified
        mode = "list" if verified else "empty"
        if query:
            found, effective = search.lookup(
                verified, query, autocorrect=request.args.get("exact") != "1",
            )
            mode = "found"
            if not found:
                choice = model.choose_card(
                    application.config["MODEL_PATH"], effective, verified, application.config["MODEL_CACHE"],
                )
                model_asked = choice["asked"]
                found = [card for card in verified if card["card_id"] == choice["card_id"]]
                mode = "model"
            if not found:
                related = search.suggestions(verified, effective)
                if not category:
                    articles = norms.find_articles(
                        application.config["NORMS_PATH"], effective, application.config["NORMS_CACHE"],
                    )
                mode = "norms" if articles else "miss"
            branch = {"found": "words", "model": "model", "norms": "rag", "miss": "refuse"}
            elapsed_ms = (perf_counter() - started) * 1000
            if request.method == "GET":
                stats.add_hit(db_path, branch[mode], elapsed_ms, corrected=effective != query)

        return render_template(
            "index.html", title="Поиск", query=query, cards=found,
            articles=articles, mode=mode, model_asked=model_asked, related=related,
            category=category, categories=categories, effective=effective,
        )

    @application.route("/card/<card_id>", methods=["GET", "POST"])
    def card_page(card_id):
        card = db.get_card(application.config["DB_PATH"], card_id)
        if card is None:
            return render_template("missing.html", title="Нет карточки"), 404
        if card["status"] != "проверено":
            if request.method == "POST":
                abort(404)
            return render_template("hidden.html", title="Карточка не подтверждена", card=card)

        # У каждого браузера свой случайный ключ. В таблицу попадает только
        # хеш с ID карточки, поэтому оценки разных тем нельзя связать по ключу.
        browser = request.cookies.get("vega_feedback", "")
        new_browser = not re.fullmatch(r"[a-f0-9]{48}", browser)
        if new_browser:
            browser = secrets.token_hex(24)
        voter = hashlib.sha256(f"{card_id}:{browser}".encode()).hexdigest()
        if request.method == "POST":
            if new_browser or not secrets.compare_digest(
                    request.form.get("token", "").encode(), feedback_token.encode()):
                abort(403)
            choices = {"yes": 1, "no": 0, "clear": None}
            value = request.form.get("vote")
            if value not in choices:
                abort(400)
            rating = choices[value]
            stats.vote(db_path, card_id, voter, rating)
            if request.accept_mimetypes.best == "application/json":
                return jsonify(rating=rating)
        elif request.method == "GET":
            rating = stats.open_card(db_path, card_id, voter)
        else:
            rating = None
        number = article_number(card["clause_ref"])
        if "18-ФЗ" not in card["act_number"] or number not in charter:
            number = None
        response = make_response(render_template(
            "card.html", title="Карточка", card=card, number=number, rating=rating,
            feedback_token=feedback_token,
        ))
        if new_browser:
            response.set_cookie("vega_feedback", browser, max_age=31536000,
                                path="/card/", httponly=True, samesite="Lax")
        return response

    @application.get("/g0")
    def g0_page():
        cards = db.get_cards(application.config["DB_PATH"], verified_only=True)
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


def load_charter(folder):
    # В CSV статьи записаны в одну строку. Восстанавливаем абзацы,
    # только если они дословно совпадают со снимком из базы.
    text = (folder / "18-fz.txt").read_text(encoding="utf-8")
    blocks = re.split(r"(?m)(?=^Статья \d+(?: \d+)?\.)", text)
    paragraphs = {" ".join(block.split()): block.strip().split("\n\n") for block in blocks}
    articles = {}
    for row in db.read_csv(folder / "chunks.csv"):
        row["paragraphs"] = paragraphs.get(row["text"], [row["text"]])
        articles[row["clause_ref"].split()[-1]] = row
    return articles


def article_number(text):
    match = re.fullmatch(r"(?:(?:статья|ст\.?)\s*)?(\d{1,3}(?:\.\d+)?)(?:\s+устава)?", text, re.I)
    return match.group(1) if match else None


def default_paths():
    cards_path = os.path.join(ROOT, "data", "cards.csv")
    questions_path = os.path.join(ROOT, "src", "Данные_нормативка", "questions.csv")
    db_path = os.path.join(ROOT, "data", "helper.sqlite")
    return cards_path, questions_path, db_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Справочник Вега")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    cards_path, questions_path, db_path = default_paths()
    application = create_app(cards_path, questions_path, db_path)
    application.run(host="127.0.0.1", port=args.port)
