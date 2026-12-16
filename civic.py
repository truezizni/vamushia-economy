# -*- coding: utf-8 -*-
"""Гражданские механики: магазин, лотерея и выборы.

Состояние хранится в Economy.d["shop"], ["lottery"], ["elections"] и
разделено по серверам. Модуль не зависит от discord.py.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timezone

import events
from economy import Economy, InsufficientFunds, WalletError, fmt, num


class CivicError(WalletError):
    """Ошибка магазина, лотереи или выборов."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _guild_state(eco: Economy, root_key: str, guild_id) -> dict:
    root = eco.d.get(root_key)
    if not isinstance(root, dict):
        root = {}
        eco.d[root_key] = root
    guilds = root.get("guilds")
    if not isinstance(guilds, dict):
        guilds = {}
        root["guilds"] = guilds
    gid = str(guild_id or 0)
    state = guilds.get(gid)
    if not isinstance(state, dict):
        state = {}
        guilds[gid] = state
    return state


# ---------- магазин ----------
def _shop_state(eco: Economy, guild_id) -> dict:
    state = _guild_state(eco, "shop", guild_id)
    items = state.get("items")
    if not isinstance(items, dict):
        items = {}
        state["items"] = items
    try:
        next_id = int(state.get("next_id") or 1)
    except (TypeError, ValueError):
        next_id = 1
    state["next_id"] = max(1, next_id)
    if not isinstance(state.get("log"), list):
        state["log"] = []
    for item_id, item in items.items():
        if not isinstance(item, dict):
            continue
        item["id"] = str(item.get("id") or item_id)
        item["name"] = str(item.get("name") or "").strip()
        item["desc"] = str(item.get("desc") or "").strip()
        item["price"] = num(item.get("price"))
        try:
            item["role"] = max(0, int(num(item.get("role"))))
        except (TypeError, ValueError):
            item["role"] = 0
    return state


def shop_items(eco: Economy, guild_id) -> list[dict]:
    state = _shop_state(eco, guild_id)
    items = [item for item in state["items"].values() if isinstance(item, dict)]
    items.sort(key=lambda item: int(num(item.get("id"), 0)))
    return items


def shop_item(eco: Economy, guild_id, ref) -> dict | None:
    state = _shop_state(eco, guild_id)
    ref = str(ref or "").strip().lstrip("#")
    if not ref:
        return None
    if ref in state["items"] and isinstance(state["items"][ref], dict):
        return state["items"][ref]
    low = ref.casefold().replace("ё", "е")
    for item in state["items"].values():
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").casefold().replace("ё", "е")
        if name == low:
            return item
    return None


def _shop_name(name) -> str:
    name = " ".join(str(name or "").split())
    if len(name) < 2:
        raise CivicError("Название товара — минимум 2 символа.")
    if len(name) > 48:
        raise CivicError("Название товара — максимум 48 символов.")
    if any(ch in name for ch in "`\n\r\t"):
        raise CivicError("В названии есть запрещённые символы.")
    return name


def shop_add(eco: Economy, guild_id, name, price, role_id=0, desc="") -> dict:
    state = _shop_state(eco, guild_id)
    name = _shop_name(name)
    price = round(num(price))
    if price <= 0:
        raise CivicError("Цена должна быть больше нуля.")
    if price > 100_000_000:
        raise CivicError("Слишком большая цена.")
    low = name.casefold().replace("ё", "е")
    for item in state["items"].values():
        if isinstance(item, dict) and str(item.get("name") or "").casefold().replace("ё", "е") == low:
            raise CivicError("Товар с таким названием уже есть.")
    try:
        role_id = max(0, int(role_id or 0))
    except (TypeError, ValueError):
        role_id = 0
    item_id = str(state["next_id"])
    state["next_id"] += 1
    item = {"id": item_id, "name": name, "price": price, "role": role_id,
            "desc": " ".join(str(desc or "").split())[:200], "created": _now()}
    state["items"][item_id] = item
    eco.save()
    return item


def shop_remove(eco: Economy, guild_id, ref) -> dict:
    state = _shop_state(eco, guild_id)
    item = shop_item(eco, guild_id, ref)
    if not item:
        raise CivicError("Товар не найден.")
    state["items"].pop(str(item["id"]), None)
    eco.save()
    return item


