# -*- coding: utf-8 -*-
"""Государственная биржа: сессии, котировки, покупка и продажа акций.

Порт команды !биржа. Портфели хранятся в Economy.d["portfolios"],
сессия — в Economy.d["market"].
"""
from __future__ import annotations

import math
import time

from business import (EMOJI, MINCAP, BusinessError, canon, card_text, licensed,
                      norm_key, put, require, status_of)
from economy import Economy, fmt, n0, n1, num

PER_PAGE = 1800
START_INDEX = 1000.0


def now_ms() -> int:
    return int(time.time() * 1000)


def state(eco: Economy) -> dict:
    return eco.d.setdefault("market", {})


def is_open(eco: Economy) -> bool:
    return num(state(eco).get("open_until")) > now_ms()


def session_id(eco: Economy) -> str:
    return str(int(num(state(eco).get("open_until")))) if is_open(eco) else ""


def _rnd(x) -> int:
    return int(math.floor(x + 0.5))


def _ceil(x) -> int:
    return int(math.ceil(x))


def _floor(x) -> int:
    return int(math.floor(x))


def _msg(title, desc, color="3498db", footer="Государственная биржа", buttons=None):
    return {"title": title, "description": desc, "color": color,
            "footer": footer, "buttons": buttons or []}


def _fee(gross: float, pct: float) -> int:
    if pct <= 0:
        return 0
    return _ceil(gross * pct / 100)


def _fee_pct(eco: Economy, guild_id=None, fee_pct=None) -> float:
    if fee_pct is not None:
        return max(0.0, float(fee_pct))
    if guild_id is None:
        return 1.0
    return num(eco.setting(guild_id, "биржа.комиссия"))


def open_session(eco: Economy, days: int | None = None,
                 guild_id=None) -> tuple[int, float]:
    if days is None:
        days = (eco.setting(guild_id, "биржа.сессия")
                if guild_id is not None else 7)
    until = now_ms() + max(1, int(days)) * 86_400_000
    eco.d["market"] = {"open_until": until, "start_sum": 0.0, "start_index": START_INDEX}
    traded = [canon(c) for c in eco.d.get("companies", []) if canon(c)["total"] > 0]
    for c in traded:
        c["open_price"] = c["price"]
        c["open_session"] = str(until)
        put(eco, c)
    top = sorted(traded, key=lambda c: c["price"], reverse=True)[:5]
    start = sum(c["price"] for c in top)
    state(eco)["start_sum"] = start
    eco.save()
    return until, start


def stop_session(eco: Economy) -> None:
    eco.d["market"] = {"open_until": 0, "start_sum": 0.0, "start_index": START_INDEX}
    eco.save()


def index(eco: Economy) -> dict | None:
    if not is_open(eco):
        return None
    start = num(state(eco).get("start_sum"))
    traded = [canon(c) for c in eco.d.get("companies", []) if canon(c)["total"] > 0]
    cur = sum(c["price"] for c in sorted(traded, key=lambda c: c["price"], reverse=True)[:5])
    if start <= 0 or cur <= 0:
        return None
    return {"value": START_INDEX * cur / start, "change": (cur / start - 1) * 100}


