# -*- coding: utf-8 -*-
"""Реестр настроек сервера: значения экономики, доступ и кулдауны команд.

Модуль не зависит от economy.py, чтобы его могли импортировать и экономика,
и Discord-бот. Все значения хранятся в Economy.d["settings"]["guilds"].
"""
from __future__ import annotations

import math
import re

MAX_COOLDOWN = 2_592_000  # 30 дней

LEVELS = ("все", "регулятор", "админ", "выкл")
LEVEL_LABELS = {
    "все": "Все",
    "регулятор": "Регуляторы",
    "админ": "Админы",
    "выкл": "Выключено",
}
LEVEL_ALIASES = {
    "все": "все", "всем": "все", "all": "все", "everyone": "все",
    "регулятор": "регулятор", "регуляторы": "регулятор", "рег": "регулятор",
    "regulator": "регулятор", "regulators": "регулятор",
    "админ": "админ", "админы": "админ", "администрация": "админ",
    "admin": "админ", "administrator": "админ",
    "выкл": "выкл", "выключено": "выкл", "нет": "выкл", "off": "выкл",
    "none": "выкл", "disable": "выкл", "disabled": "выкл",
}

# Ключ команды -> описание. Ключи уже нормализованы (ё -> е, разделители -> точка).
COMMANDS = {
    "хелп": {"display": "!хелп", "label": "Помощь", "emoji": "📖",
             "level": "все", "category": "Основное"},
    "баланс": {"display": "!баланс", "label": "Баланс", "emoji": "💵",
               "level": "все", "category": "Экономика"},
    "перевод": {"display": "!перевод", "label": "Переводы", "emoji": "💸",
                "level": "все", "category": "Экономика"},
    "работа": {"display": "!работа", "label": "Работа", "emoji": "💼",
               "level": "все", "category": "Экономика"},
    "бонус": {"display": "!бонус", "label": "Ежедневный бонус", "emoji": "🎁",
              "level": "все", "category": "Экономика"},
    "топ": {"display": "!топ", "label": "Рейтинги", "emoji": "🏆",
            "level": "все", "category": "Экономика"},
    "магазин": {"display": "!магазин", "label": "Магазин", "emoji": "🛒",
                "level": "все", "category": "Экономика"},
    "магазин.управление": {"display": "!магазин добавить/удалить",
                           "label": "Управление магазином", "emoji": "🛒",
                           "level": "регулятор", "category": "Экономика"},
    "лотерея": {"display": "!лотерея", "label": "Лотерея", "emoji": "🎲",
                "level": "все", "category": "Развлечения"},
    "лотерея.управление": {"display": "!лотерея розыгрыш",
                           "label": "Управление лотереей", "emoji": "🎲",
                           "level": "регулятор", "category": "Развлечения"},
    "выборы": {"display": "!выборы", "label": "Выборы", "emoji": "🗳",
               "level": "все", "category": "Развлечения"},
    "выборы.управление": {"display": "!выборы старт/стоп",
                          "label": "Управление выборами", "emoji": "🗳",
                          "level": "регулятор", "category": "Развлечения"},
    "дивиденды": {"display": "!дивиденды", "label": "Дивиденды", "emoji": "💰",
                  "level": "все", "category": "Бизнес"},
    "кредит": {"display": "!кредит", "label": "Кредиты", "emoji": "💳",
               "level": "все", "category": "Экономика"},
    "вклад": {"display": "!вклад", "label": "Вклады", "emoji": "🏦",
              "level": "все", "category": "Экономика"},
    "аукцион": {"display": "!аукцион", "label": "Аукцион", "emoji": "🔨",
                "level": "все", "category": "Развлечения"},
    "аукцион.управление": {"display": "!аукцион лот/итоги",
                           "label": "Управление аукционом", "emoji": "🔨",
                           "level": "регулятор", "category": "Развлечения"},
    "событие": {"display": "!событие", "label": "События", "emoji": "🎲",
                "level": "все", "category": "Развлечения"},
    "событие.управление": {"display": "!событие старт/стоп",
                           "label": "Управление событиями", "emoji": "🎲",
                           "level": "регулятор", "category": "Развлечения"},
    "банк": {"display": "!банк", "label": "Банки", "emoji": "🏦",
             "level": "все", "category": "Экономика"},
    "банк.создать": {"display": "!банк создать", "label": "Создание банка",
                     "emoji": "🏦", "level": "регулятор", "category": "Экономика"},
    "счет": {"display": "!счёт", "label": "Банковский счёт", "emoji": "🏦",
             "level": "все", "category": "Экономика"},
    "украсть": {"display": "!украсть", "label": "Воровство", "emoji": "🕵️",
                "level": "все", "category": "Экономика"},
    "бизреестр": {"display": "!бизреестр", "label": "Реестр компаний",
                  "emoji": "🏢", "level": "все", "category": "Бизнес"},
    "бизреестр.управление": {"display": "!бизреестр (управление)",
                             "label": "Управление компаниями", "emoji": "🏢",
                             "level": "регулятор", "category": "Бизнес"},
    "биржа": {"display": "!биржа", "label": "Биржа", "emoji": "📊",
              "level": "все", "category": "Биржа"},
    "биржа.управление": {"display": "!биржа старт/стоп/цена",
                         "label": "Управление биржей", "emoji": "📊",
                         "level": "регулятор", "category": "Биржа"},
    "внж": {"display": "!внж", "label": "ВНЖ", "emoji": "🛂",
            "level": "все", "category": "ВНЖ"},
    "внж.управление": {"display": "!внж цена/выдать/забрать",
                       "label": "Управление ВНЖ", "emoji": "🛂",
                       "level": "регулятор", "category": "ВНЖ"},
    "партия": {"display": "!партия", "label": "Партии", "emoji": "🎉",
               "level": "все", "category": "Партии"},
    "партия.управление": {"display": "!партия управление",
                          "label": "Управление партиями", "emoji": "🎉",
                          "level": "регулятор", "category": "Партии"},
    "цб": {"display": "!цб", "label": "Госбюджет", "emoji": "🏛",
           "level": "регулятор", "category": "Регулирование"},
    "арест": {"display": "!арест", "label": "Арест", "emoji": "🚔",
              "level": "регулятор", "category": "Регулирование"},
    "налог": {"display": "!налог", "label": "Налоги", "emoji": "🏛",
              "level": "регулятор", "category": "Регулирование"},
    "выдать": {"display": "!выдать", "label": "Выдача денег", "emoji": "💸",
               "level": "админ", "category": "Администрирование"},
    "рег": {"display": "!рег", "label": "Регуляторы", "emoji": "🔐",
            "level": "админ", "category": "Администрирование"},
    "настройки": {"display": "!настройки", "label": "Настройки", "emoji": "⚙️",
                  "level": "админ", "category": "Администрирование"},
}

