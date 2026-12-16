# -*- coding: utf-8 -*-
"""Инварианты экономики, атомарность отказов и seeded-фаззинг операций."""
import json
import math
import random
import tempfile
import unittest
from pathlib import Path

import events
from economy import Economy, InsufficientFunds, WalletError

UID = "1" * 18
OTHER = "2" * 18
THIRD = "3" * 18
USERS = (UID, OTHER, THIRD)
BANK_KEY = "1234567890123"
ADMIN = "9" * 18


def company(**over):
    data = {
        "key": BANK_KEY, "kind": "банк", "owner": UID, "name": "Тест-банк",
        "desc": "", "total": 1000, "held": 0, "price": 100,
        "open_price": 100, "capital": 100000, "license": "LIC00001",
        "need": 0, "status": "A", "low_since": 0, "div": 0, "div_at": 0,
        "round": 0, "open_session": "",
    }
    data.update(over)
    return data


def sample():
    accounts = {
        uid: {"cash": 50000.0, "bank": 50000.0, "reserve": 0.0,
              "acct": True, "bank_id": BANK_KEY}
        for uid in USERS
    }
    data = {
        "pop": 100,
        "cfg": {"gov": 100000},
        "companies": [company()],
        "rich": [],
        "accounts": accounts,
        "portfolios": {},
        "licenses": {},
        "market": {},
        "legacy": {},
    }
    return data


def total_money(eco):
    """Деньги сектора: счета + резервы + казна + статьи + вклады."""
    accounts = 0.0
    for acc in eco.d.get("accounts", {}).values():
        if isinstance(acc, dict):
            accounts += num(acc.get("cash")) + num(acc.get("bank")) + num(acc.get("reserve"))
    deposits = 0.0
    for raw in eco.d.get("deposits", {}).values():
        if isinstance(raw, dict):
            deposits += num(raw.get("amount"))
    articles = sum(num(art.get("balance")) for art in eco.articles())
    return accounts + num(eco.d.get("cfg", {}).get("gov")) + articles + deposits