def shop_set_price(eco: Economy, guild_id, ref, price) -> dict:
    item = shop_item(eco, guild_id, ref)
    if not item:
        raise CivicError("Товар не найден.")
    price = round(num(price))
    if price <= 0 or price > 100_000_000:
        raise CivicError("Цена должна быть от 1 до 100 000 000 в.р.")
    item["price"] = price
    eco.save()
    return item


def shop_buy(eco: Economy, guild_id, uid, ref) -> dict:
    state = _shop_state(eco, guild_id)
    item = shop_item(eco, guild_id, ref)
    if not item:
        raise CivicError("Товар не найден.")
    price = round(num(item["price"]))
    base = price
    event_mult = events.shop_mult(eco, guild_id)
    if event_mult != 1.0:
        price = max(1, round(price * event_mult))
    acc = eco.get_account(uid)
    available = num(acc["cash"]) + num(acc["bank"])
    if available < price:
        raise InsufficientFunds(available)
    take_cash = min(num(acc["cash"]), price)
    acc["cash"] = num(acc["cash"]) - take_cash
    acc["bank"] = num(acc["bank"]) - (price - take_cash)
    eco._credit_gov(price)
    state["log"].append({"ts": _now(), "uid": str(uid), "item": item["id"],
                         "name": item["name"], "amount": price})
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    return {"item": item, "amount": price, "cash": take_cash,
            "bank": price - take_cash, "cash_left": acc["cash"],
            "bank_left": acc["bank"], "available": available,
            "base": base, "event_mult": event_mult}


def shop_refund(eco: Economy, guild_id, uid, amount) -> int:
    amount = round(num(amount))
    if amount <= 0:
        return 0
    paid = eco._spend_gov(amount, "spent_refunds", "возврат за товар",
                          uid=uid, guild_id=guild_id, allow_partial=True)
    if paid <= 0:
        return 0
    acc = eco.get_account(uid)
    acc["cash"] = num(acc["cash"]) + paid
    state = _shop_state(eco, guild_id)
    state["log"].append({"ts": _now(), "uid": str(uid), "refund": paid})
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    return paid


# ---------- лотерея ----------
def _lottery_state(eco: Economy, guild_id) -> dict:
    state = _guild_state(eco, "lottery", guild_id)
    state["pot"] = max(0.0, num(state.get("pot")))
    try:
        state["round"] = max(1, int(num(state.get("round"), 1)))
    except (TypeError, ValueError):
        state["round"] = 1
    tickets = state.get("tickets")
    if not isinstance(tickets, dict):
        tickets = {}
        state["tickets"] = tickets
    clean = {}
    for uid, count in tickets.items():
        try:
            count = int(num(count))
        except (TypeError, ValueError):
            continue
        if count > 0:
            clean[str(uid)] = count
    state["tickets"] = clean
    if not isinstance(state.get("last"), dict):
        state["last"] = None
    if not isinstance(state.get("log"), list):
        state["log"] = []
    return state


def lottery_info(eco: Economy, guild_id, uid=None) -> dict:
    state = _lottery_state(eco, guild_id)
    price = round(num(eco.setting(guild_id, "лотерея.билет")))
    fee = num(eco.setting(guild_id, "лотерея.комиссия"))
    tickets = state["tickets"]
    total_tickets = sum(tickets.values())
    return {
        "price": price, "fee": fee, "pot": num(state["pot"]),
        "round": state["round"], "tickets": tickets,
        "total_tickets": total_tickets, "participants": len(tickets),
        "your_tickets": int(tickets.get(str(uid), 0)) if uid is not None else 0,
        "last": state.get("last"),
    }