# Эти команды нельзя открыть никому, кроме администрации.
LOCKED = {"рег", "настройки"}

COMMAND_ALIASES = {
    "помощь": "хелп", "команды": "хелп", "хэлп": "хелп", "гайд": "хелп",
    "банки": "банк", "банк.открыть": "банк.создать",
    "счет.открыть": "счет", "счет.закрыть": "счет",
    "счет.снять": "счет", "счет.пополнить": "счет",
    "кража": "украсть", "ограбить": "украсть", "воровство": "украсть",
    "перевести": "перевод", "перевод.денег": "перевод", "пей": "перевод",
    "pay": "перевод", "transfer": "перевод",
    "зарплата": "работа", "работать": "работа", "job": "работа",
    "налоги": "налог", "налог.собрать": "налог", "tax": "налог",
    "рейтинг": "топ", "топ.богатых": "топ", "top": "топ",
    "дейли": "бонус", "ежедневно": "бонус", "daily": "бонус",
    "магаз": "магазин", "shop": "магазин", "store": "магазин",
    "магазин.добавить": "магазин.управление",
    "магазин.удалить": "магазин.управление",
    "магазин.цена": "магазин.управление",
    "магазин.админ": "магазин.управление",
    "лот": "лотерея", "lottery": "лотерея",
    "лотерея.розыгрыш": "лотерея.управление",
    "лотерея.тираж": "лотерея.управление",
    "лотерея.админ": "лотерея.управление",
    "выборы.старт": "выборы.управление",
    "выборы.стоп": "выборы.управление",
    "выборы.итоги": "выборы.управление",
    "выборы.роль": "выборы.управление",
    "выборы.админ": "выборы.управление",
    "дивиденды.выплатить": "дивиденды", "div": "дивиденды",
    "займ": "кредит", "loan": "кредит", "кредит.взять": "кредит",
    "кредит.погасить": "кредит", "кредит.оплатить": "кредит",
    "депозит": "вклад", "deposit": "вклад", "вклад.открыть": "вклад",
    "вклад.пополнить": "вклад", "вклад.закрыть": "вклад",
    "аук": "аукцион", "auction": "аукцион",
    "аукцион.лот": "аукцион.управление",
    "аукцион.создать": "аукцион.управление",
    "аукцион.итоги": "аукцион.управление",
    "аукцион.отмена": "аукцион.управление",
    "аукцион.админ": "аукцион.управление",
    "события": "событие", "event": "событие", "events": "событие",
    "событие.старт": "событие.управление",
    "событие.стоп": "событие.управление",
    "событие.админ": "событие.управление",
    "бизнес": "бизреестр", "компании": "бизреестр",
    "бизреестр.привязать": "бизреестр.управление",
    "бизреестр.закрыть": "бизреестр.управление",
    "бизреестр.открыть": "бизреестр.управление",
    "бизреестр.передать": "бизреестр.управление",
    "бизреестр.пересчитать": "бизреестр.управление",
    "бизреестр.удалить": "бизреестр.управление",
    "бизреестр.очистить": "бизреестр.управление",
    "бизнес.управление": "бизреестр.управление",
    "биржа.старт": "биржа.управление", "биржа.стоп": "биржа.управление",
    "биржа.цена": "биржа.управление", "биржа.админ": "биржа.управление",
    "внж.цена": "внж.управление", "внж.выдать": "внж.управление",
    "внж.забрать": "внж.управление", "внж.админ": "внж.управление",
    "партии": "партия", "парт": "партия", "party": "партия",
    "parties": "партия", "партия.список": "партия",
    "партия.создать": "партия", "партия.вступить": "партия",
    "партия.выйти": "партия", "партия.название": "партия",
    "партия.описание": "партия", "партия.участники": "партия",
    "партия.добавить": "партия", "партия.исключить": "партия",
    "партия.передать": "партия", "партия.удалить": "партия",
    "партия.открыть": "партия", "партия.закрыть": "партия",
    "партия.админ": "партия.управление",
    "регулятор": "рег", "регуляторы": "рег",
    "выдача": "выдать", "начислить": "выдать",
    "настройка": "настройки", "конфиг": "настройки", "сет": "настройки",
    "settings": "настройки", "cfg": "настройки",
    "арестовать": "арест", "цб": "цб",
}

