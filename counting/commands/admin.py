"""
MIT License

Copyright (c) 2022-present ltzmax

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import discord
from redbot.core import commands
from redbot.core.utils.views import ConfirmView

from ..utils import channel_problem
from ..views.panel import SettingsPanel


class AdminCommands(commands.Cog):
    @commands.group(name="countingset")
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def countingset(self, ctx: commands.Context) -> None:
        """Configure the counting game."""

    @countingset.command(name="panel", aliases=["settings", "toggle"])
    async def countingset_panel(self, ctx: commands.Context) -> None:
        """Open the settings panel."""
        await SettingsPanel(self, ctx).start()

    @countingset.command(name="channel")
    async def countingset_channel(
        self, ctx: commands.Context, channel: discord.TextChannel | None = None
    ) -> None:
        """Set or clear the counting channel."""
        if channel is None:
            await self.settings.set(ctx.guild, channel=None)
            return await ctx.send("Counting channel cleared.")
        problem = channel_problem(channel, ctx.guild.me)
        if problem:
            return await ctx.send(problem)
        await self.settings.set(ctx.guild, channel=channel.id)
        message = f"Counting channel set to {channel.mention}."
        if not (await self.settings.get(ctx.guild))["enabled"]:
            message += f"\nTurn counting on with `{ctx.clean_prefix}countingset panel`."
        await ctx.send(message)

    @countingset.command(name="reset")
    async def countingset_reset(self, ctx: commands.Context) -> None:
        """Reset all counting settings back to default."""
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            "Are you sure you want to reset all counting settings?", view=view
        )
        await view.wait()
        if not view.result:
            return await ctx.send("Reset cancelled.")
        await self.game.release_roles(ctx.guild, await self.settings.get(ctx.guild), force=True)
        await self.settings.reset(ctx.guild)
        await ctx.send("All counting settings have been reset.")