def lottery_buy(eco: Economy, guild_id, uid, qty=1) -> dict:
    state = _lottery_state(eco, guild_id)
    try:
        qty = int(num(qty, 1))
    except (TypeError, ValueError):
        qty = 1
    if qty < 1:
        raise CivicError("Количество билетов должно быть не меньше 1.")
    if qty > 100:
        raise CivicError("За один раз можно купить не больше 100 билетов.")
    price = round(num(eco.setting(guild_id, "лотерея.билет")))
    cost = price * qty
    fee_pct = num(eco.setting(guild_id, "лотерея.комиссия"))
    fee = round(cost * fee_pct / 100)
    acc = eco.get_account(uid)
    available = num(acc["cash"]) + num(acc["bank"])
    if available < cost:
        raise InsufficientFunds(available)
    take_cash = min(num(acc["cash"]), cost)
    acc["cash"] = num(acc["cash"]) - take_cash
    acc["bank"] = num(acc["bank"]) - (cost - take_cash)
    state["pot"] = num(state["pot"]) + (cost - fee)
    if fee:
        eco._credit_gov(fee)
    state["tickets"][str(uid)] = int(state["tickets"].get(str(uid), 0)) + qty
    state["log"].append({"ts": _now(), "uid": str(uid), "qty": qty,
                         "cost": cost, "fee": fee, "round": state["round"]})
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    return {"qty": qty, "cost": cost, "fee": fee, "pot": state["pot"],
            "cash_left": acc["cash"], "bank_left": acc["bank"],
            "your_tickets": state["tickets"][str(uid)]}


def lottery_draw(eco: Economy, guild_id, rng=None) -> dict:
    state = _lottery_state(eco, guild_id)
    if not state["tickets"]:
        raise CivicError("Билетов нет — розыгрыш невозможен.")
    pot = num(state["pot"])
    if pot <= 0:
        raise CivicError("Призовой фонд пуст.")
    uids = list(state["tickets"])
    weights = [state["tickets"][uid] for uid in uids]
    total = sum(weights)
    if rng is None:
        winner = random.choices(uids, weights=weights, k=1)[0]
    else:
        point = max(0.0, min(0.999999, float(rng()))) * total
        acc = 0
        winner = uids[-1]
        for uid, weight in zip(uids, weights):
            acc += weight
            if point < acc:
                winner = uid
                break
    amount = round(pot)
    acc = eco.get_account(winner)
    acc["cash"] = num(acc["cash"]) + amount
    result = {"winner": winner, "amount": amount, "round": state["round"],
              "tickets": total}
    state["last"] = dict(result, ts=_now())
    state["log"].append(dict(result, ts=_now()))
    del state["log"][:-500]
    state["pot"] = 0.0
    state["tickets"] = {}
    state["round"] += 1
    eco.save()
    eco.refresh_people()
    return result


# ---------- выборы ----------
def _election_state(eco: Economy, guild_id) -> dict:
    state = _guild_state(eco, "elections", guild_id)
    state["active"] = bool(state.get("active"))
    state["ends"] = num(state.get("ends"))
    try:
        state["role"] = max(0, int(num(state.get("role"))))
    except (TypeError, ValueError):
        state["role"] = 0
    try:
        state["round"] = max(0, int(num(state.get("round"))))
    except (TypeError, ValueError):
        state["round"] = 0
    candidates = state.get("candidates")
    if not isinstance(candidates, dict):
        candidates = {}
        state["candidates"] = candidates
    for uid, info in candidates.items():
        if not isinstance(info, dict):
            candidates[uid] = {"name": "", "party": "", "ts": 0}
            continue
        info["name"] = str(info.get("name") or "")
        info["party"] = str(info.get("party") or "")
        info["ts"] = num(info.get("ts"))
    votes = state.get("votes")
    if not isinstance(votes, dict):
        votes = {}
        state["votes"] = votes
    state["votes"] = {str(voter): str(cand) for voter, cand in votes.items()
                      if str(cand) in candidates}
    if not isinstance(state.get("last"), dict):
        state["last"] = None
    if not isinstance(state.get("log"), list):
        state["log"] = []
    return state


def election_status(eco: Economy, guild_id) -> dict:
    state = _election_state(eco, guild_id)
    counts = {}
    for candidate in state["votes"].values():
        counts[candidate] = counts.get(candidate, 0) + 1
    rows = []
    for uid, info in state["candidates"].items():
        rows.append({"uid": uid, "name": info["name"],
                     "party": info["party"], "votes": counts.get(uid, 0),
                     "ts": info["ts"]})
    rows.sort(key=lambda row: (-row["votes"], row["ts"]))
    now = time.time()
    return {"active": state["active"], "ends": state["ends"],
            "left": max(0, int(state["ends"] - now)) if state["active"] else 0,
            "role": state["role"], "round": state["round"],
            "candidates": rows, "votes": counts,
            "total_votes": len(state["votes"]), "last": state["last"]}


