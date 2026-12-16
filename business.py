# -*- coding: utf-8 -*-
"""Государственный реестр компаний и операции с ними.

Порт команды !бизреестр. Данные лежат в Economy.d["companies"], никаких
атрибутов и индексов Juniper нет.
"""
from __future__ import annotations

import time
from typing import Any

from economy import Economy, fmt, n0, num

MINCAP = 100
WEEK_MS = 7 * 24 * 60 * 60 * 1000
EMOJI = {"банк": "🏦", "торговля": "🛒", "производство": "🏭",
         "услуги": "🧰", "медиа": "📰", "прочее": "📦"}
LAT = str.maketrans({"х": "x", "о": "o", "н": "h", "а": "a", "в": "b",
                     "е": "e", "к": "k", "м": "m", "р": "p", "с": "c", "т": "t"})


class BusinessError(Exception):
    """Ошибка операции с компанией."""


def now_ms() -> int:
    return int(time.time() * 1000)


def norm_key(value: Any) -> str:
    return str(value or "").strip().lower().translate(LAT).upper()


def canon(raw: dict) -> dict:
    c = dict(raw)
    c["key"] = norm_key(c.get("key"))
    c["kind"] = str(c.get("kind") or c.get("type") or "")
    c["owner"] = str(c.get("owner") or "")
    c["name"] = str(c.get("name") or c["key"])
    c["desc"] = str(c.get("desc") or "")
    c["license"] = str(c.get("license") or "")
    c["status"] = str(c.get("status") or "A")
    c["total"] = num(c.get("total", c.get("shares")))
    c["held"] = num(c.get("held"))
    c["price"] = num(c.get("price"))
    c["open_price"] = num(c.get("open_price", c["price"]))
    c["capital"] = num(c.get("capital"))
    c["need"] = num(c.get("need"))
    c["low_since"] = num(c.get("low_since", c.get("low", 0)))
    c["div"] = num(c.get("div"))
    c["div_at"] = num(c.get("div_at"))
    c["round"] = num(c.get("round"))
    c["open_session"] = str(c.get("open_session") or "")
    return c


def find(eco: Economy, key: str) -> dict | None:
    key = norm_key(key)
    for c in eco.d.get("companies", []):
        if norm_key(c.get("key")) == key:
            return canon(c)
    return None


def require(eco: Economy, key: str) -> dict:
    c = find(eco, key)
    if not c:
        raise BusinessError("❌ Компания не найдена.")
    return c


def put(eco: Economy, company: dict) -> None:
    c = canon(company)
    rows = eco.d.setdefault("companies", [])
    for i, old in enumerate(rows):
        if norm_key(old.get("key")) == c["key"]:
            rows[i] = c
            return
    rows.append(c)


def add(eco: Economy, company: dict) -> dict:
    c = canon(company)
    if find(eco, c["key"]):
        raise BusinessError("❌ Компания с таким ID уже есть.")
    eco.d.setdefault("companies", []).append(c)
    eco.save()
    eco.refresh_companies()
    return c


def licensed(c: dict) -> bool:
    return len(c.get("license", "")) == 8 and num(c.get("need")) == 0


def banks(eco: Economy) -> list[dict]:
    """Действующие банки с лицензией, доступные для привязки счёта."""
    rows = []
    for raw in eco.d.get("companies", []):
        c = canon(raw)
        if c["kind"] == "банк" and c["status"] == "A" and licensed(c):
            rows.append(c)
    return sorted(rows, key=lambda c: c["name"].lower())


def status_of(c: dict) -> tuple[str, str]:
    if c["status"] != "A":
        return "🔨 НА ТОРГАХ", "e67e22"
    if not licensed(c):
        return "🔒 ЗАМОРОЖЕНА", "e74c3c"
    if c["total"] == 0:
        return "🏢 ДЕЙСТВУЕТ (без акций)", "95a5a6"
    return "🟢 ДЕЙСТВУЕТ", "2ecc71"


