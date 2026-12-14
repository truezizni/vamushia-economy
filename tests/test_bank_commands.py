"""Роль клиента банка и список ролей с окладом."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

try:
    import discord
except ModuleNotFoundError:
    discord = None
else:
    import bot
    import business

BANK_KEY = "1000000000001"


def make_role(role_id, name):
    return SimpleNamespace(id=role_id, name=name,
                           mention=f"<@&{role_id}>",
                           is_default=lambda: False)


@unittest.skipIf(discord is None, "Нужен discord.py из requirements.txt")
class BankRoleCommandsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        data = patch.object(bot, "DATA", Path(self.folder.name) / "test.json")
        data.start()
        self.addCleanup(data.stop)
        self.client = bot.commands.Bot(command_prefix="!",
                                       intents=discord.Intents.none())
        self.addAsyncCleanup(self.client.close)
        self.cog = bot.Gov(self.client)
        await self.client.add_cog(self.cog)
        business.add(self.cog.eco, {
            "key": BANK_KEY, "kind": "банк", "owner": "1", "name": "Тестбанк",
            "total": 1000, "held": 600, "price": 100, "open_price": 100,
            "capital": 100000, "license": "BNK12345", "need": 0, "status": "A",
        })

    def make_guild(self, roles=(), owner_id=1):
        mapping = {role.id: role for role in roles}
        guild = SimpleNamespace(
            id=777, owner_id=owner_id, roles=list(roles),
            get_role=mapping.get,
            fetch_role=AsyncMock(side_effect=lambda rid: mapping.get(rid)),
            create_role=AsyncMock(),
            get_member=lambda uid: None,
        )
        return guild

    @staticmethod
    def make_member(uid, guild, roles=None):
        member = Mock(spec=discord.Member, id=uid, guild=guild,
                      roles=list(roles or []),
                      guild_permissions=discord.Permissions.none(),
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
        return member

    async def invoke(self, name, member, guild, args="", key=None,
                     role_mentions=None):
        command = self.client.get_command(name)
        self.assertIsNotNone(command, name)
        kwargs = {}
        if args:
            kwargs["args"] = args
        if key is not None:
            kwargs["key"] = key
        ctx = SimpleNamespace(
            author=member, guild=guild, command=command, prefix="!",
            send=AsyncMock(),
            message=SimpleNamespace(
                id=9001, content=f"!{name} {args}".strip(),
                role_mentions=list(role_mentions or []),
                mentions=[],
            ),
        )
        await self.cog.cog_before_invoke(ctx)
        await command(ctx, **kwargs)
        return ctx

    @staticmethod
    def shown(ctx):
        return ctx.send.await_args.kwargs["embed"]

    async def test_configured_bank_role_granted_and_removed(self):
        role = make_role(333, "Президент")
        guild = self.make_guild([role])
        owner = self.make_member(1, guild)
        member = self.make_member(2, guild)

        denied = self.shown(await self.invoke(
            "банк", member, guild, "роль <@&333>", role_mentions=[role]))
        self.assertIn("Нет доступа", denied.description)
        self.assertEqual(self.cog.eco.setting(guild.id, "банк.роль"), 0)

        configured = self.shown(await self.invoke(
            "банк", owner, guild, "роль <@&333>", role_mentions=[role]))
        self.assertIn(role.mention, configured.description)
        self.assertEqual(self.cog.eco.setting(guild.id, "банк.роль"), role.id)

        opened = self.shown(await self.invoke(
            "счёт открыть", member, guild, key=BANK_KEY))
        self.assertIn(role.mention, opened.description)
        member.add_roles.assert_awaited_once_with(
            role, reason="экономика: банковский счёт привязан")
        self.assertTrue(self.cog.eco.get_account(member.id)["acct"])

        balance = self.shown(await self.invoke("баланс", member, guild))
        fields = {field.name: field.value for field in balance.fields}
        self.assertIn(role.mention, fields["🏦 Банковский счёт"])

        closed = self.shown(await self.invoke("счёт закрыть", member, guild))
        self.assertIn("закрыт", closed.title.casefold())
        member.remove_roles.assert_awaited_once_with(
            role, reason="экономика: банковский счёт закрыт")
        self.assertFalse(self.cog.eco.get_account(member.id)["acct"])

        reset = self.shown(await self.invoke("банк", owner, guild, "роль сброс"))
        self.assertIn("авто", reset.description.casefold())
        self.assertEqual(self.cog.eco.setting(guild.id, "банк.роль"), 0)

    async def test_auto_creates_custom_role_on_bind(self):
        guild = self.make_guild()
        member = self.make_member(2, guild)
        created = make_role(444, "Клиент банка")

        async def create_role(**kwargs):
            guild.roles.append(created)
            guild.get_role = {created.id: created}.get
            return created

        guild.create_role = AsyncMock(side_effect=create_role)

        with patch.object(bot, "BANK_BIND_ROLE", 0):
            opened = self.shown(await self.invoke(
                "счёт открыть", member, guild, key=BANK_KEY))
        guild.create_role.assert_awaited_once()
        self.assertEqual(guild.create_role.await_args.kwargs["name"],
                         bot.BANK_BIND_ROLE_NAME)
        self.assertIn(created.mention, opened.description)
        member.add_roles.assert_awaited_once_with(
            created, reason="экономика: банковский счёт привязан")

        with patch.object(bot, "BANK_BIND_ROLE", 0):
            self.shown(await self.invoke("счёт закрыть", member, guild))
        member.remove_roles.assert_awaited_once_with(
            created, reason="экономика: банковский счёт закрыт")

    async def test_balance_lists_salary_roles(self):
        guild = self.make_guild()
        member = self.make_member(2, guild)
        first = make_role(333, "Президент")
        second = make_role(334, "Министр")
        self.cog.eco.add_work_role(guild.id, first.id, 2500, "2д")
        self.cog.eco.add_work_role(guild.id, second.id, 1800, "1д")
        member.roles.append(first)

        balance = self.shown(await self.invoke("баланс", member, guild))
        fields = {field.name: field.value for field in balance.fields}
        value = fields["💰 Оклады за роли"]
        self.assertIn(first.mention, value)
        self.assertIn("2 500 в.р.", value)
        self.assertIn("доступно", value)
        self.assertIn(second.mention, value)
        self.assertLess(value.index(first.mention), value.index(second.mention))