COOLDOWN_DEFAULTS = {"украсть": 600, "работа": 4 * 3600, "бонус": 86400}

VALUE_SPECS = {
    "кража.минимум": {
        "label": "Минимальная сумма кражи", "default": 100, "min": 1,
        "max": 10_000_000, "kind": "int", "unit": "в.р.",
        "category": "🕵️ Кража",
        "aliases": ("кража.мин", "кража.минимальная", "theft.min",
                    "theft.minimum"),
    },
    "кража.шанс_макс": {
        "label": "Максимальный шанс кражи", "default": 70, "min": 0,
        "max": 100, "kind": "int", "unit": "%",
        "category": "🕵️ Кража",
        "aliases": ("кража.шанс", "кража.макс", "theft.chance.max",
                    "theft.chance"),
    },
    "кража.шанс_мин": {
        "label": "Минимальный шанс кражи", "default": 30, "min": 0,
        "max": 100, "kind": "int", "unit": "%",
        "category": "🕵️ Кража",
        "aliases": ("кража.мин.шанс", "theft.chance.min"),
    },
    "кража.штраф": {
        "label": "Штраф при провале", "default": 25, "min": 0,
        "max": 100, "kind": "int", "unit": "%",
        "category": "🕵️ Кража",
        "aliases": ("кража.процент", "кража.штраф.процент", "theft.fine",
                    "theft.fine.rate"),
    },
    "кража.штраф_мин": {
        "label": "Минимальная компенсация жертве", "default": 100,
        "min": 0, "max": 10_000_000, "kind": "int", "unit": "в.р.",
        "category": "🕵️ Кража",
        "aliases": ("кража.компенсация", "кража.компенсация.мин",
                    "theft.fine.min"),
    },
    "внж.цена": {
        "label": "Цена ВНЖ", "default": 50_000, "min": 1,
        "max": 100_000_000, "kind": "int", "unit": "в.р.",
        "category": "🛂 ВНЖ",
        "aliases": ("внж.стоимость", "внж.price", "residence.price"),
    },
    "внж.роль": {
        "label": "Роль ВНЖ", "default": 0, "min": 0,
        "max": 18_446_744_073_709_551_615, "kind": "role", "unit": "",
        "category": "🛂 ВНЖ",
        "aliases": ("внж.role", "residence.role", "роль.внж",
                    "внж.роль_выдачи"),
    },
    "биржа.комиссия": {
        "label": "Комиссия биржи", "default": 1, "min": 0, "max": 50,
        "kind": "float", "unit": "%", "category": "📊 Биржа",
        "aliases": ("биржа.процент", "market.commission", "market.fee"),
    },
    "биржа.сессия": {
        "label": "Длительность сессии", "default": 7, "min": 1,
        "max": 365, "kind": "int", "unit": "дн.", "category": "📊 Биржа",
        "aliases": ("биржа.дней", "биржа.дни", "market.days",
                    "market.session"),
    },
    "выдать.максимум": {
        "label": "Лимит одной выдачи", "default": 0, "min": 0,
        "max": 1_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "💸 Выдача",
        "aliases": ("выдать.лимит", "выдача.лимит", "grant.max",
                    "grant.limit"),
    },
    "партия.пошлина": {
        "label": "Пошлина за создание партии", "default": 0, "min": 0,
        "max": 100_000_000, "kind": "int", "unit": "в.р.",
        "category": "🎉 Партии",
        "aliases": ("партии.пошлина", "партия.взнос", "партии.взнос",
                    "party.fee", "parties.fee"),
    },
    "перевод.комиссия": {
        "label": "Комиссия за перевод", "default": 1, "min": 0, "max": 50,
        "kind": "float", "unit": "%", "category": "💸 Экономика",
        "aliases": ("перевод.процент", "перевод.налог", "transfer.fee",
                    "transfer.commission"),
    },
    "работа.зарплата": {
        "label": "Зарплата за работу", "default": 2000, "min": 1,
        "max": 1_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "💼 Работа",
        "aliases": ("работа.доход", "зарплата", "job.salary"),
    },
    "налог.ставка": {
        "label": "Ставка налога на богатство", "default": 0, "min": 0,
        "max": 50, "kind": "float", "unit": "%", "category": "🏛 Налоги",
        "aliases": ("налог.процент", "налог.ставка_богатства",
                    "tax.rate", "tax.wealth"),
    },
    "налог.порог": {
        "label": "Необлагаемый порог", "default": 0, "min": 0,
        "max": 1_000_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "🏛 Налоги",
        "aliases": ("налог.минимум", "налог.порог_богатства",
                    "tax.threshold", "tax.min"),
    },
    "бонус.сумма": {
        "label": "Ежедневный бонус", "default": 500, "min": 1,
        "max": 1_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "🎁 Бонус",
        "aliases": ("бонус.размер", "дейли.сумма", "daily.amount",
                    "bonus.amount"),
    },
    "лотерея.билет": {
        "label": "Цена билета лотереи", "default": 500, "min": 1,
        "max": 1_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "🎲 Лотерея",
        "aliases": ("лотерея.цена", "лот.билет", "lottery.ticket",
                    "lottery.price"),
    },
    "лотерея.комиссия": {
        "label": "Комиссия лотереи в казну", "default": 10, "min": 0,
        "max": 50, "kind": "float", "unit": "%", "category": "🎲 Лотерея",
        "aliases": ("лотерея.процент", "лот.комиссия", "lottery.fee",
                    "lottery.commission"),
    },
    "кредит.ставка": {
        "label": "Ставка по кредиту", "default": 10, "min": 0, "max": 100,
        "kind": "float", "unit": "%", "category": "💳 Банк",
        "aliases": ("кредит.процент", "займ.ставка", "loan.rate"),
    },
    "кредит.лимит": {
        "label": "Максимальный кредит", "default": 100_000, "min": 1_000,
        "max": 1_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "💳 Банк",
        "aliases": ("кредит.максимум", "займ.лимит", "loan.limit"),
    },
    "вклад.ставка": {
        "label": "Ставка по вкладу за сутки", "default": 0.5, "min": 0,
        "max": 10, "kind": "float", "unit": "%/сутки", "category": "💳 Банк",
        "aliases": ("вклад.процент", "депозит.ставка", "deposit.rate"),
    },
    "вклад.максимум": {
        "label": "Максимальный вклад", "default": 1_000_000, "min": 1_000,
        "max": 1_000_000_000_000, "kind": "int", "unit": "в.р.",
        "category": "💳 Банк",
        "aliases": ("вклад.лимит", "депозит.максимум", "deposit.limit"),
    },
    "аукцион.длительность": {
        "label": "Длительность аукциона", "default": 3, "min": 1, "max": 30,
        "kind": "int", "unit": "дн.", "category": "🔨 Аукцион",
        "aliases": ("аукцион.дни", "аук.длительность", "auction.days"),
    },
    "событие.длительность": {
        "label": "Длительность события", "default": 24, "min": 1,
        "max": 720, "kind": "int", "unit": "ч", "category": "🎲 События",
        "aliases": ("событие.часы", "события.длительность", "event.hours"),
    },
}

