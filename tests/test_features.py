# -*- coding: utf-8 -*-
"""Тесты кошельков, реестра компаний и биржи."""
import json
import tempfile
import time
import unittest
from pathlib import Path

import business
import market
import settings
from economy import (AccountError, Economy, InsufficientFunds, PartyError,
                     ResidenceError, TheftCooldown, TheftError, TreasuryError)

UID = "1" * 18
OTHER = "2" * 18
BANK_KEY = "1234567890123"


def company(**over):
    base = {
        "key": BANK_KEY, "kind": "банк", "owner": UID, "name": "Тест-банк",
        "desc": "Тестовый банк", "total": 1000, "held": 0, "price": 100,
        "open_price": 100, "capital": 50000, "license": "LIC00001",
        "need": 0, "status": "A", "low_since": 0, "div": 0, "div_at": 0,
        "round": 0, "open_session": "",
    }
    base.update(over)
    return base


def sample(**over):
    data = {
        "pop": 100,
        "companies": [company()],
        "rich": [{"id": UID, "value": 1005000, "cash": 5000, "bank": 1000000,
                  "reserve": 0, "acct": True, "bank_id": BANK_KEY,
                  "roles": ["owner", "bind", "cit"]}],
        "accounts": {}, "portfolios": {}, "licenses": {}, "market": {},
        "legacy": {},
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


class WalletTest(Base):
    def test_arrest_takes_cash_then_bank(self):
        rec = self.eco.arrest(UID, 5200, admin=OTHER)
        acc = self.eco.get_account(UID)
        self.assertEqual(rec["amount"], 5200)
        self.assertEqual(rec["cash"], 5000)
        self.assertEqual(rec["bank"], 200)
        self.assertEqual(acc["cash"], 0)
        self.assertEqual(acc["bank"], 999800)
        self.assertEqual(acc["reserve"], 5200)
        self.assertTrue(acc["acct"])
        self.assertEqual(len(self.eco.d["arrest_log"]), 1)

    def test_arrest_all_and_release(self):
        rec = self.eco.arrest(UID)
        self.assertEqual(rec["amount"], 1005000)
        self.assertEqual(self.eco.get_account(UID)["bank"], 0)
        back = self.eco.release(UID, 5000)
        acc = self.eco.get_account(UID)
        self.assertEqual(back["amount"], 5000)
        self.assertEqual(acc["cash"], 5000)
        self.assertEqual(acc["reserve"], 1000000)
        self.assertEqual(len(self.eco.d["arrest_log"]), 2)
        self.assertTrue(self.eco.d["arrest_log"][-1]["release"])

    def test_arrest_insufficient(self):
        with self.assertRaises(InsufficientFunds):
            self.eco.arrest(UID, 2000000)
        with self.assertRaises(ValueError):
            self.eco.arrest(UID, 0)
        with self.assertRaises(InsufficientFunds):
            self.eco.release(UID, 1)

    def test_close_account(self):
        with self.assertRaises(AccountError):
            self.eco.close_account(UID)  # на счёте есть деньги
        acc = self.eco.get_account(UID)
        acc["bank"] = 0.0
        self.assertEqual(self.eco.close_account(UID), "Тест-банк")
        acc = self.eco.get_account(UID)
        self.assertFalse(acc["acct"])
        self.assertEqual(acc["bank_id"], "")

    def test_close_account_with_debt(self):
        self.eco.get_account(UID)["bank"] = -50
        with self.assertRaises(AccountError):
            self.eco.close_account(UID)

    def test_close_account_without_account(self):
        with self.assertRaises(AccountError):
            self.eco.close_account(OTHER)

    def test_bind_account(self):
        acc = self.eco.get_account(OTHER)
        acc["bank"] = 125
        self.eco.bind_account(OTHER, BANK_KEY)
        acc = self.eco.get_account(OTHER)
        self.assertTrue(acc["acct"])
        self.assertEqual(acc["bank_id"], BANK_KEY)
        self.assertEqual(acc["bank"], 125)
        with self.assertRaises(AccountError):
            self.eco.bind_account(OTHER, BANK_KEY)

    def test_switch_account_keeps_balance(self):
        self.eco.get_account(UID)["bank"] = 900
        self.eco.bind_account(UID, "9999999999999", switch=True)
        acc = self.eco.get_account(UID)
        self.assertEqual(acc["bank_id"], "9999999999999")
        self.assertEqual(acc["bank"], 900)
        with self.assertRaises(AccountError):
            self.eco.bind_account(UID, "9999999999999", switch=True)

    def test_switch_requires_account(self):
        with self.assertRaises(AccountError):
            self.eco.bind_account(OTHER, BANK_KEY, switch=True)

    def test_people_uses_account_balances(self):
        acc = self.eco.get_account(UID)
        acc["cash"], acc["bank"], acc["reserve"] = 100.0, 200.0, 300.0
        p = self.eco.refresh_people()
        self.assertEqual(p["rich_tot"], 600)
        self.assertEqual((p["cash"], p["bank"], p["reserve"]), (100, 200, 300))
        self.assertEqual(p["rich_max"], 600)


class TheftTest(Base):
    def setUp(self):
        super().setUp()
        self.eco.get_account(OTHER)["cash"] = 10000.0
        self.eco.save()

    def victim_cash(self):
        return self.eco.get_account(OTHER)["cash"]

    def test_success(self):
        rec = self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.0)
        self.assertTrue(rec["success"])
        self.assertEqual(rec["amount"], 1000)
        self.assertEqual(rec["chance"], 66.0)
        self.assertEqual(rec["fine"], 0)
        self.assertEqual(rec["thief_cash"], 6000)
        self.assertEqual(rec["victim_cash"], 9000)
        self.assertEqual(self.victim_cash(), 9000)
        self.assertEqual(len(self.eco.d["theft"]["log"]), 1)

    def test_success_takes_all(self):
        rec = self.eco.steal(UID, OTHER, None, rng=lambda: 0.0)
        self.assertTrue(rec["success"])
        self.assertEqual(rec["amount"], 10000)
        self.assertEqual(rec["chance"], 30.0)
        self.assertEqual(self.victim_cash(), 0)
        self.assertEqual(self.eco.get_account(UID)["cash"], 15000)

    def test_failure_pays_compensation(self):
        rec = self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.99)
        self.assertFalse(rec["success"])
        self.assertEqual(rec["fine"], 250)
        self.assertEqual(rec["thief_cash"], 4750)
        self.assertEqual(rec["thief_bank"], 1000000)
        self.assertEqual(self.victim_cash(), 10250)

    def test_fine_capped_by_available_money(self):
        acc = self.eco.get_account(UID)
        acc["cash"], acc["bank"] = 0.0, 50.0
        rec = self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.99)
        self.assertFalse(rec["success"])
        self.assertEqual(rec["fine"], 50)
        self.assertEqual(rec["thief_cash"], 0)
        self.assertEqual(rec["thief_bank"], 0)
        self.assertEqual(self.victim_cash(), 10050)

    def test_cooldown_after_attempt(self):
        self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.0)
        with self.assertRaises(TheftCooldown) as caught:
            self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.0)
        self.assertGreater(caught.exception.seconds, 590)
        self.assertLessEqual(caught.exception.seconds, 600)

    def test_invalid_attempts_do_not_start_cooldown(self):
        with self.assertRaises(TheftError):
            self.eco.steal(UID, OTHER, 99)
        with self.assertRaises(TheftError):
            self.eco.steal(UID, OTHER, 10001)
        with self.assertRaises(TheftError):
            self.eco.steal(UID, UID, 100)
        with self.assertRaises(TheftError):
            self.eco.steal(UID, "3" * 18, 100)
        self.assertEqual(self.eco.theft_wait(UID), 0)

    def test_theft_state_persists(self):
        self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.0)
        reloaded = Economy(self.path)
        self.assertEqual(len(reloaded.d["theft"]["log"]), 1)
        self.assertGreater(reloaded.theft_wait(UID), 0)