def election_start(eco: Economy, guild_id, days=3, role_id=0) -> dict:
    state = _election_state(eco, guild_id)
    try:
        days = int(num(days, 3))
    except (TypeError, ValueError):
        days = 3
    if days < 1 or days > 30:
        raise CivicError("Длительность выборов — от 1 до 30 дней.")
    state["active"] = True
    state["ends"] = time.time() + days * 86400
    state["candidates"] = {}
    state["votes"] = {}
    state["round"] = max(1, int(state["round"]) + 1)
    try:
        state["role"] = max(0, int(role_id or 0))
    except (TypeError, ValueError):
        state["role"] = 0
    state["log"].append({"ts": _now(), "action": "start", "days": days,
                         "role": state["role"], "round": state["round"]})
    del state["log"][:-500]
    eco.save()
    return {"days": days, "ends": state["ends"], "round": state["round"],
            "role": state["role"]}


def election_join(eco: Economy, guild_id, uid, name="", party="") -> dict:
    state = _election_state(eco, guild_id)
    if not state["active"]:
        raise CivicError("Сейчас нет активных выборов.")
    if state["ends"] and time.time() >= state["ends"]:
        raise CivicError("Выборы уже завершились — дождись итогов.")
    uid = str(uid)
    if uid in state["candidates"]:
        raise CivicError("Ты уже зарегистрирован кандидатом.")
    name = " ".join(str(name or "").split())[:48]
    party = " ".join(str(party or "").split())[:48]
    state["candidates"][uid] = {"name": name, "party": party, "ts": time.time()}
    state["log"].append({"ts": _now(), "action": "join", "uid": uid,
                         "round": state["round"]})
    del state["log"][:-500]
    eco.save()
    return {"uid": uid, "name": name, "party": party}


def election_vote(eco: Economy, guild_id, voter, candidate) -> dict:
    state = _election_state(eco, guild_id)
    if not state["active"]:
        raise CivicError("Сейчас нет активных выборов.")
    if state["ends"] and time.time() >= state["ends"]:
        raise CivicError("Выборы уже завершились.")
    candidate = str(candidate)
    if candidate not in state["candidates"]:
        raise CivicError("Кандидат не найден.")
    state["votes"][str(voter)] = candidate
    eco.save()
    counts = {}
    for cand in state["votes"].values():
        counts[cand] = counts.get(cand, 0) + 1
    return {"candidate": candidate, "votes": counts.get(candidate, 0),
            "total_votes": len(state["votes"])}


def election_set_role(eco: Economy, guild_id, role_id) -> int:
    state = _election_state(eco, guild_id)
    try:
        state["role"] = max(0, int(role_id or 0))
    except (TypeError, ValueError):
        state["role"] = 0
    eco.save()
    return state["role"]


def election_finish(eco: Economy, guild_id) -> dict:
    state = _election_state(eco, guild_id)
    if not state["active"]:
        raise CivicError("Сейчас нет активных выборов.")
    status = election_status(eco, guild_id)
    rows = status["candidates"]
    winner = ""
    if rows:
        top = rows[0]
        if top["votes"] > 0:
            tied = [row for row in rows if row["votes"] == top["votes"]]
            tied.sort(key=lambda row: row["ts"])
            winner = tied[0]["uid"]
    result = {"winner": winner, "round": state["round"],
              "role": state["role"], "votes": status["votes"],
              "candidates": rows, "ts": _now()}
    state["active"] = False
    state["ends"] = 0
    state["last"] = result
    state["log"].append(dict(result, action="finish"))
    del state["log"][:-500]
    eco.save()
    return result


def election_auto_finish(eco: Economy, guild_id) -> dict | None:
    state = _election_state(eco, guild_id)
    if state["active"] and state["ends"] and time.time() >= state["ends"]:
        return election_finish(eco, guild_id)
    return None


