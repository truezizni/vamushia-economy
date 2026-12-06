#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Discord-бот экономики Вамушии."""
from __future__ import annotations

import asyncio
import os
import random
from pathlib import Path

import discord
from discord.ext import commands

import business
import market
from economy import (AccountError, Economy, InsufficientFunds, ResidenceError,
                     WalletError, fmt, fmt_wait, num, parse_amount)

DATA = Path(os.getenv("GOV_DATA") or (Path(__file__).resolve().parent / "data" / "gov_data.json"))
ADMIN_ROLE = int(os.getenv("ADMIN_ROLE_ID", "1571220473088581765"))
OWNER_ROLE = int(os.getenv("OWNER_ROLE_ID", "1571167095713042492"))
BANK_OWNER_ROLE = int(os.getenv("BANK_OWNER_ROLE_ID", "1571178543034142720"))
BANK_BIND_ROLE = int(os.getenv("BANK_BIND_ROLE_ID", "1571182027246669914"))
BANKRUPT_ROLE = int(os.getenv("BANKRUPT_ROLE_ID", "1571181686530773163"))
RESIDENCE_ROLE_ID = int(os.getenv("RESIDENCE_ROLE_ID") or 0)
RESIDENCE_ROLE_NAME = os.getenv("RESIDENCE_ROLE_NAME", "ВНЖ")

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
     "• ID компании — 13 символов, виден в `!бизреестр`.\n\n"
     "**📖 Разделы помощи**\n"
     "`!хелп` — этот гайд\n"
     "`!хелп старт` · `!хелп бюджет` · `!хелп баланс` · `!хелп бизнес` · `!хелп биржа` · `!хелп внж`"),
    ("budget", "🏛 Госбюджет", "3498db",
     "**`!цб`** — дашборд, 8 страниц с кнопками ◀ ▶\n"
     "**`!цб 0…7`** — открыть страницу\n"
     "**`!цб ко`** — пересчитать компании\n"
     "**`!цб люди`** — пересчитать богатство и роли (топ-25)\n"
     "**`!цб рп <ключ> <значение>`** — служебные РП-показатели\n"
     "ключи: `gdp m2 priv rgov spend co tax cb usd base sync sec1…sec6`\n"
     "**`!цб миграция`** — перенести старые атрибуты Juniper\n"
     "**`!цб население N`** — задать население DS\n\n"
     "**🔒 Арест — только администрация**\n"
     "**`!арест @человек <сумма|все>`** — списать наличные, затем счёт; остаток в резерв\n"
     "**`!арест вернуть @человек <сумма|все>`** — вернуть из резерва наличными"),
    ("wallet", "💵 Баланс и счёт", "2ecc71",
     "**`!баланс`** — финансовый профиль:\n"
     "совокупный капитал, наличные, резерв, счёт, компании и портфель.\n"
     "Кнопки: «Привязать банк», «Сменить банк», «Отвязать банк».\n\n"
     "**`!банк`** — список банков с лицензией\n"
     "**`!банк создать <название> [@владелец]`** — создать банк (админ)\n"
     "**`!счёт`** — справка по счёту\n"
     "**`!счёт открыть [ID банка]`** — открыть счёт; без ID — первый банк с лицензией\n"
     "**`!счёт закрыть`** — закрыть счёт (нулевой баланс, без долга)\n"
     "**`!счёт снять <сумма|все>`** — снять со счёта\n"
     "**`!счёт пополнить <сумма|все>`** — внести наличные\n\n"
     "**🕵️ Воровство**\n"
     "**`!украсть @человек <сумма|все>`** (алиасы `!ограбить`, `!воровство`)\n"
     "• крадутся только наличные; счёт и резерв защищены\n"
     "• минимум 100 в.р.\n"
     "• шанс 70% на маленькую сумму → 30% на все деньги\n"
     "• кулдаун 10 минут\n"
     "• при провале компенсация жертве: 25% суммы, минимум 100 в.р. (наличные → счёт)"),
    ("business", "🏢 Бизнес", "9b59b6",
     "**`!бизреестр`** — реестр компаний\n"
     "**`!бизреестр <страница>`** — страница реестра\n"
     "**`!бизреестр <ID>`** — карточка компании\n"
     "**`!бизреестр помощь`** — краткая справка\n\n"
     "**🔒 Администрация**\n"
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
     "**🔒 Администрация**\n"
     "**`!биржа старт [дней]`** — открыть сессию (по умолчанию 7)\n"
     "**`!биржа стоп`** — закрыть сессию\n"
     "**`!биржа цена <ID> <+N|-N|=N|+N%|-N%>`** — изменить цену\n\n"
     "Комиссия 1% уходит в госбюджет. Покупка более 50% акций передаёт контроль над компанией; лицензию нужно привязать заново. Индекс-5 = 1000 × текущая сумма топ-5 / сумма топ-5 на открытии."),
    ("residence", "🛂 ВНЖ", "e67e22",
     "**`!внж`** — статус и цена ВНЖ\n"
     "**`!внж купить`** — купить ВНЖ\n"
     "Оплата: сначала наличные, затем банковский счёт.\n"
     "После покупки выдаётся роль **ВНЖ**.\n\n"
     "**🔒 Администрация**\n"
     "**`!внж цена <сумма>`** — установить цену\n"
     "**`!внж выдать @человек`** — выдать бесплатно\n"
     "**`!внж забрать @человек`** — отозвать ВНЖ"),
]
HELP_ALIASES = {
    "старт": 0, "начало": 0, "0": 0,
    "бюджет": 1, "госбюджет": 1, "цб": 1, "арест": 1, "1": 1,
    "баланс": 2, "счёт": 2, "счет": 2, "деньги": 2, "воровство": 2,
    "украсть": 2, "2": 2,
    "бизнес": 3, "бизнесреестр": 3, "бизреестр": 3, "компании": 3, "3": 3,
    "биржа": 4, "акции": 4, "рынок": 4, "4": 4,
    "внж": 5, "вид": 5, "жительство": 5, "5": 5,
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


async def get_residence_role(guild, create=True):
    if not guild:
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


def route_button(eco: Economy, cid: str) -> tuple[dict, dict | None]:
    try:
        if cid.startswith("gov_page_"):
            return eco.render(int(cid.rsplit("_", 1)[1])), None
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
    def __init__(self, eco: Economy, resp: dict):
        super().__init__(timeout=900)
        self.eco = eco
        for item in resp.get("buttons", []):
            btn = discord.ui.Button(label=item["label"], custom_id=item["id"],
                                    style=STYLES.get(item.get("style", "SECONDARY"),
                                                     discord.ButtonStyle.secondary),
                                    emoji=item.get("emoji") or None)
            btn.callback = self._click(item["id"])
            self.add_item(btn)

    def _click(self, cid: str):
        async def callback(inter: discord.Interaction):
            if cid.startswith("act:") and not is_admin(inter.user):
                await inter.response.send_message("⛔ Только для администрации.", ephemeral=True)
                return
            resp, events = route_button(self.eco, cid)
            if events:
                await apply_events(inter.guild, self.eco, events)
            await inter.response.edit_message(embed=to_embed(resp), view=ActionView(self.eco, resp))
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
        try:
            self.cog.eco.bind_account(self.member.id, key, switch=self.switch)
            await self.cog.grant_bank_role(inter.user)
        except (AccountError, WalletError, ValueError) as e:
            return await inter.response.send_message(
                embed=to_embed(err(str(e))), ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member),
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
                                   "Админ: `!банк создать <название>`.")), ephemeral=True)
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
                                   "Админ: `!банк создать <название>`.")), ephemeral=True)
        if len(banks) == 1:
            return await self._apply(inter, banks[0]["key"], True)
        await inter.response.edit_message(
            embed=self.cog.bank_picker_embed(self.member, True),
            view=BankPickerView(self.cog, self.member, banks, True))

    async def _apply(self, inter: discord.Interaction, key: str, switch: bool):
        try:
            self.cog.eco.bind_account(self.member.id, key, switch=switch)
            await self.cog.grant_bank_role(inter.user)
        except (AccountError, WalletError, ValueError) as e:
            return await inter.response.send_message(
                embed=to_embed(err(str(e))), ephemeral=True)
        await inter.response.edit_message(
            embed=self.cog.balance_embed(self.member),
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

    def balance_embed(self, member) -> discord.Embed:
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
                    value=f"**{fmt(bank)}**\n{bank_name}", inline=True)
        e.add_field(name="🏢 Компаний", value=f"**{companies}**", inline=True)
        e.add_field(name="📊 Позиций в портфеле", value=f"**{positions}**", inline=True)
        e.add_field(name="\u200b", value="\u200b", inline=True)
        e.set_footer(text="Государственная банковская система")
        return e

    def bank_picker_embed(self, member, switch: bool) -> discord.Embed:
        action = "Смена банка" if switch else "Привязка банка"
        name = getattr(member, "display_name", "") or "Профиль"
        return discord.Embed(
            title=f"🏦 {action}", color=0xF1C40F,
            description=(f"**{name}**\n\n"
                         "Выбери банк с действующей лицензией из списка ниже.\n"
                         "Баланс счёта сохранится."))

    async def grant_bank_role(self, member) -> None:
        if not isinstance(member, discord.Member) or has_role(member, BANK_BIND_ROLE):
            return
        try:
            await member.add_roles(discord.Object(id=BANK_BIND_ROLE),
                                   reason="экономика: банковский счёт привязан")
        except (discord.HTTPException, discord.Forbidden):
            pass

    async def close_account_for(self, member) -> str:
        bank = self.eco.close_account(member.id)
        if isinstance(member, discord.Member) and has_role(member, BANK_BIND_ROLE):
            try:
                await member.remove_roles(discord.Object(id=BANK_BIND_ROLE),
                                          reason="экономика: банковский счёт закрыт")
            except (discord.HTTPException, discord.Forbidden):
                pass
        return bank

    async def grant_residence_role(self, member, guild) -> bool:
        if not isinstance(member, discord.Member):
            return False
        role = await get_residence_role(guild)
        if not role:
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
        role = await get_residence_role(guild, create=False)
        if role and member.get_role(role.id):
            try:
                await member.remove_roles(role, reason="экономика: ВНЖ отозван")
            except (discord.HTTPException, discord.Forbidden):
                pass

    @commands.command(name="хелп", aliases=["помощь", "команды", "хэлп", "гайд"])
    async def help_cmd(self, ctx, section: str = ""):
        key = section.casefold().replace("ё", "е")
        page = HELP_ALIASES.get(key, 0)
        if key.isdigit():
            page = max(0, min(int(key) - 1, len(HELP_PAGES) - 1))
        await ctx.send(embed=help_embed(page), view=HelpView(page))

    @commands.command(name="цб")
    async def cb(self, ctx, *, args: str = ""):
        resp = self.eco.handle("!цб " + args)
        await ctx.send(embed=to_embed(resp), view=ActionView(self.eco, resp) if resp["buttons"] else None)

    @commands.command(name="арест")
    async def arrest(self, ctx, *, args: str = ""):
        if not is_admin(ctx.author):
            return await ctx.send(embed=to_embed(err("⛔ Команда доступна только администрации.")))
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
            amount = parse_amount(left[-1])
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
        await ctx.send(embed=self.balance_embed(ctx.author),
                       view=BalanceView(self, ctx.author))

    @commands.command(name="банк", aliases=["банки"])
    async def bank(self, ctx, *, args: str = ""):
        parts = args.split(maxsplit=1)
        sub = parts[0].lower() if parts else ""
        rest = parts[1] if len(parts) > 1 else ""
        if sub in ("помощь", "help"):
            return await ctx.send(embed=discord.Embed(
                title="🏦 Банки", color=0xF1C40F,
                description=("`!банк` — список банков с лицензией\n"
                             "`!банк создать <название> [@владелец]` — создать банк (админ)\n"
                             "`!счёт открыть [ID]` — открыть счёт\n"
                             "`!баланс` — профиль и кнопки банка")))
        if sub in ("создать", "открыть"):
            if not is_admin(ctx.author):
                return await ctx.send(embed=to_embed(err("⛔ Только для администрации.")))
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
                                  view=ActionView(self.eco, resp) if resp["buttons"] else None)
        rows = business.banks(self.eco)
        if not rows:
            desc = ("Активных банков с лицензией нет.\n\n"
                    "Админ: `!банк создать <название> [@владелец]`")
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
                             "Админ:\n"
                             "`!внж цена <сумма>`\n"
                             "`!внж выдать @человек`\n"
                             "`!внж забрать @человек`")))

        if sub in ("цена", "price"):
            if not is_admin(ctx.author):
                return await ctx.send(embed=to_embed(err("⛔ Только для администрации.")))
            if not rest.strip():
                return await ctx.send(embed=discord.Embed(
                    title="🛂 Цена ВНЖ", color=0xF1C40F,
                    description=(f"Сейчас: **{fmt(self.eco.residence_price())}**\n"
                                 "Изменить: `!внж цена <сумма>`")))
            try:
                amount = parse_amount(rest)
                if amount is None:
                    raise ValueError("Укажи число.")
                price = self.eco.set_residence_price(amount)
            except (WalletError, ValueError) as e:
                return await ctx.send(embed=to_embed(err(str(e))))
            return await ctx.send(embed=discord.Embed(
                title="🛂 Цена ВНЖ изменена", color=0x2ECC71,
                description=f"Новая цена: **{fmt(price)}**"))

        if sub in ("выдать", "grant", "забрать", "revoke"):
            if not is_admin(ctx.author):
                return await ctx.send(embed=to_embed(err("⛔ Только для администрации.")))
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
                             f"Выдан администратором <@{ctx.author.id}>")))

        if sub in ("купить", "buy"):
            if has_role(ctx.author, BANKRUPT_ROLE):
                return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
            if self.eco.residence_of(ctx.author.id):
                return await ctx.send(embed=to_embed(err("У тебя уже есть ВНЖ.")))
            price = self.eco.residence_price()
            acc = self.eco.get_account(ctx.author.id)
            available = num(acc["cash"]) + num(acc["bank"])
            if available < price:
                return await ctx.send(embed=to_embed(err(
                    f"❌ Нужно {fmt(price)}. У тебя {fmt(available)} наличными и на счёте.")))
            added = False
            try:
                if isinstance(ctx.author, discord.Member) and ctx.guild:
                    added = await self.grant_residence_role(ctx.author, ctx.guild)
                rec = self.eco.buy_residence(ctx.author.id)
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
        price = self.eco.residence_price()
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
            rec = self.eco.steal(ctx.author.id, target.id, amount)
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
                "Админ: `!банк создать <название> [@владелец]`.")))
        try:
            self.eco.bind_account(ctx.author.id, bank["key"])
        except AccountError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        await self.grant_bank_role(ctx.author)
        await ctx.send(embed=discord.Embed(
            title="🏦 Счёт открыт", color=0x2ECC71,
            description=f"Банк: **{bank['name'].split(' / ')[0]}**\nСчёт привязан к профилю."))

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
    async def account_withdraw(self, ctx, amount: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        if not amount:
            return await ctx.send(embed=to_embed(err("Использование: `!счёт снять <сумма|все>`")))
        acc = self.eco.get_account(ctx.author.id)
        if not acc["acct"]:
            return await ctx.send(embed=to_embed(err("❌ У тебя нет открытого банковского счёта.")))
        try:
            amt = parse_amount(amount)
        except ValueError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        amt = acc["bank"] if amt is None else amt
        if amt <= 0 or amt > acc["bank"]:
            return await ctx.send(embed=to_embed(err(f"❌ На счёте только {fmt(acc['bank'])}.")))
        acc["bank"] -= amt
        acc["cash"] += amt
        self.eco.save()
        await ctx.send(embed=discord.Embed(title="💵 Снято со счёта", color=0x2ECC71,
                                           description=f"Снято: **{fmt(amt)}**\nНа счету: {fmt(acc['bank'])}"))

    @account.command(name="пополнить")
    async def account_deposit(self, ctx, amount: str = ""):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        if not amount:
            return await ctx.send(embed=to_embed(err("Использование: `!счёт пополнить <сумма|все>`")))
        acc = self.eco.get_account(ctx.author.id)
        if not acc["acct"]:
            return await ctx.send(embed=to_embed(err("❌ У тебя нет открытого банковского счёта.")))
        try:
            amt = parse_amount(amount)
        except ValueError as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        amt = acc["cash"] if amt is None else amt
        if amt <= 0 or amt > acc["cash"]:
            return await ctx.send(embed=to_embed(err(f"❌ Наличных только {fmt(acc['cash'])}.")))
        acc["cash"] -= amt
        acc["bank"] += amt
        self.eco.save()
        await ctx.send(embed=discord.Embed(title="🏦 Пополнено", color=0x2ECC71,
                                           description=f"Внесено: **{fmt(amt)}**\nНа счету: {fmt(acc['bank'])}"))

    @commands.command(name="бизреестр")
    async def registry(self, ctx, *, args: str = ""):
        parts = args.split()
        sub = parts[0].lower() if parts else ""
        try:
            if not parts:
                resp = business.registry(self.eco, 0)
            elif len(business.norm_key(sub)) == 13:
                resp = business.card(self.eco, sub, is_admin(ctx.author))
            elif sub.isdigit():
                resp = business.registry(self.eco, int(sub) - 1)
            elif sub in ("помощь", "help"):
                resp = {"title": "🏛 Государственный реестр",
                        "description": ("`!бизреестр` — реестр компаний\n"
                                        "`!бизреестр <страница>` — страница реестра\n"
                                        "`!бизреестр <ID>` — карточка компании\n\n"
                                        "Админ: `привязать ID [код]`, `закрыть ID`, `открыть ID`, "
                                        "`передать ID @человек`, `пересчитать ID`, `удалить ID`, `очистить`"),
                        "color": "5865F2", "footer": "Государственный реестр компаний", "buttons": []}
            else:
                if not is_admin(ctx.author):
                    return await ctx.send(embed=to_embed(err("⛔ Только для администрации.")))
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
                               "Админ: `удалить`, `очистить`, `привязать ID [код]`, `закрыть`, `открыть`, "
                               "`передать ID @человек`, `пересчитать ID`")
            await ctx.send(embed=to_embed(resp), view=ActionView(self.eco, resp) if resp["buttons"] else None)
        except (business.BusinessError, WalletError, ValueError) as e:
            await ctx.send(embed=to_embed(err(str(e))))

    @commands.command(name="биржа")
    async def exchange(self, ctx, *, args: str = ""):
        parts = args.split()
        sub = parts[0].lower() if parts else ""
        try:
            if not sub or sub in ("помощь", "help", "0"):
                resp = market.help_page()
            elif len(business.norm_key(sub)) == 13:
                resp = market.stock(self.eco, sub)
            elif sub.isdigit():
                resp = market.quotes(self.eco, int(sub) - 1)
            elif sub in ("старт", "стоп", "цена"):
                if not is_admin(ctx.author):
                    return await ctx.send(embed=to_embed(err("⛔ Только для администрации.")))
                if sub == "старт":
                    days = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 7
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
                    resp = market.set_price(self.eco, parts[1], parts[2])
            elif sub in ("купить", "продать"):
                if has_role(ctx.author, BANKRUPT_ROLE):
                    return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
                if len(parts) < 3 or not parts[2].isdigit():
                    return await ctx.send(embed=to_embed(err(
                        "Использование: `!биржа купить|продать <ID> <кол-во>`")))
                if sub == "купить":
                    resp = market.buy(self.eco, ctx.author.id, parts[1], int(parts[2]))
                else:
                    resp = market.sell(self.eco, ctx.author.id, parts[1], int(parts[2]))
                events = resp.pop("events", None)
                if events:
                    await apply_events(ctx.guild, self.eco, events)
            else:
                resp = market.help_page()
            view = ActionView(self.eco, resp) if resp.get("buttons") else None
            await ctx.send(embed=to_embed(resp), view=view)
        except (business.BusinessError, WalletError, ValueError) as e:
            await ctx.send(embed=to_embed(err(str(e))))


def bot_token() -> str | None:
    return (os.getenv("DISCORD_TOKEN") or os.getenv("TOKEN")
            or os.getenv("BOT_TOKEN"))


async def main():
    token = bot_token()
    if not token:
        raise SystemExit("Не задан TOKEN (или DISCORD_TOKEN) в переменных окружения")
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

    @bot.event
    async def on_ready():
        print(f"Вошёл как {bot.user} · серверов: {len(bot.guilds)}", flush=True)

    await bot.add_cog(Gov(bot))
    await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