class ResidenceTest(Base):
    def test_buy_takes_cash_then_bank(self):
        gov = self.eco.d["cfg"]["gov"]
        rec = self.eco.buy_residence(UID)
        acc = self.eco.get_account(UID)
        self.assertEqual(rec["amount"], 50000)
        self.assertEqual(rec["cash"], 5000)
        self.assertEqual(rec["bank"], 45000)
        self.assertEqual(acc["cash"], 0)
        self.assertEqual(acc["bank"], 955000)
        self.assertEqual(self.eco.d["cfg"]["gov"], gov + 50000)
        permit = self.eco.residence_of(UID)
        self.assertEqual(permit["paid"], 50000)
        self.assertEqual(permit["by"], "purchase")
        self.assertTrue(permit["number"].startswith("ВНЖ-"))

    def test_buy_insufficient_funds(self):
        self.eco.get_account(UID)["bank"] = 100
        with self.assertRaises(InsufficientFunds):
            self.eco.buy_residence(UID)
        self.assertIsNone(self.eco.residence_of(UID))
        self.assertEqual(self.eco.get_account(UID)["cash"], 5000)

    def test_buy_twice_rejected(self):
        self.eco.buy_residence(UID)
        with self.assertRaises(ResidenceError):
            self.eco.buy_residence(UID)

    def test_grant_and_revoke(self):
        permit = self.eco.grant_residence(OTHER, admin=UID)
        self.assertEqual(permit["paid"], 0)
        self.assertIn(f"admin:{UID}", permit["by"])
        self.assertIsNotNone(self.eco.residence_of(OTHER))
        with self.assertRaises(ResidenceError):
            self.eco.grant_residence(OTHER)
        removed = self.eco.revoke_residence(OTHER)
        self.assertEqual(removed["number"], permit["number"])
        self.assertIsNone(self.eco.residence_of(OTHER))
        with self.assertRaises(ResidenceError):
            self.eco.revoke_residence(OTHER)

    def test_set_price(self):
        self.assertEqual(self.eco.set_residence_price(1234), 1234)
        self.assertEqual(self.eco.residence_price(), 1234)
        with self.assertRaises(ValueError):
            self.eco.set_residence_price(0)
        with self.assertRaises(ValueError):
            self.eco.set_residence_price(-5)

    def test_price_used_by_purchase(self):
        self.eco.set_residence_price(1000)
        rec = self.eco.buy_residence(UID)
        self.assertEqual(rec["amount"], 1000)
        self.assertEqual(rec["cash"], 1000)
        self.assertEqual(rec["bank"], 0)

    def test_residence_persists(self):
        self.eco.buy_residence(UID)
        self.eco.set_residence_price(7000)
        reloaded = Economy(self.path)
        self.assertEqual(reloaded.residence_price(), 7000)
        self.assertIsNotNone(reloaded.residence_of(UID))