# ---------- аукцион ----------
def _auction_state(eco: Economy, guild_id) -> dict:
    state = _guild_state(eco, "auction", guild_id)
    lots = state.get("lots")
    if not isinstance(lots, dict):
        lots = {}
        state["lots"] = lots
    try:
        next_id = int(state.get("next_id") or 1)
    except (TypeError, ValueError):
        next_id = 1
    state["next_id"] = max(1, next_id)
    if not isinstance(state.get("log"), list):
        state["log"] = []
    for lot_id, lot in lots.items():
        if not isinstance(lot, dict):
            continue
        lot["id"] = str(lot.get("id") or lot_id)
        lot["name"] = str(lot.get("name") or "").strip()
        lot["start"] = max(0.0, num(lot.get("start")))
        lot["ends"] = num(lot.get("ends"))
        lot["created"] = num(lot.get("created"))
        lot["top"] = max(0.0, num(lot.get("top")))
        lot["held"] = max(0.0, num(lot.get("held")))
        lot["leader"] = str(lot.get("leader") or "")
        lot["winner"] = str(lot.get("winner") or "")
        lot["active"] = bool(lot.get("active"))
        try:
            lot["role"] = max(0, int(num(lot.get("role"))))
        except (TypeError, ValueError):
            lot["role"] = 0
        if not isinstance(lot.get("bids"), list):
            lot["bids"] = []
    return state


def _auction_name(name) -> str:
    name = " ".join(str(name or "").split())
    if len(name) < 2:
        raise CivicError("Название лота — минимум 2 символа.")
    if len(name) > 64:
        raise CivicError("Название лота — максимум 64 символа.")
    if any(ch in name for ch in "`\n\r\t"):
        raise CivicError("В названии есть запрещённые символы.")
    return name


def auction_lots(eco: Economy, guild_id) -> list[dict]:
    state = _auction_state(eco, guild_id)
    lots = [lot for lot in state["lots"].values() if isinstance(lot, dict)]
    lots.sort(key=lambda lot: (not lot["active"], -num(lot["created"])))
    return lots


def auction_lot(eco: Economy, guild_id, ref) -> dict | None:
    state = _auction_state(eco, guild_id)
    ref = str(ref or "").strip().lstrip("#")
    if not ref:
        return None
    if ref in state["lots"] and isinstance(state["lots"][ref], dict):
        return state["lots"][ref]
    low = ref.casefold().replace("ё", "е")
    for lot in state["lots"].values():
        if not isinstance(lot, dict):
            continue
        if str(lot.get("name") or "").casefold().replace("ё", "е") == low:
            return lot
    return None


def auction_create(eco: Economy, guild_id, name, start, role_id=0,
                   days=None, by=None) -> dict:
    state = _auction_state(eco, guild_id)
    name = _auction_name(name)
    start = round(num(start))
    if start <= 0:
        raise CivicError("Стартовая цена должна быть больше нуля.")
    if start > 1_000_000_000:
        raise CivicError("Слишком большая стартовая цена.")
    if days is None:
        days = eco.setting(guild_id, "аукцион.длительность")
    try:
        days = int(num(days))
    except (TypeError, ValueError):
        days = 3
    days = max(1, min(30, days))
    try:
        role_id = max(0, int(role_id or 0))
    except (TypeError, ValueError):
        role_id = 0
    now = time.time()
    lot_id = str(state["next_id"])
    state["next_id"] += 1
    lot = {
        "id": lot_id, "name": name, "start": start, "role": role_id,
        "created": now, "ends": now + days * 86400, "days": days,
        "created_by": str(by or ""), "active": True,
        "leader": "", "top": 0.0, "held": 0.0, "bids": [],
        "winner": "", "final": 0.0, "finished": 0.0, "refunded": False,
    }
    state["lots"][lot_id] = lot
    state["log"].append({"ts": _now(), "action": "create", "id": lot_id,
                         "name": name, "start": start, "days": days,
                         "role": role_id})
    del state["log"][:-500]
    eco.save()
    return lot


def _auction_take(eco: Economy, uid, amount) -> None:
    acc = eco.get_account(uid)
    available = num(acc["cash"]) + num(acc["bank"])
    if available < amount:
        raise InsufficientFunds(available)
    take_cash = min(num(acc["cash"]), amount)
    acc["cash"] = num(acc["cash"]) - take_cash
    acc["bank"] = num(acc["bank"]) - (amount - take_cash)


def _auction_refund(eco: Economy, uid, amount) -> None:
    if amount <= 0 or not uid:
        return
    acc = eco.get_account(uid)
    acc["cash"] = num(acc["cash"]) + amount


