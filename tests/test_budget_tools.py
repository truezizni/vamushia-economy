# -*- coding: utf-8 -*-
"""Тесты чеков и отчётов по статьям бюджета."""
import json
import tempfile
import unittest
from pathlib import Path

from economy import BudgetError, Economy

UID = "1" * 18
OTHER = "2" * 18
ADMIN = "3" * 18


class BudgetToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "gov.json"
        self.path.write_text("{}", "utf-8")
        self.eco = Economy(self.path)
        self.eco.add_treasury(200000, admin=ADMIN)

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_article_creates_receipt_and_can_be_given(self):
        self.eco.allocate_article("зарплаты", 5000, admin=ADMIN)
        resp = self.eco.handle("!цб статья обнулить зарплаты", admin=ADMIN)
        self.assertEqual(resp["title"], "📊 Статья обнулена")
        self.assertIn("Чек", resp["description"])
        self.assertIn("000001", resp["description"])
        receipt = self.eco.receipt("1")
        self.assertEqual(receipt["kind"], "empty")
        self.assertEqual(receipt["amount"], 5000)
        self.assertEqual(receipt["title"], "Зарплаты")
        self.assertEqual(receipt["balance_after"], 0)

        self.eco.allocate_article("зарплаты", 3000, admin=ADMIN)
        resp = self.eco.handle(
            f"!цб статья снять зарплаты 1200 <@{OTHER}>", admin=ADMIN)
        self.assertIn(f"<@{OTHER}>", resp["description"])
        second = self.eco.receipt("2")
        self.assertEqual(second["kind"], "withdraw")
        self.assertEqual(second["amount"], 1200)
        self.assertEqual(second["balance_after"], 1800)
        self.assertEqual(second["to"], OTHER)

        given = self.eco.handle(f"!цб чек 1 <@{OTHER}>", admin=ADMIN)
        self.assertIn("выдан", given["title"])
        self.assertEqual(self.eco.receipt("1")["to"], OTHER)
        given = self.eco.handle(f"!цб чек выдать 2 <@{UID}>", admin=ADMIN)
        self.assertEqual(self.eco.receipt("2")["to"], UID)

        reloaded = Economy(self.path)
        self.assertEqual(reloaded.receipt("1")["to"], OTHER)

    def test_receipt_card_and_lists(self):
        self.eco.allocate_article("зарплаты", 5000, admin=ADMIN)
        self.eco.handle(f"!цб статья обнулить зарплаты <@{OTHER}>",
                        admin=ADMIN)
        card = self.eco.receipt_card("чек 000001")
        self.assertIn("Зарплаты", card["description"])
        self.assertIn("5 000 в.р.", card["description"])
        self.assertIn(f"<@{OTHER}>", card["description"])
        self.assertIn("!чек 000001", card["footer"])
        self.assertIn("000001",
                      self.eco.receipts_card(uid=OTHER)["description"])
        self.assertIn("000001",
                      self.eco.receipts_card()["description"])
        self.assertNotIn("000001",
                         self.eco.receipts_card(uid=UID)["description"])
        missing = self.eco.handle("!цб чек 999", admin=ADMIN)
        self.assertIn("не найден", missing["description"])
        with self.assertRaises(BudgetError):
            self.eco.give_receipt("999", OTHER)
        with self.assertRaises(BudgetError):
            self.eco.give_receipt("1", "")

    def test_receipts_number_is_list_limit(self):
        self.eco.allocate_article("зарплаты", 5000, admin=ADMIN)
        self.eco.handle("!цб статья обнулить зарплаты", admin=ADMIN)
        self.eco.allocate_article("зарплаты", 3000, admin=ADMIN)
        self.eco.handle("!цб статья обнулить зарплаты", admin=ADMIN)
        listing = self.eco.handle("!цб чеки 1", admin=ADMIN)
        self.assertEqual(listing["title"], "🧾 Чеки")
        self.assertIn("000002", listing["description"])
        self.assertNotIn("000001", listing["description"])
        card = self.eco.handle("!цб чек 1", admin=ADMIN)
        self.assertEqual(card["title"], "🧾 Чек № 000001")

    def test_spend_amount_with_digits_in_purpose(self):
        self.eco.create_article("ремонт", admin=ADMIN)
        self.eco.allocate_article("ремонт", 10000, admin=ADMIN)
        resp = self.eco.handle(
            "!цб статья расход ремонт 1500 закупка 10 труб", admin=ADMIN)
        self.assertEqual(resp["title"], "📊 Расход из статьи")
        receipt = self.eco.receipt("1")
        self.assertEqual(receipt["amount"], 1500)
        self.assertEqual(receipt["purpose"], "закупка 10 труб")
        self.assertEqual(self.eco.article("ремонт")["balance"], 8500)

    def test_spend_article_creates_receipt_with_purpose_and_recipient(self):
        self.eco.create_article("ремонт", admin=ADMIN)
        self.eco.allocate_article("ремонт", 8000, admin=ADMIN)
        resp = self.eco.handle(
            f"!цб статья расход ремонт 1500 <@{OTHER}> ремонт моста",
            admin=ADMIN)
        self.assertEqual(resp["title"], "📊 Расход из статьи")
        receipt = self.eco.receipt("1")
        self.assertEqual(receipt["kind"], "spend")
        self.assertEqual(receipt["amount"], 1500)
        self.assertEqual(receipt["purpose"], "ремонт моста")
        self.assertEqual(receipt["to"], OTHER)
        self.assertEqual(receipt["title"], "ремонт")
        self.assertEqual(self.eco.article("ремонт")["balance"], 6500)
        self.assertEqual(self.eco.article("ремонт")["spent"], 1500)

    def test_article_and_global_spending_reports(self):
        self.eco.create_article("ремонт", admin=ADMIN)
        self.eco.allocate_article("ремонт", 8000, admin=ADMIN)
        self.eco.spend_article("ремонт", 1200, purpose="мост",
                               admin=ADMIN)
        rep = self.eco.handle("!цб статья отчёт ремонт 5", admin=ADMIN)
        self.assertIn("Отчёт о тратах", rep["title"])
        self.assertIn("Израсходовано всего: **1 200 в.р.**",
                      rep["description"])
        self.assertIn("Остаток: **6 800 в.р.**", rep["description"])
        self.assertIn("мост", rep["description"])
        full = self.eco.handle("!цб отчёт 5", admin=ADMIN)
        self.assertEqual(full["title"], "📊 Отчёт о тратах")
        self.assertIn("**ремонт**", full["description"])
        self.assertIn("Последние траты", full["description"])
        missing = self.eco.handle("!цб статья отчёт нетакой", admin=ADMIN)
        self.assertIn("не найдена", missing["description"])

    def test_report_name_ending_with_number_is_not_limit(self):
        self.eco.create_article("склад 5", admin=ADMIN)
        self.eco.allocate_article("склад 5", 1000, admin=ADMIN)
        self.eco.spend_article("склад 5", 100, purpose="доставка",
                               admin=ADMIN)
        rep = self.eco.handle("!цб статья отчёт склад 5", admin=ADMIN)
        self.assertIn("склад 5", rep["title"])
        self.assertIn("доставка", rep["description"])

    def test_report_numeric_article_name(self):
        self.eco.create_article("50", admin=ADMIN)
        self.eco.allocate_article("50", 1000, admin=ADMIN)
        self.eco.spend_article("50", 100, purpose="доставка", admin=ADMIN)
        rep = self.eco.handle("!цб статья отчёт 50", admin=ADMIN)
        self.assertIn("Отчёт о тратах · 50", rep["title"])
        self.assertIn("доставка", rep["description"])

    def test_old_budget_state_gets_receipt_storage_without_conflict(self):
        data = {
            "cfg": {"gov": 1000},
            "budget": {
                "articles": {"зарплаты": {"title": "Зарплаты",
                                          "balance": 500, "spent": 0}},
                "log": [],
                "receipts": {"7": {"id": "7", "amount": 1}},
                "next_receipt": 1,
            },
        }
        self.path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        eco = Economy(self.path)
        rec = eco.withdraw_article("зарплаты", admin=ADMIN)
        self.assertEqual(rec["receipt"]["id"], "8")
        self.assertEqual(eco.receipt("7")["amount"], 1)


if __name__ == "__main__":
    unittest.main()
