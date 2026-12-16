#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Discord-бот экономики Вамушии."""
from __future__ import annotations

import asyncio
import os
import random
import re
import socket
import time
from pathlib import Path

import discord
from discord.ext import commands

import business
import civic
import events
import market
import settings
from economy import (AccountError, Economy, InsufficientFunds, PartyError,
                     ResidenceError, WalletError, fmt, fmt_wait,
                     num, parse_amount)

DATA = Path(os.getenv("GOV_DATA") or (Path(__file__).resolve().parent / "data" / "gov_data.json"))
ADMIN_ROLE = int(os.getenv("ADMIN_ROLE_ID", "1571220473088581765"))
OWNER_ROLE = int(os.getenv("OWNER_ROLE_ID", "1571167095713042492"))
BANK_OWNER_ROLE = int(os.getenv("BANK_OWNER_ROLE_ID", "1571178543034142720"))
BANK_BIND_ROLE = int(os.getenv("BANK_BIND_ROLE_ID", "1571182027246669914"))
BANK_BIND_ROLE_NAME = os.getenv("BANK_BIND_ROLE_NAME", "Клиент банка")
BANKRUPT_ROLE = int(os.getenv("BANKRUPT_ROLE_ID", "1571181686530773163"))
RESIDENCE_ROLE_ID = int(os.getenv("RESIDENCE_ROLE_ID") or 0)
RESIDENCE_ROLE_NAME = os.getenv("RESIDENCE_ROLE_NAME", "ВНЖ")

BOT_VERSION = "2.1.0"
BOT_STARTED = time.time()
INSTANCE_ID = f"{socket.gethostname()}:{os.getpid()}"


def _env_ints(name: str) -> set[int]:
    out: set[int] = set()
    for part in (os.getenv(name) or "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


def _norm_role_name(name) -> str:
    text = str(name or "").strip().lstrip("@").casefold().replace("ё", "е")
    cleaned = "".join(ch if ch.isalnum() or ch in " _-" else " " for ch in text)
    return " ".join(cleaned.split())


REGULATOR_ROLE_IDS = _env_ints("REGULATOR_ROLE_IDS")
REGULATOR_ROLE_NAMES = {
    _norm_role_name(part)
    for part in os.getenv(
        "REGULATOR_ROLE_NAMES", "・Центробанк,💱・Министр финансов"
    ).split(",")
    if part.strip()
}

STYLES = {
    "PRIMARY": discord.ButtonStyle.primary,
    "SECONDARY": discord.ButtonStyle.secondary,
    "SUCCESS": discord.ButtonStyle.success,
    "DANGER": discord.ButtonStyle.danger,
}

HELP_PAGES = [
    ("start", "🧭 Старт", "3498db",
     "**Префикс команд:** `!`\n"
     "**Валюта:** виртуальные рубли (**в.р.**)\n\n"
     "**🚀 Как начать**\n"
     "1. `!баланс` — профиль, капитал и кнопки банка\n"
     "2. `!банк` — список банков; админ: `!банк создать`\n"
     "3. `!счёт открыть` — привязать банковский счёт\n"
     "4. `!счёт пополнить <сумма|все>` — внести наличные\n"
     "5. `!биржа 1` — котировки и Индекс-5\n"
     "6. `!бизреестр` — компании сервера\n\n"
     "**📌 Важно**\n"
     "• Банкротам запрещены все экономические операции.\n"
     "• Кнопки живут 15 минут: после рестарта открой сообщение заново.\n"
     "• ID компании — 13 символов, виден в `!бизреестр`.\n"
     "• Если на команду отвечают два окна — запущено две копии бота: `!версия` покажет экземпляр.\n\n"
     "**📖 Разделы помощи**\n"
     "`!хелп` — этот гайд\n"
     "`!хелп старт` · `!хелп бюджет` · `!хелп баланс` · `!хелп бизнес` · `!хелп биржа` · `!хелп внж` · `!хелп партии` · `!хелп кредиты` · `!хелп аукцион` · `!хелп магазин` · `!хелп рег` · `!хелп настройки`\n"
     "`!версия` — версия, экземпляр, путь к данным и диагностика дублей"),
    ("budget", "🏛 Госбюджет", "3498db",
     "**`!цб`** — единый дашборд из 7 блоков без страниц\n"
     "курс и инфляция · ВВП и ППС · реальная зарплата · эмиссия · "
     "средняя акция · налог/индексы/ставка ЦБ · статьи бюджета\n"
     "**`!цб ко`** — пересчитать компании\n"
     "**`!цб люди`** — пересчитать богатство и роли (топ-25)\n"
     "**`!цб рп <ключ> <значение>`** — служебные РП-показатели\n\n"
     "**🏦 Эмиссия ЦБ**\n"
     "**`!цб эмиссия`** — наличные, безнал, денежная масса и инфляция\n"
     "**`!цб эмиссия наличные +<сумма>`** — выпуск наличных\n"
     "**`!цб эмиссия безнал +<сумма>`** — выпуск безналичных\n"
     "**`!цб эмиссия наличные -<сумма>`** — изъятие\n"
     "Эмиссия влияет на денежную массу и инфляцию. Казна в неё не входит.\n\n"
     "**💰 Казна и статьи бюджета**\n"
     "**`!цб казна`** — свободный остаток казны\n"
     "**`!цб казна +<сумма>`** / **`!цб казна -<сумма>`** — пополнить/изъять\n"
     "**`!цб статья`** — статьи, остатки и движение денег\n"
     "**`!цб статья выделить <статья> <сумма>`** — зарезервировать из казны\n"
     "**`!цб статья снять <статья> [сумма|все] [@кому]`** — вернуть в казну\n"
     "**`!цб статья обнулить <статья> [@кому]`** — опустошить статью в казну; создаётся чек\n"
     "**`!цб статья расход <статья> <сумма> [@кому] [назначение]`** — списать расход\n"
     "**`!цб статья отчёт [статья] [N]`** · **`!цб отчёт`** — отчёт о тратах\n"
     "**`!цб чеки`** · **`!цб чек <номер> [@кому]`** — список чеков и передача чека\n"
     "**`!чек <номер>`** — посмотреть чек (доступно всем)\n"
     "**`!цб статья добавить <название>`** — своя статья\n"
     "Стартовые статьи: зарплаты, бонусы, кредиты, проценты, выдачи, прочее.\n"
     "Выплаты берутся сначала из статьи, затем из свободной казны.\n\n"
     "**`!цб миграция`** — перенести старые атрибуты Juniper\n"
     "**`!цб население N`** — задать население DS\n\n"
     "Зарплаты, бонусы, кредиты, проценты по вкладам и `!выдать` "
     "списываются из казны/статей. Если денег нет, выплаты блокируются — "
     "новые деньги не создаются (кроме `!украсть`).\n\n"
     "**🔒 Арест — администрация и регуляторы**\n"
     "**`!арест @человек <сумма|все>`** — списать наличные, затем счёт; остаток в резерв\n"
     "**`!арест вернуть @человек <сумма|все>`** — вернуть из резерва наличными\n\n"
     "**🏛 Налог на богатство**\n"
     "**`!налог`** — ставка, порог и история сборов\n"
     "**`!налог ставка <процент>`** · **`!налог порог <сумма>`**\n"
     "**`!налог собрать`** — взыскать со всех счетов в госбюджет"),
    ("wallet", "💵 Баланс и счёт", "2ecc71",
     "**`!баланс`** — финансовый профиль:\n"
     "совокупный капитал, наличные, резерв, счёт, компании и портфель.\n"
     "Показывает роль клиента банка и список ролей с окладом.\n"
     "Кнопки: «Привязать банк», «Сменить банк», «Отвязать банк».\n\n"
     "**`!банк`** — список банков с лицензией\n"
     "**`!банк создать <название> [@владелец]`** — создать банк (админ/регулятор)\n"
     "**`!банк роль [@роль|сброс]`** — роль клиента банка (админ/регулятор)\n"
     "**`!счёт`** — справка по счёту\n"
     "**`!счёт открыть [ID банка]`** — открыть счёт; без ID — первый банк с лицензией\n"
     "**`!счёт закрыть`** — закрыть счёт (нулевой баланс, без долга)\n"
     "**`!счёт снять <сумма|все>`** — снять со счёта\n"
     "**`!счёт пополнить <сумма|все>`** — внести наличные\n\n"
     "**🕵️ Воровство**\n"
     "**`!украсть @человек <сумма|все>`** (алиасы `!ограбить`, `!воровство`)\n"
     "• крадутся только наличные; счёт и резерв защищены\n"
     "• минимум, шансы, штраф и кулдаун задаются в `!настройки`\n"
     "• по умолчанию: минимум 100 в.р., шанс 70% → 30%, кулдаун 10 минут\n"
     "• при провале компенсация жертве: 25% суммы, минимум 100 в.р. (наличные → счёт)\n\n"
     "**💼 Доходы и переводы**\n"
     "**`!работа`** — случайная зарплата из статьи «Зарплаты»/казны\n"
     "**`!работа инфо`** — диапазон и кулдаун смены\n"
     "**`!зп`** или **`!зп @роль`** — забрать оклад наличными, проверить `!баланс`\n"
     "**`!зп список`** — все роли с окладом, суммы и сроки выплат\n"
     "**`!бонус`** — ежедневный бонус из казны, серия до ×2\n"
     "**`!перевод @человек <сумма>`** — перевод с комиссией 1%\n"
     "**`!топ`** — топ по капиталу; ещё `!топ наличные`, "
     "`!топ компании`, `!топ партии`\n\n"
     "**🔒 Настройка работы**\n"
     "**`!работа минимум <сумма>`** · **`!работа максимум <сумма>`** — общий диапазон\n"
     "**`!работа сумма <сумма>`** — фиксированная зарплата\n"
     "**`!работа кулдаун <4ч|0>`** — кулдаун общего диапазона\n"
     "**`!зп добавить @роль 2500 2д`** — оклад раз в два дня\n"
     "**`!зп удалить @роль`** — убрать оклад"),
    ("business", "🏢 Бизнес", "9b59b6",
     "**`!бизреестр`** — реестр компаний\n"
     "**`!бизреестр <страница>`** — страница реестра\n"
     "**`!бизреестр <ID>`** — карточка компании\n"
     "**`!бизреестр помощь`** — краткая справка\n\n"
     "**🔒 Администрация и регуляторы**\n"
     "**`!бизреестр привязать <ID> [код]`** — привязать лицензию (8 символов)\n"
     "**`!бизреестр закрыть <ID>`** — остановить торги\n"
     "**`!бизреестр открыть <ID>`** — вернуть компанию\n"
     "**`!бизреестр передать <ID> @человек`** — сменить владельца\n"
     "**`!бизреестр пересчитать <ID>`** — выдать акции без выпуска\n"
     "**`!бизреестр удалить <ID>`** — удалить компанию\n"
     "**`!бизреестр очистить`** — убрать компании без владельца и акций\n\n"
     "Компания без лицензии заморожена. При капитале ниже 100 в.р. закрывается через неделю."),
    ("market", "📊 Биржа", "f1c40f",
     "**`!биржа`** — помощь по бирже\n"
     "**`!биржа 1`** — котировки и Индекс-5\n"
     "**`!биржа <ID>`** — карточка акции\n"
     "**`!биржа купить <ID> <кол-во>`** — покупка через банковский счёт\n"
     "**`!биржа продать <ID> <кол-во>`** — продажа\n\n"
     "**🔒 Администрация и регуляторы**\n"
     "**`!биржа старт [дней]`** — открыть сессию (по умолчанию 7)\n"
     "**`!биржа стоп`** — закрыть сессию\n"
     "**`!биржа цена <ID> <+N|-N|=N|+N%|-N%>`** — изменить цену\n\n"
     "Комиссия (по умолчанию 1%, настраивается) уходит в госбюджет. Покупка более 50% акций передаёт контроль над компанией; лицензию нужно привязать заново. Индекс-5 = 1000 × текущая сумма топ-5 / сумма топ-5 на открытии."),
    ("residence", "🛂 ВНЖ", "e67e22",
     "**`!внж`** — статус и цена ВНЖ\n"
     "**`!внж купить`** — купить ВНЖ\n"
     "Оплата: сначала наличные, затем банковский счёт.\n"
     "После покупки выдаётся роль **ВНЖ**.\n\n"
     "**🔒 Администрация и регуляторы**\n"
     "**`!внж цена <сумма>`** — установить цену\n"
     "**`!внж роль @роль`** — какую роль выдавать с ВНЖ\n"
     "**`!внж роль сброс`** — авто (роль из настроек/`ВНЖ`)\n"
     "**`!внж выдать @человек`** — выдать бесплатно\n"
     "**`!внж забрать @человек`** — отозвать ВНЖ"),
    ("access", "🔐 Регуляторы", "e74c3c",
     "**Кто может регулировать**\n"
     "Администрация сервера и роли **Центробанк** / **Министр финансов**.\n"
     "Роли настраиваются под любой сервер.\n\n"
     "**`!рег`** — текущие роли регуляторов\n"
     "**`!рег роль @роль [@роль…]`** — задать список\n"
     "**`!рег добавить @роль`** — добавить роль\n"
     "**`!рег убрать @роль`** — убрать роль\n"
     "**`!рег сброс`** — вернуть роли по умолчанию\n\n"
     "**🔒 Только администрация**\n"
     "**`!выдать <сумма>`** — выдать деньги себе (из казны)\n"
     "**`!выдать @человек <сумма>`** — выдать другому (из казны)\n\n"
     "Регуляторам доступны: `!цб`, `!арест`, `!налог`, "
     "`!банк создать`, `!банк роль`, "
     "админ-разделы `!бизреестр`, `!биржа`, `!магазин`, `!лотерея`, "
     "`!выборы`, `!аукцион`, `!событие`, "
     "`!внж цена/роль/выдать/забрать`."),
    ("settings", "⚙️ Настройки", "95a5a6",
     "**Только администрация**\n"
     "`!настройки` — обзор\n"
     "`!настройки список` — все значения\n"
     "`!настройки доступ` — доступ команд\n"
     "`!настройки кулдауны` — кулдауны\n\n"
     "**Значения**\n"
     "`!настройки <ключ> <значение>`\n"
     "`!настройки внж.цена 50000`\n"
     "`!настройки внж.роль @роль`\n"
     "`!настройки кража.шанс_макс 80`\n"
     "`!настройки биржа.комиссия 2`\n\n"
     "**Доступ**\n"
     "`!настройки доступ <команда> все|регулятор|админ|выкл`\n"
     "`!настройки доступ <команда> роль @роль…`\n"
     "`!настройки доступ <команда> +@роль` / `-@роль`\n\n"
     "**Кулдаун**\n"
     "`!настройки кулдаун <команда> <секунды|10м|1ч>`\n"
     "`!настройки кулдаун украсть 0` — отключить\n\n"
     "**Сброс**\n"
     "`!настройки сброс <ключ>`\n"
     "`!настройки сброс` — всё для сервера\n\n"
     "Ключи: `кража.минимум`, `кража.шанс_макс`, `кража.шанс_мин`, "
     "`кража.штраф`, `кража.штраф_мин`, `внж.цена`, `внж.роль`, "
     "`банк.роль`, "
     "`биржа.комиссия`, `биржа.сессия`, `выдать.максимум`, "
     "`партия.пошлина`, `перевод.комиссия`, `работа.зарплата`, "
     "`работа.минимум`, `работа.максимум`, "
     "`налог.ставка`, `налог.порог`, `бонус.сумма`, `лотерея.билет`, "
     "`лотерея.комиссия`, `кредит.ставка`, `кредит.лимит`, "
     "`вклад.ставка`, `вклад.максимум`, `аукцион.длительность`, "
     "`событие.длительность`."),
    ("parties", "🎉 Партии", "9b59b6",
     "**`!партия`** — список партий (формируется автоматически)\n"
     "**`!партия инфо <ID|название>`** — карточка\n"
     "**`!партия создать <название>`** — создать партию\n"
     "**`!партия вступить <ID|название>`** — вступить\n"
     "**`!партия выйти`** — выйти из партии\n"
     "**`!партия участники [ID]`** — состав\n\n"
     "**Владелец партии**\n"
     "`!партия название <новое>` · `!партия описание <текст>`\n"
     "`!партия открыть` · `!партия закрыть` — приём участников\n"
     "`!партия добавить @человек` · `!партия исключить @человек`\n"
     "`!партия передать @человек` · `!партия удалить`\n\n"
     "**Регуляторы**\n"
     "`!партия управление <ID> инфо|название|описание|открыть|закрыть|"
     "добавить|исключить|передать|удалить`\n\n"
     "Пошлина за создание по умолчанию **бесплатно**. "
     "Изменить: `!настройки партия.пошлина <сумма>`."),
    ("banking", "💳 Кредиты и вклады", "2ecc71",
     "**`!кредит`** — статус кредита\n"
     "**`!кредит взять <сумма>`** — получить кредит наличными\n"
     "**`!кредит погасить <сумма|все>`** — внести платёж\n"
     "Кредит выдаётся из казны и только клиентам банка (`!счёт открыть`).\n"
     "Одновременно можно иметь один кредит. Ставка и лимит — "
     "`!настройки кредит.ставка`, `!настройки кредит.лимит`.\n\n"
     "**`!вклад`** — статус вклада\n"
     "**`!вклад открыть <сумма>`** — открыть вклад\n"
     "**`!вклад пополнить <сумма>`** — добавить деньги\n"
     "**`!вклад закрыть`** — снять всё с процентами\n\n"
     "Проценты начисляются раз в полные 24 часа из госбюджета "
     "и прибавляются к вкладу. Если казна пуста, проценты не начисляются. "
     "Ставка и максимум — `!настройки вклад.ставка`, "
     "`!настройки вклад.максимум`."),
    ("auction", "🔨 Аукцион и события", "f1c40f",
     "**`!аукцион`** — активные лоты\n"
     "**`!аукцион ставка <лот> <сумма>`** — сделать ставку\n"
     "Средства лидера удерживаются до итогов; при перебитии ставки "
     "предыдущему лидеру деньги возвращаются.\n\n"
     "**🔒 Регуляторы**\n"
     "**`!аукцион лот <цена> <название> [@роль] [дней]`** — создать лот\n"
     "**`!аукцион итоги <лот>`** — завершить досрочно\n"
     "**`!аукцион отмена <лот>`** — отменить и вернуть ставку\n\n"
     "**`!событие`** — текущее событие и история\n"
     "**`!событие старт [ключ] [часы]`** — запустить событие\n"
     "**`!событие стоп`** — остановить\n\n"
     "События меняют зарплату, цены магазина и ставку налога. "
     "Длительность по умолчанию — `!настройки событие.длительность`."),
    ("civic", "🛒 Магазин, лотерея, выборы", "e67e22",
     "**`!магазин`** — товары и цены\n"
     "**`!магазин купить <ID|название>`** — покупка; деньги в госбюджет\n"
     "**`!лотерея`** — тираж и призовой фонд\n"
     "**`!лотерея купить [кол-во]`** — купить билеты\n"
     "**`!выборы`** — кандидаты и голоса\n"
     "**`!выборы выдвинуться`** — стать кандидатом\n"
     "**`!выборы голос @человек`** — проголосовать (можно переголосовать)\n\n"
     "**🔒 Регуляторы**\n"
     "**`!магазин добавить <цена> <название> [@роль]`**\n"
     "**`!магазин цена <ID> <сумма>`** · **`!магазин удалить <ID>`**\n"
     "**`!лотерея розыгрыш`** — провести тираж\n"
     "**`!выборы старт <дней> [@роль]`** · **`!выборы стоп`**\n"
     "**`!выборы роль @роль|сброс`** — роль победителю\n\n"
     "Роль товара/победителя должна быть ниже роли бота. "
     "Настройки: `лотерея.билет`, `лотерея.комиссия`."),
]
HELP_ALIASES = {
    "старт": 0, "начало": 0, "0": 0,
    "бюджет": 1, "госбюджет": 1, "цб": 1, "арест": 1, "1": 1,
    "баланс": 2, "счёт": 2, "счет": 2, "деньги": 2, "воровство": 2,
    "зп": 2, "зарплата": 2, "работа": 2,
    "украсть": 2, "2": 2,
    "бизнес": 3, "бизнесреестр": 3, "бизреестр": 3, "компании": 3, "3": 3,
    "биржа": 4, "акции": 4, "рынок": 4, "4": 4,
    "внж": 5, "вид": 5, "жительство": 5, "5": 5,
    "рег": 6, "регулятор": 6, "регуляторы": 6, "права": 6, "доступ": 6, "6": 6,
    "настройки": 7, "настройка": 7, "конфиг": 7, "сет": 7, "7": 7,
    "партии": 8, "партия": 8, "парт": 8, "party": 8, "parties": 8, "8": 8,
    "кредит": 9, "кредиты": 9, "займ": 9, "вклад": 9, "вклады": 9,
    "депозит": 9, "банк.кредит": 9, "9": 9,
    "аукцион": 10, "аук": 10, "событие": 10, "события": 10, "event": 10,
    "10": 10,
    "магазин": 11, "магаз": 11, "shop": 11, "лотерея": 11, "лот": 11,
    "выборы": 11, "elections": 11, "11": 11,
}


def help_embed(page=0) -> discord.Embed:
    page = max(0, min(int(page), len(HELP_PAGES) - 1))
    _, title, color, body = HELP_PAGES[page]
    e = discord.Embed(title=f"📖 Помощь · {title}", description=body,
                      color=int(color, 16))
    e.set_footer(text=f"Страница {page + 1}/{len(HELP_PAGES)} · листай кнопками ◀ ▶")
    return e


def is_admin(member) -> bool:
    if not isinstance(member, discord.Member):
        return False
    if member.id == member.guild.owner_id or member.guild_permissions.administrator:
        return True
    return any(r.id == ADMIN_ROLE for r in member.roles)


def has_role(member, role_id: int) -> bool:
    return isinstance(member, discord.Member) and any(r.id == role_id for r in member.roles)


def guild_regulator_ids(eco: Economy | None, guild) -> set[int] | None:
    """Действующие ID ролей-регуляторов для сервера.

    None — настройки нет и сервер не передан. Пустой set — регуляторов нет.
    """
    if not guild:
        return None
    custom = eco.regulation_roles(guild.id) if eco is not None else None
    if custom is not None:
        return set(custom)
    ids = set(REGULATOR_ROLE_IDS)
    for role in getattr(guild, "roles", []) or []:
        if _norm_role_name(getattr(role, "name", "")) in REGULATOR_ROLE_NAMES:
            ids.add(role.id)
    return ids


def is_regulator(member, eco: Economy | None = None) -> bool:
    """Администрация или участник с ролью Центробанка/Минфина."""
    if is_admin(member):
        return True
    if not isinstance(member, discord.Member):
        return False
    if eco is None:
        return any(
            getattr(role, "id", 0) in REGULATOR_ROLE_IDS
            or _norm_role_name(getattr(role, "name", "")) in REGULATOR_ROLE_NAMES
            for role in member.roles
        )
    ids = guild_regulator_ids(eco, member.guild)
    if ids is None:
        return False
    return any(role.id in ids for role in member.roles)


def can_use(eco: Economy, member, key: str) -> bool:
    """Проверка доступа к команде с учётом настроек сервера."""
    if not isinstance(member, discord.Member):
        return False
    if is_admin(member):
        return True
    command = settings.command_key(key)
    if not command:
        return False
    if command in settings.LOCKED:
        return False
    guild = getattr(member, "guild", None)
    if not guild:
        return settings.default_level(command) == "все"
    rule = eco.access_rule(guild.id, command)
    level = rule["level"]
    if level == "выкл":
        return False
    if any(role.id in rule["roles"] for role in member.roles):
        return True
    if level == "все":
        return True
    if level == "регулятор":
        return is_regulator(member, eco)
    return False


def command_nonce(ctx, prefix: str) -> str | None:
    """Одинаковый nonce у всех копий бота для одного сообщения-команды.

    Discord вернёт уже созданный ответ вместо второго, если команду
    одновременно обработали две копии бота с одним токеном.
    """
    message_id = getattr(getattr(ctx, "message", None), "id", None)
    if not isinstance(message_id, int):
        return None
    return f"{prefix}:{message_id}"[:25]


def to_embed(resp: dict) -> discord.Embed:
    color = resp.get("color") or "3498db"
    color = int(color, 16) if isinstance(color, str) else int(color)
    e = discord.Embed(title=resp.get("title", ""), description=resp.get("description", ""), color=color)
    if resp.get("footer"):
        e.set_footer(text=resp["footer"])
    return e


def err(text: str, title: str = "⛔ Ошибка") -> dict:
    return {"title": title, "description": text, "color": "e74c3c", "footer": "", "buttons": []}


def ru_date(value) -> str:
    parts = str(value).split("-")
    if len(parts) == 3:
        return f"{parts[2]}.{parts[1]}.{parts[0]}"
    return str(value)


async def get_member(guild, uid):
    """Ищет участника в кэше, при промахе — через REST."""
    if not guild or not uid:
        return None
    try:
        uid = int(uid)
    except (TypeError, ValueError):
        return None
    member = guild.get_member(uid)
    if member:
        return member
    try:
        return await guild.fetch_member(uid)
    except (discord.NotFound, discord.HTTPException, discord.Forbidden):
        return None


async def get_residence_role(guild, create=True, role_id=0):
    if not guild:
        return None
    if role_id:
        role_id = int(role_id)
        role = guild.get_role(role_id)
        if role:
            return role
        try:
            return await guild.fetch_role(role_id)
        except (discord.NotFound, discord.HTTPException, discord.Forbidden):
            return None
    if RESIDENCE_ROLE_ID:
        role = guild.get_role(RESIDENCE_ROLE_ID)
        if role:
            return role
        try:
            return await guild.fetch_role(RESIDENCE_ROLE_ID)
        except (discord.NotFound, discord.HTTPException, discord.Forbidden):
            return None
    role = discord.utils.get(guild.roles, name=RESIDENCE_ROLE_NAME)
    if role or not create:
        return role
    try:
        return await guild.create_role(name=RESIDENCE_ROLE_NAME,
                                       color=discord.Color.gold(),
                                       reason="экономика: роль ВНЖ")
    except (discord.HTTPException, discord.Forbidden):
        return None


async def add_owner_roles(guild, eco: Economy, uid, kind: str = "") -> None:
    if not guild or not uid:
        return
    member = await get_member(guild, uid)
    if not member:
        return
    try:
        await member.add_roles(discord.Object(id=OWNER_ROLE), reason="экономика: владелец компании")
        if kind == "банк":
            await member.add_roles(discord.Object(id=BANK_OWNER_ROLE), reason="экономика: владелец банка")
    except (discord.HTTPException, discord.Forbidden):
        pass


async def sync_owner_roles(guild, eco: Economy, uid) -> None:
    if not guild or not uid:
        return
    member = await get_member(guild, uid)
    if not member:
        return
    owned = business.owned_by(eco, uid)
    try:
        if not owned:
            ids = [r for r in (OWNER_ROLE, BANK_OWNER_ROLE) if member.get_role(r)]
            if ids:
                await member.remove_roles(*[discord.Object(id=i) for i in ids],
                                          reason="экономика: компаний не осталось")
            return
        if not member.get_role(OWNER_ROLE):
            await member.add_roles(discord.Object(id=OWNER_ROLE), reason="экономика: владелец компании")
        if any(c["kind"] == "банк" for c in owned):
            if not member.get_role(BANK_OWNER_ROLE):
                await member.add_roles(discord.Object(id=BANK_OWNER_ROLE), reason="экономика: владелец банка")
        elif member.get_role(BANK_OWNER_ROLE):
            await member.remove_roles(discord.Object(id=BANK_OWNER_ROLE), reason="экономика: банка нет")
    except (discord.HTTPException, discord.Forbidden):
        pass


async def apply_events(guild, eco: Economy, ev: dict) -> None:
    if ev.get("new_owner"):
        await add_owner_roles(guild, eco, ev["new_owner"], ev.get("kind", ""))
    for uid in {ev.get("old_owner")} | set(ev.get("sync", [])):
        if uid:
            await sync_owner_roles(guild, eco, uid)


def route_button(eco: Economy, cid: str, guild_id=None,
                 role_ids=None) -> tuple[dict, dict | None]:
    try:
        if cid.startswith("gov_page_"):
            return eco.render(int(cid.rsplit("_", 1)[1]), guild_id=guild_id,
                              role_ids=role_ids), None
        if cid.startswith("reg:"):
            return business.registry(eco, int(cid.split(":")[1])), None
        if cid.startswith("act:"):
            _, act, key = cid.split(":", 2)
            key = business.norm_key(key)
            events = None
            if act == "bind":
                business.bind(eco, key)
            elif act == "close":
                business.set_status(eco, key, True)
            elif act == "open":
                business.set_status(eco, key, False)
            elif act == "recount":
                c = business.recount(eco, key)
                events = {"sync": [c["owner"]]}
            elif act == "delete":
                c = business.delete(eco, key)
                return business.registry(eco, 0), {"sync": [c["owner"]]}
            else:
                return err("Неизвестное действие."), None
            return business.card(eco, key, True), events
        if cid == "bx:help":
            return market.help_page(), None
        if cid.startswith("bx:q:"):
            return market.quotes(eco, int(cid.split(":")[2])), None
        return err("Неизвестная кнопка."), None
    except (business.BusinessError, WalletError, ValueError) as e:
        return err(str(e)), None


class ActionView(discord.ui.View):
    def __init__(self, eco: Economy, resp: dict, guild_id=None):
        super().__init__(timeout=900)
        self.eco = eco
        self.guild_id = guild_id
        for item in resp.get("buttons", []):
            btn = discord.ui.Button(label=item["label"], custom_id=item["id"],
                                    style=STYLES.get(item.get("style", "SECONDARY"),
                                                     discord.ButtonStyle.secondary),
                                    emoji=item.get("emoji") or None)
            btn.callback = self._click(item["id"])
            self.add_item(btn)

    def _click(self, cid: str):
        async def callback(inter: discord.Interaction):
            protected = ("бизреестр.управление" if cid.startswith("act:")
                         else "цб" if cid.startswith("gov_page_") else "")
            if protected and not can_use(self.eco, inter.user, protected):
                await inter.response.send_message(
                    "⛔ Нет доступа к этому действию.", ephemeral=True)
                return
            role_ids = [role.id for role in
                        getattr(inter.user, "roles", []) or []]
            resp, events = route_button(
                self.eco, cid, self.guild_id, role_ids)
            if events:
                await apply_events(inter.guild, self.eco, events)
            await inter.response.edit_message(embed=to_embed(resp), view=ActionView(self.eco, resp, self.guild_id))
        return callback


class BankPickerView(discord.ui.View):
    def __init__(self, cog, member, banks, switch):
        super().__init__(timeout=900)
        self.cog = cog
        self.member = member
        self.switch = switch
        options = [
            discord.SelectOption(
                label=(b["name"].split(" / ")[0] or b["key"])[:100],
                value=b["key"],
                description=f"ID {b['key']}",
            )
            for b in banks[:25]
        ]
        select = discord.ui.Select(placeholder="Выбери банк", options=options)
        select.callback = self._pick
        self.add_item(select)
        back = discord.ui.Button(label="Назад", style=discord.ButtonStyle.secondary, emoji="◀️")
        back.callback = self._back
        self.add_item(back)

    async def _pick(self, inter: discord.Interaction):
        if inter.user.id != self.member.id:
            return await inter.response.send_message("⛔ Это чужой профиль.", ephemeral=True)
        if has_role(inter.user, BANKRUPT_ROLE):
            return await inter.response.send_message(
                "❌ Ты банкрот. Все экономические операции заблокированы.", ephemeral=True)
        key = (inter.data.get("values") or [""])[0]
        # Между показом списка и кликом банк могли закрыть или лишить
        # лицензии — привязываться к нему уже нельзя.
        bank = business.find(self.cog.eco, key)
        if (not bank or bank["kind"] != "банк" or bank["status"] != "A"
                or not business.licensed(bank)):
            return await inter.response.send_message(
                embed=to_embed(err("❌ Этот банк больше недоступен. "
                                   "Открой `!баланс` и выбери другой.")),
                ephemeral=True)
        try:
            self.cog.eco.bind_account(self.member.id, key, switch=self.switch)
            role = await self.cog.grant_bank_role(inter.user)
        except (AccountError, WalletError, ValueError) as e:
            return await inter.response.send_message(
                embed=to_embed(err(str(e))), ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member, bank_role=role),
            view=BalanceView(self.cog, self.member))

    async def _back(self, inter: discord.Interaction):
        if inter.user.id != self.member.id:
            return await inter.response.send_message("⛔ Это чужой профиль.", ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member),
            view=BalanceView(self.cog, self.member))


