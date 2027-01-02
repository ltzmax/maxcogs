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
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import discord
from redbot.core import Config


DEFAULT_TITLE = "Giveaway"
DEFAULT_EMOJI = "🎉"
KEEP_SECONDS = 30 * 24 * 60 * 60

GUILD_DEFAULTS: dict[str, Any] = {
    "title": DEFAULT_TITLE,
    "emoji": DEFAULT_EMOJI,
    "channel": None,
    "image": None,
    "ping_role": None,
    "required_roles": [],
    "blocked_roles": [],
    "dm_winners": True,
    "level": 0,
}


@dataclass
class Giveaway:
    guild_id: int
    channel_id: int
    message_id: int
    host_id: int
    prize: str
    title: str
    emoji: str
    winners: int
    ends_at: int
    image: str | None = None
    ping_role: int | None = None
    required_roles: list[int] = field(default_factory=list)
    entries: list[int] = field(default_factory=list)
    ended: bool = False
    won: list[int] = field(default_factory=list)
    drawn: list[int] = field(default_factory=list)
    level: int = 0

    @property
    def url(self) -> str:
        return f"https://discord.com/channels/{self.guild_id}/{self.channel_id}/{self.message_id}"

    def allows(self, member: discord.Member) -> bool:
        roles = [role_id for role_id in self.required_roles if member.guild.get_role(role_id)]
        return not roles or any(member.get_role(role_id) for role_id in roles)

    @property
    def due(self) -> bool:
        return time.time() >= self.ends_at


class Storage:
    def __init__(self, config: Config, folder: Path) -> None:
        self.config = config
        self.folder = folder
        self.giveaways: dict[int, Giveaway] = {}
        self.unsaved: set[int] = set()
        self.lock = asyncio.Lock()

    async def load(self) -> None:
        for guild_id, data in (await self.config.all_guilds()).items():
            if "required_role" in data:
                group = self.config.guild_from_id(guild_id)
                if data["required_role"] and not data["required_roles"]:
                    await group.required_roles.set([data["required_role"]])
                await group.clear_raw("required_role")
            if "level_source" in data:
                group = self.config.guild_from_id(guild_id)
                if data["level_source"] != "levelup":
                    await group.level.clear()
                await group.clear_raw("level_source")
        for message_id, data in (await self.config.custom("GIVEAWAY").all()).items():
            old = data.pop("required_role", None)
            data.setdefault("required_roles", [old] if old else [])
            if data.pop("level_source", "levelup") != "levelup":
                data["level"] = 0
            self.giveaways[int(message_id)] = Giveaway(**data)

    def active(self, guild_id: int | None = None) -> list[Giveaway]:
        rows = [
            gw
            for gw in self.giveaways.values()
            if not gw.ended and (guild_id is None or gw.guild_id == guild_id)
        ]
        return sorted(rows, key=lambda gw: gw.ends_at)

    def finished(self, guild_id: int) -> list[Giveaway]:
        rows = [gw for gw in self.giveaways.values() if gw.ended and gw.guild_id == guild_id]
        return sorted(rows, key=lambda gw: gw.ends_at, reverse=True)

    async def save(self, gw: Giveaway) -> None:
        async with self.lock:
            self.unsaved.discard(gw.message_id)
            if gw.message_id not in self.giveaways:
                return
            try:
                await self.config.custom("GIVEAWAY", str(gw.message_id)).set(asdict(gw))
            except Exception:
                self.unsaved.add(gw.message_id)
                raise

    async def flush(self) -> None:
        for message_id in list(self.unsaved):
            gw = self.giveaways.get(message_id)
            if gw is None:
                self.unsaved.discard(message_id)
            else:
                await self.save(gw)

    async def add(self, gw: Giveaway) -> None:
        self.giveaways[gw.message_id] = gw
        await self.save(gw)

    async def remove(self, message_id: int) -> None:
        self.giveaways.pop(message_id, None)
        self.unsaved.discard(message_id)
        async with self.lock:
            await self.config.custom("GIVEAWAY", str(message_id)).clear()

    async def purge(self) -> None:
        limit = time.time() - KEEP_SECONDS
        for gw in list(self.giveaways.values()):
            if gw.ended and gw.ends_at < limit:
                await self.remove(gw.message_id)

    async def remove_guild(self, guild_id: int) -> None:
        for gw in list(self.giveaways.values()):
            if gw.guild_id == guild_id:
                await self.remove(gw.message_id)
        await self.reset_image(guild_id)
        await self.config.guild_from_id(guild_id).clear()

    async def forget_user(self, user_id: int) -> None:
        for gw in list(self.giveaways.values()):
            if user_id not in (gw.host_id, *gw.entries, *gw.won, *gw.drawn):
                continue
            for users in (gw.entries, gw.won, gw.drawn):
                if user_id in users:
                    users.remove(user_id)
            if gw.host_id == user_id:
                gw.host_id = 0
            await self.save(gw)

    async def set_image(self, guild_id: int, data: bytes, suffix: str) -> None:
        await self.reset_image(guild_id)
        name = f"{guild_id}{suffix}"
        (self.folder / name).write_bytes(data)
        await self.config.guild_from_id(guild_id).image.set(name)

    async def reset_image(self, guild_id: int) -> None:
        name = await self.config.guild_from_id(guild_id).image()
        if name:
            (self.folder / name).unlink(missing_ok=True)
            await self.config.guild_from_id(guild_id).image.set(None)

    def image_file(self, name: str | None) -> discord.File | None:
        if not name or not (self.folder / name).is_file():
            return None
        path = self.folder / name
        return discord.File(path, filename=f"giveaway{path.suffix}")
