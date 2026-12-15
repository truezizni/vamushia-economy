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
        r = self.eco.render(0)
        self.assertTrue(r["title"])
        self.assertEqual(r["buttons"], [])
        text = r["description"]
        for number in range(1, 8):
            self.assertIn(f"**{number}.", text)
        self.assertEqual(self.eco.render(7)["description"], text)
        self.assertEqual(self.eco.handle("!цб 7")["description"], text)

    def test_rp(self):
        attr, value = self.eco.set_rp("gdp", "100")
        self.assertEqual(attr, "rp_gdp")
        self.assertEqual(value, 100.0)
        with self.assertRaises(KeyError):
            self.eco.set_rp("nope", "1")

    def test_bad_input_does_not_crash(self):
        self.auth = self.eco.handle("!цб рп gdp abc")
        self.assertIn("конечным числом", self.auth["description"])
        self.eco.d["companies"] = [{"price": None}]
        self.eco.refresh_companies()

    def test_money_and_salary_metrics(self):
        self.eco.refresh_companies()
        self.eco.refresh_people()
        m = self.eco.metrics()
        self.assertNotIn("M0", m)
        self.assertNotIn("M1", m)
        self.assertNotIn("M2", m)
        self.assertNotIn("rp_m2", m)
        self.assertEqual(m["money"], m["cash"] + m["bank"] + m["gov"]
                         + m["capital"] + m["sec_tot"] + m["reserve"])
        self.assertAlmostEqual(m["avg_salary"], m["gdp"] / m["pop"])
        self.assertAlmostEqual(m["avg_salary_usd"],
                               m["avg_salary"] / m["usd"])
        self.assertAlmostEqual(m["rp_salary"], m["rp_gdp"] / m["rp_wf"])
        self.assertAlmostEqual(m["rp_salary_usd"],
                               m["rp_salary"] / m["usd"])

    def test_pages_hide_money_aggregates(self):
        self.eco.refresh_companies()
        self.eco.refresh_people()
        for page in range(8):
            text = self.eco.render(page)["description"]
            self.assertNotIn("M0", text)
            self.assertNotIn("M1", text)
            self.assertNotIn("M2", text)
        self.assertIn("Денежная масса", self.eco.render(0)["description"])

    def test_dashboard_uses_guild_tax_rate(self):
        self.eco.set_setting(777, "налог.ставка", 10)
        self.eco.d["cfg"]["tax"] = 15
        text = self.eco.render(0, guild_id=777)["description"]
        self.assertIn("Налог: **10%**", text)
        self.assertNotIn("Налог: **15%**", text)
        handled = self.eco.handle("!цб", guild_id=777)
        self.assertIn("Налог: **10%**", handled["description"])
        button = self.eco.handle(component_id="gov_page_0", guild_id=777)
        self.assertIn("Налог: **10%**", button["description"])

    def test_dashboard_role_check(self):
        self.eco.set_work_role(777, 111, 2500, "2д")
        text = self.eco.render(0, guild_id=777, role_ids=[111])["description"]
        self.assertIn("твой доступ: **✅ есть**", text)
        text = self.eco.render(0, guild_id=777, role_ids=[222])["description"]
        self.assertIn("твой доступ: **⛔ нет**", text)
        self.eco.clear_work_roles(777)
        text = self.eco.render(0, guild_id=777, role_ids=[])["description"]
        self.assertIn("Оклады `!зп` не настроены", text)

    def test_dashboard_shows_role_salary(self):
        self.eco.set_work_roles(777, {
            111: {"amount": 5000, "cooldown": 0},
            222: {"amount": 9000, "cooldown": 0},
        })
        text = self.eco.render(0, guild_id=777,
                               role_ids=[111])["description"]
        self.assertIn("твой доступ: **✅ есть**", text)
        self.assertIn("оклады **5 000–9 000 в.р.**", text)
        self.assertIn("<@&111>: **5 000 в.р.**", text)
        self.assertIn("Ставка `!работа`:", text)

    def test_dashboard_uses_effective_salary(self):
        self.eco.set_setting(777, "работа.зарплата", 1234)
        text = self.eco.render(0, guild_id=777)["description"]
        self.assertIn("Ставка `!работа`: **1 234 в.р.**", text)
        self.eco.set_setting(777, "работа.минимум", 1000)
        self.eco.set_setting(777, "работа.максимум", 1500)
        text = self.eco.render(0, guild_id=777)["description"]
        self.assertIn("Ставка `!работа`: **1 000–1 500 в.р.**", text)

    def test_deposits_do_not_change_money_supply(self):
        self.eco.refresh_people()
        before = self.eco.metrics()["money"]
        uid = "1" * 18
        acc = self.eco.get_account(uid)
        acc["bank"] = acc["bank"] - 100
        self.eco.d["deposits"] = {uid: {"amount": 100.0}}
        self.eco.refresh_people()
        self.assertAlmostEqual(self.eco.metrics()["money"], before)
        self.assertEqual(self.eco.metrics()["deposits"], 100)
        self.assertIn("Реальная средняя зарплата",
                      self.eco.render(6)["description"])

    def test_treasury_emission_and_withdrawal(self):
        rec = self.eco.add_treasury(100000, admin="admin")
        self.assertEqual(rec["amount"], 100000)
        self.assertEqual(rec["gov"], 100000)
        rec = self.eco.add_treasury(-40000, admin="admin")
        self.assertEqual(rec["gov"], 60000)
        with self.assertRaises(ValueError):
            self.eco.add_treasury(-100000, admin="admin")
        with self.assertRaises(ValueError):
            self.eco.add_treasury(0)
        history = self.eco.emission_history(10)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["amount"], 100000)
        self.assertEqual(history[1]["amount"], -40000)
        self.assertIn("60 000", self.eco.treasury_card()["description"])
        resp = self.eco.handle("!цб казна +5000", admin="admin")
        self.assertIn("Пополнение казны", resp["title"])
        self.assertEqual(self.eco.d["cfg"]["gov"], 65000)
        resp = self.eco.handle("!цб казна -5000", admin="admin")
        self.assertIn("Изъятие", resp["title"])
        self.assertEqual(self.eco.d["cfg"]["gov"], 60000)

    def test_emission_cash_bank_inflation_and_treasury_separate(self):
        self.eco.refresh_people()
        self.eco.metrics()
        base_money = self.eco.metrics()["money"]
        rec = self.eco.emit_money("cash", 100000, admin="admin")
        self.assertEqual(rec["cash"], 100000)
        self.assertEqual(rec["bank"], 0)
        self.assertEqual(rec["total"], 100000)
        self.assertGreater(rec["infl"], 0)
        self.assertGreater(rec["money"], base_money)
        rec = self.eco.emit_money("bank", 50000, admin="admin")
        self.assertEqual(rec["cash"], 100000)
        self.assertEqual(rec["bank"], 50000)
        self.assertEqual(rec["total"], 150000)
        gov = self.eco.treasury_balance()
        self.eco.grant_money("1" * 18, 5000, admin="admin", guild_id=0)
        self.assertLess(self.eco.treasury_balance(), gov)
        self.assertEqual(self.eco.emission_summary()["total"], 150000)
        card = self.eco.emission_card()["description"]
        self.assertIn("Всего: **+150 000 в.р.**", card)
        self.assertIn("Казна-бюджет", card)
        self.assertEqual(self.eco.handle("!цб эмиссия")["title"], "🏦 Эмиссия")

    def test_emission_withdrawal_limits(self):
        self.eco.emit_money("cash", 1000)
        rec = self.eco.emit_money("cash", -400)
        self.assertEqual(rec["cash"], 600)
        with self.assertRaises(Exception):
            self.eco.emit_money("cash", -1000)
        with self.assertRaises(ValueError):
            self.eco.emit_money("unknown", 10)

    def test_budget_articles_allocate_spend_withdraw(self):
        self.eco.add_treasury(100000, admin="admin")
        self.eco.metrics()
        money = self.eco.metrics()["money"]
        rec = self.eco.allocate_article("зарплаты", 5000, admin="admin")
        self.assertEqual(rec["article"]["balance"], 5000)
        self.assertEqual(rec["gov"], 95000)
        self.assertEqual(rec["budget"], 5000)
        self.assertAlmostEqual(self.eco.metrics()["money"], money)
        art = self.eco.create_article("Ремонт", admin="admin")
        self.assertEqual(art["title"], "Ремонт")
        self.eco.allocate_article("ремонт", 3000, admin="admin")
        self.eco.spend_article("ремонт", 1000, admin="admin")
        self.assertEqual(self.eco.article("ремонт")["balance"], 2000)
        rec = self.eco.withdraw_article("ремонт", admin="admin")
        self.assertEqual(rec["amount"], 2000)
        self.assertEqual(self.eco.article("ремонт")["balance"], 0)
        self.eco.delete_article("ремонт", admin="admin")
        self.assertIsNone(self.eco.article("ремонт"))
        with self.assertRaises(Exception):
            self.eco.delete_article("зарплаты", admin="admin")
        card = self.eco.budget_card()["description"]
        self.assertIn("Зарплаты", card)
        self.assertIn("Движение денег", card)

    def test_empty_article_returns_to_treasury(self):
        self.eco.add_treasury(100000, admin="admin")
        self.eco.metrics()
        self.eco.allocate_article("зарплаты", 5000, admin="admin")
        gov = self.eco.treasury_balance()

        rec = self.eco.handle("!цб статья обнулить зарплаты", admin="admin")
        self.assertEqual(rec["title"], "📊 Статья обнулена")
        self.assertIn("5 000 в.р.", rec["description"])
        self.assertEqual(self.eco.article("зарплаты")["balance"], 0)
        self.assertEqual(self.eco.treasury_balance(), gov + 5000)
        self.assertEqual(self.eco.budget_total(), 0)
        self.assertEqual(self.eco.budget_history(1)[0]["action"], "withdraw")

        again = self.eco.handle("!цб статья обнулить зарплаты", admin="admin")
        self.assertIn("уже пуста", again["description"])

        self.eco.allocate_article("зарплаты", 1500, admin="admin")
        self.eco.handle("!цб статья снять зарплаты все", admin="admin")
        self.assertEqual(self.eco.article("зарплаты")["balance"], 0)

    def test_work_pays_from_salary_article(self):
        self.eco.add_treasury(100000, admin="admin")
        self.eco.allocate_article("зарплаты", 2000, admin="admin")
        gov = self.eco.treasury_balance()
        rec = self.eco.work("1" * 18, guild_id=0)
        self.assertEqual(rec["salary"], 2000)
        self.assertEqual(self.eco.treasury_balance(), gov)
        self.assertEqual(self.eco.article("зарплаты")["balance"], 0)
        self.assertEqual(self.eco.article("зарплаты")["spent"], 2000)


if __name__ == "__main__":
    unittest.main()
