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
import events
import market
from economy import (AccountError, Economy, InsufficientFunds, TheftError,
                     TreasuryError, WalletError, parse_amount)

UID = "1" * 18
OTHER = "2" * 18
ADMIN = "9" * 18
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

    def test_topup_does_not_accrue_retroactive_interest(self):
        self.eco.open_deposit(UID, 100, 0)
        raw = self.eco.d["deposits"][UID]
        gov = self.eco.treasury_balance()
        raw["last"] -= 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 0)
        self.assertAlmostEqual(raw["carry"], 0.5)
        self.assertGreater(raw["last"], time.time() - 86400)
        self.eco.topup_deposit(UID, 5000, 0)
        raw["last"] -= 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 26)
        self.assertEqual(info["amount"], 5126)
        self.assertEqual(self.eco.treasury_balance(), gov - 26)

    def test_topup_rechecks_limit_after_interest(self):
        self.eco.set_setting(0, "вклад.ставка", 1)
        self.eco.set_setting(0, "вклад.максимум", 10000)
        self.eco.open_deposit(UID, 9900, 0)
        raw = self.eco.d["deposits"][UID]
        raw["last"] -= 86400
        gov = self.eco.treasury_balance()
        with self.assertRaises(WalletError):
            self.eco.topup_deposit(UID, 100, 0)
        self.assertEqual(raw["amount"], 9999)
        self.assertEqual(raw["interest"], 99)
        self.assertEqual(self.eco.treasury_balance(), gov - 99)
        self.assertEqual(self.eco.get_account(UID)["cash"], 100)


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


class RpAndPopulationTest(Base):
    def test_empty_rp_value_does_not_zero_treasury(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = self.eco.handle("!цб рп gov")
        self.assertIn("конечным числом", rec["description"])
        self.assertEqual(self.eco.d["cfg"]["gov"], gov)

    def test_nan_and_bad_sync_are_rejected(self):
        with self.assertRaises(ValueError):
            self.eco.set_rp("gdp", "nan")
        with self.assertRaises(ValueError):
            self.eco.set_rp("sync", "2")

    def test_population_rejects_invalid_values(self):
        pop = self.eco.d["pop"]
        for value in ("", "-100", "nan", "inf", "1.5"):
            self.eco.handle(f"!цб население {value}".strip())
            self.assertEqual(self.eco.d["pop"], pop)
        self.eco.handle("!цб население 123456")
        self.assertEqual(self.eco.d["pop"], 123456)


class TransferFeeTest(Base):
    def test_small_transfer_pays_at_least_one_fee(self):
        self.eco.set_setting(0, "перевод.комиссия", 50)
        gov = self.eco.treasury_balance()
        rec = self.eco.transfer(UID, OTHER, 1, 0)
        self.assertEqual(rec["fee"], 1)
        self.assertEqual(rec["total"], 2)
        self.assertEqual(self.eco.treasury_balance(), gov + 1)


class TheftEdgeTest(Base):
    def test_negative_bank_does_not_pay_thief(self):
        thief = self.eco.get_account(UID)
        thief["cash"], thief["bank"] = 0.0, -50.0
        victim = self.eco.get_account(OTHER)
        victim["cash"] = 10000.0
        rec = self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.99)
        self.assertEqual(rec["fine"], 0)
        self.assertEqual(thief["cash"], 0)
        self.assertEqual(thief["bank"], -50)
        self.assertEqual(victim["cash"], 10000)

    def test_fractional_cash_is_not_rounded_up(self):
        self.eco.set_setting(0, "кража.минимум", 1)
        victim = self.eco.get_account(OTHER)
        victim["cash"] = 0.6
        with self.assertRaises(TheftError):
            self.eco.steal(UID, OTHER, None)
        self.assertEqual(victim["cash"], 0.6)

    def test_fractional_arrest_and_release_do_not_create_money(self):
        acc = self.eco.get_account(UID)
        acc["cash"], acc["bank"], acc["reserve"] = 0.6, 0.0, 0.0
        with self.assertRaises(ValueError):
            self.eco.arrest(UID)
        self.assertEqual((acc["cash"], acc["reserve"]), (0.6, 0.0))
        acc["reserve"] = 0.6
        with self.assertRaises(ValueError):
            self.eco.release(UID)
        self.assertEqual((acc["cash"], acc["reserve"]), (0.6, 0.6))

    def test_bind_keeps_account_debt(self):
        acc = self.eco.get_account(OTHER)
        acc["acct"], acc["bank"] = False, -50.0
        self.eco.bind_account(OTHER, BANK_KEY)
        self.assertTrue(acc["acct"])
        self.assertEqual(acc["bank"], -50)