CATEGORIES = ("🕵️ Кража", "🛂 ВНЖ", "📊 Биржа", "💸 Выдача", "🎉 Партии",
              "💸 Экономика", "💼 Работа", "🏛 Налоги", "🎁 Бонус",
              "🎲 Лотерея", "💳 Банк", "🔨 Аукцион", "🎲 События")


def _norm(text) -> str:
    s = str(text or "").strip().casefold().replace("ё", "е")
    s = re.sub(r"[\s_\-:/]+", ".", s)
    return s.strip(".")


def _build_value_aliases() -> dict[str, str]:
    out = {}
    for key, spec in VALUE_SPECS.items():
        out[_norm(key)] = key
        for alias in spec.get("aliases", ()):
            out[_norm(alias)] = key
    return out


VALUE_ALIASES = _build_value_aliases()


def resolve_value_key(text) -> str | None:
    return VALUE_ALIASES.get(_norm(text))


def resolve_command_key(text) -> str | None:
    raw = _norm(text)
    if raw in COMMAND_ALIASES:
        return COMMAND_ALIASES[raw]
    if raw in COMMANDS:
        return raw
    return None


def command_key(name) -> str | None:
    """Нормализует qualified_name команды Discord в ключ настроек."""
    return resolve_command_key(name)


def resolve_level(text) -> str | None:
    raw = _norm(text).strip("@")
    return LEVEL_ALIASES.get(raw)


