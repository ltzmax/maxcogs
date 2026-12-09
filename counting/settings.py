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

from typing import Any

import discord
from redbot.core import Config


GUILD_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "channel": None,
    "count": 0,
    "last_user_id": None,
    "reply_lifetime": 10,
    "delete_replies": False,
    "silent": False,
    "reactions": False,
    "reaction_emoji": "✅",
    "block_consecutive": False,
    "min_account_age": 0,
    "ruin_mode": False,
    "ruin_role_id": None,
    "ruin_role_duration": None,
    "ruin_exempt_roles": [],
    "reset_roles": [],
    "temp_roles": {},
    "goals": [],
    "delete_goal_message": False,
    "progress": False,
    "progress_interval": 10,
    "delete_progress_message": False,
    "notify_wrong": False,
    "notify_edit": False,
    "messages": {},
}

USER_DEFAULTS: dict[str, Any] = {"count": 0, "last_count_timestamp": None}

RENAMED: dict[str, str] = {
    "toggle": "enabled",
    "delete_after": "reply_lifetime",
    "toggle_delete_after": "delete_replies",
    "use_silent": "silent",
    "toggle_reactions": "reactions",
    "default_reaction": "reaction_emoji",
    "same_user_to_count": "block_consecutive",
    "allow_ruin": "ruin_mode",
    "excluded_roles": "ruin_exempt_roles",
    "toggle_goal_delete": "delete_goal_message",
    "toggle_progress": "progress",
    "toggle_progress_delete": "delete_progress_message",
    "toggle_edit_message": "notify_edit",
    "toggle_next_number_message": "notify_wrong",
}

LEGACY_MESSAGES: dict[str, tuple[str, str]] = {
    "default_edit_message": (
        "edit",
        "You can't edit your messages here. Next number: {next_count}",
    ),
    "default_next_number_message": ("wrong", "Next number should be {next_count}."),
    "default_same_user_message": (
        "same_user",
        "You cannot count consecutively. Wait for someone else.",
    ),
    "ruin_message": ("ruin", "{user} ruined the count at {count}! Starting back at 1."),
    "goal_message": ("goal", "{user} reached the goal of {goal}! Congratulations!"),
    "progress_message": (
        "progress",
        "{remaining} counts left to reach the goal of {goal}!",
    ),
}


def migrate(data: dict[str, Any]) -> bool:
    changed = False
    for old, new in RENAMED.items():
        if old in data:
            data[new] = data.pop(old)
            changed = True
    for old, (kind, default) in LEGACY_MESSAGES.items():
        if old in data:
            text = data.pop(old)
            if text != default:
                data.setdefault("messages", {}).setdefault(kind, [text])
            changed = True
    if "goal" in data:
        legacy = data.pop("goal")
        values = legacy if isinstance(legacy, list) else [legacy]
        goals = {int(g) for g in data.get("goals", []) if isinstance(g, (int, float))}
        goals.update(
            int(g) for g in values if isinstance(g, (int, float)) and not isinstance(g, bool)
        )
        data["goals"] = sorted(goals)
        changed = True
    return changed


class SettingsManager:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._guilds: dict[int, dict[str, Any]] = {}
        self._users: dict[int, dict[str, Any]] = {}

    async def load(self) -> None:
        for guild_id, data in (await self.config.all_guilds()).items():
            if migrate(data):
                async with self.config.guild_from_id(guild_id).all() as stored:
                    stored.clear()
                    stored.update(data)
            self._guilds[guild_id] = data
        self._users = await self.config.all_users()

    async def get(self, guild: discord.Guild) -> dict[str, Any]:
        if guild.id not in self._guilds:
            self._guilds[guild.id] = await self.config.guild(guild).all()
        return self._guilds[guild.id]

    async def set(self, guild: discord.Guild, **updates: Any) -> None:
        async with self.config.guild(guild).all() as data:
            data.update(updates)
        if guild.id in self._guilds:
            self._guilds[guild.id].update(updates)
        else:
            self._guilds[guild.id] = await self.config.guild(guild).all()

    async def reset(self, guild: discord.Guild) -> None:
        await self.config.guild(guild).clear()
        self._guilds[guild.id] = await self.config.guild(guild).all()

    def cached_guilds(self) -> list[tuple[int, dict[str, Any]]]:
        return list(self._guilds.items())

    async def user(self, user_id: int) -> dict[str, Any]:
        if user_id not in self._users:
            self._users[user_id] = await self.config.user_from_id(user_id).all()
        return self._users[user_id]

    async def set_user(self, user_id: int, **updates: Any) -> None:
        async with self.config.user_from_id(user_id).all() as data:
            data.update(updates)
        if user_id in self._users:
            self._users[user_id].update(updates)
        else:
            self._users[user_id] = await self.config.user_from_id(user_id).all()

    async def reset_user(self, user_id: int) -> None:
        await self.config.user_from_id(user_id).clear()
        self._users.pop(user_id, None)

    def ranking(self, guild: discord.Guild) -> list[tuple[discord.Member, int]]:
        rows = []
        for user_id, data in self._users.items():
            count = data.get("count", 0)
            member = guild.get_member(user_id)
            if count > 0 and member is not None and not member.bot:
                rows.append((member, count))
        rows.sort(key=lambda row: row[1], reverse=True)
        return rows
