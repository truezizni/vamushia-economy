#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Discord-бот экономики Вамушии."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import discord
from discord.ext import commands

from economy import Economy

DATA = Path(os.getenv("GOV_DATA", "data/gov_data.json"))


def to_embed(r: dict) -> discord.Embed:
    e = discord.Embed(title=r["title"], description=r["description"], color=int(r["color"], 16))
    if r["footer"]:
        e.set_footer(text=r["footer"])
    return e


class GovView(discord.ui.View):
    def __init__(self, eco: Economy, resp: dict):
        super().__init__(timeout=600)
        for style, cid, label in resp["buttons"]:
            b = discord.ui.Button(
                label=label,
                custom_id=cid,
                style=discord.ButtonStyle.primary if style == "PRIMARY" else discord.ButtonStyle.secondary,
            )
            b.callback = self._click(eco, cid)
            self.add_item(b)

    def _click(self, eco: Economy, cid: str):
        async def callback(inter: discord.Interaction):
            r = eco.handle(component_id=cid)
            await inter.response.edit_message(embed=to_embed(r), view=GovView(eco, r))
        return callback


class Gov(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.eco = Economy(DATA)

    @commands.command(name="цб")
    async def cb(self, ctx: commands.Context, *, args: str = ""):
        r = self.eco.handle("!цб " + args)
        view = GovView(self.eco, r) if r["buttons"] else None
        await ctx.send(embed=to_embed(r), view=view)


async def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Не задан DISCORD_TOKEN")
    intents = discord.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

    @bot.event
    async def on_ready():
        print(f"Вошёл как {bot.user}")

    await bot.add_cog(Gov(bot))
    await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