def auction_bid(eco: Economy, guild_id, uid, ref, amount) -> dict:
    state = _auction_state(eco, guild_id)
    lot = auction_lot(eco, guild_id, ref)
    if not lot:
        raise CivicError("Лот не найден.")
    if not lot["active"]:
        raise CivicError("Лот уже завершён.")
    if time.time() >= lot["ends"]:
        raise CivicError("Время лота истекло — дождись итогов.")
    uid = str(uid)
    amount = round(num(amount))
    if amount <= 0:
        raise CivicError("Ставка должна быть больше нуля.")
    if amount < lot["start"] or amount <= lot["top"]:
        floor = lot["top"] if lot["top"] > 0 else lot["start"]
        raise CivicError(
            f"Ставка должна быть выше {fmt(floor)}.")
    previous = lot["leader"]
    if previous == uid:
        need = amount - lot["top"]
    else:
        need = amount
    _auction_take(eco, uid, need)
    refunded = 0.0
    if previous and previous != uid:
        refunded = lot["held"]
        _auction_refund(eco, previous, refunded)
    lot["held"] = amount if previous != uid else num(lot["held"]) + need
    lot["top"] = amount
    lot["leader"] = uid
    lot["bids"].append({"ts": _now(), "uid": uid, "amount": amount})
    del lot["bids"][:-100]
    state["log"].append({"ts": _now(), "action": "bid", "id": lot["id"],
                         "uid": uid, "amount": amount})
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    acc = eco.get_account(uid)
    return {"lot": lot, "amount": amount, "need": need,
            "refunded": refunded, "previous": previous,
            "cash_left": num(acc["cash"]),
            "bank_left": num(acc["bank"])}


def auction_settle(eco: Economy, guild_id, ref, role_exists=True,
                   force=False) -> dict:
    state = _auction_state(eco, guild_id)
    lot = auction_lot(eco, guild_id, ref)
    if not lot:
        raise CivicError("Лот не найден.")
    if not lot["active"]:
        raise CivicError("Лот уже завершён.")
    if not force and time.time() < lot["ends"]:
        left = int(lot["ends"] - time.time())
        raise CivicError(f"Лот ещё идёт: осталось {left} секунд.")
    winner = lot["leader"]
    amount = round(num(lot["held"]))
    refunded = False
    if winner and lot["role"] and not role_exists:
        _auction_refund(eco, winner, amount)
        refunded = True
        state["log"].append({"ts": _now(), "action": "refund",
                             "id": lot["id"], "uid": winner,
                             "amount": amount})
    elif winner and amount > 0:
        eco._credit_gov(amount)
        state["log"].append({"ts": _now(), "action": "settle",
                             "id": lot["id"], "uid": winner,
                             "amount": amount})
    lot["active"] = False
    lot["finished"] = time.time()
    lot["winner"] = winner
    lot["final"] = amount
    lot["refunded"] = refunded
    lot["held"] = 0.0
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    return {"lot": lot, "winner": winner, "amount": amount,
            "role": lot["role"], "refunded": refunded,
            "cancelled": False}


def auction_cancel(eco: Economy, guild_id, ref) -> dict:
    state = _auction_state(eco, guild_id)
    lot = auction_lot(eco, guild_id, ref)
    if not lot:
        raise CivicError("Лот не найден.")
    if not lot["active"]:
        raise CivicError("Лот уже завершён.")
    amount = round(num(lot["held"]))
    if lot["leader"] and amount > 0:
        _auction_refund(eco, lot["leader"], amount)
    lot["active"] = False
    lot["finished"] = time.time()
    lot["winner"] = ""
    lot["final"] = 0.0
    lot["cancelled"] = True
    lot["held"] = 0.0
    state["log"].append({"ts": _now(), "action": "cancel", "id": lot["id"],
                         "refunded": amount, "uid": lot["leader"]})
    del state["log"][:-500]
    eco.save()
    eco.refresh_people()
    return {"lot": lot, "refunded": amount, "uid": lot["leader"]}


def auction_expired(eco: Economy, guild_id) -> list[dict]:
    return [lot for lot in auction_lots(eco, guild_id)
            if lot["active"] and lot["ends"] and time.time() >= lot["ends"]]