def tick(eco: Economy) -> bool:
    """Закрывает компании, у которых капитал ниже минимума больше недели."""
    changed = False
    now = now_ms()
    for c in eco.d.get("companies", []):
        cc = canon(c)
        if cc["status"] != "A":
            continue
        if cc["capital"] >= MINCAP:
            if cc["low_since"] != 0:
                cc["low_since"] = 0
                put(eco, cc)
                changed = True
            continue
        if cc["low_since"] == 0:
            cc["low_since"] = now
            put(eco, cc)
            changed = True
        elif now - cc["low_since"] >= WEEK_MS:
            cc["status"] = "C"
            put(eco, cc)
            changed = True
    if changed:
        eco.save()
        eco.refresh_companies()
    return changed


def owned_by(eco: Economy, uid: str | int) -> list[dict]:
    uid = str(uid)
    return [canon(c) for c in eco.d.get("companies", [])
            if str(c.get("owner")) == uid]


def card_text(c: dict) -> str:
    st, _ = status_of(c)
    name = c["name"].split(" / ")[0]
    owner = f"<@{c['owner']}>" if c["owner"] else "Не указан"
    lic = c["license"] or "нет"
    lines = [
        f"{EMOJI.get(c['kind'], '📦')} **{name}**",
        f"┌ {st}",
        f"│ 🆔 `{c['key']}`",
        f"│ 👤 Владелец: {owner}",
        f"│ 📜 `{lic}`",
        "├────────────",
        f"│ 💰 Капитал: {fmt(c['capital'])}",
        f"│ 📈 Акция: {fmt(c['price'])}",
    ]
    if c["total"] > 0:
        lines.append(f"│ 📊 Акции: {n0(c['held'])} / {n0(c['total'])}")
    if c["capital"] < MINCAP and c["status"] == "A" and c["low_since"] > 0:
        left = max(0, c["low_since"] + WEEK_MS - now_ms())
        lines.append(f"│ ⚠️ Закрытие через {left // 86400000} дн.")
    lines.append("└────────────")
    if c["desc"]:
        lines.append(f"📝 {c['desc']}")
    return "\n".join(lines)


def _msg(title, desc, color="5865F2", footer="", buttons=None):
    return {"title": title, "description": desc, "color": color,
            "footer": footer, "buttons": buttons or []}


def registered(eco: Economy) -> list[dict]:
    rows = [canon(c) for c in eco.d.get("companies", [])
            if str(c.get("owner", "")) not in ("", "0")]
    return sorted(rows, key=lambda c: c["name"].lower())


def registry(eco: Economy, page: int = 0, per_page_limit: int = 1800) -> dict:
    tick(eco)
    rows = registered(eco)
    pages: list[str] = []
    cur, used = "", 0
    for c in rows:
        text = card_text(c)
        n = len(text)
        if cur and used + n + 1 > per_page_limit:
            pages.append(cur)
            cur, used = "", 0
        cur = (cur + "\n" if cur else "") + text
        used += n + 1
    if cur:
        pages.append(cur)
    if not pages:
        pages = ["В государственном реестре пока нет зарегистрированных компаний."]
    page = max(0, min(int(page), len(pages) - 1))
    body = pages[page]
    head = ("**База предприятий**\n━━━━━━━━━━━━━━━━━━━━\n\n"
            f"{body}\n\n━━━━━━━━━━━━━━━━━━━━\n"
            f"📑 Страница **{page + 1} / {len(pages)}**\n"
            f"🏢 Всего предприятий: **{len(rows)}**")
    buttons = []
    if page > 0:
        buttons.append({"id": f"reg:{page - 1}", "label": "Назад", "style": "SECONDARY", "emoji": "◀️"})
    if page + 1 < len(pages):
        buttons.append({"id": f"reg:{page + 1}", "label": "Следующая", "style": "PRIMARY", "emoji": "▶️"})
    return _msg("🏛️ ГОСУДАРСТВЕННЫЙ РЕЕСТР", head, "5865F2",
                "ГОСУДАРСТВЕННЫЙ РЕЕСТР • !бизреестр", buttons)