class FractionalBudgetTest(Base):
    def test_partial_spend_keeps_treasury_non_negative(self):
        self.eco.d["cfg"]["gov"] = 0.6
        paid = self.eco._spend_gov(10, "spent_jobs", "тест",
                                   allow_partial=True)
        self.assertAlmostEqual(paid, 0.6)
        self.assertEqual(self.eco.treasury_balance(), 0)
        self.assertAlmostEqual(self.eco.d["cfg"]["spent_jobs"], 0.6)

    def test_article_balance_not_overdrawn_by_rounding(self):
        art = self.eco.article("зарплаты")
        art["balance"] = 10.6
        gov = self.eco.treasury_balance()
        paid = self.eco._spend_gov(20, "spent_jobs", "тест")
        self.assertEqual(paid, 20)
        self.assertEqual(art["balance"], 0)
        self.assertAlmostEqual(self.eco.treasury_balance(), gov - 9.4)

    def test_fractional_article_withdraw_and_delete_return_exact_sum(self):
        self.eco.create_article("дробь")
        self.eco.d["budget"]["articles"]["дробь"]["balance"] = 0.6
        gov = self.eco.treasury_balance()
        rec = self.eco.withdraw_article("дробь")
        self.assertAlmostEqual(rec["amount"], 0.6)
        self.assertEqual(self.eco.article("дробь")["balance"], 0)
        self.assertAlmostEqual(self.eco.treasury_balance(), gov + 0.6)

        self.eco.create_article("дробь2")
        self.eco.d["budget"]["articles"]["дробь2"]["balance"] = 0.6
        gov = self.eco.treasury_balance()
        rec = self.eco.delete_article("дробь2")
        self.assertAlmostEqual(rec["returned"], 0.6)
        self.assertAlmostEqual(self.eco.treasury_balance(), gov + 0.6)

    def test_article_name_ending_with_number_is_withdrawn_fully(self):
        self.eco.create_article("фонд 2024")
        self.eco.allocate_article("фонд 2024", 500)
        rec = self.eco.handle("!цб статья снять фонд 2024")
        self.assertIn("500", rec["description"])
        self.assertEqual(self.eco.article("фонд 2024")["balance"], 0)


class DeflationMetricsTest(Base):
    def test_negative_inflation_uses_deflator(self):
        self.eco.d["accounts"] = {
            UID: {"cash": 500.0, "bank": 0.0, "reserve": 0.0,
                  "acct": True, "bank_id": BANK_KEY}}
        self.eco.d["deposits"] = {}
        self.eco.d["companies"] = []
        self.eco.d["cfg"].update({"gov": 0, "sec_h": 1000,
                                  "base_m": 3000, "usd": 100})
        self.eco.refresh_people()
        m = self.eco.metrics()
        self.assertAlmostEqual(m["infl"], -50)
        self.assertAlmostEqual(m["real_ex"], 50)
        self.assertAlmostEqual(m["gdp_real"], m["gdp"] * 2)
        self.assertAlmostEqual(m["avg_salary_real"], m["avg_salary"] * 2)


class NonFiniteInputTest(Base):
    def test_parse_amount_rejects_infinity_and_nan(self):
        for value in ("inf", "-inf", "nan"):
            with self.assertRaises(ValueError):
                parse_amount(value)

    def test_num_returns_default_for_non_finite(self):
        from economy import num
        self.assertEqual(num("nan"), 0)
        self.assertEqual(num("inf"), 0)

    def test_parse_amount_rejects_values_rounded_to_zero(self):
        for value in ("0.4", "0.5", "0.49"):
            with self.assertRaises(ValueError):
                parse_amount(value)
        self.assertEqual(parse_amount("0.6"), 1)


