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

import asyncio
import time
from typing import Any, Final

import discord
from dcv2nav import LayoutViewPaginator
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.bot import Red

from .view import (
    MAX_ACHIEVEMENTS,
    PAGE_SIZE,
    AchievementPanel,
    build_announce_view,
    build_list_pages,
    sort_achievements,
)


log = getLogger("red.maxcogs.achievements")

DEFAULT_GUILD: Final[dict[str, Any]] = {
    "achievements": [],
    "next_id": 1,
    "earned": {},
    "announce": True,
    "announce_channel": None,
}


class Achievements(commands.Cog):
    """Server achievements that members earn by reaching levels in LevelUp."""

    __version__: Final[str] = "1.0.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/Achievements.md"

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=7249118362, force_registration=True)
        self.config.register_guild(**DEFAULT_GUILD)
        self.locks: dict[int, asyncio.Lock] = {}

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        pre_processed = super().format_help_for_context(ctx)
        return f"{pre_processed}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        for guild_id in await self.config.all_guilds():
            async with self.config.guild_from_id(guild_id).earned() as earned:
                earned.pop(str(user_id), None)

    def get_lock(self, guild_id: int) -> asyncio.Lock:
        return self.locks.setdefault(guild_id, asyncio.Lock())

    def get_levelup(self):
        cog = self.bot.get_cog("LevelUp")
        if cog is None:
            raise LookupError("LevelUp is not loaded")
        return cog

    @staticmethod
    def effective_level(conf, profile) -> int:
        level = int(profile.level)
        if profile.prestige and conf.prestigelevel:
            level = max(level, int(conf.prestigelevel))
        return level

    async def member_level(self, member: discord.Member, floor: int = 0) -> int:
        cog = self.get_levelup()
        try:
            conf = cog.db.configs.get(member.guild.id)
            if conf is None:
                return floor
            profile = conf.users.get(member.id)
            level = self.effective_level(conf, profile) if profile else 0
        except AttributeError:
            level = await cog.get_level(member)
        return max(level, floor)

    async def sync_member(self, member: discord.Member, floor: int = 0) -> list[dict[str, Any]]:
        achievements = await self.config.guild(member.guild).achievements()
        if not achievements:
            return []
        level = await self.member_level(member, floor)
        now = int(time.time())
        async with (
            self.get_lock(member.guild.id),
            self.config.guild(member.guild).earned() as earned,
        ):
            mine = earned.get(str(member.id), {})
            new = [a for a in achievements if level >= a["level"] and str(a["id"]) not in mine]
            if new:
                earned.setdefault(str(member.id), {}).update({str(a["id"]): now for a in new})
        return new

    async def backfill(self, guild: discord.Guild) -> int:
        cog = self.get_levelup()
        achievements = await self.config.guild(guild).achievements()
        if not achievements:
            return 0
        conf = cog.db.configs.get(guild.id)
        if conf is None:
            return 0
        levels = {uid: self.effective_level(conf, p) for uid, p in list(conf.users.items())}
        now = int(time.time())
        changed = 0
        async with self.get_lock(guild.id), self.config.guild(guild).earned() as earned:
            for index, (uid, level) in enumerate(levels.items()):
                if index % 1000 == 999:
                    await asyncio.sleep(0)
                if level <= 0:
                    continue
                member = guild.get_member(uid)
                if member is None or member.bot:
                    continue
                mine = earned.get(str(uid), {})
                new = {
                    str(a["id"]): now
                    for a in achievements
                    if level >= a["level"] and str(a["id"]) not in mine
                }
                if new:
                    earned.setdefault(str(uid), {}).update(new)
                    changed += 1
        return changed

    async def apply_draft(
        self, guild: discord.Guild, draft: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        async with self.get_lock(guild.id):
            group = self.config.guild(guild)
            next_id = await group.next_id()
            saved = []
            for item in draft[:MAX_ACHIEVEMENTS]:
                ach_id = item.get("id")
                if ach_id is None:
                    ach_id = next_id
                    next_id += 1
                saved.append(
                    {
                        "id": ach_id,
                        "level": item["level"],
                        "text": item["text"],
                        "emoji": item.get("emoji") or "",
                    }
                )
            saved = sort_achievements(saved)
            keep = {str(a["id"]) for a in saved}
            await group.achievements.set(saved)
            await group.next_id.set(next_id)
            async with group.earned() as earned:
                for uid in list(earned):
                    earned[uid] = {k: v for k, v in earned[uid].items() if k in keep}
                    if not earned[uid]:
                        del earned[uid]
        return saved

    async def announce(
        self,
        guild: discord.Guild,
        member: discord.Member,
        new: list[dict[str, Any]],
        channel: discord.abc.GuildChannel | None,
    ) -> None:
        settings = await self.config.guild(guild).all()
        if not settings["announce"]:
            return
        target = (
            guild.get_channel(settings["announce_channel"])
            if settings["announce_channel"]
            else None
        )
        target = target or channel
        if target is None or not hasattr(target, "send"):
            return
        perms = target.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages):
            return
        try:
            await target.send(
                view=build_announce_view(member, new),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            log.debug("Could not announce achievements in %s.", target.id)

    @commands.Cog.listener()
    async def on_member_levelup(
        self,
        guild: discord.Guild,
        member: discord.Member,
        message: discord.Message | None,
        channel: discord.abc.GuildChannel | None,
        new_level: int,
    ) -> None:
        if member.bot:
            return
        try:
            new = await self.sync_member(member, floor=new_level)
            if new:
                await self.announce(guild, member, new, channel)
        except Exception:
            log.exception("Could not process achievements for %s in %s.", member.id, guild.id)

    @commands.guild_only()
    @commands.hybrid_command(name="achievements", aliases=["achievement"])
    @commands.bot_has_permissions(send_messages=True)
    async def achievements(self, ctx: commands.Context, member: discord.Member | None = None):
        """
        Show the achievements of a member or yourself.

        **Example:**
        - `[p]achievements` - Show your achievements.
        - `[p]achievements @smiley` - Show the achievements of smeily.

        **Arguments:**
        - `[member]` - The member to look at.
        """
        member = member or ctx.author
        achievements = await self.config.guild(ctx.guild).achievements()
        if not achievements:
            return await ctx.send("This server has no achievements yet.")
        try:
            await self.sync_member(member)
        except LookupError:
            return await ctx.send(
                "The LevelUp cog isn't loaded, so achievements can't be checked."
            )
        earned = (await self.config.guild(ctx.guild).earned()).get(str(member.id), {})
        pages = build_list_pages(member, achievements, earned)
        none = discord.AllowedMentions.none()
        if len(achievements) <= PAGE_SIZE:
            view = discord.ui.LayoutView(timeout=None)
            view.add_item(discord.ui.Container(*pages[0], accent_color=await ctx.embed_color()))
            return await ctx.send(view=view, allowed_mentions=none)
        view = LayoutViewPaginator(pages, ctx, timeout=180)
        view.message = await ctx.send(view=view, allowed_mentions=none)

    @commands.guild_only()
    @commands.group(name="achievementset", aliases=["achset"], invoke_without_command=True)
    @commands.admin_or_permissions(manage_guild=True)
    @commands.bot_has_permissions(send_messages=True)
    async def achievementset(self, ctx: commands.Context):
        """
        Manage the achievements of this server.

        Opens a panel where you add achievements with a level and a text,
        remove them by number, and save the changes.
        """
        saved = await self.config.guild(ctx.guild).achievements()
        panel = AchievementPanel(self, ctx, saved, await ctx.embed_color())
        panel.message = await ctx.send(view=panel, allowed_mentions=discord.AllowedMentions.none())

    @achievementset.command(name="sync")
    async def achievementset_sync(self, ctx: commands.Context):
        """Check every member's LevelUp level and give out achievements they already qualify for."""
        async with ctx.typing():
            try:
                changed = await self.backfill(ctx.guild)
            except LookupError:
                return await ctx.send("The LevelUp cog isn't loaded.")
        await ctx.send(f"Done. {changed} member(s) received achievements.")

    @achievementset.command(name="announce")
    async def achievementset_announce(self, ctx: commands.Context, state: bool | None = None):
        """
        Turn the announcement of newly earned achievements on or off.

        Achievements given out by saving or syncing are never announced.
        """
        group = self.config.guild(ctx.guild).announce
        if state is None:
            state = not await group()
        await group.set(state)
        await ctx.send(f"Announcements are now {'on' if state else 'off'}.")

    @achievementset.command(name="channel")
    async def achievementset_channel(
        self, ctx: commands.Context, channel: discord.TextChannel | None = None
    ):
        """
        Set the channel for announcements.

        Leave it out to announce in the channel of the level up instead.
        """
        await self.config.guild(ctx.guild).announce_channel.set(channel.id if channel else None)
        if channel:
            await ctx.send(f"Announcements will be sent in {channel.mention}.")
        else:
            await ctx.send("Announcements will be sent where the level up happened.")
