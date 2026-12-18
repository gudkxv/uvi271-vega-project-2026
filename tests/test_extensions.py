"""Проверки без сети, весов моделей и записи в рабочий каталог данных."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import app
import db
import model
import search
import websearch


LEGAL = """
<div class="search_result"><h3><a href="/doc/123/">Акт <b>123</b></a></h3>
<p>Фрагмент &lt;script&gt;опасно&lt;/script&gt;</p></div>
<div class="search_result"><h3><a href="/doc/123/#part">Дубль</a></h3></div>
<div class="search_result"><h3><a href="javascript:alert(1)">Подмена</a></h3></div>
""".encode()
MINTRANS = """
<div id="total-search"></div>
<div class="news-list-item"><a class="news-text" href="/press-center/news/5">Новость</a></div>
<div class="document-list-item"><span class="date-span">1 января</span>
<a href="/documents/7/11"><br></a><p class="download-item-text">Приказ</p></div>
""".encode()


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        cards, questions, _ = app.default_paths()
        self.site = app.create_app(cards, questions, os.path.join(folder.name, "test.sqlite"))
        self.site.config.update(TESTING=True, WEB_ENABLED=True, NORMS_PATH="", MODEL_PATH="")
        self.client = self.site.test_client()
        self.token = BeautifulSoup(self.client.get("/web").data, "html.parser").select_one("[name=token]")["value"]

    def web(self, q):
        return self.client.post("/web", data={"q": q, "token": self.token})

    @patch("websearch.fetch")
    def test_local_is_private(self, fetch):
        self.client.get("/?q=секретный-запрос")
        self.client.get("/g0")
        self.client.get("/ustav?q=штраф")
        page = self.client.get("/web?q=секретный-запрос")
        self.assertNotIn("секретный-запрос", page.text)
        self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(self.client.post("/web", data={"q": "запрос"}).status_code, 403)
        for q in ["   ", "я", "а" * 181]:
            self.assertIn("Введите от", self.web(q).text)
        self.site.config["WEB_ENABLED"] = False
        self.assertEqual(self.web("Груз").status_code, 403)
        self.assertNotIn('href="/web"', self.client.get("/").text)
        self.assertEqual(self.client.get("/stats").json["web"], 0)
        fetch.assert_not_called()

    @patch("websearch.fetch")
    def test_search_and_stats(self, fetch):
        fetch.side_effect = lambda url: LEGAL if "legalacts.ru" in url else MINTRANS
        response = self.web("груз & вагон")
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="https://legalacts.ru/doc/123/"', response.text)
        self.assertIn("Фрагмент &lt;script&gt;", response.text)
        self.assertNotIn("Дубль", response.text)
        self.assertNotIn("Подмена", response.text)
        self.assertLess(response.text.index("Приказ"), response.text.index("Новость"))
        self.assertEqual(fetch.call_count, 2)
        for call in fetch.call_args_list:
            self.assertEqual(list(parse_qs(urlsplit(call.args[0]).query).values()), [["груз & вагон"]])
        self.assertEqual(self.client.get("/stats").json, dict(words=0, model=0, rag=0, refuse=0, web=1))
        self.assertEqual(self.client.post("/stats/reset").json["web"], 0)

    @patch("websearch.fetch")
    def test_partial_outage_and_empty(self, fetch):
        def fake(url):
            if "legalacts.ru" in url:
                raise TimeoutError
            return MINTRANS
        fetch.side_effect = fake
        page = self.web("вагон").text
        self.assertIn("Не удалось загрузить", page)
        self.assertIn("Приказ", page)
        fetch.side_effect = None
        fetch.return_value = b'<form action="/search/"></form><div id="total-search"></div>'
        self.assertEqual(self.web("вагон").text.count("ничего не найдено"), 2)
        fetch.return_value = b"<html>blocked</html>"
        self.assertEqual(self.web("вагон").text.count("Не удалось загрузить"), 2)

    def test_relevance(self):
        page = MINTRANS.replace("Новость".encode(), "Сроки доставки".encode())
        results = websearch.parse(websearch.PORTALS[1], page, "срок доставки")
        self.assertEqual(results[0]["title"], "Сроки доставки")
        self.assertFalse(results[0]["partial"])
        self.assertTrue(results[1]["partial"])

    def test_links_and_limit(self):
        for url in ["//example.org/doc", "https://legalacts.ru@example.org", "data:text/html,x",
                    "https://legalacts.ru.example.org", "/\\example.org", "https://[bad"]:
            self.assertIsNone(websearch.safe_url("legalacts.ru", url))
        listing = b"".join(LEGAL.replace(b"123", str(i).encode()) for i in range(10))
        self.assertEqual(len(websearch.parse(websearch.PORTALS[0], listing)), 5)

    def test_charter(self):
        for query in ["33", "СТ.33", "статья 33 Устава", "ст. 2.1"]:
            response = self.client.get("/", query_string={"q": query}, follow_redirects=True)
            self.assertEqual(response.request.path, "/ustav/" + ("2.1" if "2.1" in query else "33"))
            self.assertIn("01.09.2026", response.text)
        self.assertIn("Исчисление срока доставки", self.client.get("/ustav/33").text)
        self.assertIn("/ustav/33", self.client.get("/ustav?q=исчисление+срока+доставки").text)
        self.assertIn("/ustav/33", self.client.get("/card/C003").text)
        self.assertNotIn("/ustav/26", self.client.get("/card/C057").text)
        self.assertEqual(self.client.get("/ustav/999").status_code, 404)
        self.assertIn("не найдена", self.client.get("/?q=статья+999", follow_redirects=True).text)

    @patch.dict(os.environ, {"VEGA_E5": "0"})
    def test_filter_and_suggestions(self):
        response = self.client.get("/", query_string={"category": "Сроки доставки"})
        self.assertIn("/card/C003", response.text)
        self.assertNotIn("/card/C057", response.text)
        self.assertIn("/card/C057", self.client.get("/?q=переадресовках").text)
        page = self.client.get("/?q=переадресовка+заявление+неизвестно").text
        self.assertIn("Похожие темы", page)
        self.assertIn("Подходящей проверенной карточки нет", page)
        self.assertIn("/card/C057", page)
        self.assertEqual(self.client.get("/stats").json["refuse"], 1)

    def test_all_catalog_questions(self):
        cards = db.get_cards(self.site.config["DB_PATH"], verified_only=True)
        for card in cards:
            self.assertIn(card["card_id"], [item["card_id"] for item in search.find_cards(cards, card["question"])])

    @patch.dict(os.environ, {"VEGA_E5": "1"})
    @patch("model.best_meaning", return_value="C057")
    def test_e5_without_gguf(self, meaning):
        self.assertEqual(model.choose_card("", "запрос", [{}], model.empty_cache())["card_id"], "C057")
        meaning.assert_called_once()

    @patch("model.open_embedder")
    def test_vector_cache_follows_edits(self, embedder):
        cache = model.empty_cache()
        cards = [{"card_id": "C1", "question": "тема", "keywords": "вагон"}]
        model.remember_cards(cards, cache)
        model.remember_cards(cards, cache)
        cards[0]["keywords"] = "вагон отправка"
        model.remember_cards(cards, cache)
        self.assertEqual(embedder.return_value.encode.call_count, 2)


if __name__ == "__main__":
    unittest.main()