def card(eco: Economy, key: str, admin: bool = False) -> dict:
    tick(eco)
    c = require(eco, key)
    st, color = status_of(c)
    body = card_text(c)
    buttons = [{"id": "reg:0", "label": "Реестр", "style": "SECONDARY", "emoji": "🏛️"}]
    if admin:
        admin_buttons = [
            {"id": f"act:bind:{c['key']}", "label": "Привязать", "style": "PRIMARY", "emoji": "🔗"},
        ]
        if c["status"] == "A":
            admin_buttons.append({"id": f"act:close:{c['key']}", "label": "Закрыть", "style": "DANGER", "emoji": "🔨"})
        else:
            admin_buttons.append({"id": f"act:open:{c['key']}", "label": "Открыть", "style": "SUCCESS", "emoji": "✅"})
        admin_buttons += [
            {"id": f"act:recount:{c['key']}", "label": "Пересчитать", "style": "SECONDARY", "emoji": "🔄"},
            {"id": f"act:delete:{c['key']}", "label": "Удалить", "style": "DANGER", "emoji": "🗑️"},
        ]
        buttons = admin_buttons + buttons
    return _msg(f"{EMOJI.get(c['kind'], '📦')} {c['name'].split(' / ')[0]}",
                body, color, "Государственный реестр компаний", buttons)


def delete(eco: Economy, key: str) -> dict:
    c = require(eco, key)
    eco.d["companies"] = [x for x in eco.d.get("companies", [])
                          if norm_key(x.get("key")) != c["key"]]
    for pf in eco.d.get("portfolios", {}).values():
        pf.pop(c["key"], None)
    eco.save()
    eco.refresh_companies()
    return c


def cleanup(eco: Economy) -> int:
    rows = eco.d.get("companies", [])
    keep = []
    removed = set()
    for c in rows:
        owner = str(c.get("owner", ""))
        total = num(c.get("total", c.get("shares")))
        if owner not in ("", "0") or total > 0:
            keep.append(c)
        else:
            removed.add(norm_key(c.get("key")))
    if removed:
        portfolios = eco.d.get("portfolios", {})
        if isinstance(portfolios, dict):
            for pf in portfolios.values():
                if not isinstance(pf, dict):
                    continue
                for key in removed:
                    pf.pop(key, None)
    n = len(rows) - len(keep)
    eco.d["companies"] = keep
    eco.save()
    eco.refresh_companies()
    return n


def bind(eco: Economy, key: str, code: str = "") -> dict:
    c = require(eco, key)
    code = str(code or "").strip().upper()
    if not code:
        code = str(eco.d.get("licenses", {}).get(c["owner"], "")) or c["license"]
    if len(code) != 8:
        raise BusinessError("❌ Нужен код лицензии из 8 символов: `!бизреестр привязать ID КОД`.")
    c["license"] = code
    c["need"] = 0
    eco.d.setdefault("licenses", {})[c["owner"]] = code
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    return c


def set_status(eco: Economy, key: str, closed: bool) -> dict:
    c = require(eco, key)
    if closed:
        c["status"] = "C"
    else:
        c["status"] = "A"
        c["low_since"] = 0
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    return c


def transfer(eco: Economy, key: str, new_owner: str | int) -> tuple[dict, str]:
    c = require(eco, key)
    new_owner = str(new_owner)
    old = c["owner"]
    if old == new_owner:
        raise BusinessError("❌ Этот человек уже владелец.")
    c["owner"] = new_owner
    c["need"] = 1
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    return c, old


def recount(eco: Economy, key: str) -> dict:
    c = require(eco, key)
    if c["total"] == 0:
        c["total"] = 1000
        c["held"] = 600
        c["price"] = 100
        c["open_price"] = 100
        c["capital"] = max(c["capital"], MINCAP)
    if c["license"]:
        c["need"] = 0
    if c["capital"] >= MINCAP:
        c["low_since"] = 0
    put(eco, c)
    eco.save()
    eco.refresh_companies()
    return c
