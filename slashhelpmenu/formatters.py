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

from collections import defaultdict
from dataclasses import dataclass, field

import discord
from redbot.core import app_commands, commands
from redbot.core.bot import Red


_TITLE = "Available Slash Commands"
_DESCRIPTION = (
    "These are all the slash commands available on this bot.\n"
    "~~Strikethrough~~ indicates missing permissions.\n"
    "Note: not all permission requirements can be detected."
)
HEADER = f"## {_TITLE}\n{_DESCRIPTION}"


def _cog_of(cmd) -> commands.Cog | None:
    return getattr(cmd, "binding", None) or getattr(cmd, "cog", None)


def collect_commands(commands_list: list) -> defaultdict:
    """
    Recursively walk the app command tree and bucket every non-context-menu
    command under its cog name.
    """
    cog_commands: defaultdict = defaultdict(list)
    seen: set[str] = set()

    def process(cmd, group_prefix: str = "", parent_cog_name: str | None = None) -> None:
        if isinstance(cmd, app_commands.ContextMenu):
            return
        if cmd.name == "help" and not group_prefix:
            return

        cog = _cog_of(cmd)
        if cog is not None:
            cog_name = getattr(cog, "qualified_name", type(cog).__name__)
        elif parent_cog_name:
            cog_name = parent_cog_name
        elif getattr(cmd, "module", None):
            cog_name = cmd.module.split(".")[-1].replace("cog", "").title()
        else:
            cog_name = "Uncategorized"

        display_name = f"{group_prefix} {cmd.name}".strip()

        if isinstance(cmd, app_commands.Group):
            for subcmd in cmd.commands:
                process(subcmd, display_name, cog_name)
            return
        if display_name in seen:
            return
        seen.add(display_name)
        cog_commands[cog_name].append((display_name, cmd))

    for cmd in commands_list:
        process(cmd)

    return cog_commands


@dataclass(slots=True)
class MentionBuilder:
    """Builds command mentions for one /help request, doing the shared checks only once."""

    bot: Red
    interaction: discord.Interaction
    bypass: bool = False
    blocked: bool = False
    _ids: dict[str, int | None] = field(default_factory=dict)
    _disabled: dict[str, bool] = field(default_factory=dict)

    @classmethod
    async def create(cls, bot: Red, interaction: discord.Interaction) -> "MentionBuilder":
        self = cls(bot, interaction)
        user = interaction.user
        if (
            interaction.guild is None
            or not isinstance(user, discord.Member)
            or await bot.is_owner(user)
        ):
            self.bypass = True
        elif not await bot.allowed_by_whitelist_blacklist(who=user):
            self.blocked = True
        return self

    async def _command_id(self, base: str) -> int | None:
        if base not in self._ids:
            self._ids[base] = await self.bot.get_app_command_id(base)
        return self._ids[base]

    async def _cog_disabled(self, cog: commands.Cog) -> bool:
        name = cog.qualified_name
        if name not in self._disabled:
            self._disabled[name] = await self.bot.cog_disabled_in_guild(
                cog, self.interaction.guild
            )
        return self._disabled[name]

    async def can_use(self, cmd) -> bool:
        """Combine Red's permission system with Discord's default_permissions."""
        if self.bypass:
            return True
        if self.blocked:
            return False
        cog = _cog_of(cmd)
        if cog is not None and await self._cog_disabled(cog):
            return False

        default_perms: discord.Permissions | None = None
        current = cmd
        while current is not None and default_perms is None:
            default_perms = getattr(current, "default_permissions", None)
            current = getattr(current, "parent", None)

        if default_perms is None:
            return True
        return self.interaction.permissions.is_superset(default_perms)

    async def mention(self, display_name: str, cmd) -> str:
        """
        Return a clickable mention, or plain text when Red does not know the
        command's ID yet. Struck through when the user cannot run it.
        """
        command_id = await self._command_id(display_name.split()[0])
        text = f"</{display_name}:{command_id}>" if command_id else f"`/{display_name}`"
        if not await self.can_use(cmd):
            text = f"~~{text}~~"
        return text