class RegulationTest(Base):
    def test_default_is_none(self):
        self.assertIsNone(self.eco.regulation_roles("123"))

    def test_set_and_persist(self):
        ids = self.eco.set_regulation_roles("123", [5, "6", 6, 0, "bad", -1])
        self.assertEqual(ids, [5, 6])
        self.assertEqual(self.eco.regulation_roles("123"), [5, 6])
        reloaded = Economy(self.path)
        self.assertEqual(reloaded.regulation_roles("123"), [5, 6])

    def test_empty_list_is_explicit(self):
        self.eco.set_regulation_roles("123", [])
        self.assertEqual(self.eco.regulation_roles("123"), [])

    def test_clear(self):
        self.eco.set_regulation_roles("123", [5])
        self.assertTrue(self.eco.clear_regulation_roles("123"))
        self.assertIsNone(self.eco.regulation_roles("123"))
        self.assertFalse(self.eco.clear_regulation_roles("123"))

    def test_guilds_are_separate(self):
        self.eco.set_regulation_roles("111", [5])
        self.eco.set_regulation_roles("222", [6])
        self.assertEqual(self.eco.regulation_roles("111"), [5])
        self.assertEqual(self.eco.regulation_roles("222"), [6])


class GrantMoneyTest(Base):
    def setUp(self):
        super().setUp()
        self.eco.d["cfg"]["gov"] = 100000
        self.eco.save()

    def test_grant_to_self_and_other(self):
        rec = self.eco.grant_money(UID, 1500, admin=OTHER, guild_id="123")
        self.assertEqual(rec["amount"], 1500)
        self.assertEqual(rec["cash"], 6500)
        self.assertEqual(rec["gov"], 98500)
        self.assertEqual(self.eco.get_account(UID)["cash"], 6500)
        self.assertEqual(self.eco.d["cfg"]["gov"], 98500)
        self.assertEqual(len(self.eco.d["grants"]), 1)
        self.assertEqual(self.eco.d["grants"][0]["admin"], OTHER)
        other = self.eco.grant_money(OTHER, 250, admin=UID, guild_id="123")
        self.assertEqual(other["cash"], 250)
        self.assertEqual(self.eco.d["cfg"]["gov"], 98250)
        self.assertEqual(len(self.eco.d["grants"]), 2)

    def test_grant_persists(self):
        self.eco.grant_money(UID, 777, admin=OTHER)
        reloaded = Economy(self.path)
        self.assertEqual(reloaded.get_account(UID)["cash"], 5777)
        self.assertEqual(reloaded.d["cfg"]["gov"], 99223)
        self.assertEqual(len(reloaded.d["grants"]), 1)

    def test_grant_rejects_bad_amounts(self):
        with self.assertRaises(ValueError):
            self.eco.grant_money(UID, 0)
        with self.assertRaises(ValueError):
            self.eco.grant_money(UID, -100)
        self.assertEqual(self.eco.get_account(UID)["cash"], 5000)
        self.assertEqual(self.eco.d["cfg"]["gov"], 100000)

    def test_grant_requires_treasury(self):
        self.eco.d["cfg"]["gov"] = 0
        with self.assertRaises(TreasuryError):
            self.eco.grant_money(UID, 100)
        self.assertEqual(self.eco.get_account(UID)["cash"], 5000)