def num(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    return value if math.isfinite(value) else 0.0


def snapshot(eco):
    return json.loads(json.dumps(eco.d, ensure_ascii=False, sort_keys=True))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "gov.json"
        self.path.write_text(json.dumps(sample(), ensure_ascii=False),
                             "utf-8")
        self.eco = Economy(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class FailureAtomicityTest(Base):
    """Упавшая операция не должна менять состояние бюджета/счетов."""

    def setUp(self):
        super().setUp()
        # Прогреваем ленивые структуры, чтобы отказ не создавал их впервые.
        self.eco.articles()
        self.eco.metrics()
        self.eco.refresh_people()
        self.eco.refresh_companies()
        self.eco.loan_info(UID)
        self.eco.deposit_info(UID)
        self.eco.d.setdefault("daily", {})
        events.current(self.eco, 0)

    def assert_failure_atomic(self, fn, exc=(WalletError, ValueError)):
        before = snapshot(self.eco)
        with self.assertRaises(exc):
            fn()
        self.assertEqual(snapshot(self.eco), before)

    def test_failed_operations_are_atomic(self):
        cases = [
            ("перевод себе", lambda: self.eco.transfer(UID, UID, 100)),
            ("перевод без денег", lambda: self.eco.transfer(UID, OTHER, 10 ** 9)),
            ("перевод на ноль", lambda: self.eco.transfer(UID, OTHER, 0)),
            ("налог 0%", lambda: self.eco.collect_tax(0, rate=0)),
            ("кредит на ноль", lambda: self.eco.take_loan(UID, 0)),
            ("кредит сверх лимита", lambda: self.eco.take_loan(UID, 10 ** 9)),
            ("погашение без кредита", lambda: self.eco.repay_loan(UID, 100)),
            ("вклад на ноль", lambda: self.eco.open_deposit(UID, 0)),
            ("вклад сверх лимита", lambda: self.eco.open_deposit(UID, 10 ** 9)),
            ("пополнение без вклада", lambda: self.eco.topup_deposit(UID, 100)),
            ("закрытие без вклада", lambda: self.eco.close_deposit(UID)),
            ("выделение сверх казны",
             lambda: self.eco.allocate_article("зарплаты", 10 ** 9)),
            ("выделение в несуществующую",
             lambda: self.eco.allocate_article("нетакой", 100)),
            ("выделение на ноль",
             lambda: self.eco.allocate_article("зарплаты", 0)),
            ("снятие из пустой статьи",
             lambda: self.eco.withdraw_article("зарплаты", 100)),
            ("снятие из несуществующей",
             lambda: self.eco.withdraw_article("нетакой", 100)),
            ("расход из пустой статьи",
             lambda: self.eco.spend_article("зарплаты", 100)),
            ("расход на ноль",
             lambda: self.eco.spend_article("зарплаты", 0)),
            ("выдача на ноль", lambda: self.eco.grant_money(UID, 0)),
            ("выдача сверх казны",
             lambda: self.eco.grant_money(UID, 10 ** 9)),
        ]
        for name, fn in cases:
            with self.subTest(name=name):
                self.assert_failure_atomic(fn)

    def test_failed_claim_bonus_and_work_are_atomic(self):
        # Опустошаем все источники выплат, чтобы _spend_gov упал до записи.
        self.eco.d["cfg"]["gov"] = 0
        for art in self.eco.articles():
            live = self.eco.article(art["key"])
            live["balance"] = 0
        for name, fn in (
            ("бонус при пустой казне",
             lambda: self.eco.claim_bonus(UID, 0)),
            ("работа при пустой казне",
             lambda: self.eco.work(UID, 0)),
        ):
            with self.subTest(name=name):
                self.assert_failure_atomic(fn, exc=(WalletError,))

    def test_loan_requires_bank_client_and_keeps_state(self):
        self.eco.get_account(UID)["acct"] = False
        self.assert_failure_atomic(lambda: self.eco.take_loan(UID, 1000))
        self.eco.get_account(UID)["acct"] = True
        self.eco.take_loan(UID, 1000)
        self.assert_failure_atomic(
            lambda: self.eco.take_loan(UID, 1000))
        acc = self.eco.get_account(UID)
        acc["cash"] = 0.0
        acc["bank"] = 0.0
        self.assert_failure_atomic(
            lambda: self.eco.repay_loan(UID, 500),
            exc=(InsufficientFunds,))


class MoneyConservationTest(Base):
    def test_emission_and_treasury_change_money_by_exact_amount(self):
        before = total_money(self.eco)
        self.eco.add_treasury(5000, admin=ADMIN)
        self.assertEqual(total_money(self.eco), before + 5000)
        self.eco.emit_money("cash", 2500, admin=ADMIN)
        self.assertEqual(total_money(self.eco), before + 7500)
        self.assertEqual(self.eco.emission_summary()["cash"], 2500)

    def test_spend_article_reduces_money_by_exact_amount(self):
        self.eco.create_article("ремонт", admin=ADMIN)
        self.eco.allocate_article("ремонт", 5000, admin=ADMIN)
        before = total_money(self.eco)
        rec = self.eco.spend_article("ремонт", 1200, purpose="поставка 10 труб",
                                     admin=ADMIN)
        self.assertEqual(rec["amount"], 1200)
        self.assertEqual(total_money(self.eco), before - 1200)
        self.assertEqual(self.eco.article("ремонт")["balance"], 3800)
        self.assertEqual(self.eco.receipt("1")["purpose"], "поставка 10 труб")

    def test_budget_command_parsers_with_numeric_names_and_purposes(self):
        cases = [
            ("ремонт", 1500, "закупка 10 труб"),
            ("склад 5", 700, "партия 2026"),
            ("50", 300, "тест 1 2 3"),
        ]
        for index, (name, amount, purpose) in enumerate(cases, 1):
            with self.subTest(article=name):
                self.eco.create_article(name, admin=ADMIN)
                self.eco.allocate_article(name, 5000, admin=ADMIN)
                resp = self.eco.handle(
                    f"!цб статья расход {name} {amount} {purpose}",
                    admin=ADMIN)
                self.assertEqual(resp["title"], "📊 Расход из статьи")
                receipt = self.eco.receipt(index)
                self.assertEqual(receipt["amount"], amount)
                self.assertEqual(receipt["purpose"], purpose)
                self.assertEqual(self.eco.article(name)["balance"],
                                 5000 - amount)
                report = self.eco.handle(
                    f"!цб статья отчёт {name}", admin=ADMIN)
                self.assertIn(name, report["title"])
                self.assertIn(purpose, report["description"])
                short = self.eco.handle(
                    f"!цб статья отчёт {name} 5", admin=ADMIN)
                self.assertIn(name, short["title"])


class SeededFuzzInvariantTest(Base):
    def assert_sane(self, context):
        eco = self.eco
        gov = num(eco.d["cfg"].get("gov"))
        self.assertGreaterEqual(gov, -1e-6, f"{context}: gov={gov}")
        for art in eco.articles():
            for field in ("balance", "spent"):
                value = num(art.get(field))
                self.assertTrue(math.isfinite(value),
                                f"{context}: article {art.get('key')}.{field}")
            self.assertGreaterEqual(num(art.get("balance")), -1e-6,
                                    f"{context}: article {art.get('key')}")
        for uid, acc in eco.d.get("accounts", {}).items():
            for field in ("cash", "bank", "reserve"):
                value = num(acc.get(field))
                self.assertTrue(math.isfinite(value),
                                f"{context}: {uid}.{field}")
                self.assertGreaterEqual(value, -1e-6,
                                        f"{context}: {uid}.{field}={value}")
        for uid, raw in eco.d.get("deposits", {}).items():
            if not isinstance(raw, dict):
                continue
            for field in ("amount", "interest", "carry", "rate"):
                value = num(raw.get(field))
                self.assertTrue(math.isfinite(value),
                                f"{context}: deposit {uid}.{field}")
            self.assertGreaterEqual(num(raw.get("amount")), -1e-6,
                                    f"{context}: deposit {uid}")
        for uid, raw in eco.d.get("loans", {}).items():
            if not isinstance(raw, dict):
                continue
            for field in ("principal", "debt", "paid"):
                value = num(raw.get(field))
                self.assertTrue(math.isfinite(value),
                                f"{context}: loan {uid}.{field}")
            self.assertGreaterEqual(num(raw.get("debt")), -1e-6,
                                    f"{context}: loan {uid}")
        json.dumps(eco.d, ensure_ascii=False, allow_nan=False)

    def test_seeded_random_operations_preserve_money_and_invariants(self):
        eco = self.eco
        eco.refresh_people()
        eco.refresh_companies()
        # Настройки для разнообразных успешных и ошибочных веток.
        eco.set_setting(0, "налог.ставка", 5)
        eco.set_setting(0, "налог.порог", 1000)
        eco.set_setting(0, "перевод.комиссия", 2)
        eco.set_setting(0, "кредит.ставка", 10)
        eco.set_setting(0, "кредит.лимит", 50000)
        eco.set_setting(0, "вклад.ставка", 0.5)
        eco.set_setting(0, "вклад.максимум", 500000)
        eco.set_setting(0, "бонус.сумма", 500)
        eco.set_setting(0, "работа.зарплата", 1000)
        eco.set_command_cooldown(0, "бонус", 0)
        eco.create_article("ремонт", admin=ADMIN)
        eco.allocate_article("ремонт", 20000, admin=ADMIN)
        eco.allocate_article("зарплаты", 30000, admin=ADMIN)
        eco.allocate_article("проценты", 10000, admin=ADMIN)

        rng = random.Random(20261216)
        article_names = ["ремонт", "зарплаты", "бонусы", "кредиты",
                         "проценты", "выдачи", "прочее"]
        success = 0
        for step in range(260):
            before = total_money(eco)
            # Иногда имитируем прошедшие сутки по случайному вкладу.
            deposits = eco._deposit_state()
            if deposits and rng.random() < 0.30:
                raw = rng.choice(list(deposits.values()))
                if isinstance(raw, dict):
                    raw["last"] = num(raw.get("last")) - 86400 * rng.randint(1, 2)
            op = rng.choice([
                "transfer", "tax", "loan_take", "loan_repay",
                "deposit_open", "deposit_topup", "deposit_info",
                "deposit_close", "allocate", "withdraw", "withdraw_all",
                "grant", "bonus", "work",
            ])
            user = rng.choice(USERS)
            other = rng.choice([u for u in USERS if u != user])
            amount = rng.randint(100, 1500)
            try:
                if op == "transfer":
                    eco.transfer(user, other, amount, 0)
                elif op == "tax":
                    eco.collect_tax(0, rate=rng.randint(1, 10),
                                    threshold=rng.choice([0, 1000, 5000]))
                elif op == "loan_take":
                    eco.take_loan(user, rng.randint(500, 5000), 0)
                elif op == "loan_repay":
                    eco.repay_loan(
                        user, rng.choice([None, rng.randint(100, 3000)]), 0)
                elif op == "deposit_open":
                    eco.open_deposit(user, rng.randint(500, 5000), 0)
                elif op == "deposit_topup":
                    eco.topup_deposit(user, rng.randint(100, 2000), 0)
                elif op == "deposit_info":
                    eco.deposit_info(user)
                elif op == "deposit_close":
                    eco.close_deposit(user)
                elif op == "allocate":
                    eco.allocate_article(rng.choice(article_names), amount,
                                         admin=ADMIN)
                elif op == "withdraw":
                    eco.withdraw_article(rng.choice(article_names),
                                         rng.randint(100, 1500),
                                         admin=ADMIN)
                elif op == "withdraw_all":
                    eco.withdraw_article(rng.choice(article_names),
                                         admin=ADMIN)
                elif op == "grant":
                    eco.grant_money(user, rng.randint(100, 1000), admin=ADMIN)
                elif op == "bonus":
                    eco.claim_bonus(user, 0)
                elif op == "work":
                    eco.work(user, 0)
                success += 1
            except (WalletError, ValueError):
                pass
            context = f"шаг {step}, операция {op}"
            self.assertAlmostEqual(total_money(eco), before, places=6,
                                   msg=f"{context}: деньги не сохранились")
            self.assert_sane(context)
            expected_money = total_money(eco) + 100000  # капитал компании
            self.assertAlmostEqual(eco.metrics()["money"], expected_money,
                                   places=6, msg=f"{context}: метрика money")
        self.assertGreater(success, 50, "фаззинг почти не выполнял операций")


if __name__ == "__main__":
    unittest.main()
