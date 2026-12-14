"""Проверка команд без подключения к Discord."""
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


@unittest.skipIf(discord is None, "Нужен discord.py из requirements.txt")
class SalaryCommandsTest(unittest.IsolatedAsyncioTestCase):
    async def test_president_claim_and_balance(self):
        client = bot.commands.Bot(command_prefix="!", intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        with tempfile.TemporaryDirectory() as folder, patch.object(
                bot, "DATA", Path(folder) / "test.json"):
            cog = bot.Gov(client)
            await client.add_cog(cog)
            cog.eco.add_treasury(10000, admin=1)
            role = SimpleNamespace(id=333333333333333333, mention="<@&333333333333333333>",
                                   is_default=lambda: False)
            guild = SimpleNamespace(id=777, owner_id=1, get_role={role.id: role}.get)
            member = Mock(spec=discord.Member, id=2, guild=guild, roles=[role],
                          guild_permissions=discord.Permissions.none(),
                          display_name="Президент", display_avatar=None)

            async def invoke(name, args=""):
                command = client.get_command(name)
                ctx = SimpleNamespace(author=member, guild=guild, command=command,
                                      prefix="!", send=AsyncMock(), message=SimpleNamespace(
                                          content=f"!{name} {args}"))
                await cog.cog_before_invoke(ctx)
                await command(ctx, **({"args": args} if args else {}))
                return ctx.send.await_args.kwargs["embed"]

            setup = f"добавить {role.mention} 2500 2д"
            await invoke("зп", setup)
            self.assertFalse(cog.eco.work_roles(guild.id))
            member.id = guild.owner_id
            await invoke("зп", setup)
            member.id = 2
            listing = await invoke("зп", "список")
            self.assertIn(role.mention, listing.description)
            self.assertIn("2 дн.", listing.description)
            payment = await invoke("зп")
            self.assertIn("+2 500 в.р.", payment.description)
            retry = await invoke("зарплата", "забрать")
            self.assertIn("через", retry.description)
            balance = await invoke("баланс")
            fields = {field.name: field.value for field in balance.fields}
            self.assertIn("2 500 в.р.", fields["💵 Наличные"])
            self.assertIn(role.mention, fields["💰 Последний оклад"])
            self.assertEqual(cog.eco.treasury_balance(), 7500)
            member.id = guild.owner_id
            await invoke("зп", f"удалить {role.mention}")
            self.assertFalse(cog.eco.work_roles(guild.id))