class SettingsTest(Base):
    GID = "999888777"

    def test_defaults(self):
        self.assertEqual(self.eco.setting(self.GID, "кража.минимум"), 100)
        self.assertEqual(self.eco.setting(self.GID, "кража.шанс_макс"), 70)
        self.assertEqual(self.eco.setting(self.GID, "кража.шанс_мин"), 30)
        self.assertEqual(self.eco.command_cooldown(self.GID, "украсть"), 600)
        self.assertEqual(self.eco.command_cooldown(self.GID, "баланс"), 0)
        rule = self.eco.access_rule(self.GID, "биржа.управление")
        self.assertEqual(rule["level"], "регулятор")
        self.assertEqual(rule["roles"], [])
        self.assertFalse(rule["custom"])

    def test_set_values_and_aliases(self):
        self.assertEqual(self.eco.set_setting(self.GID, "кража мин", 250), 250)
        self.assertEqual(self.eco.setting(self.GID, "кража.минимум"), 250)
        self.assertEqual(self.eco.set_setting(self.GID, "биржа комиссия", 2.5), 2.5)
        self.assertEqual(self.eco.setting(self.GID, "биржа.комиссия"), 2.5)
        self.assertEqual(self.eco.set_setting(self.GID, "выдать лимит", 10000), 10000)
        self.assertEqual(self.eco.setting(self.GID, "выдать.максимум"), 10000)

    def test_values_persist_and_are_per_guild(self):
        self.eco.set_setting(self.GID, "кража.минимум", 250)
        self.eco.set_setting("111", "кража.минимум", 700)
        self.assertEqual(self.eco.setting("222", "кража.минимум"), 100)
        reloaded = Economy(self.path)
        self.assertEqual(reloaded.setting(self.GID, "кража.минимум"), 250)
        self.assertEqual(reloaded.setting("111", "кража.минимум"), 700)

    def test_value_validation(self):
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "кража.шанс_макс", 150)
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "кража.шанс_мин", 90)
        self.eco.set_setting(self.GID, "кража.шанс_макс", 80)
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "кража.шанс_мин", 81)
        self.eco.set_setting(self.GID, "кража.шанс_мин", 20)
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "кража.шанс_макс", 10)
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "внж.цена", 0)
        with self.assertRaises(KeyError):
            self.eco.set_setting(self.GID, "нет.такого", 1)

    def test_residence_price_per_guild(self):
        self.eco.set_setting(self.GID, "внж.цена", 12345)
        self.assertEqual(self.eco.residence_price(self.GID), 12345)
        self.assertEqual(self.eco.residence_price(), 50000)
        rec = self.eco.buy_residence(UID, guild_id=self.GID)
        self.assertEqual(rec["amount"], 12345)
        self.assertEqual(self.eco.residence_of(UID)["paid"], 12345)
        self.assertTrue(self.eco.reset_setting(self.GID, "внж.цена"))
        self.assertEqual(self.eco.residence_price(self.GID), 50000)

    def test_residence_role_setting(self):
        self.assertEqual(self.eco.setting(self.GID, "внж.роль"), 0)
        self.assertEqual(settings.format_value("внж.роль", 0), "авто")
        self.assertEqual(
            settings.format_value("внж.роль", 123456789), "<@&123456789>")
        self.assertEqual(
            self.eco.set_setting(self.GID, "внж.роль", 123456789), 123456789)
        self.assertEqual(self.eco.setting(self.GID, "внж.роль"), 123456789)
        self.assertEqual(
            self.eco.set_setting(self.GID, "внж.роль", "<@&987654321>"),
            987654321)
        with self.assertRaises(ValueError):
            self.eco.set_setting(self.GID, "внж.роль", "без id")
        self.assertEqual(
            self.eco.set_setting(self.GID, "внж.роль", "сброс"), 0)
        self.assertTrue(self.eco.has_setting(self.GID, "внж.роль"))
        self.assertEqual(
            self.eco.set_setting(self.GID, "внж.роль", "777"), 777)
        reloaded = Economy(self.path)
        self.assertEqual(reloaded.setting(self.GID, "внж.роль"), 777)
        self.assertEqual(reloaded.setting("111", "внж.роль"), 0)

    def test_access_levels_and_roles(self):
        rule = self.eco.set_access_level(self.GID, "биржа управление", "админ")
        self.assertEqual(rule["level"], "админ")
        self.assertTrue(rule["custom"])
        self.eco.set_access_roles(self.GID, "биржа.управление", [501, "502", 501])
        rule = self.eco.access_rule(self.GID, "биржа.управление")
        self.assertEqual(rule["roles"], [501, 502])
        self.eco.add_access_role(self.GID, "биржа.управление", 503)
        self.assertEqual(self.eco.access_rule(self.GID, "биржа.управление")["roles"],
                         [501, 502, 503])
        self.eco.remove_access_role(self.GID, "биржа.управление", 501)
        self.assertEqual(self.eco.access_rule(self.GID, "биржа.управление")["roles"],
                         [502, 503])
        self.assertTrue(self.eco.reset_access(self.GID, "биржа.управление"))
        self.assertEqual(self.eco.access_rule(self.GID, "биржа.управление")["level"],
                         "регулятор")
        with self.assertRaises(ValueError):
            self.eco.set_access_level(self.GID, "настройки", "все")
        with self.assertRaises(ValueError):
            self.eco.set_access_roles(self.GID, "рег", [1])

    def test_cooldowns(self):
        self.assertEqual(self.eco.set_command_cooldown(self.GID, "баланс", 120), 120)
        self.assertEqual(self.eco.command_cooldown(self.GID, "баланс"), 120)
        self.assertEqual(self.eco.cooldown_remaining(self.GID, UID, "баланс"), 0)
        self.eco.mark_cooldown(self.GID, UID, "баланс")
        wait = self.eco.cooldown_remaining(self.GID, UID, "баланс")
        self.assertGreater(wait, 110)
        self.assertLessEqual(wait, 120)
        self.assertTrue(self.eco.reset_cooldown(self.GID, UID, "баланс"))
        self.assertEqual(self.eco.cooldown_remaining(self.GID, UID, "баланс"), 0)
        self.assertTrue(self.eco.reset_command_cooldown(self.GID, "баланс"))
        self.assertEqual(self.eco.command_cooldown(self.GID, "баланс"), 0)

    def test_theft_uses_guild_settings(self):
        self.eco.set_command_cooldown(self.GID, "украсть", 0)
        self.eco.set_setting(self.GID, "кража.минимум", 500)
        self.eco.set_setting(self.GID, "кража.шанс_макс", 80)
        self.eco.set_setting(self.GID, "кража.шанс_мин", 40)
        self.eco.get_account(OTHER)["cash"] = 10000.0
        with self.assertRaises(TheftError):
            self.eco.steal(UID, OTHER, 400, rng=lambda: 0.0, guild_id=self.GID)
        rec = self.eco.steal(UID, OTHER, 500, rng=lambda: 0.0, guild_id=self.GID)
        self.assertTrue(rec["success"])
        self.assertEqual(rec["chance"], 78.0)
        self.assertEqual(rec["cooldown"], 0)
        rec = self.eco.steal(UID, OTHER, 500, rng=lambda: 0.0, guild_id=self.GID)
        self.assertTrue(rec["success"])

    def test_theft_fine_settings(self):
        self.eco.set_setting(self.GID, "кража.штраф", 50)
        self.eco.set_setting(self.GID, "кража.штраф_мин", 200)
        self.eco.get_account(OTHER)["cash"] = 10000.0
        rec = self.eco.steal(UID, OTHER, 1000, rng=lambda: 0.99,
                             guild_id=self.GID)
        self.assertFalse(rec["success"])
        self.assertEqual(rec["fine"], 500)

    def test_reset_guild(self):
        self.eco.set_setting(self.GID, "кража.минимум", 300)
        self.eco.set_access_level(self.GID, "биржа", "админ")
        self.eco.set_command_cooldown(self.GID, "биржа", 60)
        self.assertTrue(self.eco.reset_guild_settings(self.GID))
        self.assertEqual(self.eco.setting(self.GID, "кража.минимум"), 100)
        self.assertEqual(self.eco.access_rule(self.GID, "биржа")["level"], "все")
        self.assertEqual(self.eco.command_cooldown(self.GID, "биржа"), 0)

    def test_market_fee_helper(self):
        self.assertEqual(market._fee(0, 1), 0)
        self.assertEqual(market._fee(1000, 0), 0)
        self.assertEqual(market._fee(1000, 1), 10)
        self.assertEqual(market._fee(1000, 2.5), 25)


