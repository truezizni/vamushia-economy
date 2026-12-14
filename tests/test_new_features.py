# -*- coding: utf-8 -*-
"""Тесты переводов, налогов, магазина, лотереи, выборов, кредитов,
вкладов, аукциона, событий и дивидендов."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import business
import civic
import events
import market
import settings
from economy import (AccountError, Economy, InsufficientFunds, PartyError,
                     TreasuryError, WalletError, WorkCooldown, WorkError)

UID = "1" * 18
OTHER = "2" * 18
BANK_KEY = "1234567890123"
GID = 777


def company(**over):
    data = {
        "key": BANK_KEY, "kind": "банк", "owner": UID, "name": "Тест-банк",
        "desc": "", "total": 1000, "held": 200, "price": 100,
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
        "portfolios": {OTHER: {BANK_KEY: {"qty": 200, "owner": 1, "round": 0}}},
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

    def acc(self, uid=UID):
        return self.eco.get_account(uid)


class TransferTest(Base):
    def test_transfer_with_fee(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = self.eco.transfer(UID, OTHER, 1000, GID)
        self.assertEqual(rec["amount"], 1000)
        self.assertEqual(rec["fee"], 10)
        self.assertEqual(self.acc()["cash"], 8990)
        self.assertEqual(self.acc()["bank"], 90000)
        self.assertEqual(self.acc(OTHER)["cash"], 6000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 10)
        self.assertEqual(len(self.eco.d["transfers"]), 1)

    def test_transfer_from_bank_when_cash_is_low(self):
        self.acc()["cash"] = 100.0
        rec = self.eco.transfer(UID, OTHER, 1000, GID)
        self.assertEqual(rec["cash"], 100)
        self.assertEqual(rec["bank"], 910)
        self.assertEqual(self.acc()["cash"], 0)
        self.assertEqual(self.acc()["bank"], 89090)

    def test_transfer_rejects_self_and_empty_balance(self):
        with self.assertRaises(WalletError):
            self.eco.transfer(UID, UID, 100, GID)
        with self.assertRaises(ValueError):
            self.eco.transfer(UID, OTHER, 0, GID)
        with self.assertRaises(InsufficientFunds):
            self.eco.transfer(UID, OTHER, 10_000_000, GID)


class WorkBonusTaxTest(Base):
    def test_work_salary_and_event_multiplier(self):
        rec = self.eco.work(UID, GID)
        self.assertEqual(rec["salary"], 2000)
        self.assertEqual(rec["gov"], 98000)
        self.assertEqual(self.acc()["cash"], 12000)
        events.start(self.eco, GID, key="бум", hours=2)
        rec = self.eco.work(UID, GID)
        self.assertEqual(rec["salary"], 3000)
        self.assertEqual(rec["gov"], 95000)
        self.assertEqual(self.acc()["cash"], 15000)
        self.assertEqual(self.eco.d["cfg"]["gov"], 95000)
        self.assertEqual(self.eco.spending_summary()["jobs"], 5000)

    def test_work_does_not_grow_money_supply(self):
        self.eco.refresh_people()
        before = self.eco.metrics(GID)["money"]
        self.eco.work(UID, GID)
        self.eco.claim_bonus(UID, GID)
        after = self.eco.metrics(GID)["money"]
        self.assertAlmostEqual(after, before)
        self.assertEqual(self.eco.treasury_balance(), 100000 - 2000 - 500)

    def test_work_range_is_independent_of_role_and_its_cooldown(self):
        self.eco.set_work_role(GID, 111, 2500, "2д")
        self.eco.set_setting(GID, "работа.минимум", 1000)
        self.eco.set_setting(GID, "работа.максимум", 1500)
        with patch("economy.random.randint", side_effect=[1000, 1500]) as draw:
            rec = self.eco.work(UID, GID, roles=[111], enforce_cooldown=True)
            self.assertEqual(rec["salary"], 1000)
            draw.assert_called_once_with(1000, 1500)
            self.assertEqual(self.eco.work(OTHER, GID, roles=[])["salary"], 1500)
        self.eco.claim_role_salary(UID, GID, [111])
        with self.assertRaises(WorkCooldown):
            self.eco.work(UID, GID, enforce_cooldown=True)
        self.assertEqual(self.acc()["cash"], 13500)
        self.eco.set_setting(GID, "работа.минимум", 3000)
        self.assertGreaterEqual(
            self.eco.setting(GID, "работа.максимум"), 3000)

    def test_president_salary_persists_and_unlocks_at_48_hours(self):
        self.eco.set_work_role(GID, 111, 2500, "2д")
        self.eco.allocate_article("зарплаты", 2500, admin=OTHER)
        events.start(self.eco, GID, key="бум", hours=2)
        self.eco.refresh_people()
        before = self.eco.metrics(GID)["money"]
        with patch("economy.time.time", return_value=1800000000) as clock:
            rec = self.eco.claim_role_salary(UID, GID, [111])
            self.assertEqual((rec["salary"], rec["cooldown"]), (2500, 172800))
            self.eco = Economy(self.path)
            self.assertEqual(self.acc()["cash"], 12500)
            self.assertEqual(self.eco.article("зарплаты")["spent"], 2500)
            self.assertEqual(self.eco.metrics(GID)["money"], before)
            clock.return_value += 172799.8
            with self.assertRaises(WorkCooldown):
                self.eco.claim_role_salary(UID, GID, [111])
            self.assertEqual(self.acc()["cash"], 12500)
            clock.return_value = 1800172800
            self.eco.claim_role_salary(UID, GID, [111])
            self.assertEqual(self.acc()["cash"], 15000)

    def test_salary_requires_current_membership_and_active_config(self):
        self.eco.add_work_role(GID, 111, 2500, "2д")
        with self.assertRaises(WorkError):
            self.eco.claim_role_salary(UID, GID, [222], 111)
        self.eco.claim_role_salary(UID, GID, [111])
        with self.assertRaises(WorkError):
            self.eco.claim_role_salary(UID, GID, [])
        self.eco.claim_role_salary(OTHER, GID, [111])
        self.eco.remove_work_role(GID, 111)
        with self.assertRaises(WorkError):
            self.eco.claim_role_salary(UID, GID, [111])
        self.assertEqual(self.eco.work(UID, GID)["salary"], 2000)

    def test_failed_salary_does_not_spend_cooldown(self):
        self.eco.add_work_role(GID, 111, 2500, "2д")
        self.eco.d["cfg"]["gov"] = 0
        with self.assertRaises(TreasuryError):
            self.eco.claim_role_salary(UID, GID, [111])
        self.assertEqual(self.acc()["cash"], 10000)
        self.eco.add_treasury(2500, admin=OTHER)
        self.eco.claim_role_salary(UID, GID, [111])
        self.assertEqual(self.acc()["cash"], 12500)

    def test_work_picks_best_role(self):
        self.eco.set_work_roles(GID, {
            111: {"amount": 3000, "cooldown": 0},
            222: {"amount": 5000, "cooldown": 0},
        })
        rec = self.eco.claim_role_salary(UID, GID, [111, 222])
        self.assertEqual(rec["role_id"], 222)
        self.assertEqual(rec["salary"], 5000)
        self.assertEqual(rec["mode"], "role")

    def test_work_role_without_amount_cannot_claim(self):
        self.eco.set_work_roles(GID, {111: {"amount": 0, "cooldown": 0}})
        with self.assertRaises(WorkError):
            self.eco.claim_role_salary(UID, GID, [111])

    def test_legacy_work_roles_list(self):
        self.eco.d["work"] = {"roles": {str(GID): [111]}}
        self.assertEqual(
            self.eco.work_role_configs(GID),
            {111: {"amount": 0, "cooldown": 0}})
        rec = self.eco.work(UID, GID, roles=[111])
        self.assertEqual(rec["mode"], "global")
        with self.assertRaises(WorkError):
            self.eco.claim_role_salary(UID, GID, [111])

    def test_work_role_cooldowns_are_independent(self):
        self.eco.add_work_role(GID, 111, 2000, "1ч")
        self.eco.add_work_role(GID, 222, 2500, 0)
        self.eco.claim_role_salary(UID, GID, [111, 222], 111)
        rec = self.eco.claim_role_salary(UID, GID, [111, 222], 222)
        self.assertEqual(rec["role_id"], 222)
        self.assertEqual(rec["salary"], 2500)

    def test_bonus_streak_and_cooldown(self):
        self.eco.set_setting(GID, "бонус.сумма", 1000)
        rec = self.eco.claim_bonus(UID, GID)
        self.assertEqual((rec["amount"], rec["streak"]), (1000, 1))
        self.assertEqual(rec["gov"], 99000)
        with self.assertRaises(WalletError):
            self.eco.claim_bonus(UID, GID)
        self.eco.d["daily"][UID] = {
            "ts": self.eco.d["daily"][UID]["ts"] - 25 * 3600, "streak": 1}
        rec = self.eco.claim_bonus(UID, GID)
        self.assertEqual((rec["amount"], rec["streak"]), (1100, 2))
        self.assertEqual(self.acc()["cash"], 12100)
        self.assertEqual(self.eco.d["cfg"]["gov"], 97900)
        self.assertEqual(self.eco.spending_summary()["bonuses"], 2100)

    def test_empty_treasury_blocks_payouts_but_not_theft(self):
        self.eco.d["cfg"]["gov"] = 0
        self.eco.set_setting(GID, "бонус.сумма", 1000)
        with self.assertRaises(TreasuryError):
            self.eco.work(UID, GID)
        with self.assertRaises(TreasuryError):
            self.eco.claim_bonus(UID, GID)
        with self.assertRaises(TreasuryError):
            self.eco.take_loan(UID, 1000, GID)
        with self.assertRaises(TreasuryError):
            self.eco.grant_money(UID, 100, admin=OTHER, guild_id=GID)
        self.assertEqual(self.acc()["cash"], 10000)
        self.assertIsNone(self.eco.loan_info(UID))
        rec = self.eco.steal(UID, OTHER, 100, rng=lambda: 0.0)
        self.assertTrue(rec["success"])
        self.assertEqual(self.acc()["cash"], 10100)
        self.assertEqual(self.eco.d["cfg"]["gov"], 0)

    def test_treasury_card_shows_spending(self):
        self.eco.work(UID, GID)
        self.eco.claim_bonus(UID, GID)
        card = self.eco.treasury_card()["description"]
        self.assertIn("зарплаты", card)
        self.assertIn("2 000", card)
        budget = self.eco.render(6, guild_id=GID)["description"]
        self.assertIn("Зарплаты: остаток", budget)
        self.assertIn("расход **2 000", budget)
        self.assertIn("Бонусы: остаток", budget)
        self.assertIn("расход **500", budget)

    def test_tax_collects_from_cash_first(self):
        gov = self.eco.d["cfg"]["gov"]
        self.eco.set_setting(GID, "налог.ставка", 10)
        self.eco.set_setting(GID, "налог.порог", 10000)
        rec = self.eco.collect_tax(GID, admin=UID)
        self.assertEqual(rec["total"], 9000)
        self.assertEqual(rec["payers"], 1)
        self.assertEqual(self.acc()["cash"], 1000)
        self.assertEqual(self.acc()["bank"], 90000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 9000)
        self.assertEqual(self.eco.d["taxes"][-1]["total"], 9000)

    def test_tax_rate_zero_rejected_and_event_halves_rate(self):
        with self.assertRaises(ValueError):
            self.eco.collect_tax(GID)
        self.eco.set_setting(GID, "налог.ставка", 10)
        self.eco.set_setting(GID, "налог.порог", 10000)
        events.start(self.eco, GID, key="налоги", hours=2)
        rec = self.eco.collect_tax(GID)
        self.assertEqual(rec["total"], 4500)


class TopTest(Base):
    def test_top_wealth_orders_by_total(self):
        rows = self.eco.top_wealth(10)
        self.assertEqual([row["uid"] for row in rows], [UID, OTHER])
        self.assertEqual(rows[0]["total"], 100000)
        cash = self.eco.top_wealth(10, by="cash")
        self.assertEqual(cash[0]["uid"], UID)

    def test_top_companies_and_parties(self):
        self.eco.top_companies(5)
        rows = self.eco.top_companies(5)
        self.assertEqual(rows[0]["name"], "Тест-банк")
        self.assertEqual(rows[0]["value"], 100000)
        party = self.eco.create_party(GID, UID, "Тестовая партия")
        self.eco.join_party(GID, OTHER, party["id"])
        rows = self.eco.top_parties(GID, 5)
        self.assertEqual(rows[0]["members"], 2)


class ShopTest(Base):
    def test_add_buy_and_refund(self):
        gov = self.eco.d["cfg"]["gov"]
        item = civic.shop_add(self.eco, GID, "Роль горожанина", 1000,
                              role_id=123)
        self.assertEqual(item["id"], "1")
        rec = civic.shop_buy(self.eco, GID, UID, item["id"])
        self.assertEqual(rec["amount"], 1000)
        self.assertEqual(self.acc()["cash"], 9000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 1000)
        civic.shop_refund(self.eco, GID, UID, 1000)
        self.assertEqual(self.acc()["cash"], 10000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov)

    def test_shop_event_discount(self):
        item = civic.shop_add(self.eco, GID, "Скидочный товар", 1000)
        events.start(self.eco, GID, key="ярмарка", hours=2)
        rec = civic.shop_buy(self.eco, GID, UID, item["id"])
        self.assertEqual(rec["base"], 1000)
        self.assertEqual(rec["amount"], 800)

    def test_shop_validation(self):
        with self.assertRaises(civic.CivicError):
            civic.shop_add(self.eco, GID, "x", 100)
        with self.assertRaises(civic.CivicError):
            civic.shop_add(self.eco, GID, "Товар", 0)
        civic.shop_add(self.eco, GID, "Товар", 100)
        with self.assertRaises(civic.CivicError):
            civic.shop_add(self.eco, GID, "Товар", 200)


class LotteryTest(Base):
    def test_buy_and_draw(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = civic.lottery_buy(self.eco, GID, UID, 2)
        self.assertEqual(rec["cost"], 1000)
        self.assertEqual(rec["fee"], 100)
        self.assertEqual(rec["pot"], 900)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 100)
        result = civic.lottery_draw(self.eco, GID, rng=lambda: 0.5)
        self.assertEqual(result["winner"], UID)
        self.assertEqual(result["amount"], 900)
        self.assertEqual(self.acc()["cash"], 9900)
        info = civic.lottery_info(self.eco, GID, UID)
        self.assertEqual(info["pot"], 0)
        self.assertEqual(info["round"], 2)
        self.assertEqual(info["total_tickets"], 0)

    def test_draw_without_tickets(self):
        with self.assertRaises(civic.CivicError):
            civic.lottery_draw(self.eco, GID)


class ElectionTest(Base):
    def test_election_flow_and_revote(self):
        with self.assertRaises(civic.CivicError):
            civic.election_join(self.eco, GID, UID)
        civic.election_start(self.eco, GID, days=2, role_id=555)
        civic.election_join(self.eco, GID, UID, name="Первый")
        civic.election_join(self.eco, GID, OTHER, name="Второй")
        with self.assertRaises(civic.CivicError):
            civic.election_join(self.eco, GID, UID)
        civic.election_vote(self.eco, GID, UID, UID)
        civic.election_vote(self.eco, GID, OTHER, UID)
        rec = civic.election_vote(self.eco, GID, OTHER, OTHER)
        self.assertEqual(rec["total_votes"], 2)
        civic.election_vote(self.eco, GID, OTHER, UID)
        result = civic.election_finish(self.eco, GID)
        self.assertEqual(result["winner"], UID)
        self.assertEqual(result["role"], 555)
        status = civic.election_status(self.eco, GID)
        self.assertFalse(status["active"])
        self.assertEqual(status["last"]["winner"], UID)

    def test_election_requires_candidate(self):
        civic.election_start(self.eco, GID, days=1)
        with self.assertRaises(civic.CivicError):
            civic.election_vote(self.eco, GID, UID, OTHER)


class DividendTest(Base):
    def test_pay_dividends_to_owner_and_shareholders(self):
        rec = market.pay_dividends(self.eco, BANK_KEY, 10000, actor=UID)
        self.assertEqual(rec["amount"], 10000)
        payouts = {row["uid"]: row["amount"] for row in rec["payouts"]}
        self.assertEqual(payouts[UID], 8000)
        self.assertEqual(payouts[OTHER], 2000)
        self.assertEqual(self.acc()["cash"], 18000)
        self.assertEqual(self.acc(OTHER)["cash"], 7000)
        c = business.find(self.eco, BANK_KEY)
        self.assertEqual(c["capital"], 90000)
        self.assertEqual(c["div"], 10000)
        self.assertEqual(len(self.eco.d["dividend_log"]), 1)

    def test_dividends_validation(self):
        with self.assertRaises(business.BusinessError):
            market.pay_dividends(self.eco, BANK_KEY, 0)
        with self.assertRaises(business.BusinessError):
            market.pay_dividends(self.eco, BANK_KEY, 200000)


class LoanDepositTest(Base):
    def test_loan_take_and_repay(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = self.eco.take_loan(UID, 10000, GID)
        self.assertEqual(rec["rate"], 10)
        self.assertEqual(rec["debt"], 11000)
        self.assertEqual(rec["gov"], gov - 10000)
        self.assertEqual(self.acc()["cash"], 20000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov - 10000)
        with self.assertRaises(WalletError):
            self.eco.take_loan(UID, 1000, GID)
        rec = self.eco.repay_loan(UID, 5000, GID)
        self.assertEqual(rec["left"], 6000)
        self.assertEqual(self.acc()["cash"], 15000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov - 5000)
        rec = self.eco.repay_loan(UID, None, GID)
        self.assertTrue(rec["closed"])
        self.assertEqual(self.acc()["cash"], 9000)
        self.assertIsNone(self.eco.loan_info(UID))
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 1000)

    def test_loan_requires_account_and_limit(self):
        self.acc()["acct"] = False
        with self.assertRaises(AccountError):
            self.eco.take_loan(UID, 1000, GID)
        self.acc()["acct"] = True
        with self.assertRaises(WalletError):
            self.eco.take_loan(UID, 100_000_000, GID)

    def test_deposit_interest_and_close(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = self.eco.open_deposit(UID, 10000, GID)
        self.assertEqual(rec["rate"], 0.5)
        self.assertEqual(self.acc()["cash"], 0)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov)
        raw = self.eco.d["deposits"][UID]
        raw["last"] -= 2 * 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 100)
        self.assertEqual(info["amount"], 10100)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov - 100)
        rec = self.eco.close_deposit(UID)
        self.assertEqual(rec["amount"], 10100)
        self.assertEqual(rec["interest"], 100)
        self.assertEqual(self.acc()["cash"], 10100)
        self.assertIsNone(self.eco.deposit_info(UID))

    def test_deposit_interest_stops_when_treasury_empty(self):
        self.eco.open_deposit(UID, 10000, GID)
        gov = self.eco.d["cfg"]["gov"]
        self.eco.d["cfg"]["gov"] = 40
        raw = self.eco.d["deposits"][UID]
        raw["last"] -= 2 * 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 40)
        self.assertEqual(info["amount"], 10040)
        self.assertEqual(self.eco.d["cfg"]["gov"], 0)
        raw["last"] -= 86400
        info = self.eco.deposit_info(UID)
        self.assertEqual(info["interest"], 40)
        self.assertEqual(self.eco.d["cfg"]["gov"], 0)
        self.assertGreater(gov, 0)

    def test_deposit_topup_and_limit(self):
        with self.assertRaises(WalletError):
            self.eco.topup_deposit(UID, 1000, GID)
        self.eco.open_deposit(UID, 10000, GID)
        rec = self.eco.topup_deposit(UID, 5000, GID)
        self.assertEqual(rec["total"], 15000)
        self.assertEqual(self.acc()["cash"], 0)
        self.assertEqual(self.acc()["bank"], 85000)
        with self.assertRaises(WalletError):
            self.eco.open_deposit(OTHER, 2_000_000, GID)


class AuctionTest(Base):
    def test_bid_outbid_and_settle(self):
        lot = civic.auction_create(self.eco, GID, "Золотая роль", 1000,
                                   role_id=123, days=1)
        rec = civic.auction_bid(self.eco, GID, UID, lot["id"], 1500)
        self.assertEqual(rec["lot"]["leader"], UID)
        self.assertEqual(self.acc()["cash"], 8500)
        rec = civic.auction_bid(self.eco, GID, OTHER, lot["id"], 2000)
        self.assertEqual(rec["refunded"], 1500)
        self.assertEqual(self.acc()["cash"], 10000)
        self.assertEqual(self.acc(OTHER)["cash"], 3000)
        gov = self.eco.d["cfg"]["gov"]
        result = civic.auction_settle(self.eco, GID, lot["id"],
                                      role_exists=True, force=True)
        self.assertEqual(result["winner"], OTHER)
        self.assertEqual(result["amount"], 2000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 2000)
        self.assertFalse(result["lot"]["active"])

    def test_missing_role_refunds_winner(self):
        lot = civic.auction_create(self.eco, GID, "Лот с ролью", 500,
                                   role_id=999, days=1)
        civic.auction_bid(self.eco, GID, UID, lot["id"], 700)
        gov = self.eco.d["cfg"]["gov"]
        result = civic.auction_settle(self.eco, GID, lot["id"],
                                      role_exists=False, force=True)
        self.assertTrue(result["refunded"])
        self.assertEqual(self.acc()["cash"], 10000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov)

    def test_bid_validation_and_cancel(self):
        lot = civic.auction_create(self.eco, GID, "Лот", 1000, days=1)
        with self.assertRaises(civic.CivicError):
            civic.auction_bid(self.eco, GID, UID, lot["id"], 500)
        civic.auction_bid(self.eco, GID, UID, lot["id"], 1000)
        result = civic.auction_cancel(self.eco, GID, lot["id"])
        self.assertEqual(result["refunded"], 1000)
        self.assertEqual(self.acc()["cash"], 10000)
        with self.assertRaises(civic.CivicError):
            civic.auction_cancel(self.eco, GID, lot["id"])


class EventTest(Base):
    def test_start_effects_and_stop(self):
        self.eco.set_setting(GID, "работа.зарплата", 2000)
        active = events.start(self.eco, GID, key="бум", hours=2)
        self.assertEqual(active["salary"], 1.5)
        self.assertEqual(events.salary_mult(self.eco, GID), 1.5)
        rec = self.eco.work(UID, GID)
        self.assertEqual(rec["salary"], 3000)
        stopped = events.stop(self.eco, GID)
        self.assertIsNotNone(stopped)
        self.assertEqual(events.salary_mult(self.eco, GID), 1.0)
        self.assertEqual(self.eco.work(UID, GID)["salary"], 2000)

    def test_only_one_event_and_unknown_key(self):
        events.start(self.eco, GID, key="ярмарка", hours=1)
        with self.assertRaises(ValueError):
            events.start(self.eco, GID, key="бум", hours=1)
        events.stop(self.eco, GID)
        with self.assertRaises(ValueError):
            events.start(self.eco, GID, key="неизвестно", hours=1)
        with self.assertRaises(ValueError):
            events.start(self.eco, GID, key="кризис", hours=0)

    def test_status_and_history(self):
        events.start(self.eco, GID, key="ажиотаж", hours=2)
        status = events.status(self.eco, GID)
        self.assertTrue(status["active"])
        self.assertGreater(status["left"], 0)
        events.stop(self.eco, GID)
        status = events.status(self.eco, GID)
        self.assertIsNone(status["active"])
        self.assertEqual(status["history"][-1]["key"], "ажиотаж")


class PersistenceTest(Base):
    def test_new_state_survives_reload(self):
        self.eco.take_loan(UID, 1000, GID)
        self.eco.open_deposit(OTHER, 1000, GID)
        civic.auction_create(self.eco, GID, "Лот", 1000, days=1)
        events.start(self.eco, GID, key="бум", hours=2)
        reloaded = Economy(self.path)
        self.assertIsNotNone(reloaded.loan_info(UID))
        self.assertIsNotNone(reloaded.deposit_info(OTHER))
        self.assertEqual(len(civic.auction_lots(reloaded, GID)), 1)
        self.assertIsNotNone(events.current(reloaded, GID))


class SettingsTest(unittest.TestCase):
    def test_new_settings_resolve(self):
        self.assertEqual(settings.resolve_value_key("кредит ставка"),
                         "кредит.ставка")
        self.assertEqual(settings.resolve_value_key("вклад лимит"),
                         "вклад.максимум")
        self.assertEqual(settings.resolve_value_key("аукцион дни"),
                         "аукцион.длительность")
        self.assertEqual(settings.resolve_value_key("событие часы"),
                         "событие.длительность")
        self.assertEqual(settings.resolve_value_key("работа минимум"),
                         "работа.минимум")
        self.assertEqual(settings.resolve_value_key("зарплата максимум"),
                         "работа.максимум")
        self.assertEqual(settings.resolve_value_key("банк роль"),
                         "банк.роль")
        self.assertEqual(settings.resolve_value_key("bank.role"),
                         "банк.роль")

    def test_new_commands_resolve(self):
        self.assertEqual(settings.resolve_command_key("кредит"), "кредит")
        self.assertEqual(settings.resolve_command_key("займ"), "кредит")
        self.assertEqual(settings.resolve_command_key("депозит"), "вклад")
        self.assertEqual(settings.resolve_command_key("аукцион лот"),
                         "аукцион.управление")
        self.assertEqual(settings.resolve_command_key("событие старт"),
                         "событие.управление")
        self.assertEqual(settings.resolve_command_key("работа роли"),
                         "работа.управление")
        self.assertEqual(settings.resolve_command_key("работа.минимум"),
                         "работа.управление")
        self.assertEqual(settings.default_level("аукцион"), "все")
        self.assertEqual(settings.default_level("событие.управление"),
                         "регулятор")
        self.assertEqual(settings.default_level("работа.управление"),
                         "регулятор")
        self.assertEqual(settings.resolve_command_key("банк роль"),
                         "банк.роль")
        self.assertEqual(settings.default_level("банк.роль"), "регулятор")

    def test_settings_coerce_new_values(self):
        self.assertEqual(settings.coerce_value("кредит.ставка", "12,5"), 12.5)
        self.assertEqual(settings.coerce_value("вклад.ставка", "0.5"), 0.5)
        with self.assertRaises(ValueError):
            settings.coerce_value("кредит.лимит", "-1")
        self.assertEqual(settings.coerce_value("банк.роль", "<@&555>"), 555)
        self.assertEqual(settings.coerce_value("банк.роль", "сброс"), 0)
        self.assertEqual(settings.format_value("банк.роль", 0), "авто")


if __name__ == "__main__":
    unittest.main()
