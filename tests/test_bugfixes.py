# -*- coding: utf-8 -*-
"""Регрессионные тесты на исправленные баги."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import business
import civic
import market
from economy import AccountError, Economy, WalletError

UID = "1" * 18
OTHER = "2" * 18
BANK_KEY = "1234567890123"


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


def sample(**over):
    data = {
        "pop": 100,
        "cfg": {"gov": 100000},
        "companies": [company()],
        "rich": [],
        "accounts": {
            UID: {"cash": 10000.0, "bank": 90000.0, "reserve": 0.0,
                  "acct": True, "bank_id": BANK_KEY},
            OTHER: {"cash": 5000.0, "bank": 5000.0, "reserve": 0.0,
                    "acct": True, "bank_id": BANK_KEY},
        },
        "portfolios": {},
        "licenses": {}, "market": {}, "legacy": {},
    }
    data.update(over)
    return data


class Base(unittest.TestCase):
    data = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "gov.json"
        data = self.data if self.data is not None else sample()
        self.path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        self.eco = Economy(self.path)

    def tearDown(self):
        self.tmp.cleanup()


class DividendRoundingTest(Base):
    def test_dividends_do_not_create_money(self):
        holders = [str(i) * 18 for i in range(3, 9)]
        data = sample(
            companies=[company(total=6, held=6, owner="", capital=1000)],
            portfolios={uid: {BANK_KEY: {"qty": 1}} for uid in holders})
        self.path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        self.eco = Economy(self.path)
        before_gov = self.eco.treasury_balance()
        rec = market.pay_dividends(self.eco, BANK_KEY, 10)
        paid = sum(row["amount"] for row in rec["payouts"])
        cash = sum(self.eco.get_account(uid)["cash"] for uid in holders)
        self.assertEqual(paid, 10)
        self.assertEqual(cash, 10)
        self.assertEqual(self.eco.treasury_balance(), before_gov)
        self.assertEqual(self.eco.d["companies"][0]["capital"], 990)


class DepositTopupTest(Base):
    def test_failed_topup_does_not_accrue_interest(self):
        self.eco.set_setting(0, "вклад.максимум", 1000)
        self.eco.open_deposit(UID, 900, 0)
        raw = self.eco.d["deposits"][UID]
        raw["amount"] = 950
        raw["last"] = time.time() - 3 * 86400
        gov = self.eco.treasury_balance()
        with self.assertRaises(WalletError):
            self.eco.topup_deposit(UID, 100, 0)
        self.assertEqual(raw["amount"], 950)
        self.assertEqual(raw["interest"], 0)
        self.assertEqual(self.eco.treasury_balance(), gov)


class BusinessRefreshTest(Base):
    def test_delete_refreshes_company_metrics(self):
        self.eco.d["companies"].append(company(key="2222222222222"))
        business.delete(self.eco, "2222222222222")
        self.assertEqual(self.eco.d["co"]["total"], 1)

    def test_tick_refreshes_company_metrics(self):
        c = self.eco.d["companies"][0]
        c["capital"] = 0
        c["low_since"] = business.now_ms() - 8 * 86400000
        business.tick(self.eco)
        self.assertEqual(self.eco.d["co"]["auction"], 1)

    def test_bind_refreshes_company_metrics(self):
        self.eco.d["companies"][0]["need"] = 1
        business.bind(self.eco, BANK_KEY, "LIC00001")
        self.assertEqual(self.eco.d["co"]["active"], 1)


class MarketRefreshTest(Base):
    def test_buy_updates_people_metrics(self):
        self.eco.d["market"]["open_until"] = int(time.time() * 1000) + 600000
        self.eco.refresh_people()
        before = self.eco.d["ppl"]["bank"]
        market.buy(self.eco, UID, BANK_KEY, 10, fee_pct=0)
        expected = sum(acc["bank"] for acc in self.eco.d["accounts"].values())
        self.assertEqual(self.eco.d["ppl"]["bank"], expected)
        self.assertLess(self.eco.d["ppl"]["bank"], before)


class BonusCooldownTest(Base):
    def test_bonus_uses_configured_cooldown(self):
        self.eco.set_command_cooldown(0, "бонус", 3600)
        now = 1_800_000_000
        with patch("economy.time.time", return_value=now):
            self.eco.claim_bonus(UID, 0)
        with patch("economy.time.time", return_value=now + 3700):
            rec = self.eco.claim_bonus(UID, 0)
        self.assertEqual(rec["streak"], 2)


class AccountLoanTest(Base):
    def test_close_account_blocks_active_loan(self):
        acc = self.eco.get_account(UID)
        acc["bank"] = 0.0
        self.eco.take_loan(UID, 1000, 0)
        with self.assertRaises(AccountError):
            self.eco.close_account(UID)
        self.assertTrue(self.eco.get_account(UID)["acct"])


class ShopRefundTest(Base):
    def test_refund_returns_actually_paid_amount(self):
        self.eco.d["cfg"]["gov"] = 300
        acc = self.eco.get_account(UID)
        cash = acc["cash"]
        paid = civic.shop_refund(self.eco, 0, UID, 1000)
        self.assertEqual(paid, 300)
        self.assertEqual(acc["cash"], cash + 300)
        self.assertEqual(self.eco.treasury_balance(), 0)


class AtomicSaveTest(Base):
    def test_save_leaves_valid_json_and_no_temp_file(self):
        self.eco.save()
        self.assertFalse(self.path.with_name(self.path.name + ".tmp").exists())
        json.loads(self.path.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
