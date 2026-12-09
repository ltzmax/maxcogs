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

from datetime import datetime

import discord
from redbot.core import commands
from redbot.core.utils.chat_formatting import escape, humanize_number
from redbot.core.utils.views import ConfirmView, SimpleMenu

from ..utils import shorten


PER_PAGE = 15
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


class UserCommands(commands.Cog):
    @commands.hybrid_group(name="counting")
    @commands.guild_only()
    async def counting(self, ctx: commands.Context) -> None:
        """Commands for the counting game."""

    @counting.command(name="stats")
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def counting_stats(
        self, ctx: commands.Context, user: discord.Member | None = None
    ) -> None:
        """Show counting stats for a user."""
        user = user or ctx.author
        if user.bot:
            return await ctx.send("Bots cannot count.")
        data = await self.settings.user(user.id)
        if not data["count"]:
            return await ctx.send(f"{user.display_name} has not counted yet.")
        ranking = self.settings.ranking(ctx.guild)
        rank = next((i for i, (member, _) in enumerate(ranking, 1) if member.id == user.id), None)
        last = data["last_count_timestamp"]
        lines = [
            f"**{escape(user.display_name, formatting=True)}**",
            f"Total counts: **{humanize_number(data['count'])}**",
        ]
        if rank:
            lines.append(f"Server rank: **#{rank}**")
        if last:
            lines.append(
                f"Last counted: {discord.utils.format_dt(datetime.fromisoformat(last), 'R')}"
            )
        await ctx.send("\n".join(lines))

    @counting.command(name="leaderboard", aliases=["lb"])
    @commands.cooldown(1, 10, commands.BucketType.guild)
    @commands.bot_has_permissions(embed_links=True)
    async def counting_leaderboard(self, ctx: commands.Context) -> None:
        """Show the counting leaderboard for this server."""
        ranking = self.settings.ranking(ctx.guild)
        if not ranking:
            return await ctx.send("No one has counted yet in this server.")
        pages = -(-len(ranking) // PER_PAGE)
        footer = f"Counters: {len(ranking)}"
        own = next(
            (i for i, (member, _) in enumerate(ranking, 1) if member.id == ctx.author.id), 0
        )
        if own > PER_PAGE:
            footer += f" · Your rank: #{own}"
        colour = await ctx.embed_color()
        embeds = []
        for page in range(pages):
            start = page * PER_PAGE
            lines = [
                f"{MEDALS.get(rank, f'`{rank:>2}.`')} "
                f"**{escape(shorten(member.display_name, 24), formatting=True)}** "
                f"· {humanize_number(count)}"
                for rank, (member, count) in enumerate(
                    ranking[start : start + PER_PAGE], start + 1
                )
            ]
            embed = discord.Embed(
                title="🏆 Counting Leaderboard", description="\n".join(lines), colour=colour
            )
            embed.set_footer(text=f"Page {page + 1}/{pages} · {footer}")
            embeds.append(embed)
        await SimpleMenu(pages=embeds, disable_after_timeout=True, timeout=120).start(ctx)

    @counting.command(name="reset", with_app_command=False)
    async def counting_reset(self, ctx: commands.Context) -> None:
        """
        Reset the count back to 0.

        Only the server owner, administrators and the reset roles can use this.
        """
        cfg = await self.settings.get(ctx.guild)
        author = ctx.author
        allowed = (
            author == ctx.guild.owner
            or author.guild_permissions.administrator
            or any(role.id in cfg["reset_roles"] for role in author.roles)
            or await ctx.bot.is_owner(author)
        )
        if not allowed:
            return await ctx.send("You do not have permission to reset the count.")
        view = ConfirmView(author, disable_buttons=True)
        view.message = await ctx.send("Are you sure you want to reset the count?", view=view)
        await view.wait()
        if not view.result:
            return await ctx.send("Reset cancelled.")
        await self.settings.set(ctx.guild, count=0, last_user_id=None)
        await ctx.send("The count has been reset to 0.")

    @counting.command(name="resetme", with_app_command=False)
    @commands.cooldown(1, 460, commands.BucketType.user)
    async def counting_resetme(self, ctx: commands.Context) -> None:
        """
        Reset your own counting stats.

        This cannot be undone.
        """
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            "Are you sure you want to reset your counting stats? This cannot be undone.",
            view=view,
        )
        await view.wait()
        if not view.result:
            return await ctx.send("Reset cancelled.")
        await self.settings.reset_user(ctx.author.id)
        await ctx.send("Your stats have been reset.")