class BalanceView(discord.ui.View):
    def __init__(self, cog, member):
        super().__init__(timeout=900)
        self.cog = cog
        self.member = member
        acc = cog.eco.get_account(member.id)
        has_acct = bool(acc["acct"])
        self.add_item(self._button("Привязать банк", "bal:bind",
                                   discord.ButtonStyle.primary, not has_acct))
        self.add_item(self._button("Сменить банк", "bal:switch",
                                   discord.ButtonStyle.secondary, has_acct))
        self.add_item(self._button("Отвязать банк", "bal:unbind",
                                   discord.ButtonStyle.danger, has_acct))

    def _button(self, label, cid, style, enabled):
        btn = discord.ui.Button(label=label, custom_id=cid, style=style,
                                disabled=not enabled)
        btn.callback = self._click(cid)
        return btn

    def _click(self, cid):
        async def callback(inter: discord.Interaction):
            if inter.user.id != self.member.id:
                return await inter.response.send_message("⛔ Это чужой профиль.", ephemeral=True)
            if has_role(inter.user, BANKRUPT_ROLE):
                return await inter.response.send_message(
                    "❌ Ты банкрот. Все экономические операции заблокированы.", ephemeral=True)
            if cid == "bal:bind":
                await self._bind(inter)
            elif cid == "bal:switch":
                await self._switch(inter)
            else:
                await self._unbind(inter)
        return callback

    async def _bind(self, inter: discord.Interaction):
        banks = business.banks(self.cog.eco)
        if not banks:
            return await inter.response.send_message(
                embed=to_embed(err("❌ Нет банка с лицензией.\n"
                                   "Админ/регулятор: `!банк создать <название>`.")), ephemeral=True)
        if len(banks) == 1:
            return await self._apply(inter, banks[0]["key"], False)
        await inter.response.edit_message(
            embed=self.cog.bank_picker_embed(self.member, False),
            view=BankPickerView(self.cog, self.member, banks, False))

    async def _switch(self, inter: discord.Interaction):
        acc = self.cog.eco.get_account(self.member.id)
        banks = [b for b in business.banks(self.cog.eco)
                 if b["key"] != str(acc["bank_id"])]
        if not banks:
            return await inter.response.send_message(
                embed=to_embed(err("❌ Нет другого банка с лицензией.\n"
                                   "Админ/регулятор: `!банк создать <название>`.")), ephemeral=True)
        if len(banks) == 1:
            return await self._apply(inter, banks[0]["key"], True)
        await inter.response.edit_message(
            embed=self.cog.bank_picker_embed(self.member, True),
            view=BankPickerView(self.cog, self.member, banks, True))

    async def _apply(self, inter: discord.Interaction, key: str, switch: bool):
        try:
            self.cog.eco.bind_account(self.member.id, key, switch=switch)
            role = await self.cog.grant_bank_role(inter.user)
        except (AccountError, WalletError, ValueError) as e:
            return await inter.response.send_message(
                embed=to_embed(err(str(e))), ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member, bank_role=role),
            view=BalanceView(self.cog, self.member))

    async def _unbind(self, inter: discord.Interaction):
        try:
            await self.cog.close_account_for(inter.user)
        except (AccountError, WalletError, ValueError) as e:
            return await inter.response.send_message(
                embed=to_embed(err(str(e))), ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member),
            view=BalanceView(self.cog, self.member))


class HelpView(discord.ui.View):
    def __init__(self, page=0):
        super().__init__(timeout=900)
        self.page = page % len(HELP_PAGES)
        prev = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary,
                                 custom_id="help:prev")
        prev.callback = self._move(-1)
        self.add_item(prev)
        self.counter = discord.ui.Button(label=f"{self.page + 1}/{len(HELP_PAGES)}",
                                         style=discord.ButtonStyle.secondary,
                                         custom_id="help:page", disabled=True)
        self.add_item(self.counter)
        nxt = discord.ui.Button(label="▶", style=discord.ButtonStyle.primary,
                                custom_id="help:next")
        nxt.callback = self._move(1)
        self.add_item(nxt)

    def _move(self, delta):
        async def callback(inter: discord.Interaction):
            self.page = (self.page + delta) % len(HELP_PAGES)
            self.counter.label = f"{self.page + 1}/{len(HELP_PAGES)}"
            await inter.response.edit_message(embed=help_embed(self.page), view=self)
        return callback


