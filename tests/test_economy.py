# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from economy import Economy

SAMPLE = {
    "pop": 100,
    "companies": [
        {"key": "1234567890123", "type": "банк", "owner": "1" * 18,
         "shares": 100, "price": 50, "license": "AAAAAAAA",
         "capital": 1000, "status": "A", "need": 0},
        {"key": "1234567890124", "type": "завод", "owner": "",
         "shares": 10, "price": 10, "license": "", "capital": 100,
         "status": "C", "need": 0},
    ],
    "rich": [
        {"id": "1" * 18, "value": 500, "cash": 100, "bank": 300,
         "reserve": 100, "acct": True, "roles": ["cit", "bind"]},
        {"id": "2" * 18, "value": 200, "cash": 50, "bank": 150,
         "reserve": 0, "acct": False, "roles": ["for"]},
    ],
}


class EconomyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "gov.json"
        self.path.write_text(json.dumps(SAMPLE), "utf-8")
        self.eco = Economy(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_companies(self):
        co = self.eco.refresh_companies()
        self.assertEqual(co["total"], 2)
        self.assertEqual(co["active"], 1)
        self.assertEqual(co["auction"], 1)
        self.assertEqual(co["banks"], 1)
        self.assertEqual(co["comp_owners"], 1)
        self.assertEqual(co["capital"], 1100)

    def test_people(self):
        p = self.eco.refresh_people()
        self.assertEqual(p["rich_cnt"], 2)
        self.assertEqual(p["cash"], 150)
        self.assertEqual(p["bank"], 450)
        self.assertEqual(p["cit"], 1)
        self.assertEqual(p["bind"], 1)

    def test_pages(self):
        self.eco.refresh_companies()
        self.eco.refresh_people()
        for page in range(8):
            r = self.eco.render(page)
            self.assertTrue(r["title"])
            self.assertEqual(len(r["buttons"]), 2)
            self.assertIn("id", r["buttons"][0])
            self.assertEqual(r["buttons"][0]["style"], "SECONDARY")

    def test_rp(self):
        attr, value = self.eco.set_rp("gdp", "100")
        self.assertEqual(attr, "rp_gdp")
        self.assertEqual(value, 100.0)
        with self.assertRaises(KeyError):
            self.eco.set_rp("nope", "1")

    def test_bad_input_does_not_crash(self):
        self.auth = self.eco.handle("!цб рп gdp abc")
        self.assertIn("Записано", self.auth["title"])
        self.eco.d["companies"] = [{"price": None}]
        self.eco.refresh_companies()


if __name__ == "__main__":
    unittest.main()