class SmallDepositInterestTest(Base):
    def test_fractional_interest_is_not_lost_to_rounding(self):
        self.eco.open_deposit(UID, 100, 0)
        raw = self.eco.d["deposits"][UID]
        gov = self.eco.d["cfg"]["gov"]
        raw["last"] -= 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 0)
        self.assertEqual(info["amount"], 100)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov)
        raw["last"] -= 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 1)
        self.assertEqual(info["amount"], 101)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov - 1)


class AccountMetricsTest(Base):
    def test_close_account_refreshes_bind_metric(self):
        self.eco.refresh_people()
        self.assertEqual(self.eco.d["ppl"]["bind"], 2)
        self.eco.get_account(UID)["bank"] = 0.0
        self.eco.close_account(UID)
        self.assertEqual(self.eco.d["ppl"]["bind"], 1)

    def test_bind_account_refreshes_bind_metric(self):
        acc = self.eco.get_account(OTHER)
        acc["acct"] = False
        acc["bank_id"] = ""
        self.eco.refresh_people()
        self.assertEqual(self.eco.d["ppl"]["bind"], 1)
        self.eco.bind_account(OTHER, BANK_KEY)
        self.assertEqual(self.eco.d["ppl"]["bind"], 2)

    def test_withdraw_refreshes_metrics_and_transfers_funds(self):
        rec = self.eco.withdraw_from_account(UID, 5000)
        self.assertEqual(rec["amount"], 5000)
        acc = self.eco.get_account(UID)
        self.assertEqual((acc["cash"], acc["bank"]), (15000, 85000))
        self.assertEqual(self.eco.d["ppl"]["cash"], 20000)
        self.assertEqual(self.eco.d["ppl"]["bank"], 90000)

    def test_deposit_all_keeps_fractional_cash(self):
        acc = self.eco.get_account(OTHER)
        acc["cash"] = 100.4
        rec = self.eco.deposit_to_account(OTHER, None)
        self.assertAlmostEqual(rec["amount"], 100.4)
        self.assertEqual(acc["cash"], 0)
        self.assertAlmostEqual(acc["bank"], 5100.4)
        self.assertAlmostEqual(self.eco.d["ppl"]["bank"], 95100.4)

    def test_account_operations_validate_amount_and_balance(self):
        with self.assertRaises(ValueError):
            self.eco.withdraw_from_account(UID, 0)
        with self.assertRaises(ValueError):
            self.eco.deposit_to_account(UID, 0.4)
        with self.assertRaises(AccountError):
            self.eco.withdraw_from_account(UID, 999999)
        with self.assertRaises(AccountError):
            self.eco.deposit_to_account(UID, 999999)
        self.eco.get_account(OTHER)["acct"] = False
        with self.assertRaises(AccountError):
            self.eco.withdraw_from_account(OTHER, 100)
        self.eco.get_account(UID)["bank"] = 0.0
        with self.assertRaises(AccountError):
            self.eco.withdraw_from_account(UID, None)