class Gov(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.eco = Economy(DATA)
        self._tasks = set()

    @staticmethod
    def _grouped_amount(tokens) -> bool:
        """`['1', '500']` — это сумма 1 500, а не ID 1 и сумма 500."""
        if len(tokens) < 2:
            return False
        first = str(tokens[0]).lstrip("+-")
        if not (1 <= len(first) <= 3 and first.isdigit()):
            return False
        return all(re.fullmatch(r"[0-9]{3}(?:[.,][0-9]+)?", str(token))
                   for token in tokens[1:])

    @classmethod
    def _amount_prefix(cls, tokens) -> int:
        """Сколько начальных слов занимает сумма: `1 500` → 2, `500` → 1."""
        cut = 1
        while (cut < len(tokens) - 1
               and cls._grouped_amount(tokens[:cut + 1])):
            cut += 1
        return cut

    @staticmethod
    def _command_keys(ctx, key):
        """Родительская команда и её действие: `банк` + `банк.создать`."""
        keys = [key]
        content = getattr(getattr(ctx, "message", None), "content", "") or ""
        prefix = getattr(ctx, "prefix", "") or ""
        if prefix and content.startswith(prefix):
            content = content[len(prefix):]
        parts = content.split()
        if len(parts) >= 2:
            action = settings.resolve_command_key(f"{key} {parts[1]}")
            if action and action != key:
                keys.append(action)
        return keys

    async def cog_before_invoke(self, ctx):
        key = settings.command_key(ctx.command.qualified_name)
        if not key:
            return
        if not can_use(self.eco, ctx.author, key):
            display = settings.COMMANDS[key]["display"]
            await ctx.send(embed=to_embed(err(
                f"⛔ Нет доступа к команде `{display}`.\n"
                "Доступ настраивает администрация: `!настройки доступ`.")))
            raise commands.CheckFailure("access")
        if key == "украсть":
            return  # у вора свой кулдаун внутри Economy.steal
        gid = ctx.guild.id if ctx.guild else 0
        keys = self._command_keys(ctx, key)
        # Кулдаун выплаты начинается только после зачисления денег.
        if key in ("работа", "зп", "бонус") and len(keys) == 1:
            return
        # У подкоманд свой кулдаун: не расходуем кулдаун родительской
        # команды на настройку (например, `!работа роли`) или действие
        # (`!банк создать`).
        actions = [k for k in keys if k != key]
        cooldown_keys = actions or keys
        for current in cooldown_keys:
            wait = self.eco.cooldown_remaining(gid, ctx.author.id, current)
            if wait > 0:
                display = settings.COMMANDS[current]["display"]
                await ctx.send(embed=to_embed(err(
                    f"⏳ `{display}` на кулдауне.\n"
                    f"Подожди ещё **{fmt_wait(wait)}**.")))
                raise commands.CheckFailure("cooldown")
        for current in cooldown_keys:
            if self.eco.command_cooldown(gid, current) > 0:
                self.eco.mark_cooldown(gid, ctx.author.id, current)

    async def cog_command_error(self, ctx, error):
        if isinstance(error, (commands.CheckFailure, commands.CommandNotFound)):
            return
        await ctx.send(embed=to_embed(err(f"Ошибка команды: {error}")))

    def salary_roles_value(self, member) -> str | None:
        """Список ролей с окладом для профиля: все роли, свои — со статусом."""
        gid = str(getattr(getattr(member, "guild", None), "id", 0))
        configs = self.eco.work_role_configs(gid)
        paid = [(rid, cfg) for rid, cfg in configs.items()
                if num(cfg.get("amount")) > 0]
        if not paid:
            return None
        paid.sort(key=lambda item: (-num(item[1]["amount"]), item[0]))
        member_roles = {role.id for role in getattr(member, "roles", None) or []}
        lines = []
        for rid, cfg in paid[:8]:
            line = f"<@&{rid}> — **{fmt(cfg['amount'])}**"
            if rid in member_roles:
                wait = self.eco.work_role_wait(member.id, gid, rid)
                line += (f" · через {fmt_wait(wait)}" if wait else " · доступно")
            lines.append(line)
        if len(paid) > 8:
            lines.append(f"… и ещё {len(paid) - 8} · `!зп список`")
        return "\n".join(lines)

    def balance_embed(self, member, bank_role=None) -> discord.Embed:
        uid = member.id
        acc = self.eco.get_account(uid)
        cash = num(acc["cash"])
        bank = num(acc["bank"])
        reserve = num(acc["reserve"])
        total = cash + bank + reserve
        if acc["acct"]:
            bank_name = self.eco._bank_name(acc["bank_id"]).split(" / ")[0]
        else:
            bank_name = "не привязан"
        role = bank_role or self.bank_role_cached(member)
        role_note = ""
        if role and (bank_role is not None or any(
                r.id == role.id for r in getattr(member, "roles", None) or [])):
            role_note = f"\n🏷 {role.mention}"
        companies = len(business.owned_by(self.eco, uid))
        portfolio = self.eco.d.get("portfolios", {}).get(str(uid), {})
        positions = sum(1 for h in portfolio.values() if num(h.get("qty")) > 0)
        name = (getattr(member, "display_name", "") or getattr(member, "name", "")
                or "Профиль").upper()
        e = discord.Embed(
            title=name, color=0xF1C40F,
            description=("💰 **Финансовый профиль**\n\n"
                         f"{'▬' * 22}\n"
                         f"💼 **Совокупный капитал:** **{fmt(total)}**\n"
                         f"{'▬' * 22}"))
        avatar = getattr(member, "display_avatar", None)
        if avatar:
            e.set_thumbnail(url=avatar.url)
        e.add_field(name="💵 Наличные", value=f"**{fmt(cash)}**", inline=True)
        e.add_field(name="🔒 Резервный капитал", value=f"**{fmt(reserve)}**", inline=True)
        e.add_field(name="🏦 Банковский счёт",
                    value=f"**{fmt(bank)}**\n{bank_name}{role_note}", inline=True)
        e.add_field(name="🏢 Компаний", value=f"**{companies}**", inline=True)
        e.add_field(name="📊 Позиций в портфеле", value=f"**{positions}**", inline=True)
        gid = str(getattr(getattr(member, "guild", None), "id", 0))
        last_salary = next((row for row in reversed(self.eco.d.get("jobs", []))
                            if isinstance(row, dict) and row.get("mode") == "role"
                            and row.get("uid") == str(uid) and row.get("guild") == gid), None)
        if last_salary:
            e.add_field(name="💰 Последний оклад",
                        value=f"<@&{last_salary['role']}> · **+{fmt(last_salary['amount'])}**",
                        inline=True)
        salary_value = self.salary_roles_value(member)
        if salary_value:
            e.add_field(name="💰 Оклады за роли", value=salary_value, inline=False)
        e.set_footer(text=f"Государственная банковская система · v{BOT_VERSION}")
        return e

    async def _cleanup_stale_balance(self, ctx, sent):
        """Убирает второй ответ на `!баланс` от старой копии бота.

        Старые версии не ставили версию в футер и отправляли сообщение
        со случайным nonce, поэтому Discord не склеивал их ответы.
        """
        user = getattr(self.bot, "user", None)
        channel = getattr(ctx, "channel", None)
        if user is None or channel is None or not hasattr(channel, "history"):
            return
        if not getattr(ctx, "guild", None):
            return
        name = (getattr(ctx.author, "display_name", "")
                or getattr(ctx.author, "name", "") or "").upper()
        marker = f"v{BOT_VERSION}"
        for pause in (1.2, 1.8):
            await asyncio.sleep(pause)
            try:
                async for msg in channel.history(limit=20, after=ctx.message):
                    if msg.id == getattr(sent, "id", None):
                        continue
                    if msg.author.id != user.id or not msg.embeds:
                        continue
                    embed = msg.embeds[0]
                    footer = (embed.footer.text or "") if embed.footer else ""
                    if marker in footer:
                        continue
                    if "Финансовый профиль" not in (embed.description or ""):
                        continue
                    if name and (embed.title or "").casefold() != name.casefold():
                        continue
                    try:
                        await msg.delete()
                        print(f"Удалён дубль !баланс от старой копии бота: {msg.id}",
                              flush=True)
                    except (discord.NotFound, discord.Forbidden,
                            discord.HTTPException):
                        pass
            except (discord.Forbidden, discord.HTTPException):
                return

    def bank_picker_embed(self, member, switch: bool) -> discord.Embed:
        action = "Смена банка" if switch else "Привязка банка"
        name = getattr(member, "display_name", "") or "Профиль"
        return discord.Embed(
            title=f"🏦 {action}", color=0xF1C40F,
            description=(f"**{name}**\n\n"
                         "Выбери банк с действующей лицензией из списка ниже.\n"
                         "Баланс счёта сохранится."))

    def bank_role_cached(self, member):
        """Роль клиента банка из кэша сервера — для !баланс без async-запросов."""
        guild = getattr(member, "guild", None)
        if not guild:
            return None
        getter = getattr(guild, "get_role", None)
        configured = self.eco.setting(getattr(guild, "id", 0), "банк.роль")
        if configured:
            return getter(int(configured)) if getter else None
        if BANK_BIND_ROLE and getter:
            role = getter(BANK_BIND_ROLE)
            if role:
                return role
        wanted = _norm_role_name(BANK_BIND_ROLE_NAME)
        for role in getattr(guild, "roles", None) or []:
            if _norm_role_name(getattr(role, "name", "")) == wanted:
                return role
        return None

    async def resolve_bank_role(self, guild, create=True):
        """Настроенная роль клиента банка или авто-роль «Клиент банка»."""
        if not guild:
            return None
        configured = self.eco.setting(guild.id, "банк.роль")
        if configured:
            role_id = int(configured)
            role = guild.get_role(role_id)
            if role:
                return role
            try:
                return await guild.fetch_role(role_id)
            except (discord.NotFound, discord.HTTPException, discord.Forbidden):
                return None
        if BANK_BIND_ROLE:
            role = guild.get_role(BANK_BIND_ROLE)
            if role:
                return role
        wanted = _norm_role_name(BANK_BIND_ROLE_NAME)
        for role in getattr(guild, "roles", None) or []:
            if _norm_role_name(getattr(role, "name", "")) == wanted:
                return role
        if not create:
            return None
        try:
            return await guild.create_role(
                name=BANK_BIND_ROLE_NAME, color=discord.Color.green(),
                reason="экономика: роль клиента банка")
        except (discord.HTTPException, discord.Forbidden):
            return None

    async def grant_bank_role(self, member):
        """Выдаёт роль клиента банка. Возвращает роль или None при ошибке."""
        if not isinstance(member, discord.Member):
            return None
        guild = getattr(member, "guild", None)
        role = await self.resolve_bank_role(guild) if guild else None
        if role is None:
            return None
        if any(r.id == role.id for r in getattr(member, "roles", None) or []):
            return role
        try:
            await member.add_roles(role, reason="экономика: банковский счёт привязан")
        except (discord.HTTPException, discord.Forbidden):
            return None
        return role

    async def remove_bank_roles(self, member) -> None:
        """Снимает роль клиента банка при закрытии счёта."""
        if not isinstance(member, discord.Member):
            return
        guild = getattr(member, "guild", None)
        if not guild:
            return
        ids = {BANK_BIND_ROLE} if BANK_BIND_ROLE else set()
        configured = self.eco.setting(getattr(guild, "id", 0), "банк.роль")
        if configured:
            ids.add(int(configured))
        wanted = _norm_role_name(BANK_BIND_ROLE_NAME)
        targets = [role for role in getattr(member, "roles", None) or []
                   if role.id in ids
                   or _norm_role_name(getattr(role, "name", "")) == wanted]
        for role in targets:
            try:
                await member.remove_roles(
                    role, reason="экономика: банковский счёт закрыт")
            except (discord.HTTPException, discord.Forbidden):
                pass

    async def close_account_for(self, member) -> str:
        bank = self.eco.close_account(member.id)
        await self.remove_bank_roles(member)
        return bank

    async def grant_residence_role(self, member, guild) -> bool:
        if not isinstance(member, discord.Member):
            return False
        configured = self.eco.setting(guild.id, "внж.роль") if guild else 0
        role = await get_residence_role(guild, role_id=configured)
        if not role:
            if configured:
                raise ResidenceError(
                    "Роль ВНЖ не найдена на сервере. Задай её заново: "
                    "`!внж роль @роль`.")
            raise ResidenceError(
                "Не могу выдать роль ВНЖ. Проверь право «Управлять ролями» "
                "и позицию роли бота.")
        if member.get_role(role.id):
            return False
        try:
            await member.add_roles(role, reason="экономика: ВНЖ")
        except (discord.HTTPException, discord.Forbidden) as e:
            raise ResidenceError(
                "Не удалось выдать роль ВНЖ. Проверь права и позицию роли бота.") from e
        return True

    async def remove_residence_role(self, member, guild) -> None:
        if not isinstance(member, discord.Member):
            return
        configured = self.eco.setting(guild.id, "внж.роль") if guild else 0
        role = await get_residence_role(guild, create=False, role_id=configured)
        if role and member.get_role(role.id):
            try:
                await member.remove_roles(role, reason="экономика: ВНЖ отозван")
            except (discord.HTTPException, discord.Forbidden):
                pass

    # ---------- настройки ----------
    @staticmethod
    def _split_setting_key(text, resolver):
        words = str(text or "").split()
        for count in range(min(3, len(words)), 0, -1):
            key = resolver(" ".join(words[:count]))
            if key:
                return key, " ".join(words[count:]).strip()
        return None, str(text or "").strip()

    @staticmethod
    def _looks_like_access_mode(text) -> bool:
        """Проверяет, что остаток — режим доступа, а не часть имени команды."""
        text = str(text or "").strip()
        if not text:
            return False
        low = text.casefold().replace("ё", "е")
        if low in ("сброс", "reset", "по умолчанию", "поумолчанию", "default"):
            return True
        if settings.resolve_level(text):
            return True
        if text.startswith(("@", "<@&")):
            return True
        if low[0] in "+-" and len(low) > 1:
            return True
        words = text.split()
        if words and words[0].casefold().replace("ё", "е") in ("роль", "role"):
            tail = words[1:]
            return bool(tail) and all(
                token.startswith(("@", "<@&", "+", "-"))
                or token.lstrip("+-").strip("<@&>").isdigit()
                for token in tail)
        return False

    @classmethod
    def _split_access_key(cls, text):
        """Разбирает команду доступа, не принимая `роль @роль` за имя команды.

        `!настройки доступ банк роль @роль` — это доступ к `!банк`,
        а `!настройки доступ банк.роль @роль` — к `!банк роль`.
        """
        words = str(text or "").split()
        candidates = []
        for count in range(min(3, len(words)), 0, -1):
            key = settings.resolve_command_key(" ".join(words[:count]))
            if key:
                candidates.append(
                    (key, " ".join(words[count:]).strip()))
        for key, rest in reversed(candidates):
            if rest and cls._looks_like_access_mode(rest):
                return key, rest
        if candidates:
            return candidates[0]
        return None, str(text or "").strip()

    def settings_overview_embed(self, guild) -> discord.Embed:
        gid = guild.id
        minimum = self.eco.setting(gid, "кража.минимум")
        chance_max = self.eco.setting(gid, "кража.шанс_макс")
        chance_min = self.eco.setting(gid, "кража.шанс_мин")
        fine = self.eco.setting(gid, "кража.штраф")
        fine_min = self.eco.setting(gid, "кража.штраф_мин")
        cooldown = self.eco.command_cooldown(gid, "украсть")
        price = self.eco.residence_price(gid)
        commission = self.eco.setting(gid, "биржа.комиссия")
        days = self.eco.setting(gid, "биржа.сессия")
        limit = self.eco.setting(gid, "выдать.максимум")
        party_fee = self.eco.setting(gid, "партия.пошлина")
        tax_rate = self.eco.setting(gid, "налог.ставка")
        salary_min, salary_max = self.eco.work_range(gid)
        salary_cd = self.eco.command_cooldown(gid, "работа")
        work_cfgs = self.eco.work_role_configs(gid)
        role_pays = [cfg["amount"] for cfg in work_cfgs.values()
                     if cfg["amount"] > 0]
        role_pay = ""
        if role_pays:
            role_pay = (f", оклады **{fmt(min(role_pays))}**"
                        if min(role_pays) == max(role_pays)
                        else f", оклады **{fmt(min(role_pays))}–"
                             f"{fmt(max(role_pays))}**")
        bonus = self.eco.setting(gid, "бонус.сумма")
        transfer_fee = self.eco.setting(gid, "перевод.комиссия")
        residence_role = self.eco.setting(gid, "внж.роль")
        bank_role = self.eco.setting(gid, "банк.роль")
        loan_rate = self.eco.setting(gid, "кредит.ставка")
        loan_limit = self.eco.setting(gid, "кредит.лимит")
        dep_rate = self.eco.setting(gid, "вклад.ставка")
        dep_limit = self.eco.setting(gid, "вклад.максимум")
        auction_days = self.eco.setting(gid, "аукцион.длительность")
        event_hours = self.eco.setting(gid, "событие.длительность")
        e = discord.Embed(
            title="⚙️ Настройки сервера", color=0x95A5A6,
            description=(
                f"Сервер: **{guild.name}**\n"
                "Настройки действуют только на этом сервере. "
                "Администрация всегда имеет доступ.\n\n"
                "**Текущие параметры**\n"
                f"🕵️ Кража: минимум **{fmt(minimum)}**, "
                f"шанс **{chance_max}% → {chance_min}%**, "
                f"штраф **{fine}%** (мин. {fmt(fine_min)})\n"
                f"⏱ Кулдаун кражи: **{fmt_wait(cooldown) if cooldown else 'нет'}**\n"
                f"🛂 ВНЖ: **{fmt(price)}** · роль "
                f"**{settings.format_value('внж.роль', residence_role)}**\n"
                f"🏦 Банк: роль клиента "
                f"**{settings.format_value('банк.роль', bank_role)}**\n"
                f"📊 Биржа: комиссия **{commission:g}%**, сессия **{days} дн.**\n"
                f"🏛 Налог: **{tax_rate:g}%** · зарплата "
                f"**{fmt(salary_min)}–{fmt(salary_max)}** · "
                f"кулдаун **{fmt_wait(salary_cd) if salary_cd else 'нет'}** · "
                f"ролей с `!зп`: **{len(role_pays)}**"
                f"{role_pay} · "
                f"бонус **{fmt(bonus)}** · комиссия перевода **{transfer_fee:g}%**\n"
                f"💸 Выдача: **{fmt(limit) if limit else 'без лимита'}**\n"
                f"🎉 Партии: пошлина "
                f"**{settings.format_value('партия.пошлина', party_fee)}**\n"
                f"💳 Банк: кредит до **{fmt(loan_limit)}** под "
                f"**{loan_rate:g}%**, вклад **{dep_rate:g}%/сутки** "
                f"(до {fmt(dep_limit)})\n"
                f"🔨 Аукцион: **{auction_days} дн.** · "
                f"🎲 Событие: **{event_hours} ч**\n\n"
                "`!настройки список` — все значения\n"
                "`!настройки доступ` — доступ команд\n"
                "`!настройки кулдауны` — кулдауны\n"
                "`!настройки помощь` — как менять"))
        e.set_footer(text="Настройки · только администрация")
        return e

    def settings_values_embed(self, guild) -> discord.Embed:
        gid = guild.id
        lines = []
        for category in settings.CATEGORIES:
            keys = [key for key, spec in settings.VALUE_SPECS.items()
                    if spec["category"] == category]
            if not keys:
                continue
            lines.append(f"**{category}**")
            for key in keys:
                mark = " · изменено" if self.eco.has_setting(gid, key) else ""
                value = settings.format_value(key, self.eco.setting(gid, key))
                lines.append(f"`{key}` = **{value}**{mark}")
            lines.append("")
        lines.append("**⏱ Кулдауны команд**")
        any_cooldown = False
        for key, info in settings.COMMANDS.items():
            seconds = self.eco.command_cooldown(gid, key)
            if seconds:
                any_cooldown = True
                lines.append(f"`кулдаун.{key}` = **{fmt_wait(seconds)}**")
        if not any_cooldown:
            lines.append("• все команды без кулдауна")
        lines.append("\nИзменить: `!настройки <ключ> <значение>`")
        e = discord.Embed(title="⚙️ Все настройки", color=0x95A5A6,
                          description="\n".join(lines))
        e.set_footer(text="Ключи можно писать через точку или пробел")
        return e

    def _role_mentions(self, guild, role_ids) -> str:
        out = []
        for role_id in role_ids:
            role = guild.get_role(role_id) if guild else None
            out.append(role.mention if role else f"`{role_id}`")
        return ", ".join(out)

    def settings_access_embed(self, guild) -> discord.Embed:
        gid = guild.id
        lines = ["Администрация всегда имеет доступ.\n"]
        for key, info in settings.COMMANDS.items():
            rule = self.eco.access_rule(gid, key)
            level = settings.LEVEL_LABELS.get(rule["level"], rule["level"])
            extra = ""
            if rule["roles"]:
                extra = " · " + self._role_mentions(guild, rule["roles"])
            lines.append(f"{info['emoji']} `{info['display']}` — **{level}**{extra}")
        lines.append("\nИзменить: `!настройки доступ <команда> <уровень>`")
        lines.append("Уровни: `все` · `регулятор` · `админ` · `выкл`")
        e = discord.Embed(title="⚙️ Доступ к командам", color=0x95A5A6,
                          description="\n".join(lines))
        e.set_footer(text="Доп. роли: !настройки доступ <команда> роль @роль")
        return e

    def settings_cooldowns_embed(self, guild) -> discord.Embed:
        gid = guild.id
        lines = []
        for key, info in settings.COMMANDS.items():
            seconds = self.eco.command_cooldown(gid, key)
            shown = fmt_wait(seconds) if seconds else "без кулдауна"
            if key == "зп":
                shown = "по ролям: !зп список"
            lines.append(f"{info['emoji']} `{info['display']}` — **{shown}**")
        lines.append("\nИзменить: `!настройки кулдаун <команда> <секунды|10м|1ч>`")
        e = discord.Embed(title="⚙️ Кулдауны команд", color=0x95A5A6,
                          description="\n".join(lines))
        e.set_footer(text="0 или «выкл» — отключить кулдаун")
        return e

    def settings_help_embed(self) -> discord.Embed:
        return discord.Embed(
            title="⚙️ Настройки — помощь", color=0x95A5A6,
            description=(
                "**Только администрация.** Настройки хранятся отдельно для каждого сервера.\n\n"
                "**Обзор и списки**\n"
                "`!настройки` — текущие параметры\n"
                "`!настройки список` — все значения\n"
                "`!настройки доступ` — доступ команд\n"
                "`!настройки кулдауны` — кулдауны\n\n"
                "**Значения**\n"
                "`!настройки <ключ> <значение>`\n"
                "`!настройки внж.цена 50000`\n"
                "`!настройки внж.роль @роль`\n"
                "`!настройки внж.роль 0` — авто\n"
                "`!настройки кража.шанс_макс 80`\n"
                "`!настройки биржа.комиссия 2`\n"
                "`!настройки перевод.комиссия 2`\n"
                "`!настройки кредит.ставка 15`\n"
                "`!настройки событие.длительность 48`\n"
                "`!настройки выдать.максимум 100000`\n\n"
                "**Доступ**\n"
                "`!настройки доступ <команда> все|регулятор|админ|выкл`\n"
                "`!настройки доступ <команда> роль @роль…`\n"
                "`!настройки доступ <команда> +@роль` / `-@роль`\n"
                "`!настройки доступ <команда> сброс`\n\n"
                "**Кулдаун**\n"
                "`!настройки кулдаун <команда> <секунды|10м|1ч>`\n"
                "`!настройки кулдаун украсть 0` — отключить\n\n"
                "**Сброс**\n"
                "`!настройки сброс <ключ>` — один параметр\n"
                "`!настройки сброс` — всё для этого сервера\n\n"
                "Команды: " + ", ".join(f"`{k}`" for k in settings.COMMANDS)))

    def setting_card_embed(self, guild_id, key) -> discord.Embed:
        key = settings.resolve_value_key(key)
        spec = settings.VALUE_SPECS[key]
        value = self.eco.setting(guild_id, key)
        custom = self.eco.has_setting(guild_id, key)
        default = (self.eco.residence_price() if key == "внж.цена"
                   else spec["default"])
        if spec["kind"] == "role":
            limits = "Допустимо: @роль или её ID · `0` — авто"
        else:
            lo = settings.format_value(key, spec["min"])
            hi = settings.format_value(key, spec["max"])
            limits = f"Допустимо: {lo} — {hi}"
        e = discord.Embed(
            title=f"⚙️ {spec['label']}", color=0x95A5A6,
            description=(f"`{key}`\n"
                         f"Сейчас: **{settings.format_value(key, value)}**\n"
                         f"По умолчанию: {settings.format_value(key, default)}\n"
                         f"{limits}\n"
                         f"Источник: **{'настроено для сервера' if custom else 'по умолчанию'}**\n\n"
                         f"Изменить: `!настройки {key} <значение>`\n"
                         f"Сброс: `!настройки сброс {key}`"))
        return e

    def access_card_embed(self, guild, key) -> discord.Embed:
        key = settings.resolve_command_key(key)
        info = settings.COMMANDS[key]
        rule = self.eco.access_rule(guild.id, key)
        level = settings.LEVEL_LABELS.get(rule["level"], rule["level"])
        extra = self._role_mentions(guild, rule["roles"]) if rule["roles"] else "нет"
        e = discord.Embed(
            title=f"⚙️ Доступ · {info['label']}", color=0x95A5A6,
            description=(f"`{info['display']}`\n"
                         f"Уровень: **{level}**\n"
                         f"Доп. роли: {extra}\n\n"
                         f"`!настройки доступ {key} все|регулятор|админ|выкл`\n"
                         f"`!настройки доступ {key} роль @роль…`\n"
                         f"`!настройки доступ {key} +@роль` / `-@роль`\n"
                         f"`!настройки доступ {key} сброс`"))
        return e

    def cooldown_card_embed(self, guild, key) -> discord.Embed:
        key = settings.resolve_command_key(key)
        info = settings.COMMANDS[key]
        seconds = self.eco.command_cooldown(guild.id, key)
        default = settings.COOLDOWN_DEFAULTS.get(key, 0)
        e = discord.Embed(
            title=f"⚙️ Кулдаун · {info['label']}", color=0x95A5A6,
            description=(f"`{info['display']}`\n"
                         f"Сейчас: **{fmt_wait(seconds) if seconds else 'без кулдауна'}**\n"
                         f"По умолчанию: {fmt_wait(default) if default else 'без кулдауна'}\n\n"
                         f"Изменить: `!настройки кулдаун {key} <секунды|10м|1ч>`\n"
                         f"Сброс: `!настройки кулдаун {key} сброс`"))
        return e

    async def settings_set(self, ctx, guild_id, key, value_text):
        if not value_text:
            return await ctx.send(embed=self.setting_card_embed(guild_id, key))
        spec = settings.VALUE_SPECS[key]
        if spec["kind"] == "role" and ctx.message.role_mentions:
            value_text = str(ctx.message.role_mentions[0].id)
        try:
            old = self.eco.setting(guild_id, key)
            new = self.eco.set_setting(guild_id, key, value_text)
        except (ValueError, KeyError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        if spec["kind"] == "role" and new and ctx.guild:
            role = ctx.guild.get_role(new)
            if role is None:
                try:
                    role = await ctx.guild.fetch_role(new)
                except (discord.NotFound, discord.HTTPException,
                        discord.Forbidden):
                    role = None
            if role is None:
                if old:
                    self.eco.set_setting(guild_id, key, old)
                else:
                    self.eco.reset_setting(guild_id, key)
                return await ctx.send(embed=to_embed(err(
                    f"Роль <@&{new}> не найдена на сервере.")))
        e = discord.Embed(
            title=f"⚙️ {spec['label']}", color=0x2ECC71,
            description=(f"`{key}`\n"
                         f"Было: **{settings.format_value(key, old)}**\n"
                         f"Стало: **{settings.format_value(key, new)}**\n\n"
                         f"Вернуть: `!настройки сброс {key}`"))
        await ctx.send(embed=e)

    async def settings_access(self, ctx, guild_id, text):
        key, rest = self._split_access_key(text)
        if not key:
            return await ctx.send(embed=to_embed(err(
                "Неизвестная команда. Список: `!настройки доступ`.")))
        if key in settings.LOCKED:
            return await ctx.send(embed=to_embed(err(
                "Доступ к этой команде закреплён за администрацией.")))
        if not rest:
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        low = rest.casefold().replace("ё", "е").strip()
        if low in ("сброс", "reset", "по умолчанию", "поумолчанию", "default"):
            self.eco.reset_access(guild_id, key)
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        if (low.startswith("роль") or low.startswith("role")
                or rest.startswith(("@", "<@&"))):
            roles = self._role_targets(ctx, rest)
            if not roles:
                return await ctx.send(embed=to_embed(err(
                    f"Укажи роли: `!настройки доступ {key} роль @роль`.")))
            self.eco.set_access_roles(guild_id, key, [r.id for r in roles])
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        if low.startswith("+") or low.startswith("-"):
            roles = self._role_targets(ctx, rest)
            if not roles:
                return await ctx.send(embed=to_embed(err(
                    f"Укажи роль: `!настройки доступ {key} +@роль`.")))
            try:
                for role in roles:
                    if low.startswith("+"):
                        self.eco.add_access_role(guild_id, key, role.id)
                    else:
                        self.eco.remove_access_role(guild_id, key, role.id)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        level = settings.resolve_level(rest)
        if level:
            try:
                self.eco.set_access_level(guild_id, key, level)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        return await ctx.send(embed=to_embed(err(
            "Уровни: `все`, `регулятор`, `админ`, `выкл`.\n"
            "Или роли: `роль @роль`, `+@роль`, `-@роль`.")))

    async def settings_cooldown(self, ctx, guild_id, text):
        key, rest = self._split_setting_key(text, settings.resolve_command_key)
        if key == "зп":
            return await ctx.send("Кулдаун задаётся для каждой роли: `!зп добавить @роль 2500 2д`.")
        if not key:
            return await ctx.send(embed=to_embed(err(
                "Неизвестная команда. Список: `!настройки кулдауны`.")))
        if not rest:
            return await ctx.send(embed=self.cooldown_card_embed(ctx.guild, key))
        low = rest.casefold().replace("ё", "е").strip()
        if low in ("сброс", "reset", "по умолчанию", "поумолчанию", "default"):
            self.eco.reset_command_cooldown(guild_id, key)
            return await ctx.send(embed=self.cooldown_card_embed(ctx.guild, key))
        try:
            seconds = settings.parse_seconds(rest)
        except ValueError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        self.eco.set_command_cooldown(guild_id, key, seconds)
        return await ctx.send(embed=self.cooldown_card_embed(ctx.guild, key))

    async def settings_reset(self, ctx, guild_id, text):
        if not text or text.casefold() in ("все", "all", "сервер"):
            self.eco.reset_guild_settings(guild_id)
            return await ctx.send(embed=self.settings_overview_embed(ctx.guild))
        key = settings.resolve_value_key(text)
        if key:
            self.eco.reset_setting(guild_id, key)
            return await ctx.send(embed=self.setting_card_embed(guild_id, key))
        key = settings.resolve_command_key(text)
        if key:
            self.eco.reset_access(guild_id, key)
            self.eco.reset_command_cooldown(guild_id, key)
            return await ctx.send(embed=self.access_card_embed(ctx.guild, key))
        return await ctx.send(embed=to_embed(err(
            "Неизвестный ключ. Смотри `!настройки список`.")))

    @commands.command(name="настройки",
                      aliases=["настройка", "конфиг", "сет", "settings", "cfg"])
    async def settings_cmd(self, ctx, *, args: str = ""):
        if not is_admin(ctx.author):
            return await ctx.send(embed=to_embed(err(
                "⛔ Настройки доступны только администрации.")))
        if not ctx.guild:
            return await ctx.send(embed=to_embed(err(
                "Настройки работают только на сервере.")))
        gid = ctx.guild.id
        text = args.strip()
        if not text:
            return await ctx.send(embed=self.settings_overview_embed(ctx.guild))

        parts = text.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е")
        rest = parts[1].strip() if len(parts) > 1 else ""

        if sub in ("обзор", "статус", "overview"):
            return await ctx.send(embed=self.settings_overview_embed(ctx.guild))
        if sub in ("список", "все", "значения", "values", "list"):
            return await ctx.send(embed=self.settings_values_embed(ctx.guild))
        if sub in ("доступ", "доступы", "access"):
            if not rest:
                return await ctx.send(embed=self.settings_access_embed(ctx.guild))
            return await self.settings_access(ctx, gid, rest)
        if sub in ("кулдаун", "кулдауны", "cooldown", "cooldowns", "кд"):
            if not rest:
                return await ctx.send(embed=self.settings_cooldowns_embed(ctx.guild))
            return await self.settings_cooldown(ctx, gid, rest)
        if sub in ("помощь", "help", "?"):
            return await ctx.send(embed=self.settings_help_embed())
        if sub in ("сброс", "reset"):
            return await self.settings_reset(ctx, gid, rest)
        if sub in ("установить", "set"):
            key, value_text = self._split_setting_key(
                rest, settings.resolve_value_key)
            if not key:
                return await ctx.send(embed=to_embed(err(
                    "Неизвестный ключ. Смотри `!настройки список`.")))
            return await self.settings_set(ctx, gid, key, value_text)

        key, value_text = self._split_setting_key(text, settings.resolve_value_key)
        if key:
            return await self.settings_set(ctx, gid, key, value_text)
        return await ctx.send(embed=to_embed(err(
            "Неизвестная настройка.\n"
            "`!настройки` — обзор\n"
            "`!настройки список` — все ключи\n"
            "`!настройки помощь` — как менять")))

    @commands.command(name="хелп", aliases=["помощь", "команды", "хэлп", "гайд"])
    async def help_cmd(self, ctx, section: str = ""):
        key = section.casefold().replace("ё", "е")
        if key.isdigit():
            page = max(0, min(int(key) - 1, len(HELP_PAGES) - 1))
        else:
            page = HELP_ALIASES.get(key, 0)
        await ctx.send(embed=help_embed(page), view=HelpView(page))

    @commands.command(name="версия", aliases=["бот"])
    async def version_cmd(self, ctx):
        data = Path(DATA)
        exists = data.exists()
        accounts = self.eco.d.get("accounts", {})
        jobs = self.eco.d.get("jobs", [])
        if not isinstance(accounts, dict):
            accounts = {}
        if not isinstance(jobs, list):
            jobs = []
        data_line = f"Данные: `{data}`"
        if exists:
            stat = data.stat()
            data_line += (f" · {stat.st_size / 1024:.1f} КБ · "
                          f"{time.strftime('%d.%m %H:%M:%S', time.localtime(stat.st_mtime))}")
        else:
            data_line += " · файла ещё нет"
        gov_data = bool(os.getenv("GOV_DATA"))
        lines = [
            f"Версия: **v{BOT_VERSION}**",
            f"Экземпляр: `{INSTANCE_ID}`",
            f"Аптайм: **{fmt_wait(time.time() - BOT_STARTED)}**",
            data_line,
            "GOV_DATA: " + ("задан" if gov_data else
                             "**не задан** — на Railway нужен volume"),
            f"Аккаунтов: **{len(accounts)}** · выплат в журнале: **{len(jobs)}**",
        ]
        if ctx.guild:
            salary_roles = [cfg for cfg in self.eco.work_role_configs(ctx.guild.id).values()
                            if num(cfg.get("amount")) > 0]
            lines.append(f"Окладов на сервере: **{len(salary_roles)}**")
        e = discord.Embed(title="🤖 Бот экономики", color=0x3498DB,
                          description="\n".join(lines))
        e.set_footer(text="Два ответа на одну команду = запущено несколько копий бота")
        await ctx.send(embed=e)

    @commands.command(name="цб")
    async def cb(self, ctx, *, args: str = ""):
        if not can_use(self.eco, ctx.author, "цб"):
            return await ctx.send(embed=to_embed(err(
                "⛔ Нет доступа к госбюджету.")))
        resp = self.eco.handle("!цб " + args, admin=ctx.author.id,
                               guild_id=ctx.guild.id if ctx.guild else None,
                               role_ids=[role.id for role in ctx.author.roles])
        await ctx.send(embed=to_embed(resp), view=ActionView(
            self.eco, resp, ctx.guild.id if ctx.guild else None) if resp["buttons"] else None)

    @commands.command(name="чек", aliases=["чеки", "receipt"])
    async def receipt_cmd(self, ctx, *, args: str = ""):
        words = args.split()
        if not words:
            resp = self.eco.receipts_card(5, uid=ctx.author.id)
        else:
            receipt = self.eco.receipt(words[0])
            if not receipt:
                return await ctx.send(embed=to_embed(err("Чек не найден.")))
            resp = self.eco.receipt_card(receipt)
        await ctx.send(embed=to_embed(resp))

    @commands.command(name="арест")
    async def arrest(self, ctx, *, args: str = ""):
        if not can_use(self.eco, ctx.author, "арест"):
            return await ctx.send(embed=to_embed(err(
                "⛔ Нет доступа к аресту.")))
        parts = args.split()
        release = bool(parts) and parts[0].lower() == "вернуть"
        if release:
            parts = parts[1:]
        target = ctx.message.mentions[0] if ctx.message.mentions else None
        left = [p for p in parts if not p.startswith("<@")]
        if target is None and left and left[0].isdigit():
            target = ctx.guild.get_member(int(left[0])) if ctx.guild else None
            left = left[1:]
        if target is None:
            return await ctx.send(embed=to_embed(err(
                "Использование: `!арест @человек <сумма|все>` · `!арест вернуть @человек <сумма|все>`")))
        if getattr(target, "bot", False):
            return await ctx.send(embed=to_embed(err("Бота арестовать нельзя.")))
        if not left:
            return await ctx.send(embed=to_embed(err("Укажи сумму числом или `все`.")))
        try:
            amount = parse_amount(" ".join(left))
            if release:
                rec = self.eco.release(target.id, amount, admin=ctx.author.id)
                desc = (f"<@{target.id}>: возвращено **{fmt(rec['amount'])}** наличными.\n"
                        f"Осталось в резерве: **{fmt(rec['reserve'])}**")
                title, color = "🔓 Арест снят", "2ecc71"
            else:
                rec = self.eco.arrest(target.id, amount, admin=ctx.author.id)
                desc = (f"<@{target.id}>: в резерв переведено **{fmt(rec['amount'])}**\n"
                        f"💵 наличные: {fmt(rec['cash'])} · 🏦 счёт: {fmt(rec['bank'])}\n"
                        f"🔒 Всего в резерве: **{fmt(rec['reserve'])}**")
                title, color = "🔒 Деньги арестованы", "e74c3c"
            await ctx.send(embed=to_embed({"title": title, "description": desc, "color": color,
                                           "footer": "Арест · администрация", "buttons": []}))
        except InsufficientFunds as e:
            what = "В резерве" if release else "У человека доступно"
            await ctx.send(embed=to_embed(err(f"❌ {what} только {fmt(e.available)}.")))
        except (WalletError, ValueError) as e:
            await ctx.send(embed=to_embed(err(str(e))))

    @commands.command(name="баланс")
    async def balance(self, ctx):
        sent = await ctx.send(embed=self.balance_embed(ctx.author),
                              view=BalanceView(self, ctx.author),
                              nonce=command_nonce(ctx, "bal"))
        if (getattr(self.bot, "user", None) is not None
                and getattr(ctx, "channel", None) is not None):
            task = asyncio.create_task(self._cleanup_stale_balance(ctx, sent))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    @commands.command(name="перевод", aliases=["перевести", "пей", "pay"])
    async def transfer_cmd(self, ctx, *, args: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err(
                "❌ Ты банкрот. Все экономические операции заблокированы.")))
        target = ctx.message.mentions[0] if ctx.message.mentions else None
        words = [w for w in args.split() if not w.startswith("<@")]
        if target is None and words and words[0].isdigit():
            target = await get_member(ctx.guild, int(words.pop(0)))
        if target is None:
            return await ctx.send(embed=to_embed(err(
                "Использование: `!перевод @человек <сумма>`\n"
                "Или: `!перевод <ID> <сумма>`")))
        if target.id == ctx.author.id:
            return await ctx.send(embed=to_embed(err(
                "Себе переводить нельзя.")))
        if getattr(target, "bot", False):
            return await ctx.send(embed=to_embed(err("Ботам деньги не нужны.")))
        if has_role(target, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err(
                "❌ Получатель — банкрот. Переводы ему заблокированы.")))
        if not words:
            return await ctx.send(embed=to_embed(err(
                "Укажи сумму: `!перевод @человек <сумма>`.")))
        try:
            amount = parse_amount(" ".join(words))
            if amount is None:
                raise ValueError("Укажи точную сумму, а не `все`.")
            rec = self.eco.transfer(
                ctx.author.id, target.id, amount,
                guild_id=ctx.guild.id if ctx.guild else 0)
        except (WalletError, ValueError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        e = discord.Embed(
            title="💸 Перевод выполнен", color=0x2ECC71,
            description=(f"Кому: <@{target.id}>\n"
                         f"Сумма: **{fmt(rec['amount'])}**\n"
                         f"Комиссия: **{fmt(rec['fee'])}**\n"
                         f"Списано всего: **{fmt(rec['total'])}**\n\n"
                         f"💵 наличные: {fmt(rec['cash'])} · "
                         f"🏦 счёт: {fmt(rec['bank'])}\n"
                         f"Остаток: {fmt(rec['cash_left'])} / "
                         f"{fmt(rec['bank_left'])}"))
        e.set_footer(text="Комиссия уходит в госбюджет")
        await ctx.send(embed=e)

    def work_info_embed(self, guild, member=None) -> discord.Embed:
        gid = guild.id if guild else 0
        minimum, maximum = self.eco.work_range(gid)
        cooldown = self.eco.command_cooldown(gid, "работа")
        mult = events.salary_mult(self.eco, gid)
        salary = fmt(minimum) if minimum == maximum else f"{fmt(minimum)}–{fmt(maximum)}"
        article = self.eco.article("зарплаты")
        lines = [
            f"За смену: **{salary}**",
            f"Кулдаун: **{fmt_wait(cooldown) if cooldown else 'нет'}**",
            f"Событие: ×{mult:g}",
            f"Статья «Зарплаты»: **{fmt(article['balance'])}**",
            f"Казна: **{fmt(self.eco.treasury_balance())}**",
            "Оклады за роли выдаются отдельно: `!зп список`.",
        ]
        e = discord.Embed(title="💼 Работа", color=0x2ECC71,
                          description="\n".join(lines))
        e.set_footer(text="Настройка: !работа минимум|максимум|сумма|кулдаун")
        return e

    def work_changed_embed(self, guild, member, title, note) -> discord.Embed:
        e = self.work_info_embed(guild, member)
        e.title = title
        e.description = note + "\n\n" + (e.description or "")
        return e

    async def salary_list(self, ctx):
        gid = ctx.guild.id
        configs = self.eco.work_role_configs(gid)
        member_roles = {role.id for role in getattr(ctx.author, "roles", None) or []}
        paid = [(rid, cfg) for rid, cfg in configs.items()
                if num(cfg.get("amount")) > 0]
        paid.sort(key=lambda item: (-num(item[1]["amount"]), item[0]))
        mine = sum(1 for rid, _ in paid if rid in member_roles)
        lines = []
        if paid:
            lines.append(f"Окладов: **{len(paid)}** · доступно тебе: **{mine}**\n")
        for rid, cfg in paid:
            mention = self._role_mentions(ctx.guild, [rid])
            cd = fmt_wait(cfg["cooldown"]) if cfg["cooldown"] else "нет"
            line = f"{mention} — **{fmt(cfg['amount'])}** · кулдаун: {cd}"
            if rid in member_roles:
                wait = self.eco.work_role_wait(ctx.author.id, gid, rid)
                line += (f" · ⏳ через {fmt_wait(wait)}" if wait
                         else " · ✅ доступно")
            lines.append(line)
        legacy = [(rid, cfg) for rid, cfg in configs.items()
                  if num(cfg.get("amount")) <= 0]
        if legacy:
            if paid:
                lines.append("")
            lines.append("**Без оклада**")
            for rid, _ in legacy:
                lines.append(self._role_mentions(ctx.guild, [rid]))
        if not lines:
            lines.append("Оклады пока не назначены.\n"
                         "Админ: `!зп добавить @роль 2500 2д`.")
        for start in range(0, len(lines), 20):
            e = discord.Embed(title="💰 Зарплаты за роли", color=0x2ECC71,
                              description="\n".join(lines[start:start + 20]))
            e.set_footer(text="!зп — забрать лучший оклад · !зп @роль — конкретная роль")
            await ctx.send(embed=e)

    @staticmethod
    def salary_role_id(token):
        match = re.fullmatch(r"<@&([0-9]{1,20})>|([0-9]{1,20})", token)
        if not match:
            raise ValueError("Выбери роль через @упоминание или укажи её ID.")
        return int(match[1] or match[2])

    async def manage_salary(self, ctx, args):
        if not can_use(self.eco, ctx.author, "работа.управление"):
            return await ctx.send(embed=to_embed(err("Нет доступа к настройке окладов.")))
        gid = ctx.guild.id
        words = args.split()
        action = words[0].casefold() if words else ""
        if len(words) == 1 and action in ("сброс", "очистить", "reset", "clear"):
            self.eco.clear_work_roles(gid)
            return await ctx.send("Все ролевые оклады удалены.")
        removing = action in ("удалить", "убрать", "снять", "remove", "del")
        if removing or action in ("добавить", "add", "задать", "set"):
            words.pop(0)
        try:
            if removing and len(words) == 1:
                rid = self.salary_role_id(words[0])
                if self.eco.work_role(gid, rid) is None:
                    raise ValueError("Этой роли нет в списке окладов.")
                self.eco.remove_work_role(gid, rid)
                note = f"Оклад для {self._role_mentions(ctx.guild, [rid])} удалён."
            elif not removing and len(words) == 3:
                rid = self.salary_role_id(words[0])
                role = ctx.guild.get_role(rid)
                if not role or role.is_default():
                    raise ValueError("Выбери существующую роль сервера, кроме @everyone.")
                self.eco.set_work_role(gid, rid, words[1], words[2])
                cfg = self.eco.work_role(gid, rid)
                cd = fmt_wait(cfg['cooldown']) if cfg['cooldown'] else 'нет'
                note = (f"{role.mention} — **{fmt(cfg['amount'])}** · кулдаун: {cd}\n"
                        "Получить: `!зп` · Все оклады: `!зп список`")
            else:
                raise ValueError("`!зп добавить @роль 2500 2д` или `!зп удалить @роль`.")
        except ValueError as exc:
            return await ctx.send(embed=to_embed(err(str(exc))))
        await ctx.send(embed=discord.Embed(title="💰 Оклады", description=note, color=0x2ECC71))

    @commands.command(name="зп", aliases=["зарплата"])
    async def salary(self, ctx, *, args: str = ""):
        if not isinstance(ctx.author, discord.Member):
            return await ctx.send(embed=to_embed(err("Зарплата доступна только на сервере.")))
        words = args.split()
        action = words[0].casefold() if words else ""
        if action in ("список", "роли", "инфо"):
            return await self.salary_list(ctx)
        if action in ("добавить", "удалить", "сброс", "роль"):
            return await self.manage_salary(ctx, " ".join(words[1:]) if action == "роль" else args)
        if action in ("получить", "забрать"):
            words.pop(0)
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("Ты банкрот. Зарплата недоступна.")))
        try:
            if len(words) > 1:
                raise ValueError("Используй `!зп` или `!зп @роль`.")
            rid = self.salary_role_id(words[0]) if words else None
            rec = self.eco.claim_role_salary(ctx.author.id, ctx.guild.id,
                                             [r.id for r in ctx.author.roles], rid)
        except (WalletError, ValueError) as exc:
            return await ctx.send(embed=to_embed(err(str(exc))))
        e = discord.Embed(title="💰 Зарплата получена", color=0x2ECC71,
                          description=(f"<@&{rec['role_id']}> · **+{fmt(rec['salary'])}**\n"
                                       f"Наличные: **{fmt(rec['cash'])}** · `!баланс`"))
        if rec["cooldown"]:
            e.set_footer(text=(f"Следующая выплата через {fmt_wait(rec['cooldown'])}"
                               f" · v{BOT_VERSION}"))
        else:
            e.set_footer(text=f"v{BOT_VERSION}")
        await ctx.send(embed=e, nonce=command_nonce(ctx, "zp"))

    @commands.command(name="работа", aliases=["работать"])
    async def work(self, ctx, *, args: str = ""):
        if not isinstance(ctx.author, discord.Member):
            return await ctx.send(embed=to_embed(err(
                "Работа доступна только на сервере.")))
        gid = ctx.guild.id if ctx.guild else 0
        text = args.strip()
        sub = ""
        rest = ""
        if text:
            parts = text.split(maxsplit=1)
            sub = parts[0].casefold().replace("ё", "е")
            rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("инфо", "статус", "info", "помощь", "help"):
            return await ctx.send(embed=self.work_info_embed(ctx.guild, ctx.author))
        if sub in ("роли", "роль", "roles", "role"):
            if not rest:
                return await self.salary_list(ctx)
            return await self.manage_salary(ctx, rest)

        management = sub in (
            "минимум", "мин", "min", "максимум", "макс", "max",
            "сумма", "зарплата", "salary", "оклад",
            "кулдаун", "кд", "cooldown")
        if management and not can_use(self.eco, ctx.author, "работа.управление"):
            return await ctx.send(embed=to_embed(err(
                "⛔ Настройка работы доступна регуляторам и администрации.")))

        if sub in ("минимум", "мин", "min"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!работа минимум <сумма>`.")))
            try:
                value = settings.coerce_value("работа.минимум", rest)
                value = self.eco.set_setting(gid, "работа.минимум", value)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.work_changed_embed(
                ctx.guild, ctx.author, "💼 Минимум обновлён",
                f"Минимальная зарплата: **{fmt(value)}**."))

        if sub in ("максимум", "макс", "max"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!работа максимум <сумма>`.")))
            try:
                value = settings.coerce_value("работа.максимум", rest)
                value = self.eco.set_setting(gid, "работа.максимум", value)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.work_changed_embed(
                ctx.guild, ctx.author, "💼 Максимум обновлён",
                f"Максимальная зарплата: **{fmt(value)}**."))

        if sub in ("сумма", "зарплата", "salary", "оклад"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!работа сумма <сумма>`.")))
            try:
                value = settings.coerce_value("работа.минимум", rest)
                self.eco.set_setting(gid, "работа.минимум", value)
                self.eco.set_setting(gid, "работа.максимум", value)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.work_changed_embed(
                ctx.guild, ctx.author, "💼 Зарплата обновлена",
                f"Фиксированная зарплата: **{fmt(value)}**."))

        if sub in ("кулдаун", "кд", "cooldown"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!работа кулдаун 4ч` или `0`.")))
            try:
                seconds = settings.parse_seconds(rest)
                self.eco.set_command_cooldown(gid, "работа", seconds)
            except ValueError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.work_changed_embed(
                ctx.guild, ctx.author, "💼 Кулдаун обновлён",
                f"Кулдаун работы: **{fmt_wait(seconds) if seconds else 'нет'}**."))

        if sub:
            return await ctx.send(embed=to_embed(err("Используй `!работа инфо` или `!зп список`.")))
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err(
                "❌ Ты банкрот. Работа недоступна.")))
        try:
            rec = self.eco.work(ctx.author.id, gid, enforce_cooldown=True)
        except WalletError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        rate = (f"**{fmt(rec['min'])}–{fmt(rec['max'])}**"
                if rec["min"] != rec["max"] else f"**{fmt(rec['min'])}**")
        e = discord.Embed(
            title="💼 Рабочий день завершён", color=0x2ECC71,
            description=(f"Профессия: **{rec['profession']}**\n"
                         f"Зарплата: **{fmt(rec['salary'])}**\n"
                         f"Диапазон: {rate}\n"
                         f"Наличные: **{fmt(rec['cash'])}**\n"
                         f"Выплачено из статьи «Зарплаты» / казны · "
                         f"остаток: **{fmt(rec['gov'])}**"))
        cooldown = rec["cooldown"]
        e.set_footer(text=(
            f"Следующая работа через {fmt_wait(cooldown)} · v{BOT_VERSION}"
            if cooldown else f"Можно работать снова · v{BOT_VERSION}"))
        await ctx.send(embed=e, nonce=command_nonce(ctx, "work"))

    @commands.command(name="бонус", aliases=["дейли", "ежедневно", "daily"])
    async def bonus(self, ctx):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err(
                "❌ Ты банкрот. Бонус недоступен.")))
        gid = ctx.guild.id if ctx.guild else 0
        try:
            rec = self.eco.claim_bonus(ctx.author.id, gid)
        except WalletError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        e = discord.Embed(
            title="🎁 Ежедневный бонус", color=0x2ECC71,
            description=(f"Получено: **{fmt(rec['amount'])}**\n"
                         f"Серия: **{rec['streak']}** дн. "
                         f"(×{rec['multiplier']:g})\n"
                         f"Наличные: **{fmt(rec['cash'])}**\n"
                         f"Выплачено из казны · остаток: **{fmt(rec['gov'])}**"))
        e.set_footer(text="Серия растёт при заходе каждый день · максимум ×2")
        await ctx.send(embed=e)

    @commands.command(name="топ", aliases=["рейтинг", "top"])
    async def top(self, ctx, what: str = ""):
        kind = what.strip().casefold().replace("ё", "е")
        gid = ctx.guild.id if ctx.guild else 0
        if kind in ("компании", "компания", "бизнес", "co"):
            rows = self.eco.top_companies(10)
            lines = []
            for i, row in enumerate(rows, 1):
                owner = f" · <@{row['owner']}>" if row["owner"] else ""
                lines.append(f"**{i}.** {row['name']} — "
                             f"**{fmt(row['value'])}**{owner}")
            e = discord.Embed(
                title="🏢 Топ компаний", color=0x9B59B6,
                description="\n".join(lines) or "Компаний пока нет.")
            e.set_footer(text="По рыночной стоимости акций")
            return await ctx.send(embed=e)
        if kind in ("партии", "партия", "parties"):
            rows = self.eco.top_parties(gid, 10)
            lines = []
            for i, row in enumerate(rows, 1):
                owner = f" · <@{row['owner']}>" if row["owner"] else ""
                lines.append(f"**{i}.** {row['name']} — "
                             f"**{row['members']}** чел.{owner}")
            e = discord.Embed(
                title="🎉 Топ партий", color=0x9B59B6,
                description="\n".join(lines) or "Партий пока нет.")
            e.set_footer(text="По количеству участников")
            return await ctx.send(embed=e)
        by_cash = kind in ("наличные", "кэш", "cash")
        rows = [row for row in self.eco.top_wealth(
            10, "cash" if by_cash else "total")
            if (row["cash"] if by_cash else row["total"]) > 0]
        lines = []
        for i, row in enumerate(rows, 1):
            value = row["cash"] if by_cash else row["total"]
            lines.append(f"**{i}.** <@{row['uid']}> — **{fmt(value)}**")
        e = discord.Embed(
            title=("💵 Топ по наличным" if by_cash else "🏆 Топ по капиталу"),
            color=0xF1C40F,
            description="\n".join(lines) or "Пока ни у кого нет денег.")
        e.set_footer(text="Ещё: !топ наличные · !топ компании · !топ партии")
        await ctx.send(embed=e)

    @commands.command(name="налог", aliases=["налоги", "tax"])
    async def tax(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("ставка", "rate", "процент"):
            if not rest:
                value = self.eco.setting(gid, "налог.ставка")
                return await ctx.send(embed=discord.Embed(
                    title="🏛 Ставка налога",
                    description=(f"Сейчас: **{value:g}%**\n"
                                 "Изменить: `!налог ставка <процент>`"),
                    color=0xF1C40F))
            try:
                value = self.eco.set_setting(gid, "налог.ставка", rest)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🏛 Ставка налога изменена",
                description=f"Новая ставка: **{value:g}%**",
                color=0x2ECC71))
        if sub in ("порог", "threshold", "минимум"):
            if not rest:
                value = self.eco.setting(gid, "налог.порог")
                return await ctx.send(embed=discord.Embed(
                    title="🏛 Необлагаемый порог",
                    description=(f"Сейчас: **{fmt(value)}**\n"
                                 "Изменить: `!налог порог <сумма>`"),
                    color=0xF1C40F))
            try:
                value = self.eco.set_setting(gid, "налог.порог", rest)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🏛 Порог изменён",
                description=f"Не облагается сумма до **{fmt(value)}**.",
                color=0x2ECC71))
        if sub in ("собрать", "collect", "взыскать"):
            words = rest.split()
            rate = words[0] if words else None
            threshold = " ".join(words[1:]) if len(words) > 1 else None
            try:
                rec = self.eco.collect_tax(
                    gid, admin=ctx.author.id, rate=rate, threshold=threshold)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            lines = [f"Ставка: **{rec['rate']:g}%** · "
                     f"порог: **{fmt(rec['threshold'])}**",
                     f"Собрано: **{fmt(rec['total'])}** · "
                     f"плательщиков: **{rec['payers']}**"]
            if rec["details"]:
                lines.append("\n**Кто заплатил больше всех**")
                for row in rec["details"][:5]:
                    lines.append(f"• <@{row['uid']}> — {fmt(row['amount'])}")
            e = discord.Embed(title="🏛 Налог собран", color=0x2ECC71,
                              description="\n".join(lines))
            e.set_footer(text="Деньги зачислены в госбюджет")
            return await ctx.send(embed=e)
        rate = self.eco.setting(gid, "налог.ставка")
        threshold = self.eco.setting(gid, "налог.порог")
        history = [row for row in self.eco.d.get("taxes", [])
                   if isinstance(row, dict)][-5:]
        lines = [f"Ставка: **{rate:g}%**",
                 f"Необлагаемый порог: **{fmt(threshold)}**",
                 "",
                 "`!налог ставка <процент>` — изменить ставку",
                 "`!налог порог <сумма>` — изменить порог",
                 "`!налог собрать` — взыскать налог со всех счетов"]
        if history:
            lines.append("\n**Последние сборы**")
            for row in reversed(history):
                lines.append(f"• {row.get('ts', '')[:10]} — "
                             f"**{fmt(row.get('total', 0))}** "
                             f"({row.get('payers', 0)} чел.)")
        e = discord.Embed(title="🏛 Налог на богатство", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Налог списывается сначала с наличных, затем со счёта")
        await ctx.send(embed=e)

    @commands.command(name="банк", aliases=["банки"])
    async def bank(self, ctx, *, args: str = ""):
        parts = args.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        rest = parts[1] if len(parts) > 1 else ""
        if sub in ("помощь", "help"):
            return await ctx.send(embed=discord.Embed(
                title="🏦 Банки", color=0xF1C40F,
                description=("`!банк` — список банков с лицензией\n"
                             "`!банк создать <название> [@владелец]` — создать банк (админ/регулятор)\n"
                             "`!банк роль [@роль|сброс]` — роль клиента банка (админ/регулятор)\n"
                             "`!счёт открыть [ID]` — открыть счёт\n"
                             "`!баланс` — профиль и кнопки банка")))
        if sub in ("роль", "role"):
            if not can_use(self.eco, ctx.author, "банк.роль"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к настройке роли банка.")))
            if not ctx.guild:
                return await ctx.send(embed=to_embed(err(
                    "Роль клиента банка настраивается только на сервере.")))
            gid = ctx.guild.id
            current = self.eco.setting(gid, "банк.роль")
            text = rest.strip()
            if not text:
                role = await self.resolve_bank_role(ctx.guild, create=False)
                if current:
                    shown = (role.mention if role
                             else f"<@&{current}> · роль не найдена")
                elif role:
                    shown = f"{role.mention} (авто)"
                else:
                    shown = "авто · будет создана при привязке банка"
                return await ctx.send(embed=discord.Embed(
                    title="🏦 Роль клиента банка", color=0xF1C40F,
                    description=(f"Сейчас: **{shown}**\n\n"
                                 "Выдаётся при привязке банка и снимается "
                                 "при закрытии счёта.\n"
                                 "Изменить: `!банк роль @роль` или "
                                 "`!банк роль <ID>`\n"
                                 "Сбросить в авто: `!банк роль сброс`")))
            mentions = getattr(ctx.message, "role_mentions", None) or []
            value = str(mentions[0].id) if mentions else text
            try:
                new = self.eco.set_setting(gid, "банк.роль", value)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            if new and not ctx.guild.get_role(new):
                try:
                    await ctx.guild.fetch_role(new)
                except (discord.NotFound, discord.HTTPException,
                        discord.Forbidden):
                    if current:
                        self.eco.set_setting(gid, "банк.роль", current)
                    else:
                        self.eco.reset_setting(gid, "банк.роль")
                    return await ctx.send(embed=to_embed(err(
                        f"Роль <@&{new}> не найдена на сервере.")))
            if new:
                desc = (f"Роль **{settings.format_value('банк.роль', new)}** "
                        "будет выдаваться клиентам банка.\n\n"
                        "Убедись, что роль бота выше этой роли.")
            else:
                role = await self.resolve_bank_role(ctx.guild, create=False)
                desc = ("Режим **авто**.\nСейчас используется: "
                        + (role.mention if role
                           else "будет создана при привязке банка"))
            return await ctx.send(embed=discord.Embed(
                title="🏦 Роль клиента банка обновлена", color=0x2ECC71,
                description=desc))
        if sub in ("создать", "открыть"):
            if not can_use(self.eco, ctx.author, "банк.создать"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к созданию банка.")))
            target = ctx.message.mentions[0] if ctx.message.mentions else ctx.author
            words = [w for w in rest.split() if not w.startswith("<@")]
            name = " ".join(words).strip()[:100]
            if not name:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!банк создать <название> [@владелец]`")))
            if getattr(target, "bot", False):
                return await ctx.send(embed=to_embed(err("Бот не может владеть банком.")))
            key = ""
            for _ in range(20):
                key = str(random.randint(10 ** 12, 10 ** 13 - 1))
                if not business.find(self.eco, key):
                    break
            else:
                return await ctx.send(embed=to_embed(err("Не удалось создать ID банка.")))
            code = f"BNK{random.randint(10000, 99999)}"
            company = {
                "key": key, "kind": "банк", "owner": str(target.id), "name": name,
                "desc": "Банк, созданный администрацией.", "total": 1000,
                "held": 600, "price": 100, "open_price": 100, "capital": 100000,
                "license": code, "need": 0, "status": "A", "low_since": 0,
                "div": 0, "div_at": 0, "round": 0, "open_session": "",
            }
            try:
                business.add(self.eco, company)
            except business.BusinessError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            self.eco.d.setdefault("licenses", {})[str(target.id)] = code
            self.eco.save()
            self.eco.refresh_companies()
            await add_owner_roles(ctx.guild, self.eco, target.id, "банк")
            resp = business.card(self.eco, key, True)
            return await ctx.send(embed=to_embed(resp),
                                  view=ActionView(self.eco, resp,
                                                  ctx.guild.id if ctx.guild else None) if resp["buttons"] else None)
        rows = business.banks(self.eco)
        if not rows:
            desc = ("Активных банков с лицензией нет.\n\n"
                    "Админ/регулятор: `!банк создать <название> [@владелец]`")
        else:
            lines = []
            for b in rows:
                owner = f"<@{b['owner']}>" if b["owner"] else "—"
                lines.append(f"🏦 **{b['name'].split(' / ')[0]}**\n"
                             f"ID `{b['key']}` · владелец {owner}")
            desc = ("\n\n".join(lines) +
                    "\n\nОткрыть счёт: `!счёт открыть <ID>`")
        await ctx.send(embed=discord.Embed(title="🏦 Банки", description=desc,
                                           color=0xF1C40F))

    @staticmethod
    def _role_targets(ctx, text: str):
        roles = []
        for role in getattr(ctx.message, "role_mentions", []) or []:
            if role not in roles and not getattr(role, "is_default", lambda: False)():
                roles.append(role)
        for token in text.split():
            value = token.strip().lstrip("+-").strip("<@&>").strip()
            if not value.isdigit() or not ctx.guild:
                continue
            role = ctx.guild.get_role(int(value))
            if role and role not in roles and not getattr(role, "is_default", lambda: False)():
                roles.append(role)
        return roles

    def regulator_embed(self, guild) -> discord.Embed:
        custom = self.eco.regulation_roles(guild.id)
        ids = guild_regulator_ids(self.eco, guild) or set()
        lines = []
        for role_id in sorted(ids):
            role = guild.get_role(role_id)
            if role:
                mention = getattr(role, "mention", f"<@&{role_id}>")
                lines.append(f"• {mention} · `{role_id}`")
            else:
                lines.append(f"• `ID {role_id}` — роль не найдена")
        if not lines:
            lines.append("• нет — доступ только у администрации")
        source = ("настроены вручную для этого сервера" if custom is not None
                  else "по умолчанию: env + имена ролей")
        e = discord.Embed(
            title="🔐 Регуляторы", color=0xE74C3C,
            description=("Доступ к регулированию имеют администрация и роли:\n"
                         + "\n".join(lines) +
                         f"\n\nИсточник: **{source}**\n\n"
                         "`!рег роль @роль [@роль…]` — задать список\n"
                         "`!рег добавить @роль` — добавить\n"
                         "`!рег убрать @роль` — убрать\n"
                         "`!рег сброс` — вернуть настройки по умолчанию"))
        e.set_footer(text="Настройка ролей — только администрация")
        return e

    @commands.command(name="рег", aliases=["регулятор", "регуляторы"])
    async def regulators(self, ctx, *, args: str = ""):
        if not is_admin(ctx.author):
            return await ctx.send(embed=to_embed(err(
                "⛔ Настройка регуляторов доступна только администрации.")))
        if not ctx.guild:
            return await ctx.send(embed=to_embed(err(
                "Команда работает только на сервере.")))
        parts = args.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        rest = parts[1] if len(parts) > 1 else ""

        if sub in ("", "роли", "список", "статус", "list"):
            return await ctx.send(embed=self.regulator_embed(ctx.guild))

        if sub in ("помощь", "help"):
            return await ctx.send(embed=discord.Embed(
                title="🔐 Регуляторы", color=0xE74C3C,
                description=("Администрация всегда имеет доступ.\n\n"
                             "`!рег` — показать роли\n"
                             "`!рег роль @роль [@роль…]` — задать список\n"
                             "`!рег добавить @роль` — добавить\n"
                             "`!рег убрать @роль` — убрать\n"
                             "`!рег сброс` — вернуть настройки по умолчанию\n\n"
                             "По умолчанию: роли **Центробанк** и **Министр финансов**.")))

        if sub in ("сброс", "reset"):
            self.eco.clear_regulation_roles(ctx.guild.id)
            return await ctx.send(embed=self.regulator_embed(ctx.guild))

        if sub in ("роль", "задать", "set"):
            roles = self._role_targets(ctx, rest)
            if not roles:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!рег роль @роль [@роль…]`")))
            self.eco.set_regulation_roles(ctx.guild.id, [r.id for r in roles])
            return await ctx.send(embed=self.regulator_embed(ctx.guild))

        if sub in ("добавить", "add"):
            roles = self._role_targets(ctx, rest)
            if not roles:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!рег добавить @роль`")))
            current = set(guild_regulator_ids(self.eco, ctx.guild) or set())
            self.eco.set_regulation_roles(
                ctx.guild.id, sorted(current | {r.id for r in roles}))
            return await ctx.send(embed=self.regulator_embed(ctx.guild))

        if sub in ("убрать", "remove", "удалить"):
            roles = self._role_targets(ctx, rest)
            if not roles:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!рег убрать @роль`")))
            current = set(guild_regulator_ids(self.eco, ctx.guild) or set())
            self.eco.set_regulation_roles(
                ctx.guild.id, sorted(current - {r.id for r in roles}))
            return await ctx.send(embed=self.regulator_embed(ctx.guild))

        return await ctx.send(embed=self.regulator_embed(ctx.guild))

    @commands.command(name="выдать", aliases=["начислить", "выдатьденьги"])
    async def grant_money(self, ctx, *, args: str = ""):
        if not can_use(self.eco, ctx.author, "выдать"):
            return await ctx.send(embed=to_embed(err(
                "⛔ Нет доступа к выдаче денег.")))
        if not args.strip():
            return await ctx.send(embed=to_embed(err(
                "Использование: `!выдать <сумма>` или `!выдать @человек <сумма>`")))
        target = ctx.message.mentions[0] if ctx.message.mentions else None
        tokens = [p for p in args.split() if not p.startswith("<@")]
        if (target is None and len(tokens) >= 2 and tokens[0].isdigit()
                and not self._grouped_amount(tokens)):
            target = await get_member(ctx.guild, int(tokens[0]))
            if not target:
                return await ctx.send(embed=to_embed(err(
                    "❌ Получатель с таким ID не найден на сервере.")))
            tokens = tokens[1:]
        if target is None:
            target = ctx.author
        if getattr(target, "bot", False):
            return await ctx.send(embed=to_embed(err("Боту деньги не нужны.")))
        if not tokens:
            return await ctx.send(embed=to_embed(err(
                "Укажи сумму: `!выдать [@человек] <сумма>`")))
        try:
            amount = parse_amount(" ".join(tokens))
            if amount is None:
                raise ValueError("Укажи сумму числом.")
            limit = int(self.eco.setting(ctx.guild.id if ctx.guild else 0,
                                         "выдать.максимум"))
            if limit and amount > limit:
                raise ValueError(f"Лимит одной выдачи — {fmt(limit)}.")
            rec = self.eco.grant_money(target.id, amount, admin=ctx.author.id,
                                       guild_id=ctx.guild.id if ctx.guild else 0)
        except (WalletError, ValueError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        who = "себе" if target.id == ctx.author.id else f"<@{target.id}>"
        e = discord.Embed(
            title="💸 Деньги выданы", color=0x2ECC71,
            description=(f"Получатель: {who}\n"
                         f"Сумма: **{fmt(rec['amount'])}**\n"
                         f"Наличные получателя: {fmt(rec['cash'])}\n"
                         f"Выдано из казны · остаток: **{fmt(rec['gov'])}**\n"
                         f"Выдал: <@{ctx.author.id}>"))
        e.set_footer(text="Только администрация")
        await ctx.send(embed=e)

    @commands.command(name="внж")
    async def residence(self, ctx, *, args: str = ""):
        parts = args.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        rest = parts[1] if len(parts) > 1 else ""

        if sub in ("помощь", "help"):
            return await ctx.send(embed=discord.Embed(
                title="🛂 ВНЖ", color=0xF1C40F,
                description=("`!внж` — статус и цена\n"
                             "`!внж купить` — купить ВНЖ\n\n"
                             "Админ/регулятор:\n"
                             "`!внж цена <сумма>`\n"
                             "`!внж роль @роль` — роль, выдаваемая с ВНЖ\n"
                             "`!внж роль сброс` — вернуть авто-режим\n"
                             "`!внж выдать @человек`\n"
                             "`!внж забрать @человек`")))

        if sub in ("цена", "price"):
            if not can_use(self.eco, ctx.author, "внж.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению ВНЖ.")))
            gid = ctx.guild.id if ctx.guild else 0
            if not rest.strip():
                return await ctx.send(embed=discord.Embed(
                    title="🛂 Цена ВНЖ", color=0xF1C40F,
                    description=(f"Сейчас: **{fmt(self.eco.residence_price(gid))}**\n"
                                 "Изменить: `!внж цена <сумма>`")))
            try:
                amount = parse_amount(rest)
                if amount is None:
                    raise ValueError("Укажи число.")
                price = self.eco.set_residence_price(amount, guild_id=gid)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🛂 Цена ВНЖ изменена", color=0x2ECC71,
                description=f"Новая цена: **{fmt(price)}**"))

        if sub in ("роль", "role"):
            if not can_use(self.eco, ctx.author, "внж.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению ВНЖ.")))
            if not ctx.guild:
                return await ctx.send(embed=to_embed(err(
                    "Роль ВНЖ настраивается только на сервере.")))
            gid = ctx.guild.id
            current = self.eco.setting(gid, "внж.роль")
            text = rest.strip()
            if not text:
                role = await get_residence_role(ctx.guild, create=False,
                                                role_id=current)
                if current:
                    shown = (role.mention if role
                             else f"<@&{current}> · роль не найдена")
                else:
                    shown = (f"{role.mention} (по умолчанию)" if role
                             else "авто · будет создана при выдаче")
                return await ctx.send(embed=discord.Embed(
                    title="🛂 Роль ВНЖ", color=0xF1C40F,
                    description=(f"Сейчас: **{shown}**\n\n"
                                 "Изменить: `!внж роль @роль` или "
                                 "`!внж роль <ID>`\n"
                                 "Сбросить в авто: `!внж роль сброс`")))
            mentions = ctx.message.role_mentions
            value = str(mentions[0].id) if mentions else text
            try:
                new = self.eco.set_setting(gid, "внж.роль", value)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            if new and not ctx.guild.get_role(new):
                try:
                    await ctx.guild.fetch_role(new)
                except (discord.NotFound, discord.HTTPException,
                        discord.Forbidden):
                    if current:
                        self.eco.set_setting(gid, "внж.роль", current)
                    else:
                        self.eco.reset_setting(gid, "внж.роль")
                    return await ctx.send(embed=to_embed(err(
                        f"Роль <@&{new}> не найдена на сервере.")))
            if new:
                desc = (f"Роль **{settings.format_value('внж.роль', new)}** "
                        "будет выдаваться вместе с ВНЖ.\n\n"
                        "Убедись, что роль бота выше этой роли.")
                if current and current != new:
                    desc += ("\n\nУже выданные ВНЖ сохранят прежнюю роль — "
                             "сними её вручную при необходимости.")
            else:
                role = await get_residence_role(ctx.guild, create=False)
                resolved = (role.mention if role
                            else "будет создана при выдаче")
                desc = ("Режим **авто**.\n"
                        f"Сейчас используется: {resolved}")
            return await ctx.send(embed=discord.Embed(
                title="🛂 Роль ВНЖ обновлена", color=0x2ECC71,
                description=desc))

        if sub in ("выдать", "grant", "забрать", "revoke"):
            if not can_use(self.eco, ctx.author, "внж.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению ВНЖ.")))
            target = ctx.message.mentions[0] if ctx.message.mentions else None
            words = [w for w in rest.split() if not w.startswith("<@")]
            if target is None and words and words[0].isdigit():
                target = await get_member(ctx.guild, int(words[0]))
            if target is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!внж выдать|забрать @человек`")))
            if getattr(target, "bot", False):
                return await ctx.send(embed=to_embed(err("Боту ВНЖ не нужен.")))
            if sub in ("забрать", "revoke"):
                try:
                    permit = self.eco.revoke_residence(target.id)
                except (ResidenceError, ValueError) as e:
                    return await ctx.send(embed=to_embed(err(str(e))))
                await self.remove_residence_role(target, ctx.guild)
                return await ctx.send(embed=discord.Embed(
                    title="❌ ВНЖ отозван", color=0xE74C3C,
                    description=f"<@{target.id}> · номер **{permit['number']}**"))
            if self.eco.residence_of(target.id):
                return await ctx.send(embed=to_embed(err("У этого человека уже есть ВНЖ.")))
            added = False
            try:
                added = await self.grant_residence_role(target, ctx.guild)
                permit = self.eco.grant_residence(target.id, admin=ctx.author.id)
            except (ResidenceError, WalletError, ValueError) as e:
                if added:
                    await self.remove_residence_role(target, ctx.guild)
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="✅ ВНЖ выдан", color=0x2ECC71,
                description=(f"<@{target.id}> · номер **{permit['number']}**\n"
                             f"Выдал: <@{ctx.author.id}>")))

        if sub in ("купить", "buy"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
            if self.eco.residence_of(ctx.author.id):
                return await ctx.send(embed=to_embed(err("У тебя уже есть ВНЖ.")))
            gid = ctx.guild.id if ctx.guild else 0
            price = self.eco.residence_price(gid)
            acc = self.eco.get_account(ctx.author.id)
            available = num(acc["cash"]) + num(acc["bank"])
            if available < price:
                return await ctx.send(embed=to_embed(err(
                    f"❌ Нужно {fmt(price)}. У тебя {fmt(available)} наличными и на счёте.")))
            added = False
            try:
                if isinstance(ctx.author, discord.Member) and ctx.guild:
                    added = await self.grant_residence_role(ctx.author, ctx.guild)
                rec = self.eco.buy_residence(ctx.author.id, guild_id=gid)
            except (ResidenceError, WalletError, ValueError) as e:
                if added:
                    await self.remove_residence_role(ctx.author, ctx.guild)
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="✅ ВНЖ оформлен", color=0x2ECC71,
                description=(f"Номер: **{rec['permit']['number']}**\n"
                             f"Списано: **{fmt(rec['amount'])}**\n"
                             f"💵 наличные: {fmt(rec['cash'])} · 🏦 счёт: {fmt(rec['bank'])}\n"
                             f"Остаток: {fmt(rec['cash_left'])} / {fmt(rec['bank_left'])}"))
            if isinstance(ctx.author, discord.Member):
                e.description += "\nРоль **ВНЖ** выдана."
            e.set_footer(text="ВНЖ · вид на жительство")
            return await ctx.send(embed=e)

        permit = self.eco.residence_of(ctx.author.id)
        price = self.eco.residence_price(ctx.guild.id if ctx.guild else 0)
        if permit:
            e = discord.Embed(
                title="🛂 ВНЖ", color=0x2ECC71,
                description=(f"Статус: **действует**\n"
                             f"Номер: **{permit['number']}**\n"
                             f"Выдан: **{ru_date(permit['since'])}**\n"
                             f"Оплачено: **{fmt(permit['paid'])}**"))
            e.set_footer(text="Вид на жительство · бессрочный")
            return await ctx.send(embed=e)
        desc = (f"Стоимость: **{fmt(price)}**\n"
                "Оплата: наличные → банковский счёт\n\n"
                "Купить: `!внж купить`\n"
                "Справка: `!внж помощь`")
        if has_role(ctx.author, BANKRUPT_ROLE):
            desc = "❌ Покупка недоступна: ты банкрот.\n\n" + desc
        e = discord.Embed(title="🛂 ВНЖ", color=0xF1C40F, description=desc)
        e.set_footer(text="Вид на жительство")
        await ctx.send(embed=e)

    # ---------- партии ----------
    @staticmethod
    def _party_mention(uid) -> str:
        return f"<@{uid}>" if uid else "—"

    def party_card_embed(self, party, guild=None, note: str = "") -> discord.Embed:
        members = [str(uid) for uid in party.get("members", [])]
        owner = str(party.get("owner") or "")
        opened = bool(party.get("open", True))
        fee = num(party.get("fee"))
        lines = []
        if note:
            lines += [note, ""]
        if party.get("desc"):
            lines += [str(party["desc"]), ""]
        else:
            lines += ["_Описание не задано._", ""]
        lines += [
            f"**ID:** `{party.get('id')}`",
            f"**Владелец:** {self._party_mention(owner)}",
            f"**Участников:** {len(members)}",
            f"**Приём:** {'открыт' if opened else 'закрыт'}",
            f"**Создана:** {ru_date(party.get('created'))}",
            f"**Пошлина:** {'бесплатно' if not fee else fmt(fee)}",
        ]
        if members:
            shown = members[:30]
            line = "**Состав:** " + ", ".join(
                self._party_mention(uid) for uid in shown)
            if len(members) > len(shown):
                line += f" и ещё **{len(members) - len(shown)}**"
            lines += ["", line]
        e = discord.Embed(title=f"🎉 {party.get('name', 'Партия')}",
                          color=0x9B59B6, description="\n".join(lines))
        e.set_footer(text="Партии · справка: !партия помощь")
        return e

    def party_list_embed(self, guild, page: int = 0) -> discord.Embed:
        gid = guild.id if guild else 0
        parties = self.eco.party_list(gid)
        per_page = 12
        pages = max(1, (len(parties) + per_page - 1) // per_page)
        page = max(0, min(int(page), pages - 1))
        chunk = parties[page * per_page:(page + 1) * per_page]
        lines = []
        for party in chunk:
            owner = str(party.get("owner") or "")
            opened = "🔓" if party.get("open", True) else "🔒"
            lines.append(
                f"{opened} **#{party.get('id')} · {party.get('name')}**\n"
                f"👑 {self._party_mention(owner)} · "
                f"👥 {len(party.get('members', []))}")
        if not lines:
            lines = ["Пока нет ни одной партии.",
                     "Создать: `!партия создать <название>`."]
        e = discord.Embed(
            title=f"🎉 Партии · {guild.name if guild else 'сервер'}",
            color=0x9B59B6, description="\n".join(lines))
        footer = f"Всего: {len(parties)} · страница {page + 1}/{pages}"
        if pages > 1:
            footer += " · листать: !партия <страница>"
        e.set_footer(text=footer)
        return e

    def party_members_embed(self, party, guild=None) -> discord.Embed:
        members = [str(uid) for uid in party.get("members", [])]
        owner = str(party.get("owner") or "")
        lines = []
        for index, uid in enumerate(members[:50], 1):
            name = ""
            member = None
            if guild is not None and uid.isdigit():
                member = guild.get_member(int(uid))
            if member is not None:
                name = f" · {member.display_name}"
            crown = " 👑" if uid == owner else ""
            lines.append(f"{index}. {self._party_mention(uid)}{name}{crown}")
        if len(members) > 50:
            lines.append(f"… и ещё **{len(members) - 50}**")
        if not lines:
            lines = ["В партии пока нет участников."]
        e = discord.Embed(
            title=f"👥 {party.get('name', 'Партия')} · состав",
            color=0x9B59B6, description="\n".join(lines))
        e.set_footer(text=f"ID {party.get('id')} · всего {len(members)}")
        return e

    def party_help_embed(self) -> discord.Embed:
        e = discord.Embed(
            title="🎉 Партии · помощь", color=0x9B59B6,
            description=(
                "**Для всех**\n"
                "`!партия` — список партий (формируется автоматически)\n"
                "`!партия инфо <ID|название>` — карточка\n"
                "`!партия создать <название>` — создать партию\n"
                "`!партия вступить <ID|название>` — вступить\n"
                "`!партия выйти` — выйти из партии\n"
                "`!партия участники [ID|название]` — состав\n\n"
                "**Владелец партии**\n"
                "`!партия название <новое>`\n"
                "`!партия описание <текст|->`\n"
                "`!партия открыть` / `!партия закрыть` — приём участников\n"
                "`!партия добавить @человек` / `!партия исключить @человек`\n"
                "`!партия передать @человек` / `!партия удалить`\n\n"
                "**Регуляторы**\n"
                "`!партия управление <ID> инфо|название|описание|открыть|"
                "закрыть|добавить|исключить|передать|удалить`\n\n"
                "Пошлина за создание: `!настройки партия.пошлина <сумма>`.\n"
                "По умолчанию создание бесплатное."))
        e.set_footer(text="Список партий строится из данных сервера")
        return e

    async def party_target(self, ctx, text):
        mentions = getattr(ctx.message, "mentions", None) or []
        if mentions:
            return mentions[0]
        words = [w for w in str(text or "").split() if not w.startswith("<@")]
        if words and words[0].isdigit():
            return await get_member(ctx.guild, int(words[0]))
        return None

    def owned_party(self, gid, uid):
        party = self.eco.party_of(gid, uid)
        if not party:
            return None, "Ты не состоишь в партии."
        if str(party.get("owner") or "") != str(uid):
            return None, "Только владелец партии может это сделать."
        return party, ""

    async def _apply_election_role(self, guild, result):
        if not guild or not isinstance(result, dict):
            return None
        role_id = int(result.get("role") or 0)
        winner = str(result.get("winner") or "")
        if not role_id or not winner:
            return None
        role = guild.get_role(role_id)
        if role is None:
            try:
                role = await guild.fetch_role(role_id)
            except (discord.NotFound, discord.HTTPException, discord.Forbidden):
                return None
        member = await get_member(guild, winner)
        if not member:
            return role
        if not member.get_role(role.id):
            try:
                await member.add_roles(role,
                                       reason="экономика: победа на выборах")
            except (discord.HTTPException, discord.Forbidden):
                pass
        return role

    @commands.command(name="магазин", aliases=["магаз", "shop", "store"])
    async def shop(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("добавить", "add"):
            if not can_use(self.eco, ctx.author, "магазин.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению магазином.")))
            words = [w for w in rest.split() if not w.startswith("<@")]
            if len(words) < 2:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!магазин добавить <цена> <название> "
                    "[@роль]`")))
            cut = self._amount_prefix(words)
            try:
                mentions = ctx.message.role_mentions
                item = civic.shop_add(
                    self.eco, gid, " ".join(words[cut:]),
                    parse_amount(" ".join(words[:cut])),
                    mentions[0].id if mentions else 0)
            except (ValueError, WalletError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            role_text = (self._role_mentions(ctx.guild, [item["role"]])
                         if item["role"] else "без роли")
            return await ctx.send(embed=discord.Embed(
                title="🛒 Товар добавлен", color=0x2ECC71,
                description=(f"**{item['name']}** · ID `{item['id']}`\n"
                             f"Цена: **{fmt(item['price'])}**\n"
                             f"Роль: {role_text}")))
        if sub in ("удалить", "remove", "del"):
            if not can_use(self.eco, ctx.author, "магазин.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению магазином.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!магазин удалить <ID|название>`")))
            try:
                item = civic.shop_remove(self.eco, gid, rest)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🛒 Товар удалён", color=0xE74C3C,
                description=f"**{item['name']}** (`{item['id']}`)"))
        if sub in ("цена", "price"):
            if not can_use(self.eco, ctx.author, "магазин.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению магазином.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!магазин цена <ID|название> <сумма>`")))
            words = rest.split()
            item = None
            price = None
            for cut in range(len(words) - 1, 0, -1):
                candidate = civic.shop_item(self.eco, gid,
                                            " ".join(words[:cut]))
                if not candidate:
                    continue
                try:
                    value = parse_amount(" ".join(words[cut:]))
                except ValueError:
                    continue
                if value is None:
                    continue
                item, price = candidate, value
                break
            if item is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!магазин цена <ID|название> <сумма>`")))
            try:
                item = civic.shop_set_price(self.eco, gid, item["id"],
                                            price)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🛒 Цена изменена", color=0x2ECC71,
                description=f"**{item['name']}** — **{fmt(item['price'])}**"))
        if sub in ("купить", "buy"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Покупки недоступны.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!магазин купить <ID|название>`")))
            item = civic.shop_item(self.eco, gid, rest)
            if not item:
                return await ctx.send(embed=to_embed(err("Товар не найден.")))
            if item["role"] and isinstance(ctx.author, discord.Member) \
                    and ctx.author.get_role(item["role"]):
                return await ctx.send(embed=to_embed(err(
                    "У тебя уже есть эта роль.")))
            try:
                rec = civic.shop_buy(self.eco, gid, ctx.author.id, item["id"])
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            role = None
            if item["role"]:
                role = ctx.guild.get_role(item["role"]) if ctx.guild else None
                if role is None and ctx.guild:
                    try:
                        role = await ctx.guild.fetch_role(item["role"])
                    except (discord.NotFound, discord.HTTPException,
                            discord.Forbidden):
                        role = None
                if role is None:
                    refunded = civic.shop_refund(self.eco, gid, ctx.author.id,
                                                rec["amount"])
                    note = ("Деньги возвращены." if refunded >= rec["amount"]
                            else f"В казне нашлось только {fmt(refunded)} — "
                                 "остаток не вернулся.")
                    return await ctx.send(embed=to_embed(err(
                        f"Роль товара не найдена. {note}")))
                if isinstance(ctx.author, discord.Member):
                    try:
                        await ctx.author.add_roles(
                            role, reason="экономика: покупка в магазине")
                    except (discord.HTTPException, discord.Forbidden):
                        refunded = civic.shop_refund(
                            self.eco, gid, ctx.author.id, rec["amount"])
                        note = ("Деньги возвращены." if refunded >= rec["amount"]
                                else f"В казне нашлось только {fmt(refunded)} — "
                                     "остаток не вернулся.")
                        return await ctx.send(embed=to_embed(err(
                            "Не удалось выдать роль. Проверь позицию роли "
                            f"бота. {note}")))
            e = discord.Embed(
                title="🛒 Покупка", color=0x2ECC71,
                description=(f"Товар: **{item['name']}**\n"
                             f"Списано: **{fmt(rec['amount'])}**\n"
                             f"💵 наличные: {fmt(rec['cash'])} · "
                             f"🏦 счёт: {fmt(rec['bank'])}\n"
                             f"Остаток: {fmt(rec['cash_left'])} / "
                             f"{fmt(rec['bank_left'])}"))
            if role:
                e.description += f"\nРоль **{role.mention}** выдана."
            e.set_footer(text="Покупки уходят в госбюджет")
            return await ctx.send(embed=e)
        items = civic.shop_items(self.eco, gid)
        lines = []
        for item in items[:20]:
            role = (self._role_mentions(ctx.guild, [item["role"]])
                    if item["role"] else "без роли")
            lines.append(f"`{item['id']}` **{item['name']}** — "
                         f"**{fmt(item['price'])}** · {role}")
            if item["desc"]:
                lines.append(f"　{item['desc']}")
        if not lines:
            lines.append("Пока пусто. Администрация/регуляторы могут добавить "
                         "товар:\n`!магазин добавить <цена> <название> [@роль]`")
        e = discord.Embed(title="🛒 Магазин", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Купить: !магазин купить <ID> · "
                          "роль должна быть ниже роли бота")
        await ctx.send(embed=e)

    @commands.command(name="лотерея", aliases=["лот", "lottery"])
    async def lottery(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("купить", "buy", "билет"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Лотерея недоступна.")))
            qty = rest.split()[0] if rest else "1"
            try:
                rec = civic.lottery_buy(self.eco, gid, ctx.author.id, qty)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🎲 Билеты куплены", color=0x2ECC71,
                description=(f"Билетов: **{rec['qty']}**\n"
                             f"Потрачено: **{fmt(rec['cost'])}**\n"
                             f"Комиссия в казну: {fmt(rec['fee'])}\n"
                             f"Твои билеты: **{rec['your_tickets']}**\n"
                             f"Призовой фонд: **{fmt(rec['pot'])}**"))
            e.set_footer(text="Победитель определяется среди всех билетов")
            return await ctx.send(embed=e)
        if sub in ("розыгрыш", "тираж", "draw"):
            if not can_use(self.eco, ctx.author, "лотерея.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к розыгрышу лотереи.")))
            try:
                rec = civic.lottery_draw(self.eco, gid)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🎲 Лотерея разыграна", color=0xF1C40F,
                description=(f"Победитель: <@{rec['winner']}>\n"
                             f"Выигрыш: **{fmt(rec['amount'])}**\n"
                             f"Билетов в тираже: **{rec['tickets']}**")))
        info = civic.lottery_info(self.eco, gid, ctx.author.id)
        lines = [f"Тираж: **#{info['round']}**",
                 f"Призовой фонд: **{fmt(info['pot'])}**",
                 f"Билет: **{fmt(info['price'])}** · "
                 f"комиссия **{info['fee']:g}%**",
                 f"Участников: **{info['participants']}** · "
                 f"билетов: **{info['total_tickets']}**",
                 f"Твои билеты: **{info['your_tickets']}**"]
        if info["last"]:
            last = info["last"]
            lines.append(f"\nПрошлый тираж: <@{last.get('winner')}> — "
                         f"**{fmt(last.get('amount', 0))}**")
        lines.append("\n`!лотерея купить [кол-во]` — купить билеты")
        if can_use(self.eco, ctx.author, "лотерея.управление"):
            lines.append("`!лотерея розыгрыш` — провести тираж")
        e = discord.Embed(title="🎲 Лотерея", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Комиссия уходит в госбюджет")
        await ctx.send(embed=e)

    @commands.command(name="выборы", aliases=["elections"])
    async def elections(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        if not ctx.guild:
            return await ctx.send(embed=to_embed(err(
                "Выборы работают только на сервере.")))
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("старт", "start", "начать"):
            if not can_use(self.eco, ctx.author, "выборы.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению выборами.")))
            words = rest.split()
            days = words[0] if words and words[0].isdigit() else "3"
            mentions = ctx.message.role_mentions
            role_id = mentions[0].id if mentions else 0
            try:
                rec = civic.election_start(self.eco, gid, days, role_id)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            role_text = (self._role_mentions(ctx.guild, [rec["role"]])
                         if rec["role"] else "без роли")
            return await ctx.send(embed=discord.Embed(
                title="🗳 Выборы начались", color=0x2ECC71,
                description=(f"Длительность: **{rec['days']} дн.**\n"
                             f"Приз: {role_text}\n\n"
                             "Кандидаты: `!выборы выдвинуться`\n"
                             "Голос: `!выборы голос @человек`\n"
                             "Итоги: `!выборы`")))
        if sub in ("стоп", "stop", "завершить"):
            if not can_use(self.eco, ctx.author, "выборы.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению выборами.")))
            try:
                result = civic.election_finish(self.eco, gid)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            role = await self._apply_election_role(ctx.guild, result)
            return await ctx.send(embed=self._election_result_embed(
                result, role))
        if sub in ("роль", "role"):
            if not can_use(self.eco, ctx.author, "выборы.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению выборами.")))
            mentions = ctx.message.role_mentions
            if rest.casefold() in ("сброс", "reset", "0", "авто", "auto"):
                role_id = 0
            elif mentions:
                role_id = mentions[0].id
            elif rest.isdigit():
                role_id = int(rest)
            else:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!выборы роль @роль|сброс`")))
            role_id = civic.election_set_role(self.eco, gid, role_id)
            role_text = (self._role_mentions(ctx.guild, [role_id])
                         if role_id else "без роли")
            return await ctx.send(embed=discord.Embed(
                title="🗳 Приз выборов", color=0x2ECC71,
                description=f"Победитель получит: **{role_text}**"))
        if sub in ("выдвинуться", "join", "кандидат"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Участие в выборах недоступно.")))
            party = self.eco.party_of(gid, ctx.author.id)
            try:
                rec = civic.election_join(
                    self.eco, gid, ctx.author.id,
                    name=getattr(ctx.author, "display_name", ""),
                    party=party.get("name", "") if party else "")
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            party_text = f"\nПартия: **{rec['party']}**" if rec["party"] else ""
            return await ctx.send(embed=discord.Embed(
                title="🗳 Ты кандидат", color=0x2ECC71,
                description=(f"<@{rec['uid']}> зарегистрирован{party_text}\n\n"
                             "Агитируй: `!выборы голос @ты`")))
        if sub in ("голос", "голосовать", "vote"):
            target = ctx.message.mentions[0] if ctx.message.mentions else None
            words = [w for w in rest.split() if not w.startswith("<@")]
            if target is None and words and words[0].isdigit():
                target = await get_member(ctx.guild, int(words[0]))
            if target is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!выборы голос @кандидат`")))
            try:
                rec = civic.election_vote(
                    self.eco, gid, ctx.author.id, target.id)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🗳 Голос учтён", color=0x2ECC71,
                description=(f"Кандидат: <@{rec['candidate']}>\n"
                             f"У него голосов: **{rec['votes']}**\n"
                             f"Всего проголосовало: **{rec['total_votes']}**")))
        # статус / итоги
        finished = civic.election_auto_finish(self.eco, gid)
        if finished:
            role = await self._apply_election_role(ctx.guild, finished)
            return await ctx.send(embed=self._election_result_embed(
                finished, role))
        status = civic.election_status(self.eco, gid)
        if not status["active"]:
            last = status["last"]
            if last:
                return await ctx.send(embed=self._election_result_embed(
                    last, None, finished=True))
            return await ctx.send(embed=discord.Embed(
                title="🗳 Выборы", color=0xF1C40F,
                description=("Сейчас выборов нет.\n\n"
                             "Запуск: `!выборы старт <дней> [@роль]`\n"
                             "Кандидаты: `!выборы выдвинуться`\n"
                             "Голос: `!выборы голос @человек`")))
        lines = [f"До конца: **{fmt_wait(status['left'])}**",
                 f"Приз: " + (self._role_mentions(ctx.guild, [status["role"]])
                              if status["role"] else "без роли"),
                 f"Голосов: **{status['total_votes']}**", ""]
        if status["candidates"]:
            for i, row in enumerate(status["candidates"][:10], 1):
                party = f" · {row['party']}" if row["party"] else ""
                lines.append(f"**{i}.** <@{row['uid']}> — "
                             f"**{row['votes']}** голосов{party}")
        else:
            lines.append("Кандидатов пока нет.")
        lines.append("\n`!выборы выдвинуться` · `!выборы голос @человек`")
        if can_use(self.eco, ctx.author, "выборы.управление"):
            lines.append("`!выборы стоп` — завершить досрочно")
        e = discord.Embed(title="🗳 Выборы", color=0x2ECC71,
                          description="\n".join(lines))
        e.set_footer(text="Один участник — один голос · можно переголосовать")
        await ctx.send(embed=e)

    def _election_result_embed(self, result, role=None, finished=False):
        winner = str(result.get("winner") or "")
        lines = []
        if winner:
            lines.append(f"Победитель: <@{winner}>")
        else:
            lines.append("Победитель не определён: не было голосов.")
        if role:
            lines.append(f"Роль: **{role.mention}**")
        elif result.get("role"):
            lines.append(f"Роль: <@&{result['role']}>")
        rows = result.get("candidates") or []
        if rows:
            lines.append("\n**Результаты**")
            for row in rows[:10]:
                lines.append(f"• <@{row['uid']}> — **{row['votes']}**")
        e = discord.Embed(
            title=("🗳 Итоги выборов" if finished or not result.get("active")
                   else "🗳 Выборы завершены"),
            color=0xF1C40F, description="\n".join(lines))
        e.set_footer(text=f"Тираж выборов #{result.get('round', 0)}")
        return e

    @commands.command(name="дивиденды", aliases=["дивиденд", "div"])
    async def dividends(self, ctx, *, args: str = ""):
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("выплатить", "pay", "выплата"):
            text = rest
        else:
            text = args.strip()
        words = text.split()
        if not words:
            return await ctx.send(embed=to_embed(err(
                "Использование: `!дивиденды <ID> [сумма]`\n"
                "Выплата: `!дивиденды выплатить <ID> <сумма>`")))
        key = words[0]
        try:
            company = business.require(self.eco, key)
        except business.BusinessError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        if not (is_regulator(ctx.author, self.eco)
                or str(ctx.author.id) == str(company.get("owner") or "")):
            return await ctx.send(embed=to_embed(err(
                "⛔ Дивиденды выплачивает владелец компании или регулятор.")))
        amount_text = words[1] if len(words) > 1 else ""
        if not amount_text:
            e = discord.Embed(
                title=f"💰 Дивиденды · {company['name']}",
                color=0xF1C40F,
                description=(f"Капитал компании: **{fmt(company['capital'])}**\n"
                             f"Всего акций: **{num(company['total']):g}** · "
                             f"в обращении: **{num(company['held']):g}**\n"
                             f"Последняя выплата: **{fmt(company['div'])}**\n\n"
                             "`!дивиденды выплатить <ID> <сумма>`\n"
                             "Сумма делится между владельцем и акционерами "
                             "пропорционально долям."))
            e.set_footer(text="Выплата уменьшает капитал компании")
            return await ctx.send(embed=e)
        try:
            amount = parse_amount(amount_text)
            if amount is None:
                raise ValueError("Укажи точную сумму.")
            rec = market.pay_dividends(
                self.eco, company["key"], amount, actor=ctx.author.id)
        except (business.BusinessError, ValueError, WalletError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        lines = [f"Компания: **{rec['company']['name']}**",
                 f"Выплачено: **{fmt(rec['amount'])}**",
                 f"Получателей: **{rec['recipients']}**", ""]
        for row in rec["payouts"][:10]:
            lines.append(f"• <@{row['uid']}> — **{fmt(row['amount'])}**")
        e = discord.Embed(title="💰 Дивиденды выплачены", color=0x2ECC71,
                          description="\n".join(lines))
        e.set_footer(text="Капитал компании уменьшился на сумму выплаты")
        await ctx.send(embed=e)

    @commands.command(name="кредит", aliases=["займ", "loan"])
    async def credit(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("взять", "take", "получить"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Кредиты недоступны.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!кредит взять <сумма>`")))
            try:
                amount = parse_amount(rest)
                if amount is None:
                    raise ValueError("Укажи точную сумму кредита.")
                rec = self.eco.take_loan(ctx.author.id, amount, gid)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="💳 Кредит выдан", color=0x2ECC71,
                description=(f"Получено: **{fmt(rec['amount'])}**\n"
                             f"Ставка: **{rec['rate']:g}%**\n"
                             f"К возврату: **{fmt(rec['debt'])}**\n"
                             f"Наличные: **{fmt(rec['cash'])}**\n"
                             f"Выдано из казны · остаток: **{fmt(rec['gov'])}**\n\n"
                             "Погашение: `!кредит погасить <сумма|все>`"))
            e.set_footer(text="Кредит выдаётся из казны клиентам банка")
            return await ctx.send(embed=e)
        if sub in ("погасить", "оплатить", "repay", "вернуть"):
            try:
                amount = parse_amount(rest) if rest else None
                rec = self.eco.repay_loan(ctx.author.id, amount, gid)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="💳 Платёж по кредиту", color=0x2ECC71,
                description=(f"Списано: **{fmt(rec['paid'])}**\n"
                             f"Остаток долга: **{fmt(rec['left'])}**\n"
                             f"Наличные: {fmt(rec['cash'])} · "
                             f"счёт: {fmt(rec['bank'])}"))
            e.set_footer(text=("Кредит полностью погашен ✅" if rec["closed"]
                               else "Деньги ушли в госбюджет"))
            return await ctx.send(embed=e)
        loan = self.eco.loan_info(ctx.author.id)
        rate = self.eco.setting(gid, "кредит.ставка")
        limit = self.eco.setting(gid, "кредит.лимит")
        if loan:
            lines = [f"Выдано: **{fmt(loan['principal'])}**",
                     f"Ставка: **{loan['rate']:g}%**",
                     f"Остаток долга: **{fmt(loan['debt'])}**",
                     f"Уже выплачено: **{fmt(loan['paid'])}**",
                     "",
                     "`!кредит погасить <сумма|все>` — внести платёж"]
        else:
            lines = [f"Кредит до **{fmt(limit)}** под **{rate:g}%**.",
                     "Кредит выдаётся наличными и только клиентам банка.",
                     "",
                     "`!кредит взять <сумма>` — получить кредит",
                     "`!кредит погасить <сумма|все>` — погасить"]
        e = discord.Embed(title="💳 Кредит", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Проценты и тело кредита уходят в госбюджет")
        await ctx.send(embed=e)

    @commands.command(name="вклад", aliases=["депозит", "deposit"])
    async def deposit(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("открыть", "open", "создать"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Вклады недоступны.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!вклад открыть <сумма>`")))
            try:
                amount = parse_amount(rest)
                if amount is None:
                    raise ValueError("Укажи точную сумму вклада.")
                rec = self.eco.open_deposit(ctx.author.id, amount, gid)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🏦 Вклад открыт", color=0x2ECC71,
                description=(f"Сумма: **{fmt(rec['amount'])}**\n"
                             f"Ставка: **{rec['rate']:g}% в сутки**\n"
                             f"Примерно за сутки: **{fmt(rec['daily'])}**\n"
                             f"💵 наличные: {fmt(rec['cash'])} · "
                             f"🏦 счёт: {fmt(rec['bank'])}\n"
                             f"Остаток: {fmt(rec['cash_left'])} / "
                             f"{fmt(rec['bank_left'])}"))
            e.set_footer(text="Проценты начисляются раз в полные сутки")
            return await ctx.send(embed=e)
        if sub in ("пополнить", "добавить", "topup"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Пополнение вклада недоступно.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!вклад пополнить <сумма>`")))
            try:
                amount = parse_amount(rest)
                if amount is None:
                    raise ValueError("Укажи точную сумму пополнения.")
                rec = self.eco.topup_deposit(ctx.author.id, amount, gid)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🏦 Вклад пополнен", color=0x2ECC71,
                description=(f"Добавлено: **{fmt(rec['amount'])}**\n"
                             f"Всего на вкладе: **{fmt(rec['total'])}**\n"
                             f"За сутки: **{fmt(rec['daily'])}**"))
            e.set_footer(text="Закрыть вклад: !вклад закрыть")
            return await ctx.send(embed=e)
        if sub in ("закрыть", "снять", "close"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Закрытие вклада недоступно.")))
            try:
                rec = self.eco.close_deposit(ctx.author.id)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🏦 Вклад закрыт", color=0x2ECC71,
                description=(f"Получено: **{fmt(rec['amount'])}**\n"
                             f"Из них проценты: **{fmt(rec['interest'])}**\n"
                             f"Наличные: **{fmt(rec['cash'])}**"))
            e.set_footer(text="Деньги зачислены наличными")
            return await ctx.send(embed=e)
        info = self.eco.deposit_info(ctx.author.id)
        rate = self.eco.setting(gid, "вклад.ставка")
        limit = self.eco.setting(gid, "вклад.максимум")
        if info:
            lines = [f"На вкладе: **{fmt(info['amount'])}**",
                     f"Ставка: **{info['rate']:g}% в сутки**",
                     f"Начислено процентов: **{fmt(info['interest'])}**",
                     f"Примерно за сутки: **{fmt(info['daily'])}**",
                     "",
                     "`!вклад пополнить <сумма>` · `!вклад закрыть`"]
        else:
            lines = [f"Вклады принимаются до **{fmt(limit)}** "
                     f"под **{rate:g}% в сутки**.",
                     "",
                     "`!вклад открыть <сумма>` — открыть вклад",
                     "`!вклад пополнить <сумма>` — добавить",
                     "`!вклад закрыть` — снять всё с процентами"]
        e = discord.Embed(title="🏦 Вклад", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Проценты начисляются из госбюджета раз в полные сутки")
        await ctx.send(embed=e)

    async def _auction_role(self, guild, role_id):
        if not guild or not role_id:
            return None
        role = guild.get_role(role_id)
        if role is None:
            try:
                role = await guild.fetch_role(role_id)
            except (discord.NotFound, discord.HTTPException, discord.Forbidden):
                return None
        return role

    @staticmethod
    def _role_assignable(guild, role):
        if role is None:
            return False
        me = getattr(guild, "me", None)
        top = getattr(me, "top_role", None) if me is not None else None
        if top is None:
            return True
        try:
            return role < top
        except TypeError:
            return (getattr(role, "position", 0)
                    < getattr(top, "position", 0))

    async def _auction_finish(self, guild, gid, ref, force=False,
                              announce=True, channel=None):
        lot = civic.auction_lot(self.eco, gid, ref)
        if not lot:
            raise civic.CivicError("Лот не найден.")
        role = await self._auction_role(guild, lot["role"])
        role_exists = (not lot["role"]
                       or (role is not None
                           and self._role_assignable(guild, role)))
        result = civic.auction_settle(self.eco, gid, lot["id"],
                                      role_exists=role_exists, force=force)
        added = False
        if (result["winner"] and role and not result["refunded"]
                and guild):
            member = await get_member(guild, result["winner"])
            if member and not member.get_role(role.id):
                try:
                    await member.add_roles(role, reason="экономика: аукцион")
                    added = True
                except (discord.HTTPException, discord.Forbidden):
                    added = False
        result["added"] = added
        if announce:
            e = self._auction_result_embed(result, role, added)
            await self._auction_send(channel, e)
        return result

    async def _auction_send(self, channel, embed):
        if not channel:
            return
        try:
            await channel.send(embed=embed)
        except (discord.HTTPException, discord.Forbidden):
            pass

    def _auction_result_embed(self, result, role=None, added=False):
        lot = result["lot"]
        lines = [f"Лот: **{lot['name']}** (`{lot['id']}`)"]
        if result["cancelled"]:
            lines.append("Лот отменён, ставки возвращены.")
        elif result["refunded"]:
            lines.append("Роль не найдена — ставка возвращена участнику.")
        elif result["winner"]:
            lines.append(f"Победитель: <@{result['winner']}>")
            lines.append(f"Итоговая ставка: **{fmt(result['amount'])}**")
            if role:
                lines.append(f"Роль: **{role.mention}**"
                             + (" выдана." if added else " (выдать вручную)"))
        else:
            lines.append("Ставок не было — лот закрыт без победителя.")
        e = discord.Embed(title="🔨 Итоги аукциона", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Деньги победителя уходят в госбюджет")
        return e

    @commands.command(name="аукцион", aliases=["аук", "auction"])
    async def auction(self, ctx, *, args: str = ""):
        if not ctx.guild:
            return await ctx.send(embed=to_embed(err(
                "Аукцион работает только на сервере.")))
        gid = ctx.guild.id
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("лот", "создать", "add"):
            if not can_use(self.eco, ctx.author, "аукцион.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к созданию лотов.")))
            words = [w for w in rest.split() if not w.startswith("<@&")]
            if len(words) < 2:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!аукцион лот <цена> <название> "
                    "[@роль] [дней]`")))
            days = None
            if len(words) >= 3 and words[-1].isdigit() \
                    and 1 <= int(words[-1]) <= 30:
                days = int(words.pop())
            try:
                mentions = ctx.message.role_mentions
                cut = self._amount_prefix(words)
                lot = civic.auction_create(
                    self.eco, gid, " ".join(words[cut:]),
                    parse_amount(" ".join(words[:cut])),
                    role_id=mentions[0].id if mentions else 0,
                    days=days, by=ctx.author.id)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            role_text = (self._role_mentions(ctx.guild, [lot["role"]])
                         if lot["role"] else "без роли")
            return await ctx.send(embed=discord.Embed(
                title="🔨 Лот создан", color=0x2ECC71,
                description=(f"**{lot['name']}** · ID `{lot['id']}`\n"
                             f"Старт: **{fmt(lot['start'])}**\n"
                             f"Роль: {role_text}\n"
                             f"До: <t:{int(lot['ends'])}:f>\n\n"
                             f"Ставка: `!аукцион ставка {lot['id']} <сумма>`")))
        if sub in ("ставка", "bid", "сделать"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Ставки недоступны.")))
            words = rest.split()
            if len(words) < 2:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!аукцион ставка <лот> <сумма>`")))
            try:
                amount = parse_amount(" ".join(words[1:]))
                if amount is None:
                    raise ValueError("Укажи точную сумму ставки.")
                rec = civic.auction_bid(
                    self.eco, gid, ctx.author.id, words[0], amount)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🔨 Ставка принята", color=0x2ECC71,
                description=(f"Лот: **{rec['lot']['name']}**\n"
                             f"Твоя ставка: **{fmt(rec['amount'])}**\n"
                             f"Списано сейчас: **{fmt(rec['need'])}**"))
            if rec["refunded"]:
                e.description += (f"\nПредыдущему лидеру возвращено: "
                                  f"**{fmt(rec['refunded'])}**")
            e.set_footer(text="Средства лидера удерживаются до итогов")
            return await ctx.send(embed=e)
        if sub in ("итоги", "завершить", "settle", "finish"):
            if not can_use(self.eco, ctx.author, "аукцион.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к завершению аукциона.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!аукцион итоги <лот>`")))
            try:
                await self._auction_finish(ctx.guild, gid, rest, force=True,
                                           channel=ctx.channel)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return
        if sub in ("отмена", "отменить", "cancel"):
            if not can_use(self.eco, ctx.author, "аукцион.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к отмене аукциона.")))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!аукцион отмена <лот>`")))
            try:
                result = civic.auction_cancel(self.eco, gid, rest)
            except (ValueError, WalletError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🔨 Лот отменён", color=0xE74C3C,
                description=(f"**{result['lot']['name']}**\n"
                             f"Возвращено: **{fmt(result['refunded'])}**"))
            return await ctx.send(embed=e)
        settled = []
        for lot in civic.auction_expired(self.eco, gid):
            try:
                settled.append(await self._auction_finish(
                    ctx.guild, gid, lot["id"], announce=False))
            except (ValueError, WalletError):
                continue
        lots = civic.auction_lots(self.eco, gid)
        lines = []
        for lot in lots[:15]:
            role = (self._role_mentions(ctx.guild, [lot["role"]])
                    if lot["role"] else "без роли")
            if lot["active"]:
                left = max(0, int(lot["ends"] - time.time()))
                lines.append(f"`{lot['id']}` **{lot['name']}** — "
                             f"ставка **{fmt(lot['top'])}** · {role}\n"
                             f"　до конца: {fmt_wait(left)}")
            elif lot.get("winner"):
                lines.append(f"`{lot['id']}` ~~{lot['name']}~~ — "
                             f"победитель <@{lot['winner']}> "
                             f"({fmt(lot['final'])})")
        if not lines:
            lines.append("Лотов пока нет.")
        if can_use(self.eco, ctx.author, "аукцион.управление"):
            lines.append("\n`!аукцион лот <цена> <название> [@роль] [дней]`")
            lines.append("`!аукцион итоги <лот>` · "
                         "`!аукцион отмена <лот>`")
        lines.append("\n`!аукцион ставка <лот> <сумма>` — участвовать")
        e = discord.Embed(title="🔨 Аукцион", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Средства лидера удерживаются до итогов")
        await ctx.send(embed=e)
        for result in settled:
            role = await self._auction_role(ctx.guild, result["role"])
            await self._auction_send(
                ctx.channel, self._auction_result_embed(
                    result, role, result.get("added", False)))

    @commands.command(name="событие", aliases=["события", "event", "events"])
    async def event_cmd(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].casefold().replace("ё", "е") if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""
        if sub in ("старт", "start", "начать"):
            if not can_use(self.eco, ctx.author, "событие.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к запуску событий.")))
            words = rest.split()
            key = words[0] if words else None
            hours = None
            if words:
                for word in words[1:]:
                    if word.isdigit():
                        hours = int(word)
                        break
            try:
                active = events.start(self.eco, gid, key=key, hours=hours,
                                      by=ctx.author.id)
            except (ValueError, KeyError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="🎲 Событие началось", color=0x2ECC71,
                description=(f"**{active['name']}**\n{active['desc']}\n\n"
                             f"Длительность: **{active['hours']} ч**\n"
                             f"Зарплата: **×{active['salary']:g}** · "
                             f"магазин: **×{active['shop']:g}** · "
                             f"налоги: **×{active['tax']:g}**"))
            e.set_footer(text="Остановить: !событие стоп")
            return await ctx.send(embed=e)
        if sub in ("стоп", "stop", "завершить"):
            if not can_use(self.eco, ctx.author, "событие.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к остановке событий.")))
            stopped = events.stop(self.eco, gid)
            if not stopped:
                return await ctx.send(embed=to_embed(err(
                    "Сейчас нет активного события.")))
            return await ctx.send(embed=discord.Embed(
                title="🎲 Событие остановлено", color=0xE74C3C,
                description=f"**{stopped['name']}** завершено."))
        status = events.status(self.eco, gid)
        active = status["active"]
        lines = []
        if active:
            lines.append(f"**{active['name']}**\n{active['desc']}\n")
            lines.append(f"Осталось: **{fmt_wait(status['left'])}**")
            lines.append(f"💼 Зарплата: **×{active['salary']:g}** · "
                         f"🛒 Магазин: **×{active['shop']:g}** · "
                         f"🏛 Налоги: **×{active['tax']:g}**")
        else:
            lines.append("Сейчас событие не идёт. Экономика работает "
                         "по обычным правилам.")
        if status["history"]:
            lines.append("\n**Последние события**")
            for row in reversed(status["history"][-3:]):
                lines.append(f"• {row.get('name', '')} — "
                             f"{row.get('reason', '')}")
        if can_use(self.eco, ctx.author, "событие.управление"):
            lines.append("\n`!событие старт [ключ] [часы]` — запустить")
            lines.append("`!событие стоп` — остановить")
            keys = ", ".join(item["key"] for item in events.TEMPLATES)
            lines.append(f"Ключи: `{keys}` (без ключа — случайное)")
        e = discord.Embed(title="🎲 Экономические события", color=0xF1C40F,
                          description="\n".join(lines))
        e.set_footer(text="Событие действует только на этом сервере")
        await ctx.send(embed=e)

    @commands.command(name="партия", aliases=["партии", "парт", "party", "parties"])
    async def party(self, ctx, *, args: str = ""):
        gid = ctx.guild.id if ctx.guild else 0
        parts = args.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        rest = parts[1].strip() if len(parts) > 1 else ""

        if not sub or sub in ("список", "list", "стр"):
            page = int(rest) - 1 if rest.isdigit() else 0
            return await ctx.send(embed=self.party_list_embed(ctx.guild, page))
        if sub.isdigit():
            return await ctx.send(embed=self.party_list_embed(
                ctx.guild, int(sub) - 1))
        if sub in ("помощь", "help", "h"):
            return await ctx.send(embed=self.party_help_embed())

        if sub in ("инфо", "info", "карточка"):
            ref = rest
            if not ref:
                own = self.eco.party_of(gid, ctx.author.id)
                ref = own.get("id", "") if own else ""
            party = self.eco.party_by_ref(gid, ref)
            if not party:
                return await ctx.send(embed=to_embed(err(
                    "Партия не найдена. Укажи ID или точное название.")))
            return await ctx.send(embed=self.party_card_embed(party, ctx.guild))

        if sub in ("создать", "create", "новая"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия создать <название>`")))
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err(
                    "❌ Ты банкрот. Создание партии недоступно.")))
            try:
                party = self.eco.create_party(gid, ctx.author.id, rest)
            except InsufficientFunds as e:
                fee = self.eco.setting(gid, "партия.пошлина")
                return await ctx.send(embed=to_embed(err(
                    f"❌ Не хватает на пошлину: нужно **{fmt(fee)}**, "
                    f"у тебя **{fmt(e.available)}**.")))
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, "✅ Партия создана."))

        if sub in ("вступить", "join", "войти"):
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия вступить <ID|название>`")))
            try:
                party = self.eco.join_party(gid, ctx.author.id, rest)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, "✅ Ты вступил в партию."))

        if sub in ("выйти", "leave", "покинуть"):
            try:
                party = self.eco.leave_party(gid, ctx.author.id)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, "✅ Ты вышел из партии."))

        if sub in ("участники", "состав", "members"):
            if rest:
                party = self.eco.party_by_ref(gid, rest)
            else:
                party = self.eco.party_of(gid, ctx.author.id)
            if not party:
                return await ctx.send(embed=to_embed(err(
                    "Партия не найдена. Укажи ID или точное название.")))
            return await ctx.send(embed=self.party_members_embed(
                party, ctx.guild))

        if sub in ("название", "переименовать", "name"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия название <новое название>`")))
            try:
                party = self.eco.rename_party(gid, party["id"], rest)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, "✅ Название изменено."))

        if sub in ("описание", "desc", "description"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            if not rest:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия описание <текст>`\n"
                    "Очистить описание: `!партия описание -`")))
            try:
                party = self.eco.set_party_desc(
                    gid, party["id"], "" if rest == "-" else rest)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, "✅ Описание изменено."))

        if sub in ("открыть", "open", "закрыть", "close"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            opened = sub in ("открыть", "open")
            try:
                party = self.eco.set_party_open(gid, party["id"], opened)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            note = "✅ Приём открыт." if opened else "🔒 Приём закрыт."
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, note))

        if sub in ("добавить", "add", "принять"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            target = await self.party_target(ctx, rest)
            if target is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия добавить @человек`")))
            if getattr(target, "bot", False):
                return await ctx.send(embed=to_embed(err(
                    "Ботов в партию не принимаем.")))
            try:
                party = self.eco.add_party_member(gid, party["id"], target.id)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, f"✅ <@{target.id}> добавлен в партию."))

        if sub in ("исключить", "kick", "убрать"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            target = await self.party_target(ctx, rest)
            if target is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия исключить @человек`")))
            try:
                party = self.eco.kick_party_member(
                    gid, party["id"], target.id)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, f"✅ <@{target.id}> исключён из партии."))

        if sub in ("передать", "transfer"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            target = await self.party_target(ctx, rest)
            if target is None:
                return await ctx.send(embed=to_embed(err(
                    "Использование: `!партия передать @человек`")))
            if getattr(target, "bot", False):
                return await ctx.send(embed=to_embed(err(
                    "Партию нельзя передать боту.")))
            if target.id == ctx.author.id:
                return await ctx.send(embed=to_embed(err(
                    "Ты уже владелец партии.")))
            try:
                party = self.eco.transfer_party(gid, party["id"], target.id)
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, f"✅ Партия передана <@{target.id}>."))

        if sub in ("удалить", "delete", "распустить"):
            party, error = self.owned_party(gid, ctx.author.id)
            if error:
                return await ctx.send(embed=to_embed(err(error)))
            try:
                removed = self.eco.delete_party(gid, party["id"])
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            e = discord.Embed(
                title="❌ Партия удалена", color=0xE74C3C,
                description=(f"«{removed.get('name')}» · ID "
                             f"`{removed.get('id')}`\nПошлина не возвращается."))
            return await ctx.send(embed=e)

        if sub in ("управление", "админ", "admin", "manage"):
            if not can_use(self.eco, ctx.author, "партия.управление"):
                return await ctx.send(embed=to_embed(err(
                    "⛔ Нет доступа к управлению партиями.")))
            if not rest:
                return await ctx.send(embed=self.party_help_embed())
            tokens = rest.split(maxsplit=2)
            ref = tokens[0]
            action = tokens[1].lower() if len(tokens) > 1 else "инфо"
            arg = tokens[2].strip() if len(tokens) > 2 else ""
            party = self.eco.party_by_ref(gid, ref)
            if not party:
                return await ctx.send(embed=to_embed(err(
                    "Партия не найдена. Укажи ID или точное название.")))

            if action in ("инфо", "info", "карточка"):
                return await ctx.send(embed=self.party_card_embed(
                    party, ctx.guild))

            try:
                if action in ("название", "переименовать", "name"):
                    if not arg:
                        return await ctx.send(embed=to_embed(err(
                            "Использование: `!партия управление <ID> "
                            "название <новое>`")))
                    party = self.eco.rename_party(gid, party["id"], arg)
                    note = "✅ Название изменено."
                elif action in ("описание", "desc", "description"):
                    if not arg:
                        return await ctx.send(embed=to_embed(err(
                            "Использование: `!партия управление <ID> "
                            "описание <текст|->`")))
                    party = self.eco.set_party_desc(
                        gid, party["id"], "" if arg == "-" else arg)
                    note = "✅ Описание изменено."
                elif action in ("открыть", "open", "закрыть", "close"):
                    opened = action in ("открыть", "open")
                    party = self.eco.set_party_open(
                        gid, party["id"], opened)
                    note = "✅ Приём открыт." if opened else "🔒 Приём закрыт."
                elif action in ("добавить", "add", "принять"):
                    target = await self.party_target(ctx, arg)
                    if target is None:
                        return await ctx.send(embed=to_embed(err(
                            "Использование: `!партия управление <ID> "
                            "добавить @человек`")))
                    party = self.eco.add_party_member(
                        gid, party["id"], target.id)
                    note = f"✅ <@{target.id}> добавлен в партию."
                elif action in ("исключить", "kick", "убрать"):
                    target = await self.party_target(ctx, arg)
                    if target is None:
                        return await ctx.send(embed=to_embed(err(
                            "Использование: `!партия управление <ID> "
                            "исключить @человек`")))
                    party = self.eco.kick_party_member(
                        gid, party["id"], target.id)
                    note = f"✅ <@{target.id}> исключён из партии."
                elif action in ("передать", "transfer"):
                    target = await self.party_target(ctx, arg)
                    if target is None:
                        return await ctx.send(embed=to_embed(err(
                            "Использование: `!партия управление <ID> "
                            "передать @человек`")))
                    party = self.eco.transfer_party(
                        gid, party["id"], target.id)
                    note = f"✅ Партия передана <@{target.id}>."
                elif action in ("удалить", "delete", "распустить"):
                    removed = self.eco.delete_party(gid, party["id"])
                    return await ctx.send(embed=discord.Embed(
                        title="❌ Партия удалена", color=0xE74C3C,
                        description=(f"«{removed.get('name')}» · ID "
                                     f"`{removed.get('id')}`\n"
                                     f"Удалил: <@{ctx.author.id}>")))
                else:
                    return await ctx.send(embed=to_embed(err(
                        "Неизвестное действие. Справка: `!партия помощь`.")))
            except (PartyError, WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=self.party_card_embed(
                party, ctx.guild, note))

        return await ctx.send(embed=to_embed(err(
            "Неизвестная подкоманда. Справка: `!партия помощь`.")))

    @commands.command(name="украсть", aliases=["ограбить", "воровство"])
    async def steal(self, ctx, *, args: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        parts = args.split()
        target = ctx.message.mentions[0] if ctx.message.mentions else None
        left = [p for p in parts if not p.startswith("<@")]
        if target is None and left and left[0].isdigit():
            target = await get_member(ctx.guild, int(left[0]))
            left = left[1:]
        if target is None:
            return await ctx.send(embed=to_embed(err(
                "Использование: `!украсть @человек <сумма|все>`\n"
                "Красть можно только наличные. Шанс успеха — от 30% до 70%.")))
        if target.id == ctx.author.id:
            return await ctx.send(embed=to_embed(err("Себя обокрасть нельзя.")))
        if getattr(target, "bot", False):
            return await ctx.send(embed=to_embed(err("У бота нет наличных.")))
        if not left:
            return await ctx.send(embed=to_embed(err("Укажи сумму числом или `все`.")))
        try:
            amount = parse_amount(left[-1])
            rec = self.eco.steal(ctx.author.id, target.id, amount,
                                 guild_id=ctx.guild.id if ctx.guild else 0)
        except (WalletError, ValueError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))

        if rec["success"]:
            e = discord.Embed(
                title="🕵️ Кража удалась", color=0x2ECC71,
                description=(f"<@{ctx.author.id}> утащил **{fmt(rec['amount'])}** "
                             f"у <@{target.id}>.\n"
                             f"Шанс: {rec['chance']}% · наличные жертвы: {fmt(rec['victim_cash'])}\n"
                             f"Твои наличные: {fmt(rec['thief_cash'])}"))
        else:
            e = discord.Embed(
                title="🚨 Поймали", color=0xE74C3C,
                description=(f"<@{ctx.author.id}> попытался обокрасть <@{target.id}> "
                             f"на **{fmt(rec['amount'])}**, но его поймали.\n"
                             f"Компенсация жертве: **{fmt(rec['fine'])}**\n"
                             f"Твои наличные: {fmt(rec['thief_cash'])} · счёт: {fmt(rec['thief_bank'])}"))
        e.set_footer(text=f"Следующая кража через {fmt_wait(rec['cooldown'])}")
        await ctx.send(embed=e)

    @commands.group(name="счёт", invoke_without_command=True)
    async def account(self, ctx):
        acc = self.eco.get_account(ctx.author.id)
        if acc["acct"]:
            status = f"открыт в **{self.eco._bank_name(acc['bank_id'])}**"
        else:
            status = "не открыт"
        e = discord.Embed(
            title="🏦 Банковский счёт", color=0x3498DB,
            description=(f"Статус: **{status}**\n\n"
                         "`!счёт открыть [ID банка]` — открыть счёт\n"
                         "`!счёт пополнить <сумма|все>` — внести наличные\n"
                         "`!счёт снять <сумма|все>` — снять со счёта\n"
                         "`!счёт закрыть` — закрыть счёт\n\n"
                         "Роль клиента банка: `!банк роль`\n"
                         "Профиль и кнопки банка: `!баланс`"))
        e.set_footer(text="Государственная банковская система")
        await ctx.send(embed=e)

    @account.command(name="открыть")
    async def account_open(self, ctx, key: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        bank = None
        if key:
            try:
                bank = business.require(self.eco, key)
            except business.BusinessError as e:
                return await ctx.send(embed=to_embed(err(str(e))))
        else:
            available = business.banks(self.eco)
            bank = available[0] if available else None
        if not bank or bank["kind"] != "банк" or bank["status"] != "A" or not business.licensed(bank):
            return await ctx.send(embed=to_embed(err(
                "❌ Нет банка с лицензией.\n"
                "Админ/регулятор: `!банк создать <название> [@владелец]`.")))
        try:
            self.eco.bind_account(ctx.author.id, bank["key"])
        except AccountError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        role = await self.grant_bank_role(ctx.author)
        lines = [f"Банк: **{bank['name'].split(' / ')[0]}**",
                 "Счёт привязан к профилю."]
        if role:
            lines.append(f"🏷 Роль клиента банка: {role.mention}")
        else:
            lines.append("⚠️ Роль клиента не выдана: проверь право "
                         "«Управлять ролями» и позицию роли бота "
                         "или задай её через `!банк роль @роль`.")
        await ctx.send(embed=discord.Embed(
            title="🏦 Счёт открыт", color=0x2ECC71,
            description="\n".join(lines)))

    @account.command(name="закрыть")
    async def account_close(self, ctx):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        try:
            bank = await self.close_account_for(ctx.author)
        except (AccountError, WalletError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        await ctx.send(embed=discord.Embed(
            title="❌ Банковский счёт закрыт", color=0xE74C3C,
            description=(f"Банк: **{bank}**\nСчёт закрыт, остались только наличные.\n"
                         "Открыть снова: `!счёт открыть`.")))

    @account.command(name="снять")
    async def account_withdraw(self, ctx, *, amount: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        if not amount:
            return await ctx.send(embed=to_embed(err("Использование: `!счёт снять <сумма|все>`")))
        if not self.eco.get_account(ctx.author.id)["acct"]:
            return await ctx.send(embed=to_embed(err("❌ У тебя нет открытого банковского счёта.")))
        try:
            rec = self.eco.withdraw_from_account(
                ctx.author.id, parse_amount(amount))
        except (WalletError, ValueError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        await ctx.send(embed=discord.Embed(title="💵 Снято со счёта", color=0x2ECC71,
                                           description=f"Снято: **{fmt(rec['amount'])}**\nНа счету: {fmt(rec['bank'])}"))

    @account.command(name="пополнить")
    async def account_deposit(self, ctx, *, amount: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        if not amount:
            return await ctx.send(embed=to_embed(err("Использование: `!счёт пополнить <сумма|все>`")))
        if not self.eco.get_account(ctx.author.id)["acct"]:
            return await ctx.send(embed=to_embed(err("❌ У тебя нет открытого банковского счёта.")))
        try:
            rec = self.eco.deposit_to_account(
                ctx.author.id, parse_amount(amount))
        except (WalletError, ValueError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        await ctx.send(embed=discord.Embed(title="🏦 Пополнено", color=0x2ECC71,
                                           description=f"Внесено: **{fmt(rec['amount'])}**\nНа счету: {fmt(rec['bank'])}"))

    @commands.command(name="бизреестр")
    async def registry(self, ctx, *, args: str = ""):
        parts = args.split()
        sub = parts[0].lower() if parts else ""
        try:
            if not parts:
                resp = business.registry(self.eco, 0)
            elif len(business.norm_key(sub)) == 13:
                resp = business.card(
                    self.eco, sub,
                    can_use(self.eco, ctx.author, "бизреестр.управление"))
            elif sub.isdigit():
                resp = business.registry(self.eco, int(sub) - 1)
            elif sub in ("помощь", "help"):
                resp = {"title": "🏛 Государственный реестр",
                        "description": ("`!бизреестр` — реестр компаний\n"
                                        "`!бизреестр <страница>` — страница реестра\n"
                                        "`!бизреестр <ID>` — карточка компании\n\n"
                                        "Админ/регулятор: `привязать ID [код]`, `закрыть ID`, `открыть ID`, "
                                        "`передать ID @человек`, `пересчитать ID`, `удалить ID`, `очистить`"),
                        "color": "5865F2", "footer": "Государственный реестр компаний", "buttons": []}
            else:
                if not can_use(self.eco, ctx.author, "бизреестр.управление"):
                    return await ctx.send(embed=to_embed(err(
                        "⛔ Нет доступа к управлению компаниями.")))
                key = business.norm_key(parts[1]) if len(parts) > 1 else ""
                if sub == "удалить":
                    c = business.delete(self.eco, key)
                    await sync_owner_roles(ctx.guild, self.eco, c["owner"])
                    resp = {"title": "🗑 Компания удалена", "description": f"`{c['key']}` удалена.",
                            "color": "e74c3c", "footer": "", "buttons": []}
                elif sub == "очистить":
                    n = business.cleanup(self.eco)
                    resp = {"title": "🧹 Очищено", "description": f"Удалено фантомов: **{n}**",
                            "color": "2ecc71", "footer": "", "buttons": []}
                elif sub == "привязать":
                    code = parts[2] if len(parts) > 2 else ""
                    c = business.bind(self.eco, key, code)
                    resp = business.card(self.eco, c["key"], True)
                elif sub in ("закрыть", "открыть"):
                    c = business.set_status(self.eco, key, sub == "закрыть")
                    resp = business.card(self.eco, c["key"], True)
                elif sub == "передать":
                    target = ctx.message.mentions[0] if ctx.message.mentions else None
                    if target is None and len(parts) > 2 and parts[2].isdigit():
                        target = ctx.guild.get_member(int(parts[2])) if ctx.guild else None
                    if target is None:
                        return await ctx.send(embed=to_embed(err("Использование: `!бизреестр передать ID @человек`")))
                    c, old = business.transfer(self.eco, key, target.id)
                    await add_owner_roles(ctx.guild, self.eco, target.id, c["kind"])
                    await sync_owner_roles(ctx.guild, self.eco, old)
                    resp = business.card(self.eco, c["key"], True)
                elif sub == "пересчитать":
                    c = business.recount(self.eco, key)
                    await sync_owner_roles(ctx.guild, self.eco, c["owner"])
                    resp = business.card(self.eco, c["key"], True)
                else:
                    resp = err("`!бизреестр [страница|ID]`\n"
                               "Админ/регулятор: `удалить`, `очистить`, `привязать ID [код]`, `закрыть`, `открыть`, "
                               "`передать ID @человек`, `пересчитать ID`")
            await ctx.send(embed=to_embed(resp), view=ActionView(
                self.eco, resp, ctx.guild.id if ctx.guild else None) if resp["buttons"] else None)
        except (business.BusinessError, WalletError, ValueError) as e:
            await ctx.send(embed=to_embed(err(str(e))))

    @commands.command(name="биржа")
    async def exchange(self, ctx, *, args: str = ""):
        parts = args.split()
        sub = parts[0].lower() if parts else ""
        gid = ctx.guild.id if ctx.guild else 0
        try:
            if not sub or sub in ("помощь", "help", "0"):
                resp = market.help_page()
            elif len(business.norm_key(sub)) == 13:
                resp = market.stock(self.eco, sub)
            elif sub.isdigit():
                resp = market.quotes(self.eco, int(sub) - 1)
            elif sub in ("старт", "стоп", "цена"):
                if not can_use(self.eco, ctx.author, "биржа.управление"):
                    return await ctx.send(embed=to_embed(err(
                        "⛔ Нет доступа к управлению биржей.")))
                if sub == "старт":
                    spec = settings.VALUE_SPECS["биржа.сессия"]
                    if len(parts) > 1:
                        try:
                            days = int(parts[1])
                        except ValueError:
                            days = 0
                        if (not parts[1].isdigit()
                                or not spec["min"] <= days <= spec["max"]):
                            return await ctx.send(embed=to_embed(err(
                                f"❌ Длительность сессии: от {spec['min']} "
                                f"до {spec['max']} дн.")))
                    else:
                        days = int(self.eco.setting(gid, "биржа.сессия"))
                    until, start = market.open_session(self.eco, days)
                    resp = {"title": "📊 Биржа открыта", "color": "2ecc71", "footer": "",
                            "description": f"Сессия на **{days}** дн.\nИндекс-5 стартует с базой "
                                           f"**{fmt(start)}** по топ-5.", "buttons": []}
                elif sub == "стоп":
                    market.stop_session(self.eco)
                    resp = {"title": "🔒 Биржа остановлена", "color": "e67e22", "footer": "",
                            "description": "Торги закрыты до следующей сессии.", "buttons": []}
                else:
                    if len(parts) < 3:
                        return await ctx.send(embed=to_embed(err("Использование: `!биржа цена <ID> <+N|-N|=N|+N%>`")))
                    resp = market.set_price(self.eco, parts[1],
                                            " ".join(parts[2:]))
            elif sub in ("купить", "продать"):
                if has_role(ctx.author, BANKRUPT_ROLE):
                    return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
                if len(parts) < 3 or not parts[2].isdigit():
                    return await ctx.send(embed=to_embed(err(
                        "Использование: `!биржа купить|продать <ID> <кол-во>`")))
                if sub == "купить":
                    resp = market.buy(self.eco, ctx.author.id, parts[1],
                                      int(parts[2]), guild_id=gid)
                else:
                    resp = market.sell(self.eco, ctx.author.id, parts[1],
                                       int(parts[2]), guild_id=gid)
                events = resp.pop("events", None)
                if events:
                    await apply_events(ctx.guild, self.eco, events)
            else:
                resp = market.help_page()
            view = ActionView(self.eco, resp, gid) if resp.get("buttons") else None
            await ctx.send(embed=to_embed(resp), view=view)
        except (business.BusinessError, WalletError, ValueError) as e:
            await ctx.send(embed=to_embed(err(str(e))))


def bot_token() -> str | None:
    return (os.getenv("DISCORD_TOKEN") or os.getenv("TOKEN")
            or os.getenv("BOT_TOKEN"))


class InstanceLock:
    """Не даёт двум копиям бота одновременно работать с одним GOV_DATA.

    Вторая копия ждёт освобождения файла и продолжает работу, когда первая
    завершится. Блокировка снимается автоматически при выходе процесса.
    """

    def __init__(self, path):
        self.path = Path(path)
        self._file = None

    def _lock(self, fh):
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(self, fh):
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def _holder(self) -> str:
        try:
            with open(self.path, "rb") as fh:
                fh.seek(1)
                content = fh.read().decode("utf-8", "replace").strip()
        except OSError:
            return ""
        return f" ({content})" if content else ""

    def acquire(self, wait=True, log=None, interval=2.0):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        last_notice = 0.0
        while True:
            fh = open(self.path, "a+b")
            if fh.tell() == 0:
                fh.write(b"\0")
                fh.flush()
            try:
                self._lock(fh)
            except OSError:
                fh.close()
                if not wait:
                    return False
                now = time.monotonic()
                if log and now - last_notice >= 60:
                    log(f"⚠️ Другой экземпляр бота уже запущен{self._holder()}. "
                        f"Жду освобождения {self.path}…")
                    last_notice = now
                time.sleep(interval)
                continue
            try:
                fh.seek(1)
                fh.truncate()
                holder = (f"{socket.gethostname()} · pid {os.getpid()} · "
                          f"{time.strftime('%Y-%m-%d %H:%M:%S')}")
                fh.write(holder.encode("utf-8"))
                fh.flush()
            except OSError:
                pass
            self._file = fh
            return True

    def release(self):
        if self._file is None:
            return
        try:
            self._unlock(self._file)
        except OSError:
            pass
        finally:
            self._file.close()
            self._file = None


async def main():
    token = bot_token()
    if not token:
        raise SystemExit("Не задан TOKEN (или DISCORD_TOKEN) в переменных окружения")
    lock = InstanceLock(Path(f"{DATA}.lock"))
    lock.acquire(log=lambda text: print(text, flush=True))
    try:
        print(f"Бот экономики v{BOT_VERSION} · экземпляр {INSTANCE_ID} · "
              f"данные: {DATA}", flush=True)
        if not os.getenv("GOV_DATA"):
            print("⚠️ GOV_DATA не задан: на Railway без volume состояние "
                  "может потеряться при redeploy.", flush=True)
        intents = discord.Intents.default()
        intents.message_content = True
        bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

        @bot.event
        async def on_ready():
            print(f"Вошёл как {bot.user} · серверов: {len(bot.guilds)}", flush=True)

        await bot.add_cog(Gov(bot))
        await bot.start(token)
    finally:
        lock.release()


if __name__ == "__main__":
    asyncio.run(main())