class PartyTest(Base):
    GID = "999888777"

    def test_create_and_lookup(self):
        party = self.eco.create_party(self.GID, UID, "Партия тестов")
        self.assertEqual(party["id"], "1")
        self.assertEqual(party["owner"], UID)
        self.assertEqual(party["members"], [UID])
        self.assertEqual(party["fee"], 0)
        self.assertEqual(len(self.eco.party_list(self.GID)), 1)
        self.assertIs(self.eco.party_by_ref(self.GID, "1"), party)
        self.assertIs(self.eco.party_by_ref(self.GID, "партия тестов"), party)
        self.assertIs(self.eco.party_of(self.GID, UID), party)
        self.assertIsNone(self.eco.party_of(self.GID, OTHER))
        self.assertEqual(self.eco.party_list("12345"), [])

    def test_fee_goes_cash_then_bank_and_to_treasury(self):
        self.eco.set_setting(self.GID, "партия.пошлина", 7000)
        party = self.eco.create_party(self.GID, UID, "Платная")
        acc = self.eco.get_account(UID)
        self.assertEqual(acc["cash"], 0)
        self.assertEqual(acc["bank"], 998000)
        self.assertEqual(self.eco.d["cfg"]["gov"], 7000)
        self.assertEqual(party["fee"], 7000)
        with self.assertRaises(InsufficientFunds):
            self.eco.create_party(self.GID, OTHER, "Бедная")
        self.assertEqual(len(self.eco.party_list(self.GID)), 1)

    def test_fee_defaults_to_free(self):
        self.assertEqual(settings.format_value("партия.пошлина", 0),
                         "бесплатно")
        self.assertEqual(self.eco.setting(self.GID, "партия.пошлина"), 0)
        self.assertEqual(
            self.eco.set_setting(self.GID, "партия.пошлина", 1500), 1500)
        self.assertEqual(
            self.eco.setting(self.GID, "партия.пошлина"), 1500)

    def test_membership_and_owner_management(self):
        party = self.eco.create_party(self.GID, UID, "Старое имя")
        self.eco.join_party(self.GID, OTHER, party["id"])
        self.assertEqual(len(party["members"]), 2)
        self.eco.leave_party(self.GID, OTHER)
        self.assertNotIn(OTHER, party["members"])
        self.eco.join_party(self.GID, OTHER, party["id"])

        self.eco.rename_party(self.GID, party["id"], "Новое имя")
        self.assertEqual(party["name"], "Новое имя")
        self.eco.set_party_desc(self.GID, party["id"], "Описание партии")
        self.assertEqual(party["desc"], "Описание партии")
        self.eco.set_party_open(self.GID, party["id"], False)
        self.assertFalse(party["open"])
        self.eco.set_party_open(self.GID, party["id"], True)
        self.assertTrue(party["open"])

        self.eco.transfer_party(self.GID, party["id"], OTHER)
        self.assertEqual(party["owner"], OTHER)
        self.eco.kick_party_member(self.GID, party["id"], UID)
        self.assertNotIn(UID, party["members"])

        self.eco.delete_party(self.GID, party["id"])
        self.assertEqual(self.eco.party_list(self.GID), [])

    def test_party_rules(self):
        party = self.eco.create_party(self.GID, UID, "Правила")
        with self.assertRaises(PartyError):
            self.eco.create_party(self.GID, UID, "Вторая")
        with self.assertRaises(PartyError):
            self.eco.create_party(self.GID, OTHER, "правила")
        self.eco.set_party_open(self.GID, party["id"], False)
        with self.assertRaises(PartyError):
            self.eco.join_party(self.GID, OTHER, party["id"])
        self.eco.set_party_open(self.GID, party["id"], True)
        self.eco.join_party(self.GID, OTHER, party["id"])
        with self.assertRaises(PartyError):
            self.eco.join_party(self.GID, OTHER, party["id"])
        with self.assertRaises(PartyError):
            self.eco.leave_party(self.GID, UID)
        with self.assertRaises(PartyError):
            self.eco.kick_party_member(self.GID, party["id"], UID)
        with self.assertRaises(PartyError):
            self.eco.add_party_member(self.GID, party["id"], OTHER)

    def test_parties_and_emissions_persist(self):
        self.eco.create_party(self.GID, UID, "Постоянная")
        self.eco.join_party(self.GID, OTHER, "1")
        self.eco.add_treasury(12345, admin=UID)
        reloaded = Economy(self.path)
        party = reloaded.party_by_ref(self.GID, "1")
        self.assertEqual(party["name"], "Постоянная")
        self.assertIn(OTHER, party["members"])
        self.assertEqual(reloaded.d["cfg"]["gov"], 12345)
        self.assertEqual(reloaded.emission_history(1)[0]["amount"], 12345)

    def test_logs_are_capped(self):
        self.eco.d["emissions"] = [{"amount": 1} for _ in range(500)]
        self.eco.add_treasury(10, admin=UID)
        self.assertEqual(len(self.eco.d["emissions"]), 500)
        self.assertEqual(self.eco.d["emissions"][-1]["amount"], 10)
        self.eco.create_party(self.GID, UID, "Логи")
        self.eco.d["parties"]["log"] = [{"action": "x"} for _ in range(500)]
        self.eco.join_party(self.GID, OTHER, "1")
        self.assertEqual(len(self.eco.d["parties"]["log"]), 500)
        self.assertEqual(self.eco.d["parties"]["log"][-1]["action"], "join")


