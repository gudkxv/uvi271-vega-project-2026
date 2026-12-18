"""Локальная выдача, аналитика и оценки на временной базе."""

import os
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import app
import db
import search
import stats


class InsightsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "test.sqlite")
        self.site = app.create_app(*app.default_paths()[:2], self.path)
        self.site.config.update(TESTING=True, MODEL_PATH="", NORMS_PATH="")
        self.client = self.site.test_client()
        self.cards = db.get_cards(self.path, verified_only=True)

    def report(self, period="all"):
        return stats.report(self.path, period)

    def token(self, client):
        page = client.get("/card/C057")
        return BeautifulSoup(page.data, "html.parser").select_one(".feedback [name=token]")["value"]

    def vote(self, token, value, client=None):
        return (client or self.client).post("/card/C057", data={"token": token, "vote": value},
                                            headers={"Accept": "application/json"})

    def test_spelling_and_context(self):
        for typo in ("переадресвка", "переадресвока", "переадреесовка", "переадресувка"):
            found, effective = search.lookup(self.cards, typo)
            self.assertEqual(effective, "переадресовка")
            self.assertIn("C057", [c["card_id"] for c in found])
        self.assertEqual(search.correct_query(self.cards, "прикытие"), "прикытие")
        self.assertEqual(search.correct_query(self.cards, "прикытие цистерн"), "прикрытие цистерн")
        self.assertEqual(search.correct_query(self.cards, "18-ФЗ 1006 ABC123 2.1"), "18-ФЗ 1006 ABC123 2.1")
        self.assertEqual(search.lookup(self.cards, "переадресовка")[1], "переадресовка")

    @patch.dict(os.environ, {"VEGA_E5": "0"})
    @patch("websearch.search")
    def test_correction_is_reversible_and_private(self, external):
        q = "срок доставик"
        page = self.client.get("/", query_string={"q": q})
        self.assertIn("срок доставки", page.text)
        self.assertIn("Искать как введено", page.text)
        page = self.client.get("/", query_string={"q": q, "exact": "1"})
        self.assertNotIn("Искать как введено", page.text)
        self.assertNotIn("Искать как введено", self.client.get("/", query_string={
            "q": "переадресвока", "category": "Сроки доставки",
        }).text)
        self.assertEqual(self.report()["corrected"], 1)
        self.assertEqual(self.report()["local"], 3)
        external.assert_not_called()
        with closing(db.connect(self.path)) as conn:
            self.assertNotIn(q, "\n".join(conn.iterdump()))

    def test_synonyms_are_only_suggestions(self):
        q = "неправильные данные в накладной"
        self.assertFalse(search.lookup(self.cards, q)[0])
        self.assertEqual(search.suggestions(self.cards, q)[0]["card_id"], "C041")
        self.assertEqual(search.suggestions(self.cards, "вагон груз футбол"), [])

    def test_vote_idempotence_and_persistence(self):
        token = self.token(self.client)
        for value in ("yes", "yes", "no"):
            self.assertEqual(self.vote(token, value).status_code, 200)
        report = self.report()
        self.assertEqual((report["yes"], report["no"], report["helpful"]), (0, 1, 0))
        self.assertEqual(report["cards"][0]["opens"], 1)
        second = self.site.test_client()
        self.vote(self.token(second), "yes", second)
        self.assertEqual(self.report()["helpful"], 50)
        self.client.post("/edit/reload")
        self.assertEqual(self.report()["helpful"], 50)
        page = BeautifulSoup(self.client.get("/card/C057").data, "html.parser")
        self.assertEqual(page.select_one(".feedback [value=no]")["aria-pressed"], "true")
        self.assertIsNone(self.vote(token, "clear").json["rating"])
        self.assertEqual(self.report()["helpful"], 100)

    def test_hidden_and_invalid_feedback(self):
        token = self.token(self.client)
        self.assertEqual(self.vote("bad", "yes").status_code, 403)
        self.assertEqual(self.vote(token, "other").status_code, 400)
        self.assertEqual(self.vote(token, "no", self.site.test_client()).status_code, 403)
        self.vote(token, "no")
        with closing(db.connect(self.path)) as conn, conn:
            conn.execute("UPDATE cards SET status='черновик' WHERE card_id='C057'")
        self.assertEqual(self.vote(token, "yes").status_code, 404)
        self.assertNotIn('class="feedback"', self.client.get("/card/C057").text)
        self.assertEqual(self.report()["cards"], [])
        self.assertIsNone(self.report()["helpful"])

    def test_search_volume_and_times(self):
        for branch, elapsed in (("words", 1), ("words", 4), ("model", 9), ("refuse", 6),
                                ("web", 900), ("charter", 0)):
            stats.add_hit(self.path, branch, elapsed)
        r = self.report()
        self.assertEqual((r["total"], r["local"], r["refused"], r["average"]), (6, 4, 25, 5))
        self.assertEqual(sum(r["series"].values()), 6)
        self.assertEqual(self.client.get("/analytics").status_code, 200)
        self.assertEqual(self.client.get("/analytics?period=bad").status_code, 400)
        self.assertEqual(self.report()["total"], 6)

    def test_legacy_and_ranges(self):
        with closing(db.connect(self.path)) as conn, conn:
            conn.execute("UPDATE branch_stats SET hits=9 WHERE branch='words'")
            day = (date.today() - timedelta(days=7)).isoformat()
            conn.execute("INSERT INTO searches_daily VALUES (?,?,2,10,1)", (day, "words"))
        stats.init_stats(self.path)
        self.assertEqual(self.report("7")["total"], 0)
        self.assertEqual(self.report("30")["total"], 2)
        self.assertEqual(self.report()["total"], 9)
        self.assertEqual(self.report()["undated"], 7)
        self.assertEqual(self.report()["average"], 5)
        self.assertIsNone(self.report("7")["average"])

    def test_charter_and_reset(self):
        self.client.head("/?q=доставка")
        self.client.get("/")
        self.client.get("/ustav")
        self.client.get("/ustav/33")
        self.assertEqual(self.report()["total"], 0)
        self.client.get("/?q=33", follow_redirects=True)
        self.client.get("/?q=999", follow_redirects=True)
        self.client.get("/ustav?q=штраф")
        self.assertEqual(self.report()["counts"]["charter"], 3)
        self.vote(self.token(self.client), "yes")
        self.client.post("/stats/reset")
        r = self.report()
        self.assertEqual(r["total"], 0)
        self.assertIsNone(r["refused"])
        self.assertEqual(r["yes"], 1)
        self.assertEqual(r["cards"][0]["opens"], 1)


if __name__ == "__main__":
    unittest.main()
