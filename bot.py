#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Discord-бот экономики Вамушии."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import discord
from discord.ext import commands

import business
import market
from economy import (AccountError, Economy, InsufficientFunds, WalletError,
                     fmt, fmt_wait, num, parse_amount)

DATA = Path(os.getenv("GOV_DATA") or (Path(__file__).resolve().parent / "data" / "gov_data.json"))
ADMIN_ROLE = int(os.getenv("ADMIN_ROLE_ID", "1571220473088581765"))
OWNER_ROLE = int(os.getenv("OWNER_ROLE_ID", "1571167095713042492"))
BANK_OWNER_ROLE = int(os.getenv("BANK_OWNER_ROLE_ID", "1571178543034142720"))
BANK_BIND_ROLE = int(os.getenv("BANK_BIND_ROLE_ID", "1571182027246669914"))
BANKRUPT_ROLE = int(os.getenv("BANKRUPT_ROLE_ID", "1571181686530773163"))

STYLES = {
    "PRIMARY": discord.ButtonStyle.primary,
    "SECONDARY": discord.ButtonStyle.secondary,
    "SUCCESS": discord.ButtonStyle.success,
    "DANGER": discord.ButtonStyle.danger,
}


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


class Gov(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.eco = Economy(DATA)

    def balance_embed(self, uid) -> discord.Embed:
        acc = self.eco.get_account(uid)
        if not acc["acct"]:
            status = "счёта нет · `!счёт открыть`"
            bank = "—"
        else:
            status = "открыт"
            bank = self.eco._bank_name(acc["bank_id"])
        e = discord.Embed(title="🏦 Баланс", color=0x3498DB,
                          description=(f"Банк: **{bank}** · статус: **{status}**\n"
                                       f"💵 Наличные: **{fmt(acc['cash'])}**\n"
                                       f"🏦 На счёте: **{fmt(acc['bank'])}**\n"
                                       f"🔒 В резерве: **{fmt(acc['reserve'])}**"))
        e.set_footer(text="Государственная банковская система")
        return e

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
        await ctx.send(embed=self.balance_embed(ctx.author.id))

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
                         "Посмотреть баланс: `!баланс`"))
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
            for c in self.eco.d.get("companies", []):
                cc = business.canon(c)
                if cc["kind"] == "банк" and cc["status"] == "A" and business.licensed(cc):
                    bank = cc
                    break
        if not bank or bank["kind"] != "банк" or bank["status"] != "A" or not business.licensed(bank):
            return await ctx.send(embed=to_embed(err("❌ Нет доступного банка с лицензией.")))
        acc = self.eco.get_account(ctx.author.id)
        if acc["acct"]:
            return await ctx.send(embed=to_embed(err("У тебя уже открыт счёт.")))
        acc["acct"] = True
        acc["bank_id"] = bank["key"]
        acc["bank"] = max(0.0, num(acc["bank"]))
        self.eco.save()
        try:
            await ctx.author.add_roles(discord.Object(id=BANK_BIND_ROLE), reason="экономика: открыт счёт")
        except (discord.HTTPException, discord.Forbidden):
            pass
        await ctx.send(embed=discord.Embed(
            title="🏦 Счёт открыт", color=0x2ECC71,
            description=f"Банк: **{bank['name'].split(' / ')[0]}**\nСчёт привязан к профилю."))

    @account.command(name="закрыть")
    async def account_close(self, ctx):
        if has_role(ctx.author, BANKRUPT_ROLE):
            return await ctx.send(embed=to_embed(err("❌ Ты банкрот. Все экономические операции заблокированы.")))
        try:
            bank = self.eco.close_account(ctx.author.id)
        except (AccountError, WalletError) as e:
            return await ctx.send(embed=to_embed(err(str(e))))
        if has_role(ctx.author, BANK_BIND_ROLE):
            try:
                await ctx.author.remove_roles(discord.Object(id=BANK_BIND_ROLE), reason="экономика: счёт закрыт")
            except (discord.HTTPException, discord.Forbidden):
                pass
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
