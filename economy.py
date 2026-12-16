#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Экономика Вамушии: расчёты, дашборд и роутер команд.

Порт кастомной команды JuniperBot !цб. Зависимостей нет, состояние в JSON.
"""
from __future__ import annotations

import json
import math
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import settings
import events

RP_POP = 135_800_000
RP_WORK = 68_010_000

CFG = {
    "gov": 0, "led_c": 0, "led_v": 0, "tax": 0, "cb": 5, "usd": 100,
    "base_m": 0, "sync": 1, "rp_gdp": 0, "rp_m2": 0, "rp_priv": 0,
    "rp_gov": 0, "rp_spend": 0, "rp_co": 0,
    "sec_h": 0, "sec_e": 0, "sec_i": 0, "sec_ind": 0, "sec_c": 0, "sec_soc": 0,
    "spent_jobs": 0, "spent_bonuses": 0, "spent_loans": 0,
    "spent_deposit_interest": 0, "spent_grants": 0,
    "cb_cash": 0, "cb_bank": 0,
}
CO = {
    "total_all": 0, "total": 0, "active": 0, "frozen": 0, "auction": 0,
    "banks": 0, "capital": 0, "mcap": 0, "price_sum": 0, "price_cnt": 0,
    "comp_owners": 0,
}
PPL = {
    "rich_tot": 0, "rich_cnt": 0, "rich_max": 0, "cash": 0, "bank": 0,
    "reserve": 0, "role_owner": 0, "bind": 0, "bind_req": 0, "cit": 0,
    "foreign": 0, "borrow": 0, "tracked": 0,
}
RESIDENCE_PRICE = 50_000
JOBS = ("курьер", "грузчик", "продавец", "официант", "водитель",
        "охранник", "механик", "программист", "журналист", "врач")
DEFAULT_ARTICLES = {
    "зарплаты": {"title": "Зарплаты", "counter": "spent_jobs"},
    "бонусы": {"title": "Бонусы", "counter": "spent_bonuses"},
    "кредиты": {"title": "Кредиты", "counter": "spent_loans"},
    "проценты": {"title": "Проценты по вкладам",
                 "counter": "spent_deposit_interest"},
    "выдачи": {"title": "Выдачи", "counter": "spent_grants"},
    "прочее": {"title": "Прочее", "counter": ""},
}
ARTICLE_ALIASES = {
    "зарплата": "зарплаты", "зарплаты": "зарплаты", "оклады": "зарплаты",
    "бонус": "бонусы", "бонусы": "бонусы", "дейли": "бонусы",
    "кредит": "кредиты", "кредиты": "кредиты", "займы": "кредиты",
    "проценты": "проценты", "процент": "проценты",
    "проценты по вкладам": "проценты", "вклады": "проценты",
    "выдача": "выдачи", "выдачи": "выдачи", "пособия": "выдачи",
    "прочее": "прочее", "другое": "прочее", "разное": "прочее",
}
COUNTER_ARTICLES = {spec["counter"]: key for key, spec in DEFAULT_ARTICLES.items()
                    if spec["counter"]}
RP_KEYS = {
    "gov": "gov", "tax": "tax", "cb": "cb", "usd": "usd", "base": "base_m",
    "sync": "sync", "gdp": "rp_gdp", "money": "rp_m2", "priv": "rp_priv",
    "rgov": "rp_gov", "spend": "rp_spend", "co": "rp_co",
    "sec1": "sec_h", "sec2": "sec_e", "sec3": "sec_i", "sec4": "sec_ind",
    "sec5": "sec_c", "sec6": "sec_soc",
}
LEGACY = [
    ("gov", "gov_budget"), ("tax", "gov_tax_rate"), ("cb", "gov_cb_rate"),
    ("usd", "gov_usd_base"), ("base_m", "gov_base_m"), ("sync", "gov_sync_mode"),
    ("rp_gdp", "gov_rp_gdp"), ("rp_m2", "gov_rp_m2"), ("rp_priv", "gov_rp_priv"),
    ("rp_gov", "gov_rp_gov"), ("rp_spend", "gov_rp_spend"), ("rp_co", "gov_rp_companies"),
    ("sec_h", "gov_sector_здравоохранение"), ("sec_e", "gov_sector_образование"),
    ("sec_i", "gov_sector_инфраструктура"), ("sec_ind", "gov_sector_промышленность"),
    ("sec_c", "gov_sector_культура"), ("sec_soc", "gov_sector_социальная"),
]


def num(v, d=0.0):
    if v is None or v == "":
        return d
    try:
        value = float(str(v).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return d
    return value if math.isfinite(value) else d


def try_num(v):
    """Возвращает конечное число или None, не подменяя ошибку нулём."""
    try:
        value = float(str(v).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _f(x, d=0):
    return f"{num(x):,.{d}f}".replace(",", " ")


def fmt(x):
    return _f(x) + " в.р."


def fmt_signed(x):
    value = num(x)
    return ("+" if value >= 0 else "−") + fmt(abs(value))


def n0(x):
    return _f(x, 0)


def n1(x):
    return _f(x, 1)


def n2(x):
    return _f(x, 2)


def fmt_wait(seconds):
    seconds = max(0, int(seconds))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, secs = divmod(seconds, 60)
    parts = ((days, "дн."), (hours, "ч"), (minutes, "мин"), (secs, "с"))
    return " ".join(f"{n} {unit}" for n, unit in parts if n) or "0 с"


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


class WalletError(Exception):
    """Ошибка операции с кошельком."""


class InsufficientFunds(WalletError):
    def __init__(self, available):
        self.available = available
        super().__init__(f"недостаточно средств: {available}")


class TreasuryError(WalletError):
    """В госбюджете не хватает денег на выплату."""


class AccountError(WalletError):
    """Ошибка банковского счёта."""


class TheftError(WalletError):
    """Ошибка кражи."""


class TheftCooldown(WalletError):
    def __init__(self, seconds):
        self.seconds = max(0, int(seconds))
        super().__init__(f"После прошлой кражи нужно подождать ещё {fmt_wait(self.seconds)}.")


class ResidenceError(WalletError):
    """Ошибка ВНЖ."""


class PartyError(WalletError):
    """Ошибка партии."""


class WorkError(WalletError):
    """Ошибка трудоустройства: нет роли или зарплата не настроена."""


class WorkCooldown(WalletError):
    def __init__(self, seconds, action="Работа"):
        self.seconds = max(0, int(seconds))
        super().__init__(
            f"{action} будет доступна через {fmt_wait(self.seconds)}")


class BudgetError(WalletError):
    """Ошибка статьи бюджета."""


_MENTION_RE = re.compile(r"<@!?(\d+)>")


def _split_mentions(tokens):
    """Вынимает первое упоминание пользователя из списка слов."""
    uid = ""
    rest = []
    for token in tokens:
        match = _MENTION_RE.fullmatch(str(token))
        if match and not uid:
            uid = match.group(1)
        else:
            rest.append(token)
    return rest, uid


def parse_amount(text):
    """'все' -> None, иначе сумма целым числом. Бросает ValueError."""
    t = str(text).strip().lower().replace(" ", "").replace(",", ".")
    if t in ("все", "all", "*"):
        return None
    try:
        value = float(t)
    except ValueError:
        raise ValueError("Укажи сумму числом или `все`.") from None
    if not math.isfinite(value):
        raise ValueError("Сумма должна быть конечным числом.")
    if value <= 0:
        raise ValueError("Сумма должна быть больше нуля.")
    amount = round(value)
    if amount <= 0:
        raise ValueError("Сумма должна быть больше нуля.")
    return amount


class Economy:
    def __init__(self, path="gov_data.json"):
        self.path = Path(path)
        self.d = {"cfg": dict(CFG), "co": dict(CO), "ppl": dict(PPL),
                  "companies": [], "rich": [], "accounts": {}, "arrest_log": [],
                  "portfolios": {}, "licenses": {}, "market": {},
                  "theft": {"cooldowns": {}, "log": []},
                  "residence": {"price": RESIDENCE_PRICE, "permits": {}},
                  "regulation": {"guilds": {}}, "grants": [],
                  "settings": {"guilds": {}}, "command_cooldowns": {},
                  "parties": {"guilds": {}, "log": []}, "emissions": [],
                  "transfers": [], "jobs": [], "bonuses": [], "taxes": [],
                  "daily": {}, "shop": {"guilds": {}},
                  "lottery": {"guilds": {}}, "elections": {"guilds": {}},
                  "dividend_log": [], "loans": {}, "deposits": {},
                  "loan_log": [], "deposit_log": [],
                  "auction": {"guilds": {}}, "events": {"guilds": {}},
                  "budget": {"articles": {}, "log": []},
                  "work": {"roles": {}},
                  "pop": 0, "legacy": {}}
        if self.path.exists():
            raw = json.loads(self.path.read_text("utf-8"))
            for k in ("cfg", "co", "ppl"):
                self.d[k].update(raw.get(k, {}))
            for k in ("companies", "rich", "pop", "legacy", "accounts", "arrest_log",
                      "portfolios", "licenses", "market", "theft", "residence",
                      "regulation", "grants", "settings", "command_cooldowns",
                      "parties", "emissions", "transfers", "jobs", "bonuses",
                      "taxes", "daily", "shop", "lottery", "elections",
                      "dividend_log", "loans", "deposits", "loan_log",
                      "deposit_log", "auction", "events", "budget", "work"):
                if k in raw:
                    self.d[k] = raw[k]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(self.d, ensure_ascii=False, indent=1)
        # Пишем во временный файл и атомарно подменяем: падение процесса
        # не оставит обрезанный JSON.
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(data, "utf-8")
        os.replace(tmp, self.path)

    def _push_log(self, key, entry, limit=500):
        log = self.d.get(key)
        if not isinstance(log, list):
            log = []
            self.d[key] = log
        log.append(entry)
        del log[:-max(1, int(limit))]

    # ---------- обновление ----------
    def refresh_companies(self):
        active = frozen = auction = banks = owners = 0
        capital = mcap = ps = 0.0
        pc = 0
        rows = sorted(self.d["companies"],
                      key=lambda c: num(c.get("price")) * num(c.get("total", c.get("shares"))), reverse=True)
        for c in rows:
            if len(str(c.get("owner", "")).strip()) >= 17:
                owners += 1
            if str(c.get("kind", c.get("type", ""))) == "банк":
                banks += 1
            total = num(c.get("total", c.get("shares")))
            capital += num(c.get("capital"))
            mcap += num(c.get("price")) * total
            if str(c.get("status", "A")) == "C":
                auction += 1
            elif len(str(c.get("license", ""))) == 8 and num(c.get("need")) == 0:
                active += 1
                ps += num(c.get("price"))
                pc += 1
            else:
                frozen += 1
        self.d["co"] = {"total_all": len(rows), "total": len(rows), "active": active,
                        "frozen": frozen, "auction": auction, "banks": banks,
                        "capital": capital, "mcap": mcap, "price_sum": ps,
                        "price_cnt": pc, "comp_owners": owners}
        self.save()
        return self.d["co"]

    def refresh_people(self):
        accounts = self.d.get("accounts", {})
        rich_rows = {str(r.get("id")): r for r in self.d.get("rich", [])}
        values = {uid: num(r.get("value")) for uid, r in rich_rows.items()}
        for uid, acc in accounts.items():
            uid = str(uid)
            values[uid] = (num(acc.get("cash")) + num(acc.get("bank"))
                           + num(acc.get("reserve")))
        top = sorted(values.items(), key=lambda kv: kv[1], reverse=True)[:25]
        tot = sum(v for _, v in top)
        mx = max((v for _, v in top), default=0.0)
        cash = bank = res = 0.0
        owner = bind = bind_req = cit = foreign = borrow = 0
        for acc in accounts.values():
            cash += num(acc.get("cash"))
            bank += num(acc.get("bank"))
            res += num(acc.get("reserve"))
            if acc.get("acct") or str(acc.get("bank_id", "")):
                bind += 1
        for uid, r in rich_rows.items():
            if uid in accounts:
                continue
            v = values[uid]
            cash += num(r.get("cash"), v) if r.get("cash") not in (None, "") else v
            bank += num(r.get("bank"))
            res += num(r.get("reserve"))
            if r.get("acct"):
                bind += 1
        for uid, _ in top:
            r = rich_rows.get(uid)
            if not r:
                continue
            roles = r.get("roles") or []
            owner += "owner" in roles
            bind_req += "bind" in roles
            cit += "cit" in roles
            foreign += "for" in roles
            borrow += "borrow" in roles
        if cash == 0 and bank == 0 and res == 0 and tot > 0:
            cash = tot
        self.d["ppl"] = {"rich_tot": tot, "rich_cnt": len(top), "rich_max": mx,
                         "cash": cash, "bank": bank, "reserve": res,
                         "role_owner": owner, "bind": bind, "bind_req": bind_req,
                         "cit": cit, "foreign": foreign, "borrow": borrow,
                         "tracked": len(top)}
        self.save()
        return self.d["ppl"]

    def migrate(self):
        legacy = self.d.get("legacy", {})
        n = 0
        for key, old in LEGACY:
            if old in legacy and legacy[old] not in (None, ""):
                self.d["cfg"][key] = num(legacy[old], CFG[key])
                n += 1
        lg = str(legacy.get("gov_ledger", "")).split("|")
        if len(lg) >= 2:
            self.d["cfg"]["led_c"] = num(lg[0])
            self.d["cfg"]["led_v"] = num(lg[1])
            n += 2
        self.save()
        return n

    def set_rp(self, key, value):
        attr = RP_KEYS.get(key)
        if not attr:
            raise KeyError(key)
        number = try_num(value)
        if number is None:
            raise ValueError("Значение должно быть конечным числом.")
        if attr == "sync":
            if number not in (0, 1):
                raise ValueError("sync принимает только 0 или 1.")
            self.d["cfg"][attr] = int(number)
        else:
            self.d["cfg"][attr] = number
        self.save()
        return attr, self.d["cfg"][attr]

    def _bank_name(self, key):
        for c in self.d.get("companies", []):
            if str(c.get("key")) == str(key):
                return str(c.get("name") or c.get("key"))
        return str(key or "банк")

    # ---------- кошельки ----------
    def get_account(self, uid):
        uid = str(uid)
        accs = self.d.setdefault("accounts", {})
        if uid not in accs:
            acc = {"cash": 0.0, "bank": 0.0, "reserve": 0.0, "acct": False, "bank_id": ""}
            for r in self.d.get("rich", []):
                if str(r.get("id")) == uid:
                    acc["cash"] = num(r.get("cash"), num(r.get("value")))
                    acc["bank"] = num(r.get("bank"))
                    acc["reserve"] = num(r.get("reserve"))
                    acc["acct"] = bool(r.get("acct"))
                    acc["bank_id"] = str(r.get("bank_id", ""))
                    break
            accs[uid] = acc
        acc = accs[uid]
        for k in ("cash", "bank", "reserve"):
            acc[k] = num(acc.get(k))
        acc["acct"] = bool(acc.get("acct"))
        acc["bank_id"] = str(acc.get("bank_id", ""))
        return acc

    def _wallet_log(self, admin, uid, amount, release):
        log = self.d.setdefault("arrest_log", [])
        log.append({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "admin": str(admin or ""), "target": str(uid),
                    "amount": amount, "release": bool(release)})
        del log[:-500]

    def arrest(self, uid, amount=None, admin=None):
        acc = self.get_account(uid)
        available = num(acc["cash"]) + num(acc["bank"])
        amt = (int(math.floor(available)) if amount is None
               else round(num(amount)))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        if amt > available:
            raise InsufficientFunds(available)
        take_cash = min(num(acc["cash"]), amt)
        take_bank = amt - take_cash
        acc["cash"] = num(acc["cash"]) - take_cash
        acc["bank"] = num(acc["bank"]) - take_bank
        acc["reserve"] = num(acc["reserve"]) + amt
        self._wallet_log(admin, uid, amt, False)
        self.save()
        self.refresh_people()
        return {"amount": amt, "cash": take_cash, "bank": take_bank,
                "reserve": acc["reserve"], "release": False}

    def release(self, uid, amount=None, admin=None):
        acc = self.get_account(uid)
        reserve = num(acc["reserve"])
        amt = (int(math.floor(reserve)) if amount is None
               else round(num(amount)))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        if amt > reserve:
            raise InsufficientFunds(reserve)
        acc["reserve"] = reserve - amt
        acc["cash"] = num(acc["cash"]) + amt
        self._wallet_log(admin, uid, amt, True)
        self.save()
        self.refresh_people()
        return {"amount": amt, "cash": amt, "bank": 0,
                "reserve": acc["reserve"], "release": True}

    def close_account(self, uid):
        acc = self.get_account(uid)
        if not acc["acct"]:
            raise AccountError("У тебя нет открытого банковского счёта.")
        bal = num(acc["bank"])
        if bal > 0:
            raise AccountError(
                f"Перед закрытием сними все деньги: `!счёт снять {n0(bal)}`.\n"
                f"Сейчас на счёте: **{fmt(bal)}**.")
        if bal < 0:
            raise AccountError(
                f"У тебя долг по счёту: **{fmt(-bal)}**.\n"
                f"Погаси: `!счёт пополнить {n0(-bal)}`.\nЗакрыть счёт с долгом нельзя.")
        if self.loan_info(uid):
            raise AccountError(
                "Сначала погаси активный кредит: `!кредит погасить`.\n"
                "Закрывать счёт с непогашенным кредитом нельзя.")
        bank = self._bank_name(acc.get("bank_id", ""))
        acc["acct"] = False
        acc["bank_id"] = ""
        acc["bank"] = 0.0
        self.save()
        self.refresh_people()
        return bank

    def bind_account(self, uid, bank_key, switch=False):
        acc = self.get_account(uid)
        if switch and not acc["acct"]:
            raise AccountError("Сначала привяжи банк.")
        if not switch and acc["acct"]:
            raise AccountError("У тебя уже открыт счёт.")
        if switch and str(acc["bank_id"]) == str(bank_key):
            raise AccountError("Счёт уже привязан к этому банку.")
        acc["acct"] = True
        acc["bank_id"] = str(bank_key)
        self.save()
        self.refresh_people()
        return acc

    def withdraw_from_account(self, uid, amount=None):
        """Снимает деньги со счёта наличными. amount=None — всю сумму."""
        acc = self.get_account(uid)
        if not acc["acct"]:
            raise AccountError("У тебя нет открытого банковского счёта.")
        if amount is not None:
            amt = try_num(amount)
            if amt is None:
                raise ValueError("Сумма должна быть конечным числом.")
            amt = round(amt)
            if amt <= 0:
                raise ValueError("Сумма должна быть больше нуля.")
        bank = num(acc["bank"])
        if bank < 0:
            raise AccountError(f"На счёте долг: **{fmt(-bank)}**.")
        if bank <= 0:
            raise AccountError("На счёте нет денег.")
        if amount is None:
            amt = bank
        elif amt > bank:
            raise AccountError(f"❌ На счёте только {fmt(bank)}.")
        acc["bank"] = bank - amt
        acc["cash"] = num(acc["cash"]) + amt
        self.save()
        self.refresh_people()
        return {"amount": amt, "cash": acc["cash"], "bank": acc["bank"]}

    def deposit_to_account(self, uid, amount=None):
        """Вносит наличные на счёт. amount=None — все наличные."""
        acc = self.get_account(uid)
        if not acc["acct"]:
            raise AccountError("У тебя нет открытого банковского счёта.")
        if amount is not None:
            amt = try_num(amount)
            if amt is None:
                raise ValueError("Сумма должна быть конечным числом.")
            amt = round(amt)
            if amt <= 0:
                raise ValueError("Сумма должна быть больше нуля.")
        cash = num(acc["cash"])
        if cash <= 0:
            raise AccountError("Наличных нет.")
        if amount is None:
            amt = cash
        elif amt > cash:
            raise AccountError(f"❌ Наличных только {fmt(cash)}.")
        acc["cash"] = cash - amt
        acc["bank"] = num(acc["bank"]) + amt
        self.save()
        self.refresh_people()
        return {"amount": amt, "cash": acc["cash"], "bank": acc["bank"]}

    # ---------- воровство ----------
    def _theft_state(self):
        st = self.d.setdefault("theft", {})
        if not isinstance(st, dict):
            st = {"cooldowns": {}, "log": []}
            self.d["theft"] = st
        if not isinstance(st.get("cooldowns"), dict):
            st["cooldowns"] = {}
        if not isinstance(st.get("log"), list):
            st["log"] = []
        return st

    def theft_wait(self, uid, guild_id=0):
        return self.cooldown_remaining(guild_id, uid, "украсть")

    def steal(self, uid, target, amount=None, rng=None, guild_id=0):
        uid, target = str(uid), str(target)
        if uid == target:
            raise TheftError("Нельзя обокрасть самого себя.")
        wait = self.theft_wait(uid, guild_id)
        if wait > 0:
            raise TheftCooldown(wait)
        victim = self.get_account(target)
        cash = num(victim["cash"])
        if cash <= 0:
            raise TheftError("У жертвы нет наличных — красть нечего.")
        minimum = int(self.setting(guild_id, "кража.минимум"))
        amt = int(math.floor(cash)) if amount is None else round(num(amount))
        if amt < minimum:
            raise TheftError(f"Минимальная сумма кражи — {fmt(minimum)}.")
        if amt > cash:
            raise TheftError(f"У жертвы только {fmt(cash)} наличными.")
        thief = self.get_account(uid)
        chance_max = num(self.setting(guild_id, "кража.шанс_макс"))
        chance_min = num(self.setting(guild_id, "кража.шанс_мин"))
        chance = clamp(chance_max - (chance_max - chance_min) * amt / cash,
                       chance_min, chance_max)
        success = (rng or random.random)() < chance / 100
        fine = 0
        if success:
            victim["cash"] = num(victim["cash"]) - amt
            thief["cash"] = num(thief["cash"]) + amt
        else:
            available = num(thief["cash"]) + num(thief["bank"])
            fine_rate = num(self.setting(guild_id, "кража.штраф")) / 100
            fine_min = int(self.setting(guild_id, "кража.штраф_мин"))
            fine = max(0, min(math.floor(available),
                              max(fine_min, round(amt * fine_rate))))
            from_cash = min(max(0.0, num(thief["cash"])), fine)
            thief["cash"] = num(thief["cash"]) - from_cash
            thief["bank"] = num(thief["bank"]) - (fine - from_cash)
            victim["cash"] = num(victim["cash"]) + fine

        st = self._theft_state()
        cooldown = self.command_cooldown(guild_id, "украсть")
        self.mark_cooldown(guild_id, uid, "украсть")
        st["log"].append({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "thief": uid, "target": target, "amount": amt,
            "chance": round(chance, 1), "success": success, "fine": fine,
        })
        del st["log"][:-500]
        self.save()
        self.refresh_people()
        return {"success": success, "amount": amt, "chance": round(chance, 1),
                "fine": fine, "thief_cash": num(thief["cash"]),
                "thief_bank": num(thief["bank"]), "victim_cash": num(victim["cash"]),
                "cooldown": cooldown}

    # ---------- ВНЖ ----------
    def _credit_gov(self, amount):
        amount = num(amount)
        self.d["cfg"]["gov"] = num(self.d["cfg"].get("gov")) + amount
        self.d["cfg"]["led_c"] = num(self.d["cfg"].get("led_c")) + 1
        self.d["cfg"]["led_v"] = num(self.d["cfg"].get("led_v")) + amount

    def _residence_state(self):
        st = self.d.setdefault("residence", {})
        if not isinstance(st, dict):
            st = {}
            self.d["residence"] = st
        if not isinstance(st.get("permits"), dict):
            st["permits"] = {}
        st.setdefault("price", RESIDENCE_PRICE)
        return st

    def residence_price(self, guild_id=None):
        if guild_id is not None:
            raw = self._guild_settings(guild_id).get("values", {}).get("внж.цена")
            if raw is not None:
                try:
                    return round(settings.coerce_value("внж.цена", raw))
                except ValueError:
                    pass
        return round(num(self._residence_state().get("price"), RESIDENCE_PRICE))

    def set_residence_price(self, amount, guild_id=None):
        price = settings.coerce_value("внж.цена", amount)
        if guild_id is None:
            self._residence_state()["price"] = price
        else:
            self._guild_settings(guild_id, create=True)["values"]["внж.цена"] = price
        self.save()
        return price

    def residence_of(self, uid):
        return self._residence_state()["permits"].get(str(uid))

    def _residence_number(self, permits):
        used = {str(p.get("number")) for p in permits.values()}
        for _ in range(30):
            number = f"ВНЖ-{random.randint(100000, 999999)}"
            if number not in used:
                return number
        return f"ВНЖ-{random.randint(1000000, 9999999)}"

    def buy_residence(self, uid, guild_id=None):
        uid = str(uid)
        st = self._residence_state()
        permits = st["permits"]
        if uid in permits:
            raise ResidenceError("У тебя уже есть ВНЖ.")
        price = self.residence_price(guild_id)
        acc = self.get_account(uid)
        available = num(acc["cash"]) + num(acc["bank"])
        if available < price:
            raise InsufficientFunds(available)
        take_cash = min(num(acc["cash"]), price)
        acc["cash"] = num(acc["cash"]) - take_cash
        acc["bank"] = num(acc["bank"]) - (price - take_cash)
        permit = {
            "number": self._residence_number(permits),
            "since": datetime.now(timezone.utc).date().isoformat(),
            "paid": price,
            "by": "purchase",
        }
        permits[uid] = permit
        self._credit_gov(price)
        self.save()
        self.refresh_people()
        return {"permit": permit, "amount": price, "cash": take_cash,
                "bank": price - take_cash, "cash_left": acc["cash"],
                "bank_left": acc["bank"], "available": available}

    def grant_residence(self, uid, admin=None):
        uid = str(uid)
        permits = self._residence_state()["permits"]
        if uid in permits:
            raise ResidenceError("У этого человека уже есть ВНЖ.")
        permit = {
            "number": self._residence_number(permits),
            "since": datetime.now(timezone.utc).date().isoformat(),
            "paid": 0,
            "by": f"admin:{admin or ''}",
        }
        permits[uid] = permit
        self.save()
        return permit

    def revoke_residence(self, uid):
        permits = self._residence_state()["permits"]
        permit = permits.pop(str(uid), None)
        if not permit:
            raise ResidenceError("У этого человека нет ВНЖ.")
        self.save()
        return permit

    # ---------- партии ----------
    def _party_guilds(self):
        st = self.d.setdefault("parties", {})
        if not isinstance(st, dict):
            st = {}
            self.d["parties"] = st
        if not isinstance(st.get("guilds"), dict):
            st["guilds"] = {}
        return st["guilds"]

    def _party_state(self, guild_id):
        guilds = self._party_guilds()
        gid = str(guild_id or 0)
        raw = guilds.get(gid)
        if not isinstance(raw, dict):
            raw = {}
            guilds[gid] = raw
        if not isinstance(raw.get("list"), dict):
            raw["list"] = {}
        try:
            next_id = int(raw.get("next_id") or 1)
        except (TypeError, ValueError):
            next_id = 1
        raw["next_id"] = max(1, next_id)
        for party in raw["list"].values():
            if not isinstance(party, dict):
                continue
            members = party.get("members")
            if not isinstance(members, list):
                members = []
            party["members"] = [str(uid) for uid in members if str(uid)]
            owner = str(party.get("owner") or "")
            if owner and owner not in party["members"]:
                party["members"].insert(0, owner)
        return raw

    @staticmethod
    def _party_name(name):
        name = " ".join(str(name or "").split())
        if len(name) < 2:
            raise PartyError("Название партии — минимум 2 символа.")
        if len(name) > 32:
            raise PartyError("Название партии — максимум 32 символа.")
        if any(ch in name for ch in "`\n\r\t"):
            raise PartyError("В названии есть запрещённые символы.")
        return name

    def party_list(self, guild_id):
        parties = [p for p in self._party_state(guild_id)["list"].values()
                   if isinstance(p, dict)]
        return sorted(parties, key=lambda p: (
            -len(p.get("members", [])),
            str(p.get("name", "")).casefold()))

    def party_by_ref(self, guild_id, ref):
        ref = str(ref or "").strip().lstrip("#")
        if not ref:
            return None
        parties = self._party_state(guild_id)["list"]
        if ref in parties and isinstance(parties[ref], dict):
            return parties[ref]
        low = ref.casefold().replace("ё", "е")
        for party in parties.values():
            if not isinstance(party, dict):
                continue
            if str(party.get("name", "")).casefold().replace("ё", "е") == low:
                return party
        return None

    def party_of(self, guild_id, uid):
        uid = str(uid)
        for party in self._party_state(guild_id)["list"].values():
            if isinstance(party, dict) and uid in party.get("members", []):
                return party
        return None

    def _party_log(self, guild_id, action, actor, party, amount=0):
        st = self.d.setdefault("parties", {})
        if not isinstance(st, dict):
            st = {}
            self.d["parties"] = st
        log = st.setdefault("log", [])
        if not isinstance(log, list):
            log = []
            st["log"] = log
        log.append({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "guild": str(guild_id or 0), "action": str(action),
            "actor": str(actor or ""), "party": str(party.get("id", "")),
            "name": str(party.get("name", "")), "amount": round(num(amount)),
        })
        del log[:-500]

    def create_party(self, guild_id, uid, name):
        uid = str(uid)
        if self.party_of(guild_id, uid):
            raise PartyError("Ты уже в партии. Сначала выйди из неё.")
        name = self._party_name(name)
        state = self._party_state(guild_id)
        low = name.casefold().replace("ё", "е")
        for party in state["list"].values():
            if not isinstance(party, dict):
                continue
            if str(party.get("name", "")).casefold().replace("ё", "е") == low:
                raise PartyError("Партия с таким названием уже существует.")
        fee = int(self.setting(guild_id, "партия.пошлина"))
        acc = self.get_account(uid)
        available = num(acc["cash"]) + num(acc["bank"])
        if fee > 0 and available < fee:
            raise InsufficientFunds(available)
        if fee > 0:
            take_cash = min(num(acc["cash"]), fee)
            acc["cash"] = num(acc["cash"]) - take_cash
            acc["bank"] = num(acc["bank"]) - (fee - take_cash)
            self._credit_gov(fee)
        party_id = str(state["next_id"])
        state["next_id"] += 1
        party = {
            "id": party_id, "name": name, "owner": uid, "desc": "",
            "open": True, "created": datetime.now(timezone.utc).date().isoformat(),
            "members": [uid], "fee": fee,
        }
        state["list"][party_id] = party
        self._party_log(guild_id, "create", uid, party, fee)
        self.save()
        if fee > 0:
            self.refresh_people()
        return party

    def join_party(self, guild_id, uid, ref):
        uid = str(uid)
        if self.party_of(guild_id, uid):
            raise PartyError("Ты уже в партии. Сначала выйди из неё.")
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        if not bool(party.get("open", True)):
            raise PartyError("Партия закрыта для вступления.")
        party["members"].append(uid)
        self._party_log(guild_id, "join", uid, party)
        self.save()
        return party

    def leave_party(self, guild_id, uid):
        uid = str(uid)
        party = self.party_of(guild_id, uid)
        if not party:
            raise PartyError("Ты не состоишь в партии.")
        if str(party.get("owner")) == uid:
            raise PartyError("Владелец не может выйти. Передай партию или удали её.")
        party["members"].remove(uid)
        self._party_log(guild_id, "leave", uid, party)
        self.save()
        return party

    def rename_party(self, guild_id, ref, name):
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        name = self._party_name(name)
        low = name.casefold().replace("ё", "е")
        for other in self._party_state(guild_id)["list"].values():
            if not isinstance(other, dict) or other is party:
                continue
            if str(other.get("name", "")).casefold().replace("ё", "е") == low:
                raise PartyError("Партия с таким названием уже существует.")
        party["name"] = name
        self._party_log(guild_id, "rename", "", party)
        self.save()
        return party

    def set_party_desc(self, guild_id, ref, desc):
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        desc = str(desc or "").strip()
        if len(desc) > 500:
            raise PartyError("Описание — максимум 500 символов.")
        party["desc"] = desc
        self._party_log(guild_id, "desc", "", party)
        self.save()
        return party

    def set_party_open(self, guild_id, ref, open_state):
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        party["open"] = bool(open_state)
        self._party_log(guild_id, "open" if open_state else "close", "", party)
        self.save()
        return party

    def add_party_member(self, guild_id, ref, uid):
        uid = str(uid)
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        if uid in party["members"]:
            raise PartyError("Этот человек уже в партии.")
        current = self.party_of(guild_id, uid)
        if current:
            raise PartyError(f"Он уже в партии «{current.get('name')}».")
        party["members"].append(uid)
        self._party_log(guild_id, "add", uid, party)
        self.save()
        return party

    def kick_party_member(self, guild_id, ref, uid):
        uid = str(uid)
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        if str(party.get("owner")) == uid:
            raise PartyError("Владельца исключить нельзя.")
        if uid not in party["members"]:
            raise PartyError("Этот человек не в партии.")
        party["members"].remove(uid)
        self._party_log(guild_id, "kick", uid, party)
        self.save()
        return party

    def transfer_party(self, guild_id, ref, uid):
        uid = str(uid)
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        current = self.party_of(guild_id, uid)
        if current and current is not party:
            raise PartyError(f"Он уже в партии «{current.get('name')}».")
        if uid not in party["members"]:
            party["members"].append(uid)
        party["owner"] = uid
        self._party_log(guild_id, "transfer", uid, party)
        self.save()
        return party

    def delete_party(self, guild_id, ref):
        party = self.party_by_ref(guild_id, ref)
        if not party:
            raise PartyError("Партия не найдена.")
        self._party_state(guild_id)["list"].pop(str(party.get("id")), None)
        self._party_log(guild_id, "delete", "", party)
        self.save()
        return party

    # ---------- статьи бюджета ----------
    @staticmethod
    def _article_key(name):
        key = " ".join(str(name or "").strip().casefold().replace("ё", "е").split())
        return ARTICLE_ALIASES.get(key, key)

    def _budget_state(self):
        st = self.d.setdefault("budget", {})
        if not isinstance(st, dict):
            st = {}
            self.d["budget"] = st
        articles = st.get("articles")
        if not isinstance(articles, dict):
            articles = {}
            st["articles"] = articles
        log = st.get("log")
        if not isinstance(log, list):
            log = []
            st["log"] = log
        receipts = st.get("receipts")
        if not isinstance(receipts, dict):
            receipts = {}
            st["receipts"] = receipts
        next_receipt = int(num(st.get("next_receipt"), 1))
        if next_receipt < 1:
            next_receipt = 1
        for key in receipts:
            if str(key).isdigit():
                next_receipt = max(next_receipt, int(key) + 1)
        st["next_receipt"] = next_receipt
        for key, spec in DEFAULT_ARTICLES.items():
            raw = articles.get(key)
            if not isinstance(raw, dict):
                raw = {}
                articles[key] = raw
            raw["title"] = str(raw.get("title") or spec["title"])
            raw["balance"] = num(raw.get("balance"))
            raw["spent"] = num(raw.get("spent"))
            raw["counter"] = spec["counter"]
            raw["default"] = True
        for key, raw in articles.items():
            if not isinstance(raw, dict):
                continue
            raw["title"] = str(raw.get("title") or key)
            raw["balance"] = num(raw.get("balance"))
            raw["spent"] = num(raw.get("spent"))
            raw["counter"] = str(raw.get("counter") or "")
            raw["default"] = key in DEFAULT_ARTICLES
        return st

    def articles(self):
        state = self._budget_state()["articles"]
        order = list(DEFAULT_ARTICLES) + sorted(
            (key for key in state if key not in DEFAULT_ARTICLES))
        return [dict(state[key], key=key) for key in order if key in state]

    def article(self, name):
        key = self._article_key(name)
        return self._budget_state()["articles"].get(key) if key else None

    def budget_total(self):
        return sum(num(a.get("balance")) for a in self.articles())

    def create_article(self, name, admin=None, guild_id=0):
        title = " ".join(str(name or "").split())
        if len(title) < 2:
            raise BudgetError("Название статьи — минимум 2 символа.")
        if len(title) > 40:
            raise BudgetError("Название статьи — максимум 40 символов.")
        if any(ch in title for ch in "`\n\r\t"):
            raise BudgetError("В названии статьи есть запрещённые символы.")
        key = self._article_key(title)
        if key in self._budget_state()["articles"]:
            raise BudgetError("Такая статья уже существует.")
        self._budget_state()["articles"][key] = {
            "title": title, "balance": 0.0, "spent": 0.0,
            "counter": "", "default": False,
        }
        self._budget_log("create", key, 0, admin=admin, guild_id=guild_id)
        self.save()
        return self.article(key)

    def allocate_article(self, name, amount, admin=None, guild_id=0):
        art = self.article(name)
        if not art:
            raise BudgetError("Статья не найдена.")
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        balance = self.treasury_balance()
        if balance < amt:
            raise BudgetError(
                f"В казне только {fmt(balance)} — выделить {fmt(amt)} нельзя.")
        self._credit_gov(-amt)
        art["balance"] = num(art.get("balance")) + amt
        self._budget_log("allocate", self._article_key(name), amt,
                         admin=admin, guild_id=guild_id)
        self.save()
        return {"article": dict(art, key=self._article_key(name)),
                "amount": amt, "gov": self.treasury_balance(),
                "budget": self.budget_total()}

    def withdraw_article(self, name, amount=None, admin=None, guild_id=0,
                         to=None):
        art = self.article(name)
        if not art:
            raise BudgetError("Статья не найдена.")
        available = num(art.get("balance"))
        if amount is None:
            amt = max(0.0, available)
            if amt <= 0:
                raise BudgetError("Статья уже пуста.")
        else:
            amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        if amt > available:
            raise BudgetError(
                f"В статье только {fmt(available)}.")
        key = self._article_key(name)
        art["balance"] = available - amt
        self._credit_gov(amt)
        self._budget_log("withdraw", key, amt,
                         admin=admin, guild_id=guild_id)
        receipt = self._create_receipt(
            "withdraw", art, amt, admin=admin, guild_id=guild_id,
            kind="empty" if amount is None else "withdraw", to=to)
        self.save()
        return {"article": dict(art, key=key),
                "amount": amt, "gov": self.treasury_balance(),
                "budget": self.budget_total(), "receipt": receipt}

    def spend_article(self, name, amount, purpose="расход", admin=None,
                      guild_id=0, to=None):
        art = self.article(name)
        if not art:
            raise BudgetError("Статья не найдена.")
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        available = num(art.get("balance"))
        if amt > available:
            raise BudgetError(f"В статье только {fmt(available)}.")
        key = self._article_key(name)
        art["balance"] = available - amt
        art["spent"] = num(art.get("spent")) + amt
        counter = art.get("counter")
        if counter:
            self.d["cfg"][counter] = num(self.d["cfg"].get(counter)) + amt
        self._budget_log("spend", key, amt, admin=admin, guild_id=guild_id,
                         purpose=purpose)
        receipt = self._create_receipt(
            "spend", art, amt, admin=admin, guild_id=guild_id,
            kind="spend", purpose=purpose, to=to)
        self.save()
        return {"article": dict(art, key=key), "amount": amt,
                "gov": self.treasury_balance(), "budget": self.budget_total(),
                "receipt": receipt}

    def delete_article(self, name, admin=None, guild_id=0):
        key = self._article_key(name)
        if key in DEFAULT_ARTICLES:
            raise BudgetError("Стартовую статью удалить нельзя.")
        art = self._budget_state()["articles"].get(key)
        if not art:
            raise BudgetError("Статья не найдена.")
        returned = max(0.0, num(art.get("balance")))
        if returned:
            self._credit_gov(returned)
        self._budget_state()["articles"].pop(key, None)
        self._budget_log("delete", key, returned, admin=admin, guild_id=guild_id)
        self.save()
        return {"article": art, "returned": returned,
                "gov": self.treasury_balance()}

    def _budget_log(self, action, article, amount, admin=None, guild_id=0,
                    purpose=""):
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": str(action), "article": str(article),
            "amount": round(num(amount)), "admin": str(admin or ""),
            "guild": str(guild_id or 0), "purpose": str(purpose or ""),
            "gov": self.treasury_balance(),
            "budget": self.budget_total(),
        }
        log = self._budget_state()["log"]
        log.append(entry)
        del log[:-500]

    def budget_history(self, limit=5):
        return list(self._budget_state()["log"][-max(1, int(limit)):])

    def _create_receipt(self, action, art, amount, admin=None, guild_id=0,
                        purpose="", kind="", to=None):
        state = self._budget_state()
        rid = int(state["next_receipt"])
        state["next_receipt"] = rid + 1
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        to_uid = str(to or "").strip()
        if not to_uid.isdigit():
            to_uid = ""
        receipt = {
            "id": str(rid), "ts": now,
            "action": str(action), "kind": str(kind or action),
            "article": self._article_key(art.get("title") or ""),
            "title": str(art.get("title") or ""),
            "amount": num(amount),
            "balance_after": num(art.get("balance")),
            "gov": self.treasury_balance(),
            "budget": self.budget_total(),
            "admin": str(admin or ""),
            "guild": str(guild_id or 0),
            "purpose": str(purpose or ""),
            "to": to_uid,
            "given_by": str(admin or "") if to_uid else "",
            "given_at": now if to_uid else "",
        }
        receipts = state["receipts"]
        receipts[str(rid)] = receipt
        if len(receipts) > 1000:
            indexed = sorted(
                receipts.items(),
                key=lambda item: (int(item[0])
                                  if str(item[0]).isdigit() else 0))
            for old_key, _ in indexed[:-1000]:
                receipts.pop(old_key, None)
        return dict(receipt)

    @staticmethod
    def _receipt_id(ref):
        raw = str(ref or "").strip().lstrip("#№").strip()
        if raw.casefold().startswith("чек"):
            raw = raw[3:].lstrip("#№ ").strip()
        return str(int(raw)) if raw.isdigit() else ""

    def receipt(self, ref):
        rid = self._receipt_id(ref)
        if not rid:
            return None
        raw = self._budget_state()["receipts"].get(rid)
        return dict(raw) if isinstance(raw, dict) else None

    def receipts(self, limit=10):
        rows = []
        for key, raw in self._budget_state()["receipts"].items():
            if isinstance(raw, dict):
                rows.append((int(key) if str(key).isdigit() else 0, raw))
        rows.sort(key=lambda item: item[0], reverse=True)
        count = max(1, min(100, int(num(limit, 10) or 10)))
        return [dict(raw) for _, raw in rows[:count]]

    def receipts_for(self, uid, limit=5):
        uid = str(uid or "")
        rows = []
        for key, raw in self._budget_state()["receipts"].items():
            if isinstance(raw, dict) and str(raw.get("to") or "") == uid:
                rows.append((int(key) if str(key).isdigit() else 0, raw))
        rows.sort(key=lambda item: item[0], reverse=True)
        count = max(1, int(limit))
        return [dict(raw) for _, raw in rows[:count]]

    def give_receipt(self, ref, uid, admin=None, guild_id=0):
        rid = self._receipt_id(ref)
        receipts = self._budget_state()["receipts"]
        raw = receipts.get(rid) if rid else None
        if not isinstance(raw, dict):
            raise BudgetError("Чек не найден.")
        uid = str(uid or "").strip()
        if not uid.isdigit():
            raise BudgetError(
                "Укажи получателя: `!цб чек <номер> @человек`.")
        raw["to"] = uid
        raw["given_by"] = str(admin or "")
        raw["given_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.save()
        return dict(raw)

    @staticmethod
    def _receipt_label(receipt):
        action = str(receipt.get("kind") or receipt.get("action") or "")
        return {
            "empty": "обнуление статьи",
            "withdraw": "возврат из статьи в казну",
            "spend": "расход из статьи",
        }.get(action, action or "операция")

    @staticmethod
    def _receipt_line(receipt):
        rid = str(receipt.get("id") or "0").zfill(6)
        label = {
            "empty": "обнуление", "withdraw": "возврат", "spend": "расход",
        }.get(str(receipt.get("kind") or receipt.get("action") or ""),
              str(receipt.get("action") or ""))
        to_uid = str(receipt.get("to") or "")
        target = f" → <@{to_uid}>" if to_uid else ""
        when = str(receipt.get("ts") or "")[5:16].replace("T", " ")
        title = receipt.get("title") or receipt.get("article") or ""
        return (f"🧾 № {rid} · {label} · **{title}** · "
                f"**{fmt(receipt.get('amount'))}**{target} · {when}")

    def receipt_card(self, receipt):
        if isinstance(receipt, (str, int)):
            receipt = self.receipt(receipt)
        if not isinstance(receipt, dict):
            raise BudgetError("Чек не найден.")
        rid = str(receipt.get("id") or "0").zfill(6)
        title = receipt.get("title") or receipt.get("article") or ""
        to_uid = str(receipt.get("to") or "").strip()
        admin = str(receipt.get("admin") or "").strip()
        lines = [
            f"Статья: **{title}**",
            f"Операция: **{self._receipt_label(receipt)}**",
            f"Сумма: **{fmt(receipt.get('amount'))}**",
            f"Остаток статьи после: **{fmt(receipt.get('balance_after'))}**",
            f"Казна: **{fmt(receipt.get('gov'))}** · "
            f"в статьях: **{fmt(receipt.get('budget'))}**",
        ]
        purpose = str(receipt.get("purpose") or "").strip()
        if purpose:
            lines.append(f"Назначение: {purpose}")
        lines.append(f"Кому выдан: {f'<@{to_uid}>' if to_uid else 'не указан'}")
        if admin:
            lines.append(f"Оформил: {f'<@{admin}>' if admin.isdigit() else admin}")
        when = str(receipt.get("ts") or "")
        if when:
            lines.append(f"Дата: {when[:10]} {when[11:16]} UTC")
        footer = (f"Передать: !цб чек {rid} @человек · "
                  f"Проверить: !чек {rid}")
        return self.msg(f"🧾 Чек № {rid}", "\n".join(lines), "f1c40f", footer)

    def receipts_card(self, limit=10, uid=None):
        if uid is not None:
            rows = self.receipts_for(uid, limit)
            title = "🧾 Мои чеки"
            empty = "Тебе пока не передавали чеки."
        else:
            rows = self.receipts(limit)
            title = "🧾 Чеки"
            empty = ("Чеков пока нет. Обнули статью: "
                     "`!цб статья обнулить зарплаты`.")
        lines = [self._receipt_line(row) for row in rows] if rows else [empty]
        if rows:
            lines += ["", "Открыть: `!чек <номер>` · "
                          "Передать: `!цб чек <номер> @человек`"]
        return self.msg(title, "\n".join(lines), "3498db")

    def _receipt_given_msg(self, receipt):
        card = self.receipt_card(receipt)
        rid = str(receipt.get("id") or "0").zfill(6)
        card["title"] = f"🧾 Чек № {rid} выдан"
        card["color"] = "2ecc71"
        card["description"] = (
            f"Получатель: <@{receipt.get('to')}> · проверить: `!чек {rid}`\n\n"
            + card["description"])
        return card

    def _budget_entry_line(self, entry):
        labels = {"allocate": "выделено", "withdraw": "возврат",
                  "spend": "расход", "create": "создана",
                  "delete": "удалена"}
        action_raw = str(entry.get("action") or "")
        action = labels.get(action_raw, action_raw)
        key = str(entry.get("article") or "")
        art = self._budget_state()["articles"].get(key)
        title = art["title"] if isinstance(art, dict) else key
        amount = num(entry.get("amount"))
        when = str(entry.get("ts") or "")[5:16].replace("T", " ")
        line = (f"{when} · {action} · **{title}** · "
                f"**{fmt_signed(amount)}**")
        purpose = str(entry.get("purpose") or "").strip()
        if purpose:
            line += f" · {purpose}"
        admin = str(entry.get("admin") or "").strip()
        if admin:
            line += f" · {f'<@{admin}>' if admin.isdigit() else admin}"
        return line

    def _parse_report_args(self, tokens):
        tokens = list(tokens)
        limit = 10
        if tokens and tokens[-1].isdigit() and 1 <= int(tokens[-1]) <= 50:
            full = " ".join(tokens)
            candidate = " ".join(tokens[:-1])
            if not self.article(full) and (not candidate
                                           or self.article(candidate)):
                limit = int(tokens.pop())
        name = " ".join(tokens).strip()
        return name or None, limit

    @staticmethod
    def _amount_span(tokens, start):
        """Сумма с пробелами-разделителями: `1 500` -> `"1 500"`.

        Продолжаем сумму только группами по три цифры, чтобы не съесть
        назначение платежа вида `1500 10 труб`.
        """
        if start >= len(tokens):
            return None
        first = str(tokens[start])
        if try_num(first) is None:
            return None
        parts = [first]
        index = start + 1
        head = first.lstrip("+-")
        if re.fullmatch(r"[0-9]{1,3}", head):
            while (index < len(tokens)
                   and re.fullmatch(r"[0-9]{3}", str(tokens[index]))):
                parts.append(str(tokens[index]))
                index += 1
        return " ".join(parts), index

    def _article_amount(self, tokens, need_tail=False):
        """Самый длинный существующий префикс-статья и сумма после него."""
        tokens = [str(token) for token in tokens]
        for index in range(len(tokens) - 1, 0, -1):
            if not self.article(" ".join(tokens[:index])):
                continue
            span = self._amount_span(tokens, index)
            if not span:
                continue
            amount, end = span
            if need_tail and end != len(tokens):
                continue
            return index, amount, end
        return None

    def article_report(self, name=None, limit=10):
        limit = max(1, min(50, int(num(limit, 10) or 10)))
        if name:
            art = self.article(name)
            if not art:
                raise BudgetError("Статья не найдена.")
            key = self._article_key(name)
            log = [entry for entry in self._budget_state()["log"]
                   if str(entry.get("article")) == key]
            spent_log = sum(num(entry.get("amount")) for entry in log
                            if entry.get("action") == "spend")
            lines = [
                f"Статья: **{art['title']}**",
                f"Остаток: **{fmt(art['balance'])}**",
                f"Израсходовано всего: **{fmt(art['spent'])}**",
                f"Операций в журнале: **{len(log)}** · "
                f"расход по журналу: **{fmt(spent_log)}**",
                "",
                f"**Последние операции (до {limit})**",
            ]
            if log:
                lines.extend(self._budget_entry_line(entry)
                             for entry in reversed(log[-limit:]))
            else:
                lines.append("Операций пока нет.")
            return self.msg(f"📊 Отчёт о тратах · {art['title']}",
                            "\n".join(lines), "3498db")
        articles = self.articles()
        total_spent = sum(num(art.get("spent")) for art in articles)
        lines = [
            f"Казна: **{fmt(self.treasury_balance())}** · "
            f"в статьях: **{fmt(self.budget_total())}**",
            f"Израсходовано по статьям: **{fmt(total_spent)}**",
            "",
            "**По статьям**",
        ]
        for art in articles[:20]:
            lines.append(f"**{art['title']}** — остаток "
                         f"**{fmt(art['balance'])}** · расход "
                         f"**{fmt(art['spent'])}**")
        if len(articles) > 20:
            lines.append(f"… ещё статей: **{len(articles) - 20}**")
        spend_log = [entry for entry in self._budget_state()["log"]
                     if entry.get("action") == "spend"]
        lines += ["", f"**Последние траты (до {limit})**"]
        if spend_log:
            lines.extend(self._budget_entry_line(entry)
                         for entry in reversed(spend_log[-limit:]))
        else:
            lines.append("Трат пока нет.")
        return self.msg("📊 Отчёт о тратах", "\n".join(lines), "3498db")

    # ---------- казна и эмиссия ----------
    def treasury_balance(self):
        return num(self.d["cfg"].get("gov"))

    def spending_summary(self):
        cfg = self.d["cfg"]
        return {
            "jobs": num(cfg.get("spent_jobs")),
            "bonuses": num(cfg.get("spent_bonuses")),
            "loans": num(cfg.get("spent_loans")),
            "deposit_interest": num(cfg.get("spent_deposit_interest")),
            "grants": num(cfg.get("spent_grants")),
        }

    def emission_summary(self):
        cfg = self.d["cfg"]
        cash = num(cfg.get("cb_cash"))
        bank = num(cfg.get("cb_bank"))
        return {"cash": cash, "bank": bank, "total": cash + bank}

    def _article_for(self, counter, article=None):
        if article:
            return self.article(article) or self.article("прочее")
        key = COUNTER_ARTICLES.get(str(counter or ""), "прочее")
        return self.article(key) or self.article("прочее")

    def _spend_gov(self, amount, counter, purpose, uid=None, guild_id=0,
                   allow_partial=False, article=None):
        """Списывает выплату из статьи и/или казны и пишет её в учёт.

        Сначала тратится остаток статьи, затем свободная казна. Если статья
        не указана, она определяется по счётчику расходов.
        """
        amt = round(num(amount))
        if amt <= 0:
            return 0
        art = self._article_for(counter, article)
        art_balance = num(art.get("balance")) if art else 0.0
        from_article = min(amt, max(0.0, art_balance))
        remaining = amt - from_article
        balance = self.treasury_balance()
        if remaining > balance:
            if not allow_partial:
                available = from_article + balance
                raise TreasuryError(
                    f"Не хватает денег на выплату ({purpose}): нужно {fmt(amt)}, "
                    f"свободно {fmt(available)} (казна {fmt(balance)}, "
                    f"статьи {fmt(from_article)}).\n"
                    "Пополни казну: `!цб казна +<сумма>` или выдели статью: "
                    "`!цб статья выделить <статья> <сумма>`.")
            remaining = max(0.0, balance)
            amt = from_article + remaining
            if amt <= 0:
                return 0
        if art:
            art["balance"] = art_balance - from_article
            art["spent"] = num(art.get("spent")) + amt
        self._credit_gov(-remaining)
        if counter:
            self.d["cfg"][counter] = num(self.d["cfg"].get(counter)) + amt
        article_key = self._article_key(art.get("title")) if art else ""
        self._push_log("treasury_spend", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "amount": amt, "reason": str(purpose),
            "counter": str(counter or ""), "uid": str(uid or ""),
            "guild": str(guild_id or 0), "gov": self.treasury_balance(),
            "article": article_key,
        })
        self._budget_log("spend", article_key, amt, admin=uid,
                         guild_id=guild_id, purpose=purpose)
        return amt

    def add_treasury(self, amount, admin=None, reason="emission",
                     kind="treasury"):
        amt = round(num(amount))
        if amt == 0:
            raise ValueError("Сумма должна быть не равна нулю.")
        current = num(self.d["cfg"].get("gov"))
        if current + amt < 0:
            raise ValueError(f"В казне только {fmt(current)}.")
        self._credit_gov(amt)
        new = num(self.d["cfg"].get("gov"))
        log = self.d.setdefault("emissions", [])
        if not isinstance(log, list):
            log = []
            self.d["emissions"] = log
        log.append({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "admin": str(admin or ""), "amount": amt, "gov": new,
            "reason": str(reason or "emission"), "kind": str(kind or "treasury"),
        })
        del log[:-500]
        self.save()
        return {"amount": amt, "gov": new, "prev": current}

    def emit_money(self, kind, amount, admin=None):
        """Выпускает (+) или изымает (−) наличные/безналичные деньги."""
        kind = str(kind or "").strip().casefold()
        if kind in ("cash", "нал", "наличные", "наличка"):
            kind = "cash"
        elif kind in ("bank", "безнал", "безналичные", "счет", "счёт"):
            kind = "bank"
        else:
            raise ValueError("Вид эмиссии: `наличные` или `безнал`.")
        amt = round(num(amount))
        if amt == 0:
            raise ValueError("Сумма должна быть не равна нулю.")
        cfg = self.d["cfg"]
        counter = "cb_" + kind
        if amt < 0:
            withdraw = -amt
            issued = num(cfg.get(counter))
            if withdraw > issued:
                raise TreasuryError(
                    f"Изъять можно не больше выпущено ({fmt(issued)}).")
            if withdraw > self.treasury_balance():
                raise TreasuryError(
                    f"В казне только {fmt(self.treasury_balance())} — "
                    f"изъять {fmt(withdraw)} нельзя.")
        # Фиксируем базу денежной массы до первой эмиссии, чтобы инфляция
        # считалась от реального, а не нулевого уровня.
        self.metrics()
        self.add_treasury(amt, admin=admin, reason="эмиссия:" + kind, kind=kind)
        cfg[counter] = num(cfg.get(counter)) + amt
        self.save()
        summary = self.emission_summary()
        m = self.metrics()
        return {"kind": kind, "amount": amt, "cash": summary["cash"],
                "bank": summary["bank"], "total": summary["total"],
                "gov": self.treasury_balance(), "money": m["money"],
                "infl": m["infl"]}

    def emission_history(self, limit=5):
        log = self.d.get("emissions", [])
        if not isinstance(log, list):
            return []
        return [e for e in log[-max(1, int(limit)):] if isinstance(e, dict)]

    # ---------- работа и роли ----------
    def _work_state(self):
        st = self.d.setdefault("work", {})
        if not isinstance(st, dict):
            st = {}
            self.d["work"] = st
        if not isinstance(st.get("roles"), dict):
            st["roles"] = {}
        if not isinstance(st.get("cooldowns"), dict):
            st["cooldowns"] = {}
        return st

    @staticmethod
    def _work_role_config(value):
        """Старые записи без суммы сохраняются, но не дают оклада."""
        if isinstance(value, dict):
            amount = try_num(value.get("amount"))
            cooldown = try_num(value.get("cooldown"))
            return {
                "amount": max(0, round(amount or 0)),
                "cooldown": max(0, min(settings.MAX_COOLDOWN,
                                      int(round(cooldown or 0)))),
            }
        amount = try_num(value)
        return {"amount": max(0, round(amount or 0)), "cooldown": 0}

    def work_role_configs(self, guild_id):
        """Словарь {role_id: {amount, cooldown}} для сервера."""
        raw = self._work_state()["roles"].get(str(guild_id or 0))
        if raw is None:
            return {}
        out = {}
        if isinstance(raw, dict):
            for key, value in raw.items():
                try:
                    role_id = int(key)
                except (TypeError, ValueError):
                    continue
                if role_id > 0:
                    out[role_id] = self._work_role_config(value)
            return out
        for role_id in self._role_ids(raw):
            out[role_id] = {"amount": 0, "cooldown": 0}
        return out

    def work_roles(self, guild_id):
        return list(self.work_role_configs(guild_id))

    def work_role(self, guild_id, role_id):
        try:
            role_id = int(role_id)
        except (TypeError, ValueError):
            return None
        return self.work_role_configs(guild_id).get(role_id)

    def work_roles_configured(self, guild_id):
        return self._work_state()["roles"].get(str(guild_id or 0)) is not None

    def set_work_roles(self, guild_id, role_ids):
        """Принимает список ID или {role_id: {amount, cooldown}}."""
        gid = str(guild_id or 0)
        if isinstance(role_ids, dict):
            raw = {}
            for key, value in role_ids.items():
                try:
                    role_id = int(key)
                except (TypeError, ValueError):
                    continue
                if role_id > 0:
                    raw[str(role_id)] = self._work_role_config(value)
            self._work_state()["roles"][gid] = raw
            self.save()
            return self.work_roles(guild_id)
        existing = self.work_role_configs(guild_id)
        raw = {}
        for role_id in self._role_ids(role_ids):
            raw[str(role_id)] = dict(existing.get(
                role_id, {"amount": 0, "cooldown": 0}))
        self._work_state()["roles"][gid] = raw
        self.save()
        return self.work_roles(guild_id)

    def add_work_role(self, guild_id, role_id, amount=None, cooldown=None):
        try:
            role_id = int(role_id)
        except (TypeError, ValueError):
            raise ValueError("Укажи роль через @упоминание или её ID.") from None
        if role_id <= 0:
            raise ValueError("Некорректная роль.")
        configs = self.work_role_configs(guild_id)
        cfg = dict(configs.get(role_id, {"amount": 0, "cooldown": 0}))
        if amount is not None:
            cfg["amount"] = settings.coerce_value("работа.зарплата", amount)
        if cooldown is not None:
            cfg["cooldown"] = settings.parse_seconds(cooldown)
        configs[role_id] = cfg
        return self.set_work_roles(guild_id, configs)

    def set_work_role(self, guild_id, role_id, amount, cooldown=None):
        return self.add_work_role(guild_id, role_id, amount, cooldown)

    def best_work_role(self, guild_id, roles):
        """Самая дорогая роль участника с настроенной суммой."""
        configs = self.work_role_configs(guild_id)
        member = set(self._role_ids(roles))
        matches = [
            (role_id, cfg) for role_id, cfg in configs.items()
            if role_id in member and num(cfg.get("amount")) > 0
        ]
        if not matches:
            return None, None
        return max(matches, key=lambda item: (item[1]["amount"], item[0]))

    def remove_work_role(self, guild_id, role_id):
        try:
            role_id = int(role_id)
        except (TypeError, ValueError):
            raise ValueError("Укажи роль через @упоминание или её ID.") from None
        configs = self.work_role_configs(guild_id)
        configs.pop(role_id, None)
        return self.set_work_roles(guild_id, configs)

    def clear_work_roles(self, guild_id):
        gid = str(guild_id or 0)
        state = self._work_state()
        had = gid in state["roles"]
        state["roles"].pop(gid, None)
        state["cooldowns"].pop(gid, None)
        if had:
            self.save()
        return had

    def _work_role_cooldowns(self):
        return self._work_state()["cooldowns"]

    def work_role_wait(self, uid, guild_id, role_id):
        users = self._work_role_cooldowns().get(str(guild_id or 0))
        if not isinstance(users, dict):
            return 0
        roles = users.get(str(uid))
        if not isinstance(roles, dict):
            return 0
        try:
            until = float(roles.get(str(int(role_id))) or 0)
        except (TypeError, ValueError):
            return 0
        return max(0, math.ceil(until - time.time()))

    def mark_work_role(self, uid, guild_id, role_id, seconds=None):
        try:
            role_id = int(role_id)
        except (TypeError, ValueError):
            raise ValueError("Некорректная роль.") from None
        if seconds is None:
            cfg = self.work_role(guild_id, role_id)
            seconds = cfg["cooldown"] if cfg else 0
        seconds = max(0, int(seconds))
        gid = str(guild_id or 0)
        state = self._work_role_cooldowns()
        users = state.get(gid)
        if not isinstance(users, dict):
            users = {}
            state[gid] = users
        roles = users.get(str(uid))
        if not isinstance(roles, dict):
            roles = {}
            users[str(uid)] = roles
        if seconds > 0:
            roles[str(role_id)] = time.time() + seconds
        else:
            roles.pop(str(role_id), None)
        self.save()
        return seconds

    # ---------- регуляторы ----------
    def _regulation_state(self):
        st = self.d.setdefault("regulation", {})
        if not isinstance(st, dict):
            st = {}
            self.d["regulation"] = st
        if not isinstance(st.get("guilds"), dict):
            st["guilds"] = {}
        return st["guilds"]

    def regulation_roles(self, guild_id):
        """Явный список ролей сервера или None, если настройки нет."""
        raw = self._regulation_state().get(str(guild_id))
        if raw is None:
            return None
        if not isinstance(raw, (list, tuple, set)):
            return []
        out = []
        for value in raw:
            try:
                role_id = int(value)
            except (TypeError, ValueError):
                continue
            if role_id > 0 and role_id not in out:
                out.append(role_id)
        return out

    def set_regulation_roles(self, guild_id, role_ids):
        ids = []
        for value in role_ids or ():
            try:
                role_id = int(value)
            except (TypeError, ValueError):
                continue
            if role_id > 0 and role_id not in ids:
                ids.append(role_id)
        self._regulation_state()[str(guild_id)] = ids
        self.save()
        return ids

    def clear_regulation_roles(self, guild_id):
        had = str(guild_id) in self._regulation_state()
        self._regulation_state().pop(str(guild_id), None)
        if had:
            self.save()
        return had

    # ---------- настройки сервера ----------
    def _settings_guilds(self):
        st = self.d.setdefault("settings", {})
        if not isinstance(st, dict):
            st = {}
            self.d["settings"] = st
        if not isinstance(st.get("guilds"), dict):
            st["guilds"] = {}
        return st["guilds"]

    def _guild_settings(self, guild_id, create=False):
        guilds = self._settings_guilds()
        gid = str(guild_id or 0)
        if gid not in guilds:
            if not create:
                return {"values": {}, "access": {}}
            guilds[gid] = {}
        raw = guilds[gid]
        if not isinstance(raw, dict):
            raw = {}
            guilds[gid] = raw
        for key in ("values", "access"):
            if not isinstance(raw.get(key), dict):
                raw[key] = {}
        return raw

    def _values(self, guild_id, create=False):
        return self._guild_settings(guild_id, create)["values"]

    def _access(self, guild_id, create=False):
        return self._guild_settings(guild_id, create)["access"]

    @staticmethod
    def _role_ids(values):
        out = []
        for value in values or ():
            try:
                role_id = int(value)
            except (TypeError, ValueError):
                continue
            if role_id > 0 and role_id not in out:
                out.append(role_id)
        return out

    def has_setting(self, guild_id, key):
        key = settings.resolve_value_key(key)
        return bool(key and key in self._values(guild_id))

    def setting(self, guild_id, key):
        key = settings.resolve_value_key(key)
        if not key:
            raise KeyError(f"Неизвестная настройка: {key}")
        if key == "внж.цена":
            return self.residence_price(guild_id)
        raw = self._values(guild_id).get(key)
        if raw is None:
            return settings.VALUE_SPECS[key]["default"]
        try:
            return settings.coerce_value(key, raw)
        except ValueError:
            return settings.VALUE_SPECS[key]["default"]

    def set_setting(self, guild_id, key, value):
        key = settings.resolve_value_key(key)
        if not key:
            raise KeyError(f"Неизвестная настройка: {key}")
        if key == "внж.цена":
            return self.set_residence_price(value, guild_id=guild_id)
        value = settings.coerce_value(key, value)
        if key == "кража.шанс_макс" and value < self.setting(guild_id, "кража.шанс_мин"):
            raise ValueError("Максимальный шанс не может быть меньше минимального.")
        if key == "кража.шанс_мин" and value > self.setting(guild_id, "кража.шанс_макс"):
            raise ValueError("Минимальный шанс не может быть больше максимального.")
        if key == "работа.минимум" and value > self.setting(guild_id, "работа.максимум"):
            self._values(guild_id, create=True)["работа.максимум"] = value
        if key == "работа.максимум" and value < self.setting(guild_id, "работа.минимум"):
            self._values(guild_id, create=True)["работа.минимум"] = value
        self._values(guild_id, create=True)[key] = value
        self.save()
        return value

    def reset_setting(self, guild_id, key):
        key = settings.resolve_value_key(key)
        if not key:
            return False
        values = self._values(guild_id)
        if key not in values:
            return False
        values.pop(key, None)
        self.save()
        return True

    def setting_values(self, guild_id):
        return {key: self.setting(guild_id, key) for key in settings.VALUE_SPECS}

    def access_rule(self, guild_id, key):
        key = settings.resolve_command_key(key)
        if not key:
            raise KeyError(f"Неизвестная команда: {key}")
        raw = self._access(guild_id).get(key)
        if not isinstance(raw, dict):
            raw = {}
        level = raw.get("level")
        if level not in settings.LEVELS:
            level = settings.default_level(key)
        return {"level": level, "roles": self._role_ids(raw.get("roles")),
                "custom": bool(raw)}

    def set_access_level(self, guild_id, key, level):
        key = settings.resolve_command_key(key)
        if not key:
            raise KeyError(f"Неизвестная команда: {key}")
        if key in settings.LOCKED:
            raise ValueError("Доступ к этой команде закреплён за администрацией.")
        level = settings.resolve_level(level)
        if not level:
            raise ValueError("Уровень доступа: все, регулятор, админ или выкл.")
        raw = self._access(guild_id, create=True).setdefault(key, {})
        raw["level"] = level
        raw["roles"] = self._role_ids(raw.get("roles"))
        self.save()
        return self.access_rule(guild_id, key)

    def set_access_roles(self, guild_id, key, role_ids):
        key = settings.resolve_command_key(key)
        if not key:
            raise KeyError(f"Неизвестная команда: {key}")
        if key in settings.LOCKED:
            raise ValueError("Доступ к этой команде закреплён за администрацией.")
        raw = self._access(guild_id, create=True).setdefault(key, {})
        if raw.get("level") not in settings.LEVELS:
            raw["level"] = settings.default_level(key)
        raw["roles"] = self._role_ids(role_ids)
        self.save()
        return self.access_rule(guild_id, key)

    def add_access_role(self, guild_id, key, role_id):
        rule = self.access_rule(guild_id, key)
        if settings.resolve_command_key(key) in settings.LOCKED:
            raise ValueError("Доступ к этой команде закреплён за администрацией.")
        return self.set_access_roles(guild_id, key, rule["roles"] + [role_id])

    def remove_access_role(self, guild_id, key, role_id):
        rule = self.access_rule(guild_id, key)
        if settings.resolve_command_key(key) in settings.LOCKED:
            raise ValueError("Доступ к этой команде закреплён за администрацией.")
        try:
            role_id = int(role_id)
        except (TypeError, ValueError):
            return rule
        return self.set_access_roles(
            guild_id, key, [r for r in rule["roles"] if r != role_id])

    def reset_access(self, guild_id, key):
        key = settings.resolve_command_key(key)
        if not key:
            return False
        access = self._access(guild_id)
        if key not in access:
            return False
        access.pop(key, None)
        self.save()
        return True

    def command_cooldown(self, guild_id, key):
        key = settings.resolve_command_key(key)
        if not key:
            raise KeyError(f"Неизвестная команда: {key}")
        raw = self._values(guild_id).get("кулдаун." + key)
        if raw is not None:
            try:
                return max(0, min(settings.MAX_COOLDOWN, int(num(raw))))
            except (TypeError, ValueError):
                pass
        return settings.COOLDOWN_DEFAULTS.get(key, 0)

    def set_command_cooldown(self, guild_id, key, seconds):
        key = settings.resolve_command_key(key)
        if not key:
            raise KeyError(f"Неизвестная команда: {key}")
        seconds = int(round(num(seconds)))
        if seconds < 0 or seconds > settings.MAX_COOLDOWN:
            raise ValueError("Кулдаун должен быть от 0 до 30 дней.")
        self._values(guild_id, create=True)["кулдаун." + key] = seconds
        self.save()
        return seconds

    def reset_command_cooldown(self, guild_id, key):
        key = settings.resolve_command_key(key)
        if not key:
            return False
        values = self._values(guild_id)
        if "кулдаун." + key not in values:
            return False
        values.pop("кулдаун." + key, None)
        self.save()
        return True

    def guild_cooldowns(self, guild_id):
        return {key: self.command_cooldown(guild_id, key)
                for key in settings.COMMANDS}

    def _cooldown_state(self):
        st = self.d.setdefault("command_cooldowns", {})
        if not isinstance(st, dict):
            st = {}
            self.d["command_cooldowns"] = st
        return st

    def cooldown_remaining(self, guild_id, uid, key):
        key = settings.resolve_command_key(key)
        if not key:
            return 0
        seconds = self.command_cooldown(guild_id, key)
        if seconds <= 0:
            return 0
        guild = self._cooldown_state().get(str(guild_id or 0))
        if not isinstance(guild, dict):
            return 0
        user = guild.get(str(uid))
        if not isinstance(user, dict):
            return 0
        last = num(user.get(key))
        if last <= 0:
            return 0
        return max(0, int(last + seconds - time.time()))

    def mark_cooldown(self, guild_id, uid, key):
        key = settings.resolve_command_key(key)
        if not key:
            return 0
        seconds = self.command_cooldown(guild_id, key)
        if seconds <= 0:
            return 0
        st = self._cooldown_state()
        gid = str(guild_id or 0)
        guild = st.setdefault(gid, {})
        if not isinstance(guild, dict):
            guild = {}
            st[gid] = guild
        user = guild.setdefault(str(uid), {})
        if not isinstance(user, dict):
            user = {}
            guild[str(uid)] = user
        user[key] = time.time()
        self.save()
        return seconds

    def reset_cooldown(self, guild_id, uid, key):
        key = settings.resolve_command_key(key)
        if not key:
            return False
        guild = self._cooldown_state().get(str(guild_id or 0))
        if not isinstance(guild, dict):
            return False
        user = guild.get(str(uid))
        if not isinstance(user, dict) or key not in user:
            return False
        user.pop(key, None)
        if not user:
            guild.pop(str(uid), None)
        if not guild:
            self._cooldown_state().pop(str(guild_id or 0), None)
        self.save()
        return True

    def reset_guild_settings(self, guild_id):
        gid = str(guild_id or 0)
        had_settings = self._settings_guilds().pop(gid, None) is not None
        had_cooldowns = self._cooldown_state().pop(gid, None) is not None
        if had_settings or had_cooldowns:
            self.save()
        return had_settings

    # ---------- выдача денег ----------
    def grant_money(self, uid, amount, admin=None, guild_id=0):
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        self._spend_gov(amt, "spent_grants", "выдача",
                        uid=uid, guild_id=guild_id)
        acc = self.get_account(uid)
        acc["cash"] = num(acc["cash"]) + amt
        log = self.d.setdefault("grants", [])
        if not isinstance(log, list):
            log = []
            self.d["grants"] = log
        log.append({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "admin": str(admin or ""), "target": str(uid),
                    "amount": amt, "guild": str(guild_id or 0)})
        del log[:-500]
        self.save()
        self.refresh_people()
        return {"amount": amt, "cash": acc["cash"], "uid": str(uid),
                "gov": self.treasury_balance()}

    # ---------- переводы, работа, бонусы, налоги ----------
    def transfer(self, sender, target, amount, guild_id=0):
        sender, target = str(sender), str(target)
        if sender == target:
            raise WalletError("Нельзя перевести деньги самому себе.")
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма должна быть больше нуля.")
        acc = self.get_account(sender)
        available = num(acc["cash"]) + num(acc["bank"])
        pct = num(self.setting(guild_id, "перевод.комиссия"))
        fee = math.ceil(amt * pct / 100) if pct > 0 else 0
        total = amt + fee
        if available < total:
            raise InsufficientFunds(available)
        take_cash = min(num(acc["cash"]), total)
        acc["cash"] = num(acc["cash"]) - take_cash
        acc["bank"] = num(acc["bank"]) - (total - take_cash)
        dst = self.get_account(target)
        dst["cash"] = num(dst["cash"]) + amt
        if fee:
            self._credit_gov(fee)
        self._push_log("transfers", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "from": sender, "to": target, "amount": amt, "fee": fee,
            "guild": str(guild_id or 0),
        })
        self.save()
        self.refresh_people()
        return {"amount": amt, "fee": fee, "total": total,
                "cash": take_cash, "bank": total - take_cash,
                "cash_left": acc["cash"], "bank_left": acc["bank"],
                "target_cash": dst["cash"]}

    def work_range(self, guild_id):
        if not any(self.has_setting(guild_id, key) for key in
                   ("работа.минимум", "работа.максимум")):
            fixed = self.setting(guild_id, "работа.зарплата")
            return fixed, fixed
        low = self.setting(guild_id, "работа.минимум")
        high = self.setting(guild_id, "работа.максимум")
        return min(low, high), max(low, high)

    def work(self, uid, guild_id=0, roles=None, enforce_cooldown=False):
        """Смена по общему диапазону. Старый аргумент roles больше не влияет на работу."""
        if enforce_cooldown:
            wait = self.cooldown_remaining(guild_id, uid, "работа")
            if wait:
                raise WorkCooldown(wait)
        minimum, maximum = self.work_range(guild_id)
        base = random.randint(minimum, maximum)
        salary = round(base * events.salary_mult(self, guild_id))
        if salary <= 0:
            raise WorkError("Зарплата не настроена.")
        rec = self._pay_salary(uid, guild_id, salary, random.choice(JOBS))
        if enforce_cooldown:
            self.mark_cooldown(guild_id, uid, "работа")
        self.refresh_people()
        return {**rec, "min": minimum, "max": maximum, "base": base,
                "cooldown": self.command_cooldown(guild_id, "работа")}

    def claim_role_salary(self, uid, guild_id, roles, role_id=None):
        """Фиксированный оклад за фактическую роль, отдельно от смен и событий."""
        member = self._role_ids(roles)
        if role_id is not None:
            if role_id not in member:
                raise WorkError("У тебя нет этой роли.")
            member = [role_id]
        role_id, cfg = self.best_work_role(guild_id, member)
        if not cfg:
            raise WorkError("Нет роли с назначенным окладом. Проверь `!зп список`.")
        wait = self.work_role_wait(uid, guild_id, role_id)
        if wait:
            raise WorkCooldown(wait, "Зарплата по роли")
        rec = self._pay_salary(uid, guild_id, cfg["amount"], "Оклад по роли", role_id)
        self.mark_work_role(uid, guild_id, role_id, cfg["cooldown"])
        self.refresh_people()
        return {**rec, "cooldown": cfg["cooldown"], "role_amount": cfg["amount"]}

    def _pay_salary(self, uid, guild_id, salary, profession, role_id=None):
        mode = "role" if role_id else "global"
        purpose = f"оклад за роль {role_id}" if role_id else "зарплата"
        self._spend_gov(salary, "spent_jobs", purpose,
                        uid=uid, guild_id=guild_id, article="зарплаты")
        acc = self.get_account(uid)
        acc["cash"] = num(acc["cash"]) + salary
        self._push_log("jobs", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": str(uid), "profession": profession, "amount": salary,
            "guild": str(guild_id or 0), "role": str(role_id or ""), "mode": mode,
        })
        return {"profession": profession, "salary": salary,
                "cash": num(acc["cash"]), "gov": self.treasury_balance(),
                "mode": mode, "role_id": role_id}

    def claim_bonus(self, uid, guild_id=0):
        uid = str(uid)
        base = round(num(self.setting(guild_id, "бонус.сумма")))
        daily = self.d.setdefault("daily", {})
        if not isinstance(daily, dict):
            daily = {}
            self.d["daily"] = daily
        raw = daily.get(uid)
        last_ts = 0.0
        streak = 0
        if isinstance(raw, dict):
            last_ts = num(raw.get("ts"))
            streak = int(num(raw.get("streak")))
        elif isinstance(raw, (int, float)):
            last_ts = num(raw)
        now = time.time()
        cooldown = self.command_cooldown(guild_id, "бонус")
        wait = cooldown - (now - last_ts) if cooldown > 0 else 0
        if last_ts and wait > 0:
            raise WalletError(
                f"Бонус уже получен. Следующий через {fmt_wait(wait)}.")
        streak = streak + 1 if last_ts and now - last_ts <= 48 * 3600 else 1
        mult = min(1 + 0.1 * (streak - 1), 2.0)
        amount = round(base * mult)
        self._spend_gov(amount, "spent_bonuses", "бонус",
                        uid=uid, guild_id=guild_id)
        acc = self.get_account(uid)
        acc["cash"] = num(acc["cash"]) + amount
        daily[uid] = {"ts": now, "streak": streak}
        self._push_log("bonuses", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "amount": amount, "streak": streak,
            "guild": str(guild_id or 0),
        })
        self.save()
        self.mark_cooldown(guild_id, uid, "бонус")
        self.refresh_people()
        return {"amount": amount, "base": base, "streak": streak,
                "multiplier": round(mult, 2), "cash": acc["cash"],
                "gov": self.treasury_balance()}

    def collect_tax(self, guild_id=0, admin=None, rate=None, threshold=None):
        if rate is None:
            rate = self.setting(guild_id, "налог.ставка")
        else:
            rate = settings.coerce_value("налог.ставка", rate)
        if threshold is None:
            threshold = self.setting(guild_id, "налог.порог")
        else:
            threshold = settings.coerce_value("налог.порог", threshold)
        rate = num(rate)
        threshold = num(threshold)
        rate = rate * events.tax_mult(self, guild_id)
        if rate <= 0:
            raise ValueError(
                "Ставка налога 0%. Задай: `!налог ставка <процент>`.")
        ids = {str(k) for k in self.d.get("accounts", {})}
        for row in self.d.get("rich", []):
            if isinstance(row, dict) and row.get("id") is not None:
                ids.add(str(row["id"]))
        total = 0
        payers = 0
        details = []
        for uid in ids:
            acc = self.get_account(uid)
            base = max(0.0, num(acc["cash"]) + num(acc["bank"]) - threshold)
            tax = round(base * rate / 100)
            if tax <= 0:
                continue
            take_cash = min(num(acc["cash"]), tax)
            acc["cash"] = num(acc["cash"]) - take_cash
            acc["bank"] = num(acc["bank"]) - (tax - take_cash)
            total += tax
            payers += 1
            details.append({"uid": uid, "amount": tax})
        details.sort(key=lambda row: row["amount"], reverse=True)
        if total:
            self._credit_gov(total)
            self._push_log("taxes", {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "admin": str(admin or ""), "rate": rate,
                "threshold": threshold, "total": total, "payers": payers,
                "guild": str(guild_id or 0),
            })
            self.save()
            self.refresh_people()
        return {"total": total, "payers": payers, "rate": rate,
                "threshold": threshold, "details": details}

    # ---------- кредиты и вклады ----------
    def _loan_state(self):
        loans = self.d.get("loans")
        if not isinstance(loans, dict):
            loans = {}
            self.d["loans"] = loans
        return loans

    def loan_info(self, uid):
        raw = self._loan_state().get(str(uid))
        if not isinstance(raw, dict):
            return None
        debt = max(0.0, num(raw.get("debt")))
        if debt <= 0:
            return None
        return {"principal": num(raw.get("principal")),
                "rate": num(raw.get("rate")), "debt": debt,
                "paid": num(raw.get("paid")),
                "taken": num(raw.get("taken")),
                "limit": num(raw.get("limit"))}

    def take_loan(self, uid, amount, guild_id=0):
        uid = str(uid)
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма кредита должна быть больше нуля.")
        limit = round(num(self.setting(guild_id, "кредит.лимит")))
        if amt > limit:
            raise WalletError(f"Максимальный кредит — {fmt(limit)}.")
        current = self.loan_info(uid)
        if current:
            raise WalletError("Сначала погаси текущий кредит: осталось "
                              f"{fmt(current['debt'])}.")
        acc = self.get_account(uid)
        if not acc["acct"]:
            raise AccountError(
                "Кредит выдаётся только клиентам банка. "
                "Открой счёт: `!счёт открыть`.")
        rate = num(self.setting(guild_id, "кредит.ставка"))
        debt = round(amt * (1 + rate / 100))
        self._spend_gov(amt, "spent_loans", "кредит",
                        uid=uid, guild_id=guild_id)
        acc["cash"] = num(acc["cash"]) + amt
        self._loan_state()[uid] = {
            "principal": amt, "rate": rate, "debt": debt, "paid": 0,
            "limit": limit, "taken": time.time(),
            "guild": str(guild_id or 0),
        }
        self._push_log("loan_log", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "action": "take", "amount": amt, "rate": rate,
            "debt": debt, "guild": str(guild_id or 0),
        })
        self.save()
        self.refresh_people()
        return {"amount": amt, "rate": rate, "debt": debt,
                "cash": num(acc["cash"]), "limit": limit,
                "gov": self.treasury_balance()}

    def repay_loan(self, uid, amount=None, guild_id=0):
        uid = str(uid)
        loan = self.loan_info(uid)
        if not loan:
            raise WalletError("У тебя нет активного кредита.")
        acc = self.get_account(uid)
        available = num(acc["cash"]) + num(acc["bank"])
        debt = loan["debt"]
        pay = debt if amount is None else round(num(amount))
        if pay <= 0:
            raise ValueError("Сумма платежа должна быть больше нуля.")
        pay = min(pay, debt)
        if available < pay:
            raise InsufficientFunds(available)
        take_cash = min(num(acc["cash"]), pay)
        acc["cash"] = num(acc["cash"]) - take_cash
        acc["bank"] = num(acc["bank"]) - (pay - take_cash)
        self._credit_gov(pay)
        raw = self._loan_state()[uid]
        raw["debt"] = max(0.0, debt - pay)
        raw["paid"] = num(raw.get("paid")) + pay
        closed = raw["debt"] <= 0
        if closed:
            self._loan_state().pop(uid, None)
        self._push_log("loan_log", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "action": "repay", "amount": pay,
            "left": 0 if closed else raw["debt"],
            "guild": str(guild_id or 0),
        })
        self.save()
        self.refresh_people()
        return {"paid": pay, "left": 0 if closed else raw["debt"],
                "closed": closed, "cash": num(acc["cash"]),
                "bank": num(acc["bank"]), "available": available}

    def _deposit_state(self):
        deposits = self.d.get("deposits")
        if not isinstance(deposits, dict):
            deposits = {}
            self.d["deposits"] = deposits
        return deposits

    def _deposit_accrue(self, raw):
        """Начисляет проценты за полные сутки из госбюджета.

        Дробная часть процентов копится в ``carry``, а ``last`` сдвигается
        на все прошедшие полные сутки даже при нулевой выплате. Если казна
        покрыла сумму лишь частично, непокрытый остаток не переносится,
        чтобы не создавать обязательств перед вкладчиком.
        """
        now = time.time()
        last = num(raw.get("last")) or now
        days = int((now - last) // 86400)
        if days <= 0:
            return 0, 0
        rate = num(raw.get("rate"))
        amount = num(raw.get("amount"))
        carry = num(raw.get("carry"))
        total = carry + amount * rate / 100 * days
        interest = int(math.floor(total + 1e-9))
        paid = 0
        if interest > 0:
            paid = self._spend_gov(
                interest, "spent_deposit_interest", "проценты по вкладу",
                uid=raw.get("uid"), guild_id=raw.get("guild"),
                allow_partial=True)
            if paid > 0:
                raw["amount"] = amount + paid
                raw["interest"] = num(raw.get("interest")) + paid
                self._push_log("deposit_log", {
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "uid": str(raw.get("uid") or ""), "action": "interest",
                    "amount": paid, "days": days,
                })
            carry = (total - paid) if paid == interest else 0.0
        else:
            carry = max(0.0, total)
        raw["carry"] = carry
        raw["last"] = last + days * 86400
        return paid, days

    def deposit_info(self, uid):
        raw = self._deposit_state().get(str(uid))
        if not isinstance(raw, dict):
            return None
        interest, days = self._deposit_accrue(raw)
        if days:
            self.save()
        if interest:
            self.refresh_people()
        return {"amount": num(raw.get("amount")),
                "rate": num(raw.get("rate")),
                "interest": num(raw.get("interest")),
                "opened": num(raw.get("opened")),
                "daily": round(num(raw.get("amount")) * num(raw.get("rate")) / 100)}

    def _deposit_take(self, acc, amount):
        cash = num(acc["cash"])
        bank = num(acc["bank"])
        if cash + bank < amount:
            raise InsufficientFunds(cash + bank)
        take_cash = min(cash, amount)
        acc["cash"] = cash - take_cash
        acc["bank"] = bank - (amount - take_cash)
        return take_cash, amount - take_cash

    def open_deposit(self, uid, amount, guild_id=0):
        uid = str(uid)
        if self.deposit_info(uid):
            raise WalletError("Вклад уже открыт — пополни его или закрой.")
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма вклада должна быть больше нуля.")
        limit = round(num(self.setting(guild_id, "вклад.максимум")))
        if amt > limit:
            raise WalletError(f"Максимальный вклад — {fmt(limit)}.")
        acc = self.get_account(uid)
        take_cash, take_bank = self._deposit_take(acc, amt)
        rate = num(self.setting(guild_id, "вклад.ставка"))
        now = time.time()
        self._deposit_state()[uid] = {
            "uid": uid, "amount": amt, "rate": rate, "interest": 0,
            "opened": now, "last": now, "guild": str(guild_id or 0),
        }
        self._push_log("deposit_log", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "action": "open", "amount": amt, "rate": rate,
            "guild": str(guild_id or 0),
        })
        self.save()
        self.refresh_people()
        return {"amount": amt, "rate": rate, "cash": take_cash,
                "bank": take_bank, "cash_left": num(acc["cash"]),
                "bank_left": num(acc["bank"]),
                "daily": round(amt * rate / 100)}

    def topup_deposit(self, uid, amount, guild_id=0):
        uid = str(uid)
        raw = self._deposit_state().get(uid)
        if not isinstance(raw, dict):
            raise WalletError("Вклад не открыт. Сначала: `!вклад открыть <сумма>`.")
        amt = round(num(amount))
        if amt <= 0:
            raise ValueError("Сумма пополнения должна быть больше нуля.")
        limit = round(num(self.setting(guild_id, "вклад.максимум")))
        if num(raw.get("amount")) + amt > limit:
            raise WalletError(f"Максимальный вклад — {fmt(limit)}.")
        acc = self.get_account(uid)
        available = num(acc["cash"]) + num(acc["bank"])
        if available < amt:
            raise InsufficientFunds(available)
        paid, days = self._deposit_accrue(raw)
        if num(raw.get("amount")) + amt > limit:
            if days:
                self.save()
                if paid:
                    self.refresh_people()
            raise WalletError(
                f"Максимальный вклад — {fmt(limit)}. "
                "Проценты за прошедшие сутки начислены.")
        take_cash, take_bank = self._deposit_take(acc, amt)
        raw["amount"] = num(raw.get("amount")) + amt
        self._push_log("deposit_log", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "action": "topup", "amount": amt,
            "guild": str(guild_id or 0),
        })
        self.save()
        self.refresh_people()
        return {"amount": amt, "total": num(raw.get("amount")),
                "cash": take_cash, "bank": take_bank,
                "cash_left": num(acc["cash"]),
                "bank_left": num(acc["bank"]),
                "daily": round(num(raw.get("amount")) * num(raw.get("rate")) / 100)}

    def close_deposit(self, uid):
        uid = str(uid)
        raw = self._deposit_state().get(uid)
        if not isinstance(raw, dict):
            raise WalletError("Вклад не открыт.")
        self._deposit_accrue(raw)
        amount = round(num(raw.get("amount")))
        interest = num(raw.get("interest"))
        acc = self.get_account(uid)
        acc["cash"] = num(acc["cash"]) + amount
        self._deposit_state().pop(uid, None)
        self._push_log("deposit_log", {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "uid": uid, "action": "close", "amount": amount,
            "interest": interest,
        })
        self.save()
        self.refresh_people()
        return {"amount": amount, "interest": interest,
                "cash": num(acc["cash"])}

    # ---------- рейтинги ----------
    def _wealth_rows(self):
        ids = {str(k) for k in self.d.get("accounts", {})}
        for row in self.d.get("rich", []):
            if isinstance(row, dict) and row.get("id") is not None:
                ids.add(str(row["id"]))
        rows = []
        for uid in ids:
            acc = self.get_account(uid)
            cash = num(acc["cash"])
            bank = num(acc["bank"])
            rows.append({"uid": uid, "cash": cash, "bank": bank,
                         "reserve": num(acc["reserve"]), "total": cash + bank})
        rows.sort(key=lambda row: row["total"], reverse=True)
        return rows

    def top_wealth(self, limit=10, by="total"):
        rows = self._wealth_rows()
        key = "cash" if by == "cash" else "total"
        rows.sort(key=lambda row: row[key], reverse=True)
        return rows[:max(1, int(limit))]

    def top_companies(self, limit=5):
        rows = []
        for raw in self.d.get("companies", []):
            if not isinstance(raw, dict):
                continue
            total = num(raw.get("total", raw.get("shares")))
            price = num(raw.get("price"))
            rows.append({"key": str(raw.get("key") or ""),
                         "name": str(raw.get("name") or raw.get("key") or ""),
                         "owner": str(raw.get("owner") or ""),
                         "capital": num(raw.get("capital")),
                         "value": price * total})
        rows.sort(key=lambda row: row["value"], reverse=True)
        return rows[:max(1, int(limit))]

    def top_parties(self, guild_id, limit=5):
        rows = []
        for party in self.party_list(guild_id):
            rows.append({"id": str(party.get("id") or ""),
                         "name": str(party.get("name") or ""),
                         "owner": str(party.get("owner") or ""),
                         "members": len(party.get("members", []))})
        rows.sort(key=lambda row: row["members"], reverse=True)
        return rows[:max(1, int(limit))]

    def _escrow_total(self) -> float:
        """Деньги в лотерейном фонде и удержанные ставки аукциона."""
        total = 0.0
        lottery = self.d.get("lottery")
        if isinstance(lottery, dict):
            guilds = lottery.get("guilds")
            if isinstance(guilds, dict):
                for state in guilds.values():
                    if isinstance(state, dict):
                        total += max(0.0, num(state.get("pot")))
        auction = self.d.get("auction")
        if isinstance(auction, dict):
            guilds = auction.get("guilds")
            if isinstance(guilds, dict):
                for state in guilds.values():
                    if not isinstance(state, dict):
                        continue
                    lots = state.get("lots")
                    if not isinstance(lots, dict):
                        continue
                    for lot in lots.values():
                        if isinstance(lot, dict):
                            total += max(0.0, num(lot.get("held")))
        return total

    # ---------- расчёт ----------
    def metrics(self, guild_id=None):
        c = {k: num(self.d["cfg"].get(k), v) for k, v in CFG.items()}
        if guild_id is not None:
            c["tax"] = num(self.setting(guild_id, "налог.ставка"))
        co = {k: num(self.d["co"].get(k), v) for k, v in CO.items()}
        p = {k: num(self.d["ppl"].get(k), v) for k, v in PPL.items()}
        pop = int(num(self.d.get("pop")))
        cash, bank, reserve = p["cash"], p["bank"], p["reserve"]
        deposits = 0.0
        raw_deposits = self.d.get("deposits", {})
        if isinstance(raw_deposits, dict):
            for raw in raw_deposits.values():
                if isinstance(raw, dict):
                    deposits += num(raw.get("amount"))
        bank_total = bank + deposits
        priv = cash + bank_total
        if priv == 0 and reserve == 0 and p["rich_tot"] > 0:
            cash = priv = p["rich_tot"]
        sec = c["sec_h"] + c["sec_e"] + c["sec_i"] + c["sec_ind"] + c["sec_c"] + c["sec_soc"]
        budget_total = self.budget_total()
        # Деньги, удерживаемые ботом в лотерейном фонде и на аукционе,
        # всё ещё находятся в денежной массе.
        escrow = self._escrow_total()
        M0 = cash + c["gov"] + budget_total + escrow
        M1 = M0 + bank_total
        M2 = M1 + co["capital"] + sec + reserve
        circ = max(0.0, M2 - reserve)
        if c["base_m"] <= 0 and M2 > 0:
            # Первый расчёт фиксирует базу: любая последующая эмиссия
            # (казна, статьи или ЦБ) уже меняет инфляцию.
            c["base_m"] = round(M2, 2)
            self.d["cfg"]["base_m"] = c["base_m"]
            self.save()
        infl = (M2 - c["base_m"]) / c["base_m"] * 100 if c["base_m"] > 0 else 0.0
        gdp = sec + co["capital"] * 0.25 + priv * 0.1
        defl_factor = 1 + infl / 100
        if not math.isfinite(defl_factor) or defl_factor <= 0:
            defl_factor = 1.0
        gdp_real = gdp / defl_factor
        defl = gdp / gdp_real * 100 if gdp_real > 0 else 100.0
        gdp_pc = gdp / pop if pop > 0 else 0.0
        avg_price = co["price_sum"] / co["price_cnt"] if co["price_cnt"] > 0 else 0.0
        basket = 10000 + avg_price * 2
        ppp = basket / 1000
        gdp_ppp = gdp / ppp if ppp > 0 else 0.0
        ppp_dev = (ppp - c["usd"]) / c["usd"] * 100 if c["usd"] > 0 else 0.0
        real_ex = c["usd"] * defl_factor
        real_rate = c["cb"] - infl
        veloc = gdp / M2 if M2 > 0 else 0.0
        gov_sh = c["gov"] / M2 * 100 if M2 > 0 else 0.0
        priv_sh = priv / M2 * 100 if M2 > 0 else 0.0
        circ_sh = circ / M2 * 100 if M2 > 0 else 0.0
        avg_w = priv / pop if pop > 0 else 0.0
        mx_sh = p["rich_max"] / priv * 100 if priv > 0 else 0.0
        bank_pc = p["bind"] / pop * 100 if pop > 0 else 0.0
        scale = RP_POP / pop if pop > 0 else 0.0
        if int(c["sync"]) == 1:
            rp_gdp, rp_m2 = gdp * scale, M2 * scale
            rp_priv, rp_gov, rp_spend = priv * scale, c["gov"] * scale, sec * scale
        else:
            rp_gdp, rp_m2 = c["rp_gdp"], c["rp_m2"]
            rp_priv, rp_gov, rp_spend = c["rp_priv"], c["rp_gov"], c["rp_spend"]
        rp_gdp_real = rp_gdp / defl_factor
        rp_tax = rp_priv * c["tax"] / 100
        rp_bal = rp_tax - rp_spend
        rp_def, rp_sur = max(0.0, -rp_bal), max(0.0, rp_bal)
        rp_def_gdp = rp_def / rp_gdp * 100 if rp_gdp > 0 else 0.0
        rp_vel = rp_gdp / rp_m2 if rp_m2 > 0 else 0.0
        rp_m2_pc = rp_m2 / RP_POP
        tax_pot = priv * c["tax"] / 100
        spend = sec
        balance = tax_pot - spend
        deficit, surplus = max(0.0, -balance), max(0.0, balance)
        spend_gdp = spend / gdp * 100 if gdp > 0 else 0.0
        tax_gdp = tax_pot / gdp * 100 if gdp > 0 else 0.0
        def_gdp = deficit / gdp * 100 if gdp > 0 else 0.0
        ai = abs(infl)
        cp = co["active"] / co["total_all"] * 20 if co["total_all"] > 0 else 0.0
        dp = deficit / (gdp + 1) * 10 if deficit > 0 else 0.0
        esi = clamp(40 - ai * 0.5 + veloc * 30 + bank_pc * 0.3 + cp - dp)
        cri = clamp(esi * 0.7 + gov_sh * 0.3)
        max_cr = (c["gov"] + tax_pot + gdp * 0.2) * cri / 100
        rp_child = RP_POP * 0.21
        rp_mid = RP_POP * 0.18
        rp_old = RP_POP - RP_WORK - rp_child - rp_mid
        rp_wf = RP_WORK + rp_mid
        rp_dep_r = (rp_child + rp_old) / rp_wf * 100 if rp_wf > 0 else 0.0
        avg_salary = gdp / pop if pop > 0 else 0.0
        avg_salary_usd = avg_salary / c["usd"] if c["usd"] > 0 else 0.0
        avg_salary_real = avg_salary / defl_factor
        rp_salary = rp_gdp / rp_wf if rp_wf > 0 else 0.0
        rp_salary_usd = rp_salary / c["usd"] if c["usd"] > 0 else 0.0
        rp_salary_real = rp_salary / defl_factor
        money_pc = M2 / pop if pop > 0 else 0.0
        rp_money_pc = rp_m2 / RP_POP if RP_POP > 0 else 0.0
        emission = self.emission_summary()
        work_min, work_max = self.work_range(guild_id)
        work_cfgs = self.work_role_configs(guild_id)
        work_role_ids = list(work_cfgs)
        work_roles_on = self.work_roles_configured(guild_id)
        m = dict(c)
        m.pop("rp_m2", None)
        m.update(co)
        m.update(p)
        m.update({
            "pop": pop, "priv": priv, "sec_tot": sec, "money": M2,
            "money_pc": money_pc, "circ": circ, "infl": infl, "gdp": gdp,
            "gdp_real": gdp_real, "defl": defl, "gdp_pc": gdp_pc,
            "deposits": deposits, "budget_total": budget_total,
            "em_cash": emission["cash"], "em_bank": emission["bank"],
            "em_total": emission["total"],
            "work_min": work_min, "work_max": work_max,
            "work_roles": work_role_ids, "work_roles_on": work_roles_on,
            "work_role_cfgs": work_cfgs,
            "avg_price": avg_price, "basket": basket, "ppp": ppp,
            "gdp_ppp": gdp_ppp, "ppp_dev": ppp_dev, "real_ex": real_ex,
            "real_rate": real_rate, "veloc": veloc, "gov_sh": gov_sh,
            "priv_sh": priv_sh, "circ_sh": circ_sh, "avg_w": avg_w, "mx_sh": mx_sh,
            "bank_pc": bank_pc, "scale": scale, "rp_gdp": rp_gdp,
            "rp_money": rp_m2, "rp_money_pc": rp_money_pc,
            "rp_priv": rp_priv, "rp_gov": rp_gov, "rp_spend": rp_spend,
            "rp_gdp_real": rp_gdp_real, "rp_tax": rp_tax, "rp_bal": rp_bal,
            "rp_def": rp_def, "rp_sur": rp_sur, "rp_def_gdp": rp_def_gdp,
            "rp_vel": rp_vel, "tax_pot": tax_pot,
            "spend": spend, "balance": balance, "deficit": deficit,
            "surplus": surplus, "spend_gdp": spend_gdp, "tax_gdp": tax_gdp,
            "def_gdp": def_gdp, "esi": esi, "cri": cri, "max_cr": max_cr,
            "rp_child": rp_child, "rp_old": rp_old, "rp_wf": rp_wf,
            "rp_dep_r": rp_dep_r, "avg_salary": avg_salary,
            "avg_salary_usd": avg_salary_usd, "avg_salary_real": avg_salary_real,
            "rp_salary": rp_salary, "rp_salary_usd": rp_salary_usd,
            "rp_salary_real": rp_salary_real,
            "sync_txt": f"авто ×{n1(scale)}" if int(c["sync"]) == 1 else "снапшот",
            "infl_em": "🔴" if infl > 15 else ("🟡" if infl > 5 else "🟢"),
        })
        return m

    # ---------- ответы ----------
    def msg(self, title, desc, color="3498db", footer="", buttons=None):
        return {"title": title, "description": desc, "color": color,
                "footer": footer, "buttons": buttons or []}

    def render(self, page=0, guild_id=None, role_ids=None):
        """Единый дашборд из семи блоков. Параметр page оставлен для совместимости."""
        m = self.metrics(guild_id)
        work_cfgs = m["work_role_cfgs"]
        pays = [cfg["amount"] for cfg in work_cfgs.values() if cfg["amount"] > 0]
        if pays:
            role_line = f"Роли `!зп`: **{len(pays)}**"
            role_line += (f" · оклад **{fmt(pays[0])}**" if min(pays) == max(pays)
                          else f" · оклады **{n0(min(pays))}–{fmt(max(pays))}**")
            if role_ids is not None:
                best_id, best = self.best_work_role(guild_id, role_ids)
                access = "✅ есть" if best else "⛔ нет"
                role_line += f" · твой доступ: **{access}**"
                if best:
                    role_line += (f" · <@&{best_id}>: "
                                  f"**{fmt(best['amount'])}**")
        else:
            role_line = "Оклады `!зп` не настроены"
        articles = self.articles()
        budget_lines = []
        for art in articles[:12]:
            budget_lines.append(
                f"{art['title']}: остаток **{fmt(art['balance'])}** · "
                f"расход **{fmt(art['spent'])}**")
        if len(articles) > 12:
            budget_lines.append(
                f"… ещё статей: **{len(articles) - 12}** · `!цб статья`")
        balance_word = "дефицит" if m["deficit"] > 0 else "профицит"
        balance_value = m["deficit"] if m["deficit"] > 0 else m["surplus"]
        salary_rate = (f"{n0(m['work_min'])} в.р."
                       if m["work_min"] == m["work_max"]
                       else f"{n0(m['work_min'])}–{n0(m['work_max'])} в.р.")
        desc = "\n\n".join([
            "**1. 💵 Курс и инфляция**\n"
            f"Курс USD: **{n1(m['usd'])}** · реальный: **{n1(m['real_ex'])}**\n"
            f"Инфляция: **{n2(m['infl'])}%** {m['infl_em']} · "
            f"корзина: **{fmt(m['basket'])}**\n"
            f"ППС: **{n2(m['ppp'])}** · отклонение: **{n2(m['ppp_dev'])}%**",

            "**2. 🏭 ВВП и ППС**\n"
            f"Номинальный: **{fmt(m['gdp'])}** · реальный: **{fmt(m['gdp_real'])}**\n"
            f"На душу: **{fmt(m['gdp_pc'])}** · "
            f"ППС: **{n0(m['gdp_ppp'])} USD**\n"
            f"Скорость денег: **{n2(m['veloc'])}** · "
            f"РП ВВП: **{fmt(m['rp_gdp'])}**",

            "**3. 💼 Реальная средняя зарплата**\n"
            f"Средняя: **{fmt(m['avg_salary'])}** · "
            f"реальная: **{fmt(m['avg_salary_real'])}**\n"
            f"В USD: **${n2(m['avg_salary_usd'])}** · "
            f"РП: **{fmt(m['rp_salary'])}**\n"
            f"Ставка `!работа`: **{salary_rate}**\n"
            f"{role_line}",

            "**4. 🏦 Эмиссия наличных и безналичных**\n"
            f"Наличные: **{fmt_signed(m['em_cash'])}** · "
            f"безнал: **{fmt_signed(m['em_bank'])}**\n"
            f"Всего выпущено: **{fmt_signed(m['em_total'])}** "
            "(казна сюда не входит)\n"
            f"Денежная масса: **{fmt(m['money'])}** · "
            f"в обороте: **{fmt(m['circ'])}**\n"
            f"Казна-бюджет: **{fmt(m['gov'])}** · "
            f"статьи: **{fmt(m['budget_total'])}**\n"
            "`!цб эмиссия наличные +N` · `!цб эмиссия безнал +N` · "
            "`!цб эмиссия`",

            "**5. 📈 Средняя цена акции**\n"
            f"Средняя акция: **{fmt(m['avg_price'])}**\n"
            f"Капитализация: **{fmt(m['mcap'])}** · "
            f"капитал: **{fmt(m['capital'])}**\n"
            f"Активных компаний: **{n0(m['active'])}/{n0(m['total_all'])}** · "
            f"банков: **{n0(m['banks'])}**",

            "**6. 🏛 Налог, индексы и ставка ЦБ**\n"
            f"Налог: **{n0(m['tax'])}%** · потенциал: **{fmt(m['tax_pot'])}**\n"
            f"Ставка ЦБ: **{n0(m['cb'])}%** · "
            f"реальная: **{n2(m['real_rate'])}%**\n"
            f"Индекс экономики: **{n1(m['esi'])}/100** · "
            f"кредитный: **{n1(m['cri'])}/100**\n"
            f"Макс. кредит: **{fmt(m['max_cr'])}** · "
            f"{balance_word}: **{fmt(balance_value)}**",

            "**7. 📊 Статьи бюджета**\n"
            f"Казна: **{fmt(m['gov'])}** · "
            f"в статьях: **{fmt(m['budget_total'])}**\n"
            + "\n".join(budget_lines) + "\n"
            f"Налоги: **{fmt(m['tax_pot'])}** · "
            f"расходы: **{fmt(m['spend'])}** · "
            f"баланс: **{fmt(m['balance'])}**\n"
            "`!цб статья` · `!цб казна` · `!цб эмиссия`",
        ])
        return self.msg("🏛 Госбюджет · сводка", desc, "3498db",
                        "Одна страница · обновить: `!цб` · налог и ставки — `!цб рп`")

    def emission_card(self, guild_id=None):
        m = self.metrics(guild_id)
        s = self.emission_summary()
        lines = [
            "**Выпущено Центробанком**",
            f"Наличные: **{fmt_signed(s['cash'])}**",
            f"Безнал: **{fmt_signed(s['bank'])}**",
            f"Всего: **{fmt_signed(s['total'])}**",
            "",
            f"Денежная масса: **{fmt(m['money'])}**",
            f"Инфляция: **{n2(m['infl'])}%** {m['infl_em']}",
            "",
            f"Казна-бюджет: **{fmt(m['gov'])}** · "
            f"статьи: **{fmt(m['budget_total'])}**",
            "",
            "Выпуск наличных: `!цб эмиссия наличные +100000`",
            "Выпуск безнала: `!цб эмиссия безнал +100000`",
            "Изъятие: `!цб эмиссия наличные -50000`",
        ]
        history = [e for e in self.emission_history(8)
                   if e.get("kind") in ("cash", "bank")]
        if history:
            lines += ["", "**Последние операции**"]
            for entry in reversed(history[-5:]):
                amount = num(entry.get("amount"))
                kind = "нал" if entry.get("kind") == "cash" else "безнал"
                when = str(entry.get("ts", ""))[5:16].replace("T", " ")
                lines.append(f"{fmt_signed(amount)} · {kind} · {when}")
        return self.msg("🏦 Эмиссия", "\n".join(lines), "2ecc71")

    def budget_card(self, guild_id=None):
        m = self.metrics(guild_id)
        lines = [
            f"Свободно в казне: **{fmt(m['gov'])}**",
            f"В статьях: **{fmt(m['budget_total'])}**",
            "",
        ]
        articles = self.articles()
        for art in articles[:20]:
            lines.append(
                f"**{art['title']}** — остаток **{fmt(art['balance'])}** · "
                f"расход **{fmt(art['spent'])}**")
        if len(articles) > 20:
            lines.append(f"… ещё статей: **{len(articles) - 20}**")
        lines += [
            "",
            "Выделить из казны: `!цб статья выделить зарплаты 50000`",
            "Вернуть в казну: `!цб статья снять зарплаты 10000`",
            "Опустошить статью: `!цб статья обнулить зарплаты [@кому]`",
            "Отчёт о тратах: `!цб статья отчёт [статья] [N]`",
            "Чеки: `!цб чеки` · `!цб чек <номер> [@кому]`",
            "Создать свою: `!цб статья добавить ремонт`",
            "Удалить свою: `!цб статья удалить ремонт`",
        ]
        history = self.budget_history(6)
        if history:
            labels = {"allocate": "выделено", "withdraw": "возврат",
                      "spend": "расход", "create": "создана",
                      "delete": "удалена"}
            lines += ["", "**Движение денег**"]
            for entry in reversed(history):
                art = self.article(entry.get("article"))
                title = art["title"] if art else str(entry.get("article"))
                action = labels.get(str(entry.get("action")), entry.get("action"))
                when = str(entry.get("ts", ""))[5:16].replace("T", " ")
                lines.append(
                    f"{action} · {title} · **{fmt_signed(entry.get('amount'))}** "
                    f"· {when}")
        return self.msg("📊 Статьи бюджета", "\n".join(lines), "c0392b")

    def treasury_card(self):
        gov = num(self.d["cfg"].get("gov"))
        total = self.budget_total()
        lines = [
            f"Свободно в казне: **{fmt(gov)}**",
            f"В статьях бюджета: **{fmt(total)}**",
            f"Всего доступно: **{fmt(gov + total)}**",
            "",
            f"Выплачено: зарплаты **{fmt(self.spending_summary()['jobs'])}** · "
            f"бонусы **{fmt(self.spending_summary()['bonuses'])}**",
            f"кредиты **{fmt(self.spending_summary()['loans'])}** · "
            f"проценты **{fmt(self.spending_summary()['deposit_interest'])}** · "
            f"выдачи **{fmt(self.spending_summary()['grants'])}**",
            "",
            "Пополнить казну: `!цб казна +100000`",
            "Изъять из казны: `!цб казна -50000`",
            "Выделить статью: `!цб статья выделить зарплаты 50000`",
            "Эмиссия ЦБ: `!цб эмиссия` — это отдельный учёт, не казна",
        ]
        return self.msg("💰 Казна", "\n".join(lines), "2ecc71")

    # ---------- роутер ----------
    def handle(self, text="", component_id=None, admin=None, guild_id=None,
               role_ids=None):
        args = text.split()
        if args and args[0].startswith("!"):
            args = args[1:]
        a1 = args[0].lower() if args else ""
        a2 = args[1].lower() if len(args) > 1 else ""
        a3 = args[2] if len(args) > 2 else ""

        if a1 == "ко":
            co = self.refresh_companies()
            return self.msg("🏦 Компании обновлены",
                f"Всего {n0(co['total'])} · актив {n0(co['active'])} · "
                f"заморожено {n0(co['frozen'])} · торги {n0(co['auction'])}\n"
                f"Банков {n0(co['banks'])} · владельцев {n0(co['comp_owners'])}\n"
                f"Капитал {fmt(co['capital'])} · кап. рынка {fmt(co['mcap'])}",
                "9b59b6")
        if a1 in ("люди", "л"):
            p = self.refresh_people()
            return self.msg("👥 Люди обновлены",
                f"Топ-{n0(p['rich_cnt'])}: сумма {fmt(p['rich_tot'])} · "
                f"макс {fmt(p['rich_max'])}\n"
                f"Нал {fmt(p['cash'])} · банк {fmt(p['bank'])} · арест {fmt(p['reserve'])}\n"
                f"CIT {n0(p['cit'])} · FOR {n0(p['foreign'])} · счёт {n0(p['bind'])} · "
                f"привязка {n0(p['bind_req'])}\n"
                f"Владелец {n0(p['role_owner'])} · заём {n0(p['borrow'])}",
                "3498db")
        if a1 == "рп":
            try:
                attr, val = self.set_rp(a2, a3)
            except KeyError:
                return self.msg("!цб рп", "`!цб рп <ключ> <значение>`\n"
                    "ключи: `gov tax cb usd base sync gdp money priv rgov spend co sec1…sec6`", "e74c3c")
            except ValueError as e:
                return self.msg("!цб рп", str(e), "e74c3c")
            return self.msg("Записано", f"`{a2}` ({attr}) → **{n0(val)}**", "2ecc71")
        if a1 in ("казна", "treasury"):
            tokens = args[1:]
            if not tokens:
                return self.treasury_card()
            first = tokens[0].lower()
            sign = 1
            if first in ("добавить", "пополнить", "закинуть", "add", "+", "emit"):
                if len(tokens) < 2:
                    return self.msg("💰 Казна", "Укажи сумму: `!цб казна +100000`.", "e74c3c")
                raw = " ".join(tokens[1:])
            elif first in ("убрать", "изъять", "снять", "remove", "withdraw", "-"):
                if len(tokens) < 2:
                    return self.msg("💰 Казна", "Укажи сумму: `!цб казна -50000`.", "e74c3c")
                raw = " ".join(tokens[1:])
                sign = -1
            else:
                raw = " ".join(tokens)
            amount = num(raw)
            if amount < 0:
                sign = -1
            if amount == 0:
                return self.msg("💰 Казна", "Сумма должна быть не равна нулю.", "e74c3c")
            change = round(abs(amount) * sign)
            if change == 0:
                return self.msg("💰 Казна", "Сумма должна быть не равна нулю.", "e74c3c")
            if change < 0 and self.treasury_balance() + change < 0:
                return self.msg(
                    "💰 Казна",
                    f"В казне только {fmt(self.treasury_balance())}.",
                    "e74c3c")
            self.metrics()
            try:
                rec = self.add_treasury(change, admin=admin,
                                        reason="казна", kind="treasury")
            except ValueError as e:
                return self.msg("💰 Казна", str(e), "e74c3c")
            if rec["amount"] > 0:
                title = "💰 Пополнение казны"
                desc = f"В казну добавлено **{fmt(rec['amount'])}**."
                color = "2ecc71"
            else:
                title = "🔥 Изъятие из казны"
                desc = f"Из казны убрано **{fmt(-rec['amount'])}**."
                color = "e74c3c"
            return self.msg(title, desc + f"\nКазна: **{fmt(rec['gov'])}**", color)
        if a1 in ("эмиссия", "emission"):
            tokens = args[1:]
            if not tokens:
                return self.emission_card(guild_id)
            first = tokens[0].lower()
            kinds = {
                "наличные": "cash", "нал": "cash", "наличка": "cash",
                "cash": "cash", "безнал": "bank", "безналичные": "bank",
                "счет": "bank", "счёт": "bank", "bank": "bank",
            }
            kind = kinds.get(first)
            if kind:
                if len(tokens) < 2:
                    return self.msg("🏦 Эмиссия",
                                    "Укажи сумму со знаком: `+100000` или `-50000`.",
                                    "e74c3c")
                raw = " ".join(tokens[1:])
            else:
                kind, raw = "cash", " ".join(tokens)
            amount = num(raw)
            if amount == 0:
                return self.msg("🏦 Эмиссия", "Сумма должна быть не равна нулю.",
                                "e74c3c")
            try:
                rec = self.emit_money(kind, amount, admin=admin)
            except (ValueError, TreasuryError) as e:
                return self.msg("🏦 Эмиссия", str(e), "e74c3c")
            word = "наличных" if kind == "cash" else "безналичных"
            if rec["amount"] > 0:
                title, color = f"🏦 Эмиссия {word}", "2ecc71"
                desc = f"Выпущено **{fmt(rec['amount'])}** {word}."
            else:
                title, color = f"🔥 Изъятие {word}", "e74c3c"
                desc = f"Изъято **{fmt(-rec['amount'])}** {word}."
            desc += (f"\nНаличные: **{fmt_signed(rec['cash'])}** · "
                     f"безнал: **{fmt_signed(rec['bank'])}**\n"
                     f"Всего выпущено: **{fmt_signed(rec['total'])}**\n"
                     f"Денежная масса: **{fmt(rec['money'])}** · "
                     f"инфляция: **{n2(rec['infl'])}%**\n"
                     f"Казна-бюджет: **{fmt(rec['gov'])}**")
            return self.msg(title, desc, color)
        if a1 in ("чек", "чеки", "receipt", "receipts"):
            tokens = list(args[1:])
            if not tokens or a1 in ("чеки", "receipts"):
                tail = tokens
                if tail and tail[0].lower() in ("список", "list"):
                    tail = tail[1:]
                limit = 10
                if tail and tail[-1].isdigit():
                    limit = max(1, min(50, int(tail[-1])))
                return self.receipts_card(limit)
            action = tokens[0].lower()
            if action in ("список", "list"):
                limit = 10
                tail = tokens[1:]
                if tail and tail[-1].isdigit():
                    limit = max(1, min(50, int(tail[-1])))
                return self.receipts_card(limit)
            try:
                if action in ("выдать", "дать", "передать", "give", "assign"):
                    rest, uid = _split_mentions(tokens[1:])
                    if not uid and len(rest) >= 2 and rest[1].isdigit():
                        uid, rest = rest[1], [rest[0]]
                    if not rest or not uid:
                        return self.msg(
                            "🧾 Чек",
                            "`!цб чек <номер> @человек` — передать чек.\n"
                            "`!цб чеки` — последние чеки.",
                            "e74c3c")
                    receipt = self.give_receipt(
                        rest[0], uid, admin=admin, guild_id=guild_id)
                    return self._receipt_given_msg(receipt)
                rest, uid = _split_mentions(tokens)
                if uid:
                    if not rest:
                        return self.msg(
                            "🧾 Чек",
                            "Укажи номер: `!цб чек <номер> @человек`.",
                            "e74c3c")
                    receipt = self.give_receipt(
                        rest[0], uid, admin=admin, guild_id=guild_id)
                    return self._receipt_given_msg(receipt)
                receipt = self.receipt(tokens[0])
                if not receipt:
                    return self.msg("🧾 Чек",
                                    "Чек с таким номером не найден.",
                                    "e74c3c")
                return self.receipt_card(receipt)
            except BudgetError as e:
                return self.msg("🧾 Чек", str(e), "e74c3c")
        if a1 in ("отчёт", "отчет", "report", "траты"):
            name, limit = self._parse_report_args(args[1:])
            try:
                return self.article_report(name, limit)
            except (BudgetError, ValueError) as e:
                return self.msg("📊 Отчёт о тратах", str(e), "e74c3c")
        if a1 in ("статья", "статьи", "article", "articles", "бюджет"):
            tokens = args[1:]
            if not tokens:
                return self.budget_card(guild_id)
            action = tokens[0].lower()
            rest = tokens[1:]
            try:
                if action in ("добавить", "создать", "add"):
                    art = self.create_article(" ".join(rest), admin=admin,
                                              guild_id=guild_id)
                    return self.msg("📊 Статья создана",
                                    f"**{art['title']}** · "
                                    "выделить: `!цб статья выделить "
                                    f"{art['title']} <сумма>`", "2ecc71")
                if action in ("выделить", "пополнить", "allocate"):
                    found = self._article_amount(rest, need_tail=True)
                    if not found:
                        for index in range(len(rest) - 1, 0, -1):
                            span = self._amount_span(rest, index)
                            if span and span[1] == len(rest):
                                found = (index, span[0], span[1])
                                break
                    if not found:
                        return self.msg("📊 Статья",
                                        "`!цб статья выделить <название> <сумма>`",
                                        "e74c3c")
                    index, amount, _ = found
                    rec = self.allocate_article(
                        " ".join(rest[:index]), amount, admin=admin,
                        guild_id=guild_id)
                    return self.msg("📊 Средства выделены",
                                    f"**{rec['article']['title']}** → "
                                    f"**{fmt(rec['amount'])}**\n"
                                    f"Казна: **{fmt(rec['gov'])}** · "
                                    f"в статьях: **{fmt(rec['budget'])}**",
                                    "2ecc71")
                if action in ("отчёт", "отчет", "report", "траты", "история"):
                    name, limit = self._parse_report_args(rest)
                    return self.article_report(name, limit)
                if action in ("снять", "вернуть", "withdraw",
                              "опустошить", "обнулить", "очистить",
                              "empty", "zero", "clear"):
                    rest, recipient = _split_mentions(rest)
                    if not rest:
                        return self.msg("📊 Статья",
                                        "`!цб статья снять <название> [сумма|все]`\n"
                                        "`!цб статья обнулить <название>`",
                                        "e74c3c")
                    amount = None
                    name = rest
                    if action in ("снять", "вернуть", "withdraw"):
                        full_name = " ".join(rest)
                        if len(rest) >= 2 and self.article(full_name):
                            name = rest
                        elif (len(rest) >= 2
                              and rest[-1].casefold() in ("все", "всё", "all")):
                            name = rest[:-1]
                        else:
                            found = self._article_amount(rest, need_tail=True)
                            if not found:
                                for index in range(len(rest) - 1, 0, -1):
                                    span = self._amount_span(rest, index)
                                    if span and span[1] == len(rest):
                                        found = (index, span[0], span[1])
                                        break
                            if found:
                                index, amount, _ = found
                                name = rest[:index]
                    rec = self.withdraw_article(
                        " ".join(name), amount, admin=admin,
                        guild_id=guild_id, to=recipient or None)
                    title = ("📊 Статья обнулена"
                             if action in ("опустошить", "обнулить", "очистить",
                                           "empty", "zero", "clear")
                             else "📊 Средства возвращены")
                    desc = (f"**{rec['article']['title']}** → "
                            f"**{fmt(rec['amount'])}** в казну\n"
                            f"Остаток статьи: "
                            f"**{fmt(rec['article']['balance'])}**\n"
                            f"Казна: **{fmt(rec['gov'])}** · "
                            f"в статьях: **{fmt(rec['budget'])}**")
                    receipt = rec.get("receipt")
                    footer = ""
                    if receipt:
                        rid = str(receipt.get("id") or "0").zfill(6)
                        desc += f"\n🧾 Чек: **№ {rid}**"
                        if receipt.get("to"):
                            desc += f" · получатель <@{receipt['to']}>"
                        desc += (f"\nПосмотреть: `!цб чек {rid}` · "
                                 f"передать: `!цб чек {rid} @человек`")
                        footer = f"Чек № {rid} · !чек {rid}"
                    return self.msg(title, desc, "2ecc71", footer)
                if action in ("расход", "потратить", "spend"):
                    rest, recipient = _split_mentions(rest)
                    found = self._article_amount(rest)
                    if not found:
                        for index in range(1, len(rest)):
                            span = self._amount_span(rest, index)
                            if span:
                                found = (index, span[0], span[1])
                                break
                    if not found:
                        return self.msg(
                            "📊 Статья",
                            "`!цб статья расход <название> <сумма> "
                            "[@кому] [назначение]`",
                            "e74c3c")
                    index, value, end = found
                    name = " ".join(rest[:index])
                    purpose = " ".join(rest[end:]).strip() or "расход"
                    rec = self.spend_article(
                        name, value, purpose=purpose, admin=admin,
                        guild_id=guild_id, to=recipient or None)
                    desc = (f"**{rec['article']['title']}** → "
                            f"**{fmt(rec['amount'])}**\n"
                            f"Остаток: **{fmt(rec['article']['balance'])}**")
                    receipt = rec.get("receipt")
                    footer = ""
                    if receipt:
                        rid = str(receipt.get("id") or "0").zfill(6)
                        desc += f"\n🧾 Чек: **№ {rid}**"
                        footer = f"Чек № {rid} · !чек {rid}"
                    return self.msg("📊 Расход из статьи", desc,
                                    "e67e22", footer)
                if action in ("удалить", "delete"):
                    rec = self.delete_article(" ".join(rest), admin=admin,
                                              guild_id=guild_id)
                    extra = (f"\nВ казну возвращено: **{fmt(rec['returned'])}**"
                             if rec["returned"] else "")
                    return self.msg("📊 Статья удалена",
                                    f"**{rec['article'].get('title', '')}**{extra}",
                                    "e74c3c")
            except (BudgetError, ValueError) as e:
                return self.msg("📊 Статья", str(e), "e74c3c")
            return self.msg("📊 Статья",
                            "`!цб статья` — список\n"
                            "`!цб статья добавить <название>`\n"
                            "`!цб статья выделить <название> <сумма>`\n"
                            "`!цб статья снять <название> [сумма|все] [@кому]`\n"
                            "`!цб статья обнулить <название> [@кому]`\n"
                            "`!цб статья расход <название> <сумма> [@кому]`\n"
                            "`!цб статья отчёт [название] [N]`\n"
                            "`!цб статья удалить <название>`\n"
                            "`!цб чек <номер> [@кому]` · `!цб чеки`",
                            "e74c3c")
        if a1 == "миграция":
            n = self.migrate()
            return self.msg("Миграция", f"Перенесено полей: {n}.\n"
                            "Дальше: `!цб ко` и `!цб люди`.", "1abc9c")
        if a1 in ("население", "pop"):
            value = try_num(a2)
            if value is None or value <= 0 or value != int(value):
                return self.msg(
                    "Население",
                    "Укажи целое число больше нуля: `!цб население 1000000`.",
                    "e74c3c")
            self.d["pop"] = int(value)
            self.save()
            return self.msg("Население", f"Установлено: {n0(self.d['pop'])}", "3498db")
        return self.render(guild_id=guild_id, role_ids=role_ids)


def main():
    eco = Economy()
    if len(sys.argv) > 1:
        r = eco.handle("!цб " + " ".join(sys.argv[1:]))
        print(r["title"])
        print(r["description"])
        if r["footer"]:
            print(r["footer"])
        return
    print("Госбюджет. Команды: !цб, !цб ко, !цб люди, !цб рп key val, "
          "!цб казна +N|-N, !цб эмиссия наличные|безнал +N|-N, "
          "!цб статья, !цб миграция, !цб население N, exit")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line.lower() in ("exit", "quit", "выход"):
            break
        if not line:
            continue
        r = eco.handle(line)
        print(f"\n{r['title']}\n{r['description']}\n{r['footer']}\n")


if __name__ == "__main__":
    main()
