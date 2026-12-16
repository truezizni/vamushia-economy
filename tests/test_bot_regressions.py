# -*- coding: utf-8 -*-
"""Регрессии парсинга команд бота: суммы с пробелами, права и кулдауны."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

try:
    import discord
    from discord.ext import commands
    from discord.ext.commands.view import StringView
except ModuleNotFoundError:
    discord = None
else:
    import bot
    import business
    import civic
    import market


def make_role(role_id, name):
    return SimpleNamespace(id=role_id, name=name, mention=f"<@&{role_id}>",
                           is_default=lambda: False)


class FakeGuild:
    def __init__(self, gid=777, owner_id=1):
        self.id = gid
        self.name = "Тестовый сервер"
        self.owner_id = owner_id
        self.roles = []
        self.members = {}
        self.me = None

    def get_role(self, rid):
        return next((role for role in self.roles if role.id == rid), None)

    async def fetch_role(self, rid):
        return self.get_role(rid)

    async def create_role(self, **kwargs):
        role = make_role(999, kwargs.get("name", "role"))
        self.roles.append(role)
        return role

    def get_member(self, uid):
        return self.members.get(uid)

    async def fetch_member(self, uid):
        return self.members.get(uid)


def make_member(uid, guild, roles=(), admin=False):
    member = Mock(spec=discord.Member, id=uid, guild=guild,
                  roles=list(roles), bot=False,
                  guild_permissions=(discord.Permissions.all()
                                     if admin else discord.Permissions.none()),
                  display_name=f"Член {uid}", display_avatar=None)

    async def add_roles(*added, reason=None):
        for role in added:
            if role not in member.roles:
                member.roles.append(role)

    async def remove_roles(*removed, reason=None):
        for role in removed:
            if role in member.roles:
                member.roles.remove(role)

    member.add_roles = AsyncMock(side_effect=add_roles)
    member.remove_roles = AsyncMock(side_effect=remove_roles)
    member.get_role = lambda rid: next(
        (role for role in member.roles if role.id == rid), None)
    guild.members[uid] = member
    return member


@unittest.skipIf(discord is None, "Нужен discord.py из requirements.txt")
class BotParsingRegressionsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        data = patch.object(bot, "DATA", Path(self.folder.name) / "test.json")
        data.start()
        self.addCleanup(data.stop)
        self.client = commands.Bot(command_prefix="!",
                                   intents=discord.Intents.none())
        self.client.loop = asyncio.get_running_loop()
        self.addAsyncCleanup(self.client.close)
        self.cog = bot.Gov(self.client)
        self.eco = self.cog.eco
        self.guild = FakeGuild()
        await self.client.add_cog(self.cog)

    async def invoke(self, text, member, mentions=(), role_mentions=()):
        view = StringView(text)
        self.assertTrue(view.skip_string("!"), text)
        invoked = view.get_word()
        command = self.client.get_command(invoked)
        self.assertIsNotNone(command, text)
        message = SimpleNamespace(
            id=9001, content=text, author=member, guild=self.guild,
            channel=SimpleNamespace(send=AsyncMock(), history=None),
            mentions=list(mentions), role_mentions=list(role_mentions),
            attachments=[], _state=None,
        )
        ctx = commands.Context(message=message, bot=self.client, view=view,
                               prefix="!", command=command,
                               invoked_with=invoked)
        ctx.send = AsyncMock()
        await self.client.invoke(ctx)
        return ctx

    @staticmethod
    def shown(ctx):
        if not ctx.send.await_count:
            return "<нет ответа>"
        embed = ctx.send.await_args.kwargs.get("embed")
        if embed is None:
            return str(ctx.send.await_args)
        return f"{embed.title}\n{embed.description}"

    def admin(self, uid=1):
        return make_member(uid, self.guild, admin=True)

    def member(self, uid):
        return make_member(uid, self.guild)

    async def test_account_amounts_with_space(self):
        member = self.admin()
        acc = self.eco.get_account(member.id)
        acc.update(acct=True, bank=1000.0, cash=0.0)

        ctx = await self.invoke("!счёт закрыть", member)
        self.assertIn("1 000", self.shown(ctx))
        ctx = await self.invoke("!счёт снять 1 000", member)
        self.assertIn("Снято: **1 000", self.shown(ctx))
        self.assertEqual(acc["bank"], 0.0)
        self.assertEqual(acc["cash"], 1000.0)
        ctx = await self.invoke("!счёт закрыть", member)
        self.assertIn("Счёт закрыт", self.shown(ctx))

        acc.update(acct=True, bank=0.0, cash=1000.0)
        ctx = await self.invoke("!счёт пополнить 1 000", member)
        self.assertIn("Внесено: **1 000", self.shown(ctx))
        self.assertEqual(acc["bank"], 1000.0)
        self.assertEqual(acc["cash"], 0.0)

    async def test_grant_transfer_and_arrest_spaced_amounts(self):
        admin = self.admin(555)
        target = self.member(2)
        self.eco.d["cfg"]["gov"] = 100000.0
        self.eco.get_account(admin.id)["cash"] = 100000.0

        ctx = await self.invoke(f"!выдать <@{target.id}> 1 500", admin,
                                mentions=[target])
        self.assertIn("Сумма: **1 500", self.shown(ctx))
        self.assertEqual(self.eco.get_account(target.id)["cash"], 1500.0)
        self.assertEqual(self.eco.d["cfg"]["gov"], 98500.0)

        ctx = await self.invoke("!выдать 1 000", admin)
        self.assertIn("Получатель: себе", self.shown(ctx))
        self.assertIn("Сумма: **1 000", self.shown(ctx))
        self.assertEqual(self.eco.get_account(admin.id)["cash"], 101000.0)

        ctx = await self.invoke(f"!перевод <@{target.id}> 1 500", admin,
                                mentions=[target])
        self.assertIn("Сумма: **1 500", self.shown(ctx))
        self.assertIn("Комиссия: **15", self.shown(ctx))
        self.assertEqual(self.eco.get_account(target.id)["cash"], 3000.0)

        ctx = await self.invoke(f"!арест <@{target.id}> 1 500", admin,
                                mentions=[target])
        self.assertIn("переведено **1 500", self.shown(ctx))
        self.assertEqual(self.eco.get_account(target.id)["reserve"], 1500.0)
        self.assertEqual(self.eco.get_account(target.id)["cash"], 1500.0)

    async def test_tax_threshold_with_space(self):
        admin = self.admin()
        victim = self.member(2)
        self.eco.get_account(victim.id)["cash"] = 100000.0

        ctx = await self.invoke("!налог собрать 5 10 000", admin)
        self.assertIn("порог: **10 000", self.shown(ctx))
        self.assertEqual(self.eco.get_account(victim.id)["cash"], 95500.0)
        self.assertEqual(self.eco.d["cfg"]["gov"], 4500.0)

    async def test_bankrupt_cannot_close_deposit(self):
        role = make_role(bot.BANKRUPT_ROLE, "Банкрот")
        self.guild.roles.append(role)
        member = make_member(3, self.guild, roles=[role])
        acc = self.eco.get_account(member.id)
        acc["cash"] = 5000.0
        self.eco.open_deposit(member.id, 5000, self.guild.id)

        ctx = await self.invoke("!вклад закрыть", member)
        self.assertIn("банкрот", self.shown(ctx))
        self.assertEqual(acc["cash"], 0.0)
        self.assertIsNotNone(self.eco.deposit_info(member.id))

    async def test_settings_access_role_mode_targets_parent_command(self):
        admin = self.admin()
        role = make_role(333, "Мэр")
        self.guild.roles.append(role)

        ctx = await self.invoke(
            f"!настройки доступ работа роль <@&{role.id}>", admin,
            role_mentions=[role])
        self.assertIn("Доступ · Работа", self.shown(ctx))
        self.assertEqual(self.eco.access_rule(self.guild.id, "работа")["roles"],
                         [role.id])
        self.assertEqual(
            self.eco.access_rule(self.guild.id, "работа.управление")["roles"],
            [])

        ctx = await self.invoke(
            f"!настройки доступ банк роль <@&{role.id}>", admin,
            role_mentions=[role])
        self.assertIn("Доступ · Банки", self.shown(ctx))
        self.assertEqual(self.eco.access_rule(self.guild.id, "банк")["roles"],
                         [role.id])
        self.assertEqual(
            self.eco.access_rule(self.guild.id, "банк.роль")["roles"], [])

        ctx = await self.invoke(
            f"!настройки доступ банк.роль роль <@&{role.id}>", admin,
            role_mentions=[role])
        self.assertIn("Доступ · Роль клиента банка", self.shown(ctx))
        self.assertEqual(
            self.eco.access_rule(self.guild.id, "банк.роль")["roles"],
            [role.id])
        self.assertEqual(self.eco.access_rule(self.guild.id, "банк")["roles"],
                         [role.id])

    async def test_bank_parent_and_action_cooldowns_are_separate(self):
        admin = self.admin()
        gid = self.guild.id
        self.eco.set_command_cooldown(gid, "банк", 3600)
        await self.invoke("!банк", admin)
        ctx = await self.invoke("!банк создать Тестбанк", admin)
        self.assertIn("Тестбанк", self.shown(ctx))
        self.assertEqual(len(self.eco.d.get("companies", [])), 1)

        self.eco.reset_command_cooldown(gid, "банк")
        self.eco.set_command_cooldown(gid, "банк.создать", 3600)
        ctx = await self.invoke("!банк", admin)
        self.assertIn("Банки", self.shown(ctx))
        ctx = await self.invoke("!банк создать Второй", admin)
        self.assertIn("Второй", self.shown(ctx))
        ctx = await self.invoke("!банк", admin)
        self.assertIn("Банки", self.shown(ctx))
        ctx = await self.invoke("!банк создать Третий", admin)
        self.assertIn("на кулдауне", self.shown(ctx))
        self.assertEqual(len(self.eco.d.get("companies", [])), 2)

    async def test_cb_spaced_amounts_keep_exact_values(self):
        admin = self.admin()
        gid = self.guild.id
        self.eco.d["cfg"]["gov"] = 0.0

        ctx = await self.invoke("!цб казна +1 000", admin)
        self.assertIn("**1 000", self.shown(ctx))
        self.assertEqual(self.eco.d["cfg"]["gov"], 1000.0)

        cash0 = self.eco.d["cfg"]["cb_cash"]
        ctx = await self.invoke("!цб эмиссия наличные +1 000", admin)
        self.assertIn("Выпущено **1 000", self.shown(ctx))
        self.assertEqual(self.eco.d["cfg"]["cb_cash"], cash0 + 1000)

        self.eco.d["cfg"]["gov"] = 30000.0
        self.eco.create_article("Тестовая", admin=admin.id, guild_id=gid)
        ctx = await self.invoke("!цб статья выделить Тестовая 1 500", admin)
        self.assertIn("Тестовая", self.shown(ctx))
        self.assertEqual(self.eco.article("Тестовая")["balance"], 1500.0)
        self.assertEqual(self.eco.d["cfg"]["gov"], 28500.0)

        self.eco.create_article("ремонт", admin=admin.id, guild_id=gid)
        self.eco.allocate_article("ремонт", 10000, admin=admin.id,
                                  guild_id=gid)
        ctx = await self.invoke(
            "!цб статья расход ремонт 1 500 закупка 10 труб", admin)
        self.assertIn("Расход из статьи", self.shown(ctx))
        receipt = self.eco.receipt("1")
        self.assertEqual(receipt["amount"], 1500)
        self.assertEqual(receipt["purpose"], "закупка 10 труб")

        self.eco.create_article("фонд", admin=admin.id, guild_id=gid)
        self.eco.allocate_article("фонд", 5000, admin=admin.id,
                                  guild_id=gid)
        ctx = await self.invoke("!цб статья снять фонд 1 500", admin)
        self.assertIn("1 500", self.shown(ctx))
        self.assertEqual(self.eco.article("фонд")["balance"], 3500.0)

    async def test_numeric_article_names_still_win(self):
        admin = self.admin()
        gid = self.guild.id
        self.eco.d["cfg"]["gov"] = 20000.0
        self.eco.create_article("фонд", admin=admin.id, guild_id=gid)
        self.eco.create_article("фонд 2024", admin=admin.id, guild_id=gid)

        ctx = await self.invoke("!цб статья выделить фонд 2024 1 000", admin)
        self.assertIn("фонд 2024", self.shown(ctx))
        self.assertEqual(self.eco.article("фонд 2024")["balance"], 1000.0)
        self.assertEqual(self.eco.article("фонд")["balance"], 0.0)

        self.eco.allocate_article("фонд 2024", 5000, admin=admin.id,
                                  guild_id=gid)
        ctx = await self.invoke("!цб статья снять фонд 2024", admin)
        self.assertIn("фонд 2024", self.shown(ctx))
        self.assertEqual(self.eco.article("фонд 2024")["balance"], 0.0)

    async def test_shop_price_accepts_spaced_name_and_amount(self):
        admin = self.admin()
        gid = self.guild.id
        item = civic.shop_add(self.eco, gid, "Красная машина", 500)

        ctx = await self.invoke("!магазин цена красная машина 1 000", admin)
        self.assertIn("Цена изменена", self.shown(ctx))
        self.assertIn("1 000", self.shown(ctx))
        self.assertEqual(item["price"], 1000)

        ctx = await self.invoke("!магазин цена 1 750", admin)
        self.assertIn("Цена изменена", self.shown(ctx))
        self.assertEqual(item["price"], 750)

    async def test_shop_add_price_with_space(self):
        admin = self.admin()
        gid = self.guild.id

        ctx = await self.invoke("!магазин добавить 1 000 Красная машина",
                                admin)
        self.assertIn("Цена: **1 000", self.shown(ctx))
        item = civic.shop_item(self.eco, gid, "Красная машина")
        self.assertIsNotNone(item)
        self.assertEqual(item["price"], 1000)

    async def test_exchange_price_with_space(self):
        admin = self.admin()
        key = "1234567890123"
        business.add(self.eco, {
            "key": key, "kind": "банк", "owner": str(admin.id),
            "name": "Тест-банк", "desc": "", "total": 1000, "held": 0,
            "price": 100, "open_price": 100, "capital": 100000,
            "license": "LIC00001", "need": 0, "status": "A",
            "low_since": 0, "div": 0, "div_at": 0, "round": 0,
            "open_session": "",
        })
        self.eco.refresh_companies()

        ctx = await self.invoke(f"!биржа цена {key} =1 000", admin)
        self.assertIn("Стало: 1 000", self.shown(ctx))
        self.assertEqual(business.find(self.eco, key)["price"], 1000)
        ctx = await self.invoke(f"!биржа цена {key} +1 000", admin)
        self.assertIn("Стало: 2 000", self.shown(ctx))
        self.assertEqual(business.find(self.eco, key)["price"], 2000)

    async def test_auction_spaced_amounts(self):
        admin = self.admin()
        gid = self.guild.id
        self.eco.get_account(admin.id)["cash"] = 10000.0
        self.eco.d["cfg"]["gov"] = 0.0

        ctx = await self.invoke("!аукцион лот 1 000 Красная машина", admin)
        self.assertIn("Старт: **1 000", self.shown(ctx))
        lots = civic.auction_lots(self.eco, gid)
        self.assertEqual(len(lots), 1)
        lot = lots[0]
        self.assertEqual((lot["name"], lot["start"]),
                         ("Красная машина", 1000))

        ctx = await self.invoke(f"!аукцион ставка {lot['id']} 1 500", admin)
        self.assertIn("Твоя ставка: **1 500", self.shown(ctx))
        self.assertEqual(lot["top"], 1500)
        self.assertEqual(lot["held"], 1500)


    async def test_exchange_start_validates_days(self):
        admin = self.admin()
        invalid = ("0", "366", "9" * 400, "abc", "-1", "1.5")
        for value in invalid:
            ctx = await self.invoke(f"!биржа старт {value}", admin)
            self.assertIn("от 1 до 365", self.shown(ctx), value)
            self.assertFalse(
                self.eco.d.get("market", {}).get("open_until"), value)

        ctx = await self.invoke("!биржа старт 1", admin)
        self.assertIn("Сессия на **1** дн.", self.shown(ctx))
        self.assertTrue(market.is_open(self.eco))

        ctx = await self.invoke("!биржа старт 365", admin)
        self.assertIn("Сессия на **365** дн.", self.shown(ctx))
        self.assertTrue(market.is_open(self.eco))


if __name__ == "__main__":
    unittest.main()
