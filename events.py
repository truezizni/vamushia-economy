# -*- coding: utf-8 -*-
"""Случайные экономические события.

Событие действует на одном сервере и меняет множители работы, налогов
и цен в магазине. Состояние хранится в Economy.d["events"]["guilds"].
"""
from __future__ import annotations

import math
import random
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - только для подсказок типов
    from economy import Economy

TEMPLATES = (
    {
        "key": "бум", "name": "📈 Экономический бум",
        "desc": "Зарплаты выросли на 50%, магазин без изменений.",
        "salary": 1.5, "shop": 1.0, "tax": 1.0,
    },
    {
        "key": "кризис", "name": "📉 Кризис",
        "desc": "Зарплаты упали на 25%, налоги снижены вдвое.",
        "salary": 0.75, "shop": 1.0, "tax": 0.5,
    },
    {
        "key": "ярмарка", "name": "🎪 Ярмарка",
        "desc": "Скидка 20% на все товары магазина.",
        "salary": 1.0, "shop": 0.8, "tax": 1.0,
    },
    {
        "key": "налоги", "name": "🕊 Налоговые каникулы",
        "desc": "Налог на богатство взимается по половинной ставке.",
        "salary": 1.0, "shop": 1.0, "tax": 0.5,
    },
    {
        "key": "ажиотаж", "name": "🔥 Ажиотаж",
        "desc": "Зарплаты +25%, спрос поднял цены магазина на 10%.",
        "salary": 1.25, "shop": 1.1, "tax": 1.0,
    },
    {
        "key": "затишье", "name": "🌧 Затишье",
        "desc": "Зарплаты -10%, зато магазин дешевле на 10%.",
        "salary": 0.9, "shop": 0.9, "tax": 1.0,
    },
)
TEMPLATE_MAP = {item["key"]: item for item in TEMPLATES}
ALIASES = {
    "бум": "бум", "рост": "бум", "boom": "бум",
    "кризис": "кризис", "crisis": "кризис",
    "ярмарка": "ярмарка", "fair": "ярмарка", "скидки": "ярмарка",
    "налоги": "налоги", "каникулы": "налоги", "tax": "налоги",
    "ажиотаж": "ажиотаж", "спрос": "ажиотаж",
    "затишье": "затишье", "штиль": "затишье",
}


def _num(value, default=0.0) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return value if math.isfinite(value) else float(default)


def _now() -> float:
    return time.time()


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _root(eco: "Economy") -> dict:
    root = eco.d.get("events")
    if not isinstance(root, dict):
        root = {}
        eco.d["events"] = root
    guilds = root.get("guilds")
    if not isinstance(guilds, dict):
        guilds = {}
        root["guilds"] = guilds
    return root


def _state(eco: "Economy", guild_id) -> dict:
    guilds = _root(eco)["guilds"]
    gid = str(guild_id or 0)
    state = guilds.get(gid)
    if not isinstance(state, dict):
        state = {}
        guilds[gid] = state
    if not isinstance(state.get("history"), list):
        state["history"] = []
    active = state.get("active")
    if active is not None and not isinstance(active, dict):
        state["active"] = None
    return state


def _archive(eco: "Economy", state: dict, reason: str) -> dict | None:
    active = state.get("active")
    if not isinstance(active, dict):
        state["active"] = None
        return None
    active = dict(active)
    active["ended"] = _ts()
    active["reason"] = reason
    state["history"].append(active)
    del state["history"][:-50]
    state["active"] = None
    eco.save()
    return active


def current(eco: "Economy", guild_id) -> dict | None:
    """Активное событие или None. Просроченное событие архивируется."""
    state = _state(eco, guild_id)
    active = state.get("active")
    if not isinstance(active, dict):
        return None
    if _num(active.get("ends")) and _now() >= _num(active.get("ends")):
        _archive(eco, state, "expired")
        return None
    return active


def multiplier(eco: "Economy", guild_id, field: str) -> float:
    active = current(eco, guild_id)
    if not active:
        return 1.0
    value = _num(active.get(field), 1.0)
    return value if value >= 0 else 1.0


def salary_mult(eco: "Economy", guild_id) -> float:
    return multiplier(eco, guild_id, "salary")


def shop_mult(eco: "Economy", guild_id) -> float:
    return multiplier(eco, guild_id, "shop")


def tax_mult(eco: "Economy", guild_id) -> float:
    return multiplier(eco, guild_id, "tax")


def start(eco: "Economy", guild_id, key=None, hours=None, by=None) -> dict:
    state = _state(eco, guild_id)
    if isinstance(state.get("active"), dict) and current(eco, guild_id):
        raise ValueError("На сервере уже идёт событие — сначала останови его.")
    template = None
    if key:
        norm = " ".join(str(key).split()).casefold().replace("ё", "е")
        template = TEMPLATE_MAP.get(ALIASES.get(norm, norm))
        if template is None:
            names = ", ".join(item["key"] for item in TEMPLATES)
            raise ValueError(f"Неизвестное событие. Доступны: {names}.")
    else:
        template = random.choice(TEMPLATES)
    if hours is None:
        hours = eco.setting(guild_id, "событие.длительность")
    try:
        hours = int(round(_num(hours)))
    except (TypeError, ValueError):
        hours = 24
    if hours < 1 or hours > 720:
        raise ValueError("Длительность события — от 1 до 720 часов.")
    now = _now()
    active = {
        "key": template["key"], "name": template["name"],
        "desc": template["desc"], "salary": template["salary"],
        "shop": template["shop"], "tax": template["tax"],
        "started": now, "ends": now + hours * 3600, "hours": hours,
        "by": str(by or ""),
    }
    state["active"] = active
    eco.save()
    return dict(active, left=hours * 3600)


def stop(eco: "Economy", guild_id) -> dict | None:
    state = _state(eco, guild_id)
    return _archive(eco, state, "stopped")


def status(eco: "Economy", guild_id) -> dict:
    active = current(eco, guild_id)
    state = _state(eco, guild_id)
    left = 0
    if active:
        left = max(0, int(_num(active.get("ends")) - _now()))
    return {"active": active, "left": left, "history": state["history"][-10:]}
