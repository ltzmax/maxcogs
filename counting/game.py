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
from typing import Any

import discord
from discord.ext import tasks
from red_commons.logging import getLogger

from .messages import pick, render, variants
from .utils import channel_problem, parse_number


log = getLogger("red.maxcogs.counting.game")


class CountingGame:
    def __init__(self, cog) -> None:
        self.cog = cog
        self.bot = cog.bot
        self.settings = cog.settings
        self._locks: dict[int, asyncio.Lock] = {}
        self._last: dict[tuple[int, str], str] = {}
        self._expiry = tasks.loop(minutes=1)(self._release_expired)
        self._expiry.before_loop(self.bot.wait_until_ready)

    def start(self) -> None:
        self._expiry.start()

    def stop(self) -> None:
        self._expiry.cancel()

    def _lock(self, guild_id: int) -> asyncio.Lock:
        return self._locks.setdefault(guild_id, asyncio.Lock())

    async def on_message(self, message: discord.Message) -> None:
        guild = message.guild
        if guild is None or message.author.bot:
            return
        cfg = await self.settings.get(guild)
        if not cfg["enabled"] or message.channel.id != cfg["channel"]:
            return
        if await self.bot.cog_disabled_in_guild(self.cog, guild):
            return
        problem = channel_problem(message.channel, guild.me)
        if problem:
            log.warning("Cannot count in %s (%s): %s", guild.name, guild.id, problem)
            return
        async with self._lock(guild.id):
            await self._process(message, await self.settings.get(guild))

    async def on_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        data = payload.data
        if payload.guild_id is None or "content" not in data:
            return
        author = data.get("author", {})
        if author.get("bot") or not author.get("id"):
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        cfg = await self.settings.get(guild)
        if not cfg["enabled"] or payload.channel_id != cfg["channel"]:
            return
        cached = payload.cached_message
        if cached is not None and cached.content == data["content"]:
            return
        if await self.bot.cog_disabled_in_guild(self.cog, guild):
            return
        channel = guild.get_channel(payload.channel_id)
        if channel is None or channel_problem(channel, guild.me):
            return
        async with self._lock(guild.id):
            cfg = await self.settings.get(guild)
            try:
                await channel.get_partial_message(payload.message_id).delete()
            except discord.HTTPException as e:
                log.warning("Failed to delete edited message %s: %s", payload.message_id, e)
                return
            user_id = int(author["id"])
            if cfg["ruin_mode"] and cfg["count"] > 0:
                member = guild.get_member(user_id) or discord.Object(id=user_id)
                await self._ruin(channel, guild, member, cfg)
            elif cfg["notify_edit"]:
                await self._say(
                    channel,
                    cfg,
                    "edit",
                    delete=cfg["delete_replies"],
                    user=f"<@{user_id}>",
                    next_count=cfg["count"] + 1,
                )

    async def _process(self, message: discord.Message, cfg: dict[str, Any]) -> None:
        guild, author = message.guild, message.author
        minimum = cfg["min_account_age"]
        if minimum and (discord.utils.utcnow() - author.created_at).days < minimum:
            return await self._reject(message, cfg, "account_age", days=minimum)
        if cfg["block_consecutive"] and cfg["last_user_id"] == author.id:
            return await self._reject(message, cfg, "same_user", next_count=cfg["count"] + 1)
        expected = cfg["count"] + 1
        if parse_number(message.content) != expected:
            if cfg["ruin_mode"] and cfg["count"] > 0:
                return await self._ruin(message.channel, guild, author, cfg)
            return await self._reject(
                message, cfg, "wrong", notify=cfg["notify_wrong"], next_count=expected
            )
        await self.settings.set(guild, count=expected, last_user_id=author.id)
        stats = await self.settings.user(author.id)
        await self.settings.set_user(
            author.id,
            count=stats["count"] + 1,
            last_count_timestamp=discord.utils.utcnow().isoformat(),
        )
        await self._celebrate(message, cfg, expected)

    async def _celebrate(self, message: discord.Message, cfg: dict[str, Any], count: int) -> None:
        channel, guild = message.channel, message.guild
        if cfg["reactions"] and channel.permissions_for(guild.me).add_reactions:
            try:
                await message.add_reaction(cfg["reaction_emoji"])
            except discord.HTTPException as e:
                log.warning("Failed to react in %s: %s", channel.id, e)
        goals = cfg["goals"]
        if count in goals:
            await self._say(
                channel,
                cfg,
                "goal",
                delete=cfg["delete_goal_message"],
                ping=True,
                user=message.author.mention,
                goal=count,
            )
            await self.settings.set(guild, goals=[g for g in goals if g != count])
            return
        upcoming = min((g for g in goals if g > count), default=None)
        if cfg["progress"] and upcoming and count % cfg["progress_interval"] == 0:
            await self._say(
                channel,
                cfg,
                "progress",
                delete=cfg["delete_progress_message"],
                remaining=upcoming - count,
                goal=upcoming,
            )

    async def _ruin(
        self,
        channel: discord.abc.Messageable,
        guild: discord.Guild,
        author: discord.Member | discord.Object,
        cfg: dict[str, Any],
    ) -> None:
        old = cfg["count"]
        await self.settings.set(guild, count=0, last_user_id=None)
        if isinstance(author, discord.Member):
            await self._give_ruin_role(guild, author, cfg)
        await self._say(
            channel,
            cfg,
            "ruin",
            delete=cfg["delete_replies"],
            ping=True,
            user=f"<@{author.id}>",
            count=old,
        )

    async def _reject(
        self,
        message: discord.Message,
        cfg: dict[str, Any],
        kind: str,
        *,
        notify: bool = True,
        **values: Any,
    ) -> None:
        try:
            await message.delete()
        except discord.HTTPException as e:
            log.warning("Failed to delete message %s: %s", message.id, e)
        if notify:
            await self._say(
                message.channel,
                cfg,
                kind,
                delete=cfg["delete_replies"],
                user=message.author.mention,
                **values,
            )

    async def _say(
        self,
        channel: discord.abc.Messageable,
        cfg: dict[str, Any],
        kind: str,
        *,
        delete: bool = False,
        ping: bool = False,
        **values: Any,
    ) -> None:
        key = (channel.guild.id, kind)
        text = pick(variants(cfg, kind), self._last.get(key))
        self._last[key] = text
        try:
            await channel.send(
                render(text, **values),
                delete_after=cfg["reply_lifetime"] if delete else None,
                silent=cfg["silent"],
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=ping),
            )
        except discord.HTTPException as e:
            log.warning("Failed to send %s message in %s: %s", kind, channel.id, e)

    async def _give_ruin_role(
        self, guild: discord.Guild, member: discord.Member, cfg: dict[str, Any]
    ) -> None:
        role = guild.get_role(cfg["ruin_role_id"]) if cfg["ruin_role_id"] else None
        if role is None:
            return
        if not guild.me.guild_permissions.manage_roles or role >= guild.me.top_role:
            log.warning("Cannot assign ruin role %s in %s (%s)", role.id, guild.name, guild.id)
            return
        if any(r.id in cfg["ruin_exempt_roles"] for r in member.roles):
            return
        try:
            await member.add_roles(role, reason="Ruined the count")
        except discord.HTTPException as e:
            log.warning("Failed to assign ruin role in %s: %s", guild.id, e)
            return
        pending = dict(cfg["temp_roles"])
        duration = cfg["ruin_role_duration"]
        if duration:
            pending[str(member.id)] = {"role_id": role.id, "expiry": time.time() + duration}
        else:
            pending.pop(str(member.id), None)
        if pending != cfg["temp_roles"]:
            await self.settings.set(guild, temp_roles=pending)

    async def release_roles(
        self, guild: discord.Guild, cfg: dict[str, Any], *, force: bool = False
    ) -> None:
        now = time.time()
        remaining = {}
        for user_id, entry in cfg["temp_roles"].items():
            if (force or entry["expiry"] <= now) and await self._take_role(
                guild, int(user_id), entry["role_id"]
            ):
                continue
            remaining[user_id] = entry
        if remaining != cfg["temp_roles"]:
            await self.settings.set(guild, temp_roles=remaining)

    async def _take_role(self, guild: discord.Guild, user_id: int, role_id: int) -> bool:
        member, role = guild.get_member(user_id), guild.get_role(role_id)
        if member is None or role is None or role not in member.roles:
            return True
        try:
            await member.remove_roles(role, reason="Temporary ruin role expired")
        except discord.Forbidden:
            log.warning("Missing permissions to remove role %s in %s", role_id, guild.id)
        except discord.HTTPException as e:
            log.warning("Failed to remove role %s in %s: %s", role_id, guild.id, e)
            return False
        return True

    async def _release_expired(self) -> None:
        try:
            for guild_id, cfg in self.settings.cached_guilds():
                guild = self.bot.get_guild(guild_id)
                if guild is not None and cfg["temp_roles"]:
                    await self.release_roles(guild, cfg)
        except Exception:
            log.exception("Failed to release expired ruin roles")