class CoreAuditRegressionsTest(Base):
    def test_arrested_reserve_not_counted_twice(self):
        self.eco.d["accounts"] = {
            UID: {"cash": 1000.0, "bank": 0.0, "reserve": 0.0,
                  "acct": True, "bank_id": BANK_KEY},
        }
        self.eco.d["rich"] = []
        self.eco.refresh_people()
        self.eco.arrest(UID, None)
        self.assertEqual(self.eco.d["ppl"]["cash"], 0)
        self.assertEqual(self.eco.d["ppl"]["reserve"], 1000)
        self.assertEqual(self.eco.metrics()["money"], 101000)

    def test_metrics_does_not_fallback_to_rich_tot_with_reserve(self):
        self.eco.d["ppl"].update({"rich_tot": 1000, "cash": 0, "bank": 0,
                                  "reserve": 1000})
        self.assertEqual(self.eco.metrics()["money"], 101000)

    def test_receipts_for_finds_receipt_older_than_last_100(self):
        self.eco.allocate_article("зарплаты", 101, admin=ADMIN)
        for _ in range(101):
            self.eco.withdraw_article("зарплаты", 1, admin=ADMIN)
        self.assertIsNotNone(self.eco.receipt("1"))
        self.eco.give_receipt("1", UID)
        rows = self.eco.receipts_for(UID, 100)
        self.assertEqual([row["id"] for row in rows], ["1"])
        self.assertIn("000001",
                      self.eco.receipts_card(uid=UID)["description"])

    def test_fractional_theft_fine_keeps_bank_non_negative(self):
        for index, (cash, bank) in enumerate(((0.6, 0.0), (0.6, 0.9))):
            with self.subTest(cash=cash, bank=bank):
                thief_id = str(5 + index) * 18
                thief = self.eco.get_account(thief_id)
                thief["cash"], thief["bank"] = cash, bank
                victim = self.eco.get_account(OTHER)
                victim["cash"] = 10000.0
                rec = self.eco.steal(thief_id, OTHER, 1000,
                                     rng=lambda: 1.0)
                self.assertFalse(rec["success"])
                self.assertLessEqual(rec["fine"], cash + bank)
                self.assertGreaterEqual(thief["bank"], 0.0)
                self.assertAlmostEqual(victim["cash"],
                                       10000.0 + rec["fine"])
                self.assertAlmostEqual(thief["cash"] + thief["bank"],
                                       cash + bank - rec["fine"])

    def test_spend_article_prefers_longest_article_name(self):
        self.eco.create_article("фонд", admin=ADMIN)
        self.eco.create_article("фонд 2024", admin=ADMIN)
        self.eco.allocate_article("фонд", 10000, admin=ADMIN)
        self.eco.allocate_article("фонд 2024", 10000, admin=ADMIN)
        resp = self.eco.handle("!цб статья расход фонд 2024 100 отчёт",
                               admin=ADMIN)
        self.assertEqual(resp["title"], "📊 Расход из статьи")
        receipt = self.eco.receipt("1")
        self.assertEqual(receipt["title"], "фонд 2024")
        self.assertEqual(receipt["amount"], 100)
        self.assertEqual(receipt["purpose"], "отчёт")
        self.assertEqual(self.eco.article("фонд")["balance"], 10000)
        self.assertEqual(self.eco.article("фонд 2024")["balance"], 9900)

    def test_failed_emission_and_treasury_preserve_base_m(self):
        self.eco.refresh_people()
        with self.assertRaises(TreasuryError):
            self.eco.emit_money("cash", -100)
        self.assertEqual(self.eco.d["cfg"]["base_m"], 0)
        resp = self.eco.handle("!цб эмиссия -999999", admin=ADMIN)
        self.assertEqual(resp["title"], "🏦 Эмиссия")
        self.assertEqual(self.eco.d["cfg"]["base_m"], 0)
        resp = self.eco.handle("!цб казна -999999", admin=ADMIN)
        self.assertEqual(resp["title"], "💰 Казна")
        self.assertEqual(self.eco.d["cfg"]["base_m"], 0)
        resp = self.eco.handle("!цб казна 0.4", admin=ADMIN)
        self.assertEqual(resp["title"], "💰 Казна")
        self.assertIn("не равна нулю", resp["description"])
        self.assertEqual(self.eco.d["cfg"]["base_m"], 0)
        self.eco.d["cfg"]["base_m"] = 0
        rec = self.eco.emit_money("cash", 1000, admin=ADMIN)
        self.assertEqual(self.eco.d["cfg"]["base_m"], 210000)
        self.assertAlmostEqual(rec["money"], 211000)
        self.assertGreater(rec["infl"], 0)


class CleanupGhostTest(Base):
    def test_cleanup_keeps_owned_or_traded_companies(self):
        first = "1" * 13
        second = "2" * 13
        ghost = "3" * 13
        data = sample(
            companies=[
                company(key=first, owner=UID, total=0, held=0),
                company(key=second, owner="", total=1000, held=600),
                company(key=ghost, owner="", total=0, held=0),
            ],
            portfolios={OTHER: {second: {"qty": 600, "owner": 0,
                                        "round": 0}}})
        self.path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        self.eco = Economy(self.path)

        self.assertEqual(business.cleanup(self.eco), 1)
        keys = {row["key"] for row in self.eco.d["companies"]}
        self.assertEqual(keys, {first, second})
        self.assertIn(second, self.eco.d["portfolios"][OTHER])