class BusinessTest(Base):
    data = {"pop": 0, "companies": [], "rich": [], "legacy": {}}

    def add(self, **over):
        return business.add(self.eco, company(**over))

    def test_bind_license(self):
        self.add(license="", need=1)
        c = business.bind(self.eco, BANK_KEY, " abcd1234 ")
        self.assertEqual(c["license"], "ABCD1234")
        self.assertEqual(c["need"], 0)
        self.assertEqual(self.eco.d["licenses"][UID], "ABCD1234")

    def test_bind_rejects_bad_code(self):
        self.add(license="", need=1)
        with self.assertRaises(business.BusinessError):
            business.bind(self.eco, BANK_KEY, "SHORT")

    def test_status(self):
        self.add()
        c = business.set_status(self.eco, BANK_KEY, True)
        self.assertEqual(c["status"], "C")
        c = business.set_status(self.eco, BANK_KEY, False)
        self.assertEqual(c["status"], "A")
        self.assertEqual(c["low_since"], 0)

    def test_transfer(self):
        self.add()
        c, old = business.transfer(self.eco, BANK_KEY, OTHER)
        self.assertEqual(c["owner"], OTHER)
        self.assertEqual(c["need"], 1)
        self.assertEqual(old, UID)
        self.assertEqual(business.find(self.eco, BANK_KEY)["owner"], OTHER)

    def test_recount_empty_company(self):
        self.add(total=0, held=0, price=0, capital=0, license="")
        c = business.recount(self.eco, BANK_KEY)
        self.assertEqual((c["total"], c["held"], c["price"]), (1000, 600, 100))
        self.assertEqual(c["capital"], business.MINCAP)

    def test_tick_closes_low_capital(self):
        self.add(capital=50)
        self.assertTrue(business.tick(self.eco))
        c = business.find(self.eco, BANK_KEY)
        self.assertGreater(c["low_since"], 0)
        self.assertEqual(c["status"], "A")
        self.eco.d["companies"][0]["low_since"] = int(time.time() * 1000) - business.WEEK_MS - 1
        self.assertTrue(business.tick(self.eco))
        self.assertEqual(business.find(self.eco, BANK_KEY)["status"], "C")

    def test_delete_cleans_portfolios(self):
        self.add()
        self.eco.d["portfolios"] = {UID: {BANK_KEY: {"qty": 10, "owner": 1, "round": 0}}}
        c = business.delete(self.eco, "  " + BANK_KEY.lower() + " ")
        self.assertEqual(c["key"], BANK_KEY)
        self.assertIsNone(business.find(self.eco, BANK_KEY))
        self.assertNotIn(BANK_KEY, self.eco.d["portfolios"][UID])

    def test_cleanup(self):
        self.add()
        self.eco.d["companies"].append(company(key="9999999999999", owner="", total=0))
        self.assertEqual(business.cleanup(self.eco), 1)
        self.assertEqual(len(self.eco.d["companies"]), 1)

    def test_card_buttons(self):
        self.add()
        back = business.card(self.eco, BANK_KEY, False)["buttons"]
        self.assertEqual([b["id"] for b in back], ["reg:0"])
        admin = business.card(self.eco, BANK_KEY, True)["buttons"]
        self.assertIn("reg:0", [b["id"] for b in admin])
        self.assertTrue(any(b["id"].startswith("act:") for b in admin))

    def test_legacy_fields(self):
        c = business.canon({"key": "abc", "type": "банк", "shares": 100, "price": 5})
        self.assertEqual((c["key"], c["kind"], c["total"], c["held"]), ("ABC", "банк", 100, 0))

    def test_banks_listing(self):
        self.add()
        self.assertEqual([b["key"] for b in business.banks(self.eco)], [BANK_KEY])
        business.set_status(self.eco, BANK_KEY, True)
        self.assertEqual(business.banks(self.eco), [])


