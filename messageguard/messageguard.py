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
from asyncio import Lock
from typing import Any, Final

import discord
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.bot import Red

from .commands.forward import ForwardCommands
from .commands.restrict import RestrictCommands
from .commands.spoiler import SpoilerCommands
from .container import FD_WARN_MESSAGE, NS_DEFAULT_WARNING, RP_DEFAULT_MSG, RP_DEFAULT_TITLE
from .utils import (
    MODERATED_TYPES,
    can_moderate,
    has_allowed_role,
    has_attachment_or_link,
    has_spoiler,
    is_forwarded_message,
    log_missing_permissions,
    send_forward_warning,
    send_log,
    send_restrict_warning,
    send_spoiler_warning,
)


log = getLogger("red.maxcogs.messageguard")

SET_KEYS: Final[frozenset[str]] = frozenset({"fd_allowed_channels", "fd_allowed_roles"})


class MessageGuard(ForwardCommands, SpoilerCommands, RestrictCommands, commands.Cog):
    """
    A unified message moderation cog combining:
    - ForwardDeleter: deletes forwarded messages
    - NoSpoiler: deletes messages with spoiler tags or attachments
    - RestrictPosts: restricts channels to attachments and links only
    """

    __version__: Final[str] = "1.3.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/MessageGuard.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self._lock = Lock()
        self.config = Config.get_conf(self, identifier=88842069785424440, force_registration=True)
        default_guild_forward = {
            "fd_enabled": False,
            "fd_allowed_channels": [],
            "fd_allowed_roles": [],
            "fd_warn_enabled": False,
            "fd_warn_message": FD_WARN_MESSAGE,
            "fd_log_enabled": False,
            "fd_log_channel": None,
        }
        default_guild_spoiler = {
            "ns_enabled": False,
            "ns_spoiler_warn": False,
            "ns_spoiler_warn_message": NS_DEFAULT_WARNING,
            "ns_timeout": 10,
            "ns_use_embed": False,
            "ns_log_enabled": False,
            "ns_log_channel": None,
        }
        default_guild_restrict = {
            "rp_channel_ids": [],
            "rp_warning_message": RP_DEFAULT_MSG,
            "rp_default_title": RP_DEFAULT_TITLE,
            "rp_send_in_channel": False,
            "rp_delete_after": 10,
            "rp_toggle_embed": False,
            "rp_mentionable": False,
            "rp_autothread": False,
            "rp_log_enabled": False,
            "rp_log_channel": None,
        }
        self.config.register_guild(
            **default_guild_forward,
            **default_guild_spoiler,
            **default_guild_restrict,
        )
        self._cache: dict[int, dict[str, Any]] = {}

    async def cog_load(self) -> None:
        await self._initialize_cache()

    @staticmethod
    def _prepare(cfg: dict[str, Any]) -> dict[str, Any]:
        prepared = dict(cfg)
        for key in SET_KEYS:
            prepared[key] = set(cfg.get(key, []))
        prepared["rp_channel_ids"] = list(cfg.get("rp_channel_ids", []))
        return prepared

    async def _initialize_cache(self) -> None:
        all_guilds = await self.config.all_guilds()
        async with self._lock:
            self._cache = {guild_id: self._prepare(cfg) for guild_id, cfg in all_guilds.items()}
        log.info("MessageGuard cache initialised for %d guilds.", len(self._cache))

    def _get_cache(self, guild_id: int) -> dict[str, Any]:
        return self._cache.get(guild_id, {})

    async def _update_cache(self, guild: discord.Guild, key: str, value: Any) -> None:
        async with self._lock:
            await self.config.guild(guild).set_raw(key, value=value)
            cached = self._cache.get(guild.id)
            if cached is None:
                self._cache[guild.id] = self._prepare(await self.config.guild(guild).all())
            else:
                cached[key] = set(value) if key in SET_KEYS else value

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        pre = super().format_help_for_context(ctx)
        return f"{pre}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        return

    @staticmethod
    def _is_relevant(cfg: dict[str, Any], channel_id: int, edited: bool) -> bool:
        return bool(
            (cfg.get("fd_enabled") and not edited)
            or cfg.get("ns_enabled")
            or channel_id in cfg.get("rp_channel_ids", ())
        )

    def _find_violation(
        self, message: discord.Message, cfg: dict[str, Any], edited: bool
    ) -> str | None:
        channel = message.channel
        if cfg.get("fd_enabled") and not edited and is_forwarded_message(message):
            allowed = cfg.get("fd_allowed_channels", set())
            parent_id = getattr(channel, "parent_id", None)
            if (
                channel.id not in allowed
                and parent_id not in allowed
                and not has_allowed_role(message.author, cfg.get("fd_allowed_roles", set()))
            ):
                return "ForwardDeleter"
        if cfg.get("ns_enabled") and has_spoiler(message):
            return "NoSpoiler"
        if (
            channel.id in cfg.get("rp_channel_ids", ())
            and not isinstance(channel, discord.Thread)
            and not has_attachment_or_link(message)
        ):
            return "RestrictPosts"
        return None

    async def _moderate(
        self, message: discord.Message, cfg: dict[str, Any], *, edited: bool = False
    ) -> None:
        channel, guild = message.channel, message.guild
        if message.type not in MODERATED_TYPES:
            return
        feature = self._find_violation(message, cfg, edited)
        autothread = (
            feature is None
            and not edited
            and cfg.get("rp_autothread")
            and channel.id in cfg.get("rp_channel_ids", ())
            and not isinstance(channel, discord.Thread)
        )
        if feature is None and not autothread:
            return
        if await self.bot.cog_disabled_in_guild(self, guild):
            return
        if await self.bot.is_automod_immune(message.author):
            return
        if feature is None:
            return await self._maybe_create_thread(message)
        if not can_moderate(channel, guild.me):
            return log_missing_permissions(channel, guild, feature)
        try:
            await message.delete()
        except discord.NotFound:
            return
        except discord.HTTPException as e:
            log.error(
                "[%s] Failed to delete message %s in %s (%s): %s",
                feature,
                message.id,
                channel,
                guild.id,
                e,
            )
            return
        await self._notify(message, cfg, feature)

    async def _notify(self, message: discord.Message, cfg: dict[str, Any], feature: str) -> None:
        channel = message.channel
        if feature == "ForwardDeleter":
            if cfg.get("fd_warn_enabled"):
                await send_forward_warning(message, cfg.get("fd_warn_message", FD_WARN_MESSAGE))
            log_channel = cfg.get("fd_log_channel") if cfg.get("fd_log_enabled") else None
        elif feature == "NoSpoiler":
            if cfg.get("ns_spoiler_warn"):
                await send_spoiler_warning(
                    message,
                    cfg.get("ns_spoiler_warn_message", NS_DEFAULT_WARNING),
                    cfg.get("ns_timeout", 10),
                    cfg.get("ns_use_embed", False),
                    await self.bot.get_embed_color(channel),
                )
            log_channel = cfg.get("ns_log_channel") if cfg.get("ns_log_enabled") else None
        else:
            if cfg.get("rp_send_in_channel"):
                await send_restrict_warning(
                    message,
                    cfg.get("rp_warning_message", RP_DEFAULT_MSG),
                    cfg.get("rp_default_title", RP_DEFAULT_TITLE),
                    cfg.get("rp_delete_after", 10),
                    cfg.get("rp_toggle_embed", False),
                    cfg.get("rp_mentionable", False),
                )
            log_channel = cfg.get("rp_log_channel") if cfg.get("rp_log_enabled") else None
        if log_channel:
            await send_log(message, feature, await self.bot.get_embed_color(channel), log_channel)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        cfg = self._cache.get(message.guild.id)
        if not cfg or not self._is_relevant(cfg, message.channel.id, False):
            return
        if not isinstance(message.channel, (discord.TextChannel, discord.Thread)):
            return
        await self._moderate(message, cfg)

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        if not payload.guild_id or "content" not in payload.data:
            return
        cfg = self._cache.get(payload.guild_id)
        if not cfg or not self._is_relevant(cfg, payload.channel_id, True):
            return
        message = payload.message
        if message.author.bot or not isinstance(
            message.channel, (discord.TextChannel, discord.Thread)
        ):
            return
        member = message.guild.get_member(message.author.id)
        if member is None:
            return
        message.author = member
        await self._moderate(message, cfg, edited=True)

    async def _maybe_create_thread(self, message: discord.Message) -> None:
        if not message.channel.permissions_for(message.guild.me).create_public_threads:
            log_missing_permissions(message.channel, message.guild, "RestrictPosts")
            return
        try:
            await asyncio.sleep(1)
            name = f"Discussion for {message.author.display_name}'s post"
            await message.create_thread(
                name=name[:100],
                auto_archive_duration=1440,
                reason="Auto-thread for valid message",
            )
        except discord.NotFound:
            return
        except discord.HTTPException as e:
            if e.code == 160004:
                return
            if e.code == 40058:
                log.error(
                    "[RestrictPosts] Max threads reached in %s (%s)",
                    message.channel,
                    message.guild.id,
                )
            else:
                log.error(
                    "[RestrictPosts] Failed to create thread for %s: %s",
                    message.id,
                    e,
                    exc_info=True,
                )