class EscrowMetricsTest(Base):
    def test_lottery_and_auction_escrow_stays_in_money(self):
        guild = 777
        account = self.eco.get_account(UID)
        account["cash"] = 100000.0
        self.eco.refresh_people()
        before = self.eco.metrics(guild)["money"]

        rec = civic.lottery_buy(self.eco, guild, UID, 2)
        self.assertEqual(rec["pot"], 900)
        self.assertAlmostEqual(self.eco.metrics(guild)["money"], before)

        lot = civic.auction_create(self.eco, guild, "Тестовый лот", 1000,
                                   days=1)
        civic.auction_bid(self.eco, guild, UID, lot["id"], 1500)
        self.assertAlmostEqual(self.eco.metrics(guild)["money"], before)
        self.assertEqual(lot["held"], 1500)


class SetPriceCacheTest(Base):
    def test_set_price_refreshes_company_metrics(self):
        self.eco.refresh_companies()
        self.assertEqual(self.eco.d["co"]["price_sum"], 100.0)
        self.assertEqual(self.eco.d["co"]["mcap"], 100000.0)

        market.set_price(self.eco, BANK_KEY, "=200")

        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 200)
        self.assertEqual(self.eco.d["co"]["price_sum"], 200.0)
        self.assertEqual(self.eco.d["co"]["mcap"], 200000.0)
        metrics = self.eco.metrics()
        self.assertEqual(metrics["avg_price"], 200.0)
        self.assertEqual(metrics["mcap"], 200000.0)

    def test_set_price_saturates_huge_percent(self):
        for arg, expected in (("+1e308%", 99_999_999),
                              ("-1e308%", 1),
                              ("+1e307%", 99_999_999)):
            business.find(self.eco, BANK_KEY)["price"] = 100
            market.set_price(self.eco, BANK_KEY, arg)
            self.assertEqual(business.find(self.eco, BANK_KEY)["price"],
                             expected, arg)


class DividendsPhantomOwnerTest(Base):
    def test_owner_zero_is_not_paid(self):
        c = self.eco.d["companies"][0]
        c["owner"] = "0"
        c["held"] = 200
        self.eco.d["portfolios"] = {
            OTHER: {BANK_KEY: {"qty": 200, "owner": 0, "round": 0}},
            "0": {BANK_KEY: {"qty": 0, "owner": 0, "round": 0}},
        }

        rec = market.pay_dividends(self.eco, BANK_KEY, 1000)

        self.assertNotIn("0", {row["uid"] for row in rec["payouts"]})
        self.assertNotIn("0", self.eco.d["accounts"])
        self.assertEqual(sum(row["amount"] for row in rec["payouts"]), 1000)
        self.assertEqual(self.eco.get_account(OTHER)["cash"], 6000.0)
        self.assertEqual(business.find(self.eco, BANK_KEY)["capital"],
                         99000.0)


class ElectionFinishGuardTest(Base):
    def test_finish_requires_active_election(self):
        guild = 777
        with self.assertRaises(civic.CivicError):
            civic.election_finish(self.eco, guild)
        self.assertIsNone(civic.election_status(self.eco, guild)["last"])

        civic.election_start(self.eco, guild, days=1)
        first = civic.election_finish(self.eco, guild)
        with self.assertRaises(civic.CivicError):
            civic.election_finish(self.eco, guild)
        self.assertEqual(civic.election_status(self.eco, guild)["last"], first)


class EventsHugeHoursTest(Base):
    def test_huge_hours_raise_range_error(self):
        for hours in (int("9" * 310), "inf", 1e309):
            with self.assertRaises(ValueError):
                events.start(self.eco, 777, key="бум", hours=hours)
        self.assertIsNone(events.current(self.eco, 777))


if __name__ == "__main__":
    unittest.main()