def _session_line(eco: Economy) -> str:
    if not is_open(eco):
        return "🔒 Сессия закрыта. Админ: `!биржа старт`."
    left = max(0, int(num(state(eco).get("open_until")) - now_ms()) // 86_400_000)
    return f"📊 Сессия открыта · осталось {left} дн."


def _quote_card(eco: Economy, c: dict) -> str:
    text = card_text(c)
    if is_open(eco) and c["open_session"] == session_id(eco) and c["open_price"] > 0:
        ch = (c["price"] - c["open_price"]) / c["open_price"] * 100
        mark = "⚪" if abs(ch) < 0.05 else ("🟢 ▲ +" if ch > 0 else "🔴 ▼ ")
        text += f"\n{mark}{n1(abs(ch))}% с открытия ({fmt(c['open_price'])})"
    return text


def help_page() -> dict:
    desc = (
        "┌ Как торговать\n"
        "│ `!биржа` — помощь\n"
        "│ `!биржа 1` — котировки и Индекс-5\n"
        "│ `!биржа <ID>` — карточка акции\n"
        "│ `!биржа купить|продать <ID> <кол-во>`\n"
        "├────────────\n"
        "│ Только через банковский счёт, сессия открыта.\n"
        "│ Комиссия уходит в госбюджет (настраивается).\n"
        "├────────────\n"
        "│ 🔒 заморожена — нет лицензии\n"
        "│ 🟢 действует — акции торгуются\n"
        "│ 🔨 на торгах — аукцион, сделки стоп\n"
        "│ 🏢 действует без акций\n"
        "├────────────\n"
        "│ Админ: `!биржа старт [дней]` · `!биржа стоп` · `!биржа цена <ID> <+N|-N|=N|+N%>`\n"
        "└────────────"
    )
    return _msg("📊 Биржа", desc,
                buttons=[{"id": "bx:q:0", "label": "Котировки", "style": "PRIMARY", "emoji": "📊"}])


def quotes(eco: Economy, page: int = 0) -> dict:
    traded = [canon(c) for c in eco.d.get("companies", []) if canon(c)["total"] > 0]
    traded.sort(key=lambda c: c["price"], reverse=True)
    pages: list[str] = []
    cur, used = "", 0
    for c in traded:
        text = _quote_card(eco, c)
        n = len(text)
        if cur and used + n + 1 > PER_PAGE:
            pages.append(cur)
            cur, used = "", 0
        cur = (cur + "\n" if cur else "") + text
        used += n + 1
    if cur:
        pages.append(cur)
    if not pages:
        pages = ["На бирже нет компаний с выпущенными акциями."]
    page = max(0, min(int(page), len(pages) - 1))
    idx = index(eco)
    head = _session_line(eco) + "\n"
    if page == 0 and idx:
        head += f"📈 Индекс-5 `{n1(idx['value'])}` ({idx['change']:+.2f}%)\n"
    elif page == 0:
        head += "➖ Индекс-5 появится после первой сессии\n"
    full = (head + "━━━━━━━━━━━━━━━━\n\n" + pages[page] +
            f"\n\n━━━━━━━━━━━━━━━━\nСтраница {page + 1} / {len(pages)} · !биржа")
    buttons = []
    if page > 0:
        buttons.append({"id": f"bx:q:{page - 1}", "label": "Назад", "style": "SECONDARY", "emoji": "◀️"})
    buttons.append({"id": "bx:help", "label": "Помощь", "style": "SECONDARY", "emoji": "❓"})
    if page + 1 < len(pages):
        buttons.append({"id": f"bx:q:{page + 1}", "label": "Следующая", "style": "PRIMARY", "emoji": "▶️"})
    return _msg("📊 ГОСУДАРСТВЕННАЯ БИРЖА", full, "3498db", "Государственная биржа", buttons)


def stock(eco: Economy, key: str) -> dict:
    c = require(eco, key)
    if c["total"] <= 0:
        raise BusinessError("❌ У компании нет выпущенных акций.")
    st, color = status_of(c)
    body = _quote_card(eco, c)
    body += f"\n├────────────\n│ 📝 {c['desc'] or 'Нет описания'}\n└────────────"
    return _msg(f"{EMOJI.get(c['kind'], '📦')} {c['name'].split(' / ')[0]} · акция",
                body, color, f"!биржа купить {c['key']} <кол-во>")


def set_price(eco: Economy, key: str, arg: str) -> dict:
    c = require(eco, key)
    if c["total"] <= 0:
        raise BusinessError("❌ У компании нет выпущенных акций.")
    arg = str(arg or "").strip().replace(" ", "")
    if not arg:
        raise BusinessError("Использование: `!биржа цена <ID> <+N|-N|=N|+N%|-N%>`")
    sign = arg[0] if arg[0] in "+-=" else "="
    pct = arg.endswith("%")
    raw = arg.replace("+", "").replace("-", "").replace("=", "").replace("%", "")
    if not raw:
        raise BusinessError("Использование: `!биржа цена <ID> <+N|-N|=N|+N%|-N%>`")
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        raise BusinessError("Использование: `!биржа цена <ID> <+N|-N|=N|+N%|-N%>`") from None
    if not math.isfinite(value):
        raise BusinessError("Цена должна быть конечным числом.")
    delta = c["price"] * value / 100 if pct else value
    if sign == "+":
        raw = c["price"] + delta
    elif sign == "-":
        raw = c["price"] - delta
    else:
        raw = delta
    if not math.isfinite(raw):
        raw = 99_999_999.0 if raw > 0 else 1.0
    new = max(1, min(99_999_999, _rnd(raw)))
    old = c["price"]
    c["price"] = new
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    return _msg("🛠 Цена",
                f"┌ {EMOJI.get(c['kind'], '📦')} {c['name'].split(' / ')[0]}\n"
                f"│ 🆔 `{c['key']}`\n├────────────\n"
                f"│ Было: {fmt(old)}\n│ Стало: {fmt(new)}\n└────────────")


def _trade_error(text):
    return BusinessError(text)


def _check_trade(eco: Economy, key: str) -> dict:
    if not is_open(eco):
        raise _trade_error("🔒 Биржа закрыта. Сессию открывает администрация: `!биржа старт`.")
    c = require(eco, key)
    if c["total"] <= 0:
        raise _trade_error("❌ Акции этой компании не выпущены.")
    if c["status"] != "A":
        raise _trade_error("🔨 Компания на торгах, сделки с её акциями остановлены.")
    if not licensed(c):
        raise _trade_error("🔒 Компания заморожена по лицензии. Сделки остановлены.")
    return c


def _account(eco: Economy, uid) -> dict:
    acc = eco.get_account(uid)
    if not acc["acct"]:
        raise _trade_error("🏦 Торги идут только через банковский счёт. Открой его через `!счёт открыть`.")
    return acc


def holding(eco: Economy, uid, key: str) -> dict:
    pf = eco.d.setdefault("portfolios", {}).setdefault(str(uid), {})
    return pf.setdefault(str(key), {"qty": 0.0, "owner": 0, "round": 0})


def _credit_gov(eco: Economy, amount: float) -> None:
    eco.d["cfg"]["gov"] = num(eco.d["cfg"].get("gov")) + amount
    eco.d["cfg"]["led_c"] = num(eco.d["cfg"].get("led_c")) + 1
    eco.d["cfg"]["led_v"] = num(eco.d["cfg"].get("led_v")) + amount


def buy(eco: Economy, uid, key: str, qty: int, guild_id=None,
        fee_pct=None) -> dict:
    c = _check_trade(eco, key)
    acc = _account(eco, uid)
    qty = int(qty)
    if qty < 1:
        raise _trade_error("Количество должно быть не меньше 1.")
    free = c["total"] - c["held"]
    if qty > free:
        raise _trade_error(f"❌ В свободном обращении только {n0(free)} акций.")
    pr = c["price"]
    ratio = qty / (free + qty)
    p1 = max(pr, _rnd(pr * (1 + 1.2 * ratio)))
    p1 = min(99_999_999, p1)
    gross = _ceil(qty * ((pr + p1) / 2))
    fee = _fee(gross, _fee_pct(eco, guild_id, fee_pct))
    cost = gross + fee
    if acc["bank"] < cost:
        raise _trade_error(f"💸 Нужно {fmt(cost)}, на счёте {fmt(acc['bank'])}.")
    acc["bank"] = num(acc["bank"]) - cost
    c["held"] += qty
    c["capital"] += gross
    c["price"] = p1
    if c["capital"] >= MINCAP:
        c["low_since"] = 0
    control = False
    old_owner = ""
    h = holding(eco, uid, c["key"])
    new_qty = num(h["qty"]) + qty
    if new_qty * 2 > c["total"] and c["owner"] != str(uid):
        control = True
        old_owner = c["owner"]
        if old_owner:
            holding(eco, old_owner, c["key"])["owner"] = 0
        c["owner"] = str(uid)
        c["need"] = 1
        h["owner"] = 1
    if num(h["qty"]) == 0:
        h["round"] = c["round"]
    h["qty"] = new_qty
    _credit_gov(eco, fee)
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    eco.refresh_people()
    share = new_qty / c["total"] * 100 if c["total"] else 0
    extra = ""
    events = None
    if control:
        events = {"new_owner": str(uid), "old_owner": old_owner, "kind": c["kind"]}
        extra = ("\n│ 👑 Контроль твой! Привяжи лицензию:\n"
                 f"│ `!бизреестр привязать {c['key']}`")
    resp = _msg("🟢 Покупка акций",
                f"┌ {EMOJI.get(c['kind'], '📦')} {c['name'].split(' / ')[0]}\n"
                f"│ 🆔 `{c['key']}`\n├────────────\n"
                f"│ 📦 Куплено: {n0(qty)} шт.\n"
                f"│ 💰 Списано: {fmt(cost)}\n"
                f"│ Комиссия: {fmt(fee)}\n"
                f"│ 📈 Цена: {fmt(pr)} ➜ {fmt(p1)}\n"
                f"│ 📊 Доля: {n0(new_qty)} акций · {n1(share)}%{extra}\n"
                "└────────────", "2ecc71")
    if events:
        resp["events"] = events
    return resp


def sell(eco: Economy, uid, key: str, qty: int, guild_id=None,
         fee_pct=None) -> dict:
    c = _check_trade(eco, key)
    acc = _account(eco, uid)
    qty = int(qty)
    if qty < 1:
        raise _trade_error("Количество должно быть не меньше 1.")
    h = holding(eco, uid, c["key"])
    have = num(h["qty"])
    if have < qty:
        raise _trade_error(f"❌ У тебя только {n0(have)} акций этой компании.")
    pr = c["price"]
    free = c["total"] - c["held"]
    ratio = qty / (free + qty)
    p1 = min(pr, max(1, _rnd(pr * (1 - 0.8 * ratio))))
    gross = _floor(qty * ((pr + p1) / 2))
    fee = _fee(gross, _fee_pct(eco, guild_id, fee_pct))
    net = gross - fee
    cap_part = min(c["capital"], gross)
    short = gross - cap_part
    if short - fee > num(eco.d["cfg"].get("gov")):
        raise _trade_error("💸 У компании и казны нет ликвидности для выкупа. Продай меньше.")
    acc["bank"] = num(acc["bank"]) + net
    c["held"] -= qty
    c["capital"] -= cap_part
    c["price"] = p1
    eco.d["cfg"]["gov"] = num(eco.d["cfg"].get("gov")) + fee - short
    eco.d["cfg"]["led_c"] = num(eco.d["cfg"].get("led_c")) + 1
    eco.d["cfg"]["led_v"] = num(eco.d["cfg"].get("led_v")) + net
    h["qty"] = have - qty
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    eco.refresh_people()
    return _msg("🔴 Продажа акций",
                f"┌ {EMOJI.get(c['kind'], '📦')} {c['name'].split(' / ')[0]}\n"
                f"│ 🆔 `{c['key']}`\n├────────────\n"
                f"│ 📦 Продано: {n0(qty)} шт.\n"
                f"│ 💰 Зачислено: {fmt(net)}\n"
                f"│ Комиссия: {fmt(fee)}\n"
                f"│ 📉 Цена: {fmt(pr)} ➜ {fmt(p1)}\n"
                f"│ 📊 Осталось: {n0(have - qty)} акций\n"
                "└────────────", "e74c3c")


def pay_dividends(eco: Economy, key: str, amount, actor=None) -> dict:
    """Выплачивает дивиденды из капитала компании её владельцу и акционерам."""
    c = require(eco, key)
    amount = round(num(amount))
    if amount <= 0:
        raise BusinessError("Сумма дивидендов должна быть больше нуля.")
    capital = num(c["capital"])
    if amount > capital:
        raise BusinessError(
            f"У компании только {fmt(capital)} капитала — выплатить "
            f"{fmt(amount)} нельзя.")
    total = num(c["total"])
    weights = {}
    owner = str(c["owner"])
    if owner in ("", "0"):
        owner = ""
    if total > 0:
        implicit = max(0.0, total - num(c["held"]))
        if owner and implicit > 0:
            weights[owner] = weights.get(owner, 0.0) + implicit
        portfolios = eco.d.get("portfolios", {})
        if isinstance(portfolios, dict):
            for uid, pf in portfolios.items():
                if not isinstance(pf, dict):
                    continue
                h = pf.get(c["key"])
                qty = num(h.get("qty")) if isinstance(h, dict) else 0
                if qty > 0:
                    uid = str(uid)
                    weights[uid] = weights.get(uid, 0.0) + qty
    elif owner:
        weights[owner] = 1.0
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise BusinessError(
            "У компании нет держателей — дивиденды некому платить.")
    # Округляем вниз, остаток раздаём по наибольшим дробным частям:
    # сумма выплат никогда не превышает amount.
    rows = []
    for uid, weight in weights.items():
        exact = amount * weight / total_weight
        base = int(exact)
        rows.append([uid, weight, base, exact - base])
    distributed = sum(row[2] for row in rows)
    rest = amount - distributed
    if rest > 0:
        order = sorted(range(len(rows)), key=lambda i: (rows[i][3], rows[i][1]),
                       reverse=True)
        for i in range(rest):
            rows[order[i % len(order)]][2] += 1
    payouts = []
    for uid, weight, pay, _ in rows:
        if pay <= 0:
            continue
        acc = eco.get_account(uid)
        acc["cash"] = num(acc["cash"]) + pay
        payouts.append({"uid": uid, "shares": round(weight, 2),
                        "amount": pay})
    if not payouts:
        _credit_gov(eco, amount)
    c["capital"] = capital - amount
    c["div"] = amount
    c["div_at"] = now_ms()
    put(eco, c)
    eco._push_log("dividend_log", {
        "ts": int(time.time() * 1000), "company": c["key"],
        "actor": str(actor or ""), "amount": amount,
        "recipients": len(payouts),
    })
    eco.save()
    eco.refresh_companies()
    eco.refresh_people()
    payouts.sort(key=lambda row: row["amount"], reverse=True)
    return {"company": c, "amount": amount, "payouts": payouts,
            "recipients": len(payouts)}