class MarketTest(Base):
    def test_open_session_sets_prices_and_index(self):
        until, start = market.open_session(self.eco, 7)
        self.assertGreater(until, int(time.time() * 1000))
        self.assertEqual(start, 100)
        self.assertTrue(market.is_open(self.eco))
        idx = market.index(self.eco)
        self.assertAlmostEqual(idx["value"], 1000.0)
        self.assertAlmostEqual(idx["change"], 0.0)
        c = business.find(self.eco, BANK_KEY)
        self.assertEqual(c["open_price"], 100)
        self.assertEqual(c["open_session"], str(until))

    def test_buy_and_sell(self):
        market.open_session(self.eco, 7)
        r = market.buy(self.eco, UID, BANK_KEY, 100)
        acc = self.eco.get_account(UID)
        c = business.find(self.eco, BANK_KEY)
        h = market.holding(self.eco, UID, BANK_KEY)

        self.assertIn("Покупка", r["title"])
        self.assertEqual(c["held"], 100)
        self.assertEqual(c["price"], 111)
        self.assertEqual(c["capital"], 60550)
        self.assertEqual(h["qty"], 100)
        self.assertEqual(acc["bank"], 1000000 - 10656)
        self.assertEqual(self.eco.d["cfg"]["gov"], 106)
        self.assertEqual(self.eco.d["cfg"]["led_c"], 1)
        self.assertAlmostEqual(market.index(self.eco)["value"], 1110.0)

        r = market.sell(self.eco, UID, BANK_KEY, 40)
        acc = self.eco.get_account(UID)
        c = business.find(self.eco, BANK_KEY)
        h = market.holding(self.eco, UID, BANK_KEY)

        self.assertIn("Продажа", r["title"])
        self.assertEqual(h["qty"], 60)
        self.assertEqual(c["held"], 60)
        self.assertEqual(c["price"], 107)
        self.assertEqual(c["capital"], 60550 - 4360)
        self.assertEqual(acc["bank"], 1000000 - 10656 + 4316)

    def test_buy_limits(self):
        market.open_session(self.eco, 7)
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 1001)
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 0)
        market.stop_session(self.eco)
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 1)

    def test_buy_needs_bank_account(self):
        market.open_session(self.eco, 7)
        self.eco.get_account(UID)["acct"] = False
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 1)

    def test_control_transfer(self):
        self.eco.d["companies"][0]["owner"] = OTHER
        self.eco.get_account(UID)["bank"] = 1000000
        market.open_session(self.eco, 7)
        r = market.buy(self.eco, UID, BANK_KEY, 600)
        c = business.find(self.eco, BANK_KEY)
        self.assertEqual(c["owner"], UID)
        self.assertEqual(c["need"], 1)
        self.assertEqual(r["events"]["new_owner"], UID)
        self.assertEqual(r["events"]["old_owner"], OTHER)
        self.assertEqual(market.holding(self.eco, OTHER, BANK_KEY)["owner"], 0)

    def test_set_price(self):
        self.assertEqual(market.set_price(self.eco, BANK_KEY, "+10")["title"], "🛠 Цена")
        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 110)
        market.set_price(self.eco, BANK_KEY, "+10%")
        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 121)
        market.set_price(self.eco, BANK_KEY, "-10%")
        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 109)
        market.set_price(self.eco, BANK_KEY, "=50")
        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 50)
        market.set_price(self.eco, BANK_KEY, "=0")
        self.assertEqual(business.find(self.eco, BANK_KEY)["price"], 1)
        with self.assertRaises(business.BusinessError):
            market.set_price(self.eco, BANK_KEY, "+abc")
        with self.assertRaises(business.BusinessError):
            market.set_price(self.eco, BANK_KEY, "+")

    def test_frozen_company_cannot_trade(self):
        market.open_session(self.eco, 7)
        business.set_status(self.eco, BANK_KEY, True)
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 1)
        business.set_status(self.eco, BANK_KEY, False)
        c = self.eco.d["companies"][0]
        c["need"] = 1
        with self.assertRaises(business.BusinessError):
            market.buy(self.eco, UID, BANK_KEY, 1)


if __name__ == "__main__":
    unittest.main()
