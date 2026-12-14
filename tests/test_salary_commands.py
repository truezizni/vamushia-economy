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
                                      prefix="!", send=AsyncMock(),
                                      message=SimpleNamespace(
                                          id=9001, content=f"!{name} {args}"))
                await cog.cog_before_invoke(ctx)
                await command(ctx, **({"args": args} if args else {}))
                return ctx

            def shown(ctx):
                return ctx.send.await_args.kwargs["embed"]

            setup = f"добавить {role.mention} 2500 2д"
            await invoke("зп", setup)
            self.assertFalse(cog.eco.work_roles(guild.id))
            member.id = guild.owner_id
            await invoke("зп", setup)
            member.id = 2
            listing = shown(await invoke("зп", "список"))
            self.assertIn(role.mention, listing.description)
            self.assertIn("2 дн.", listing.description)
            paid = await invoke("зп")
            payment = shown(paid)
            self.assertIn("+2 500 в.р.", payment.description)
            self.assertIn(f"v{bot.BOT_VERSION}", payment.footer.text)
            self.assertEqual(paid.send.await_args.kwargs["nonce"], "zp:9001")
            retry = shown(await invoke("зарплата", "забрать"))
            self.assertIn("через", retry.description)
            balance_ctx = await invoke("баланс")
            balance = shown(balance_ctx)
            fields = {field.name: field.value for field in balance.fields}
            self.assertIn("2 500 в.р.", fields["💵 Наличные"])
            self.assertIn(role.mention, fields["💰 Последний оклад"])
            self.assertIn(role.mention, fields["💰 Оклады за роли"])
            self.assertIn("2 500 в.р.", fields["💰 Оклады за роли"])
            self.assertIn(f"v{bot.BOT_VERSION}", balance.footer.text)
            self.assertEqual(balance_ctx.send.await_args.kwargs["nonce"], "bal:9001")
            version = shown(await invoke("версия"))
            self.assertIn(f"v{bot.BOT_VERSION}", version.description)
            self.assertIn(bot.INSTANCE_ID, version.description)
            self.assertIn(str(Path(folder) / "test.json"), version.description)
            self.assertEqual(cog.eco.treasury_balance(), 7500)
            member.id = guild.owner_id
            await invoke("зп", f"удалить {role.mention}")
            self.assertFalse(cog.eco.work_roles(guild.id))

    async def test_stale_balance_cleanup(self):
        cog = bot.Gov(SimpleNamespace(user=SimpleNamespace(id=555)))
        old = discord.Embed(title="ПРЕЗИДЕНТ",
                            description="💰 **Финансовый профиль**\nстарое")
        old.set_footer(text="Государственная банковская система")
        new = discord.Embed(title="ПРЕЗИДЕНТ",
                            description="💰 **Финансовый профиль**\nновое")
        new.set_footer(text=f"Государственная банковская система · v{bot.BOT_VERSION}")

        def message(mid, author_id, embed):
            msg = SimpleNamespace(id=mid, author=SimpleNamespace(id=author_id),
                                  embeds=[embed], deleted=False)
            async def delete():
                msg.deleted = True
            msg.delete = AsyncMock(side_effect=delete)
            return msg

        other, current, stale = (message(100, 999, new),
                                 message(101, 555, new),
                                 message(102, 555, old))
        own = message(103, 555, old)

        class Channel:
            def history(self, **kwargs):
                async def gen():
                    for item in (other, current, stale, own):
                        if not item.deleted:
                            yield item
                return gen()

        ctx = SimpleNamespace(author=SimpleNamespace(display_name="Президент", name="pres"),
                              channel=Channel(), guild=SimpleNamespace(id=1),
                              message=SimpleNamespace(id=50))
        with patch("bot.asyncio.sleep", new=AsyncMock()):
            await cog._cleanup_stale_balance(ctx, own)
        other.delete.assert_not_awaited()
        current.delete.assert_not_awaited()
        stale.delete.assert_awaited_once()
        own.delete.assert_not_awaited()

    async def test_command_nonce_is_stable_and_short(self):
        ctx = SimpleNamespace(message=SimpleNamespace(id=123456789012345678))
        self.assertEqual(bot.command_nonce(ctx, "bal"), "bal:123456789012345678")
        self.assertLessEqual(len(bot.command_nonce(ctx, "work")), 25)
        self.assertIsNone(bot.command_nonce(SimpleNamespace(message=SimpleNamespace()), "bal"))

    def test_instance_lock_waits_for_release(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json.lock"
            first = bot.InstanceLock(path)
            self.assertTrue(first.acquire(wait=False))
            second = bot.InstanceLock(path)
            self.assertFalse(second.acquire(wait=False))
            first.release()
            self.assertTrue(second.acquire(wait=False))
            second.release()