def format_value(key: str, value) -> str:
    spec = VALUE_SPECS.get(key)
    if not spec:
        return str(value)
    value = coerce_value(key, value)
    if key == "выдать.максимум" and not value:
        return "без лимита"
    if key == "партия.пошлина" and not value:
        return "бесплатно"
    if spec["kind"] == "role":
        return f"<@&{int(value)}>" if value else "авто"
    if spec["kind"] == "float":
        shown = f"{value:g}"
    else:
        shown = f"{int(value):,}".replace(",", " ")
    unit = spec.get("unit", "")
    if unit == "%":
        return f"{shown}%"
    if unit == "дн.":
        return f"{shown} дн."
    if unit == "в.р.":
        return f"{shown} в.р."
    return f"{shown} {unit}".strip()


def coerce_value(key: str, raw):
    spec = VALUE_SPECS.get(key)
    if not spec:
        raise KeyError(f"Неизвестная настройка: {key}")
    if spec["kind"] == "role":
        if raw is None or raw == "":
            return 0
        if isinstance(raw, str):
            text = raw.strip().casefold()
            if text in ("", "0", "авто", "auto", "сброс", "reset",
                        "поумолчанию", "по умолчанию", "default",
                        "нет", "выкл", "off"):
                return 0
            match = re.search(r"\d+", text)
            if not match:
                raise ValueError(
                    "Укажи роль через @упоминание или её ID.")
            role_id = int(match.group(0))
        else:
            try:
                role_id = int(raw)
            except (TypeError, ValueError):
                raise ValueError(
                    "Укажи роль через @упоминание или её ID.") from None
        if role_id <= 0:
            return 0
        if role_id > spec["max"]:
            raise ValueError(f"{spec['label']}: слишком большой ID роли.")
        return role_id
    if isinstance(raw, str):
        text = raw.strip().casefold().replace(" ", "").replace(",", ".")
        for suffix in ("в.р.", "в.р", "вр", "%", "дн.", "дней", "дн"):
            if text.endswith(suffix):
                text = text[: -len(suffix)]
        if key == "выдать.максимум" and text in ("выкл", "off", "нет", "безлимита"):
            text = "0"
        try:
            value = float(text)
        except ValueError:
            raise ValueError(f"«{raw}» — не число.") from None
    else:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError("Значение должно быть числом.") from None
    if not math.isfinite(value):
        raise ValueError("Значение должно быть конечным числом.")
    if spec["kind"] == "int":
        value = int(round(value))
    else:
        value = round(value, 2)
    if value < spec["min"] or value > spec["max"]:
        lo = format_value(key, spec["min"]) if spec["min"] else "0"
        hi = format_value(key, spec["max"])
        raise ValueError(f"{spec['label']}: допустимо от {lo} до {hi}.")
    return value


def parse_seconds(text) -> int:
    raw = str(text or "").strip().casefold().replace(" ", "")
    if raw in ("0", "выкл", "off", "нет", "сброс", "reset"):
        return 0
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)([a-zа-я]*)", raw)
    if not match:
        raise ValueError("Укажи секунды: `600`, `10м`, `1ч` или `0`.")
    value = float(match.group(1).replace(",", "."))
    suffix = match.group(2)
    if suffix in ("м", "мин", "m", "min", "minutes"):
        value *= 60
    elif suffix in ("ч", "час", "h", "hour", "hours"):
        value *= 3600
    elif suffix in ("д", "дн", "d", "day", "days"):
        value *= 86_400
    elif suffix not in ("", "с", "сек", "s", "sec", "seconds"):
        raise ValueError("Не понимаю единицу времени. Используй `с`, `м`, `ч` или `д`.")
    seconds = int(round(value))
    if seconds < 0:
        raise ValueError("Кулдаун не может быть отрицательным.")
    if seconds > MAX_COOLDOWN:
        raise ValueError("Максимальный кулдаун — 30 дней.")
    return seconds


def default_level(key: str) -> str:
    return COMMANDS.get(key, {}).get("level", "все")
