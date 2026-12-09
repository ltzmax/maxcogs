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

from __future__ import annotations

import contextlib
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from .studios import STUDIOS


CHUNK = 25
KEY_URL = "https://www.themoviedb.org/settings/api"


class _Button(discord.ui.Button):
    def __init__(self, handler: Callable[[discord.Interaction], Awaitable[None]], **kwargs: Any):
        super().__init__(**kwargs)
        self.handler = handler

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.handler(interaction)


class _StudioSelect(discord.ui.Select):
    def __init__(self, panel: StudioPanel, keys: list[str], enabled: set[str], disabled: bool):
        super().__init__(
            placeholder="Studios to follow",
            min_values=0,
            max_values=len(keys),
            disabled=disabled,
            options=[
                discord.SelectOption(label=STUDIOS[k].name, value=k, default=k in enabled)
                for k in keys
            ],
        )
        self.panel = panel
        self.keys = keys

    async def callback(self, interaction: discord.Interaction) -> None:
        chosen = set(self.values)
        async with self.panel.cog.config.guild(self.panel.guild).channels_status() as statuses:
            for key in self.keys:
                statuses.setdefault(key, {})["enabled"] = key in chosen
        await self.panel.refresh(interaction)


class StudioPanel(discord.ui.LayoutView):
    def __init__(self, cog, ctx) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.author = ctx.author
        self.guild = ctx.guild
        self.message: discord.Message | None = None
        self.data: dict[str, Any] = {}

    async def start(self, ctx) -> None:
        await self._load()
        self.message = await ctx.send(view=self, allowed_mentions=discord.AllowedMentions.none())

    async def _load(self, disabled: bool = False) -> None:
        self.data = await self.cog.config.guild(self.guild).all()
        self._render(disabled)

    def _render(self, disabled: bool = False) -> None:
        self.clear_items()
        statuses = self.data.get("channels_status", {})
        enabled = {k for k, v in statuses.items() if v.get("enabled") and k in STUDIOS}
        channel = self.guild.get_channel(self.data.get("notification_channel") or 0)
        role = self.guild.get_role(self.data.get("ping_role") or 0)
        webhooks = self.data.get("use_webhook", True)

        summary = (
            "## 🎬 Trailer notifications\n"
            f"**Channel:** {channel.mention if channel else 'not set'}\n"
            f"**Ping role:** {role.mention if role else 'none'}\n"
            f"**Webhooks:** {'on' if webhooks else 'off'}\n"
            f"**Studios:** {len(enabled)} of {len(STUDIOS)} followed"
        )
        keys = list(STUDIOS)
        selects = [
            discord.ui.ActionRow(_StudioSelect(self, keys[i : i + CHUNK], enabled, disabled))
            for i in range(0, len(keys), CHUNK)
        ]
        buttons = discord.ui.ActionRow(
            _Button(
                self._all_on,
                label="Follow all",
                style=discord.ButtonStyle.success,
                disabled=disabled,
            ),
            _Button(
                self._all_off,
                label="Unfollow all",
                style=discord.ButtonStyle.danger,
                disabled=disabled,
            ),
            _Button(
                self._webhooks,
                label=f"Webhooks: {'on' if webhooks else 'off'}",
                style=discord.ButtonStyle.secondary,
                disabled=disabled,
            ),
        )
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(summary),
                discord.ui.Separator(),
                *selects,
                buttons,
            )
        )

    async def refresh(self, interaction: discord.Interaction) -> None:
        await self._load()
        await interaction.response.edit_message(view=self)

    async def _set_all(self, interaction: discord.Interaction, value: bool) -> None:
        async with self.cog.config.guild(self.guild).channels_status() as statuses:
            for key in STUDIOS:
                statuses.setdefault(key, {})["enabled"] = value
        await self.refresh(interaction)

    async def _all_on(self, interaction: discord.Interaction) -> None:
        await self._set_all(interaction, True)

    async def _all_off(self, interaction: discord.Interaction) -> None:
        await self._set_all(interaction, False)

    async def _webhooks(self, interaction: discord.Interaction) -> None:
        turning_on = not self.data.get("use_webhook", True)
        if turning_on and not self.guild.me.guild_permissions.manage_webhooks:
            return await interaction.response.send_message(
                "I need the **Manage Webhooks** permission first.", ephemeral=True
            )
        await self.cog.config.guild(self.guild).use_webhook.set(turning_on)
        await self.refresh(interaction)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user == self.author:
            return True
        await interaction.response.send_message(
            "Only the person who opened this panel can use it.", ephemeral=True
        )
        return False

    async def on_timeout(self) -> None:
        self._render(disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


class _KeyModal(discord.ui.Modal, title="TMDB API key"):
    key = discord.ui.TextInput(label="API key", max_length=100)

    def __init__(self, bot) -> None:
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.bot.set_shared_api_tokens("tmdb", api_key=self.key.value.strip())
        await interaction.response.send_message("API key saved.", ephemeral=True)


class KeyPanel(discord.ui.LayoutView):
    def __init__(self, bot, prefix: str) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        text = (
            "## 🔑 TMDB API key\n"
            "1. Create an account at <https://www.themoviedb.org/signup>.\n"
            f"2. Request a **Developer** key at <{KEY_URL}>. They approve it manually.\n"
            "3. Press **Set API key** below, or run "
            f"`{prefix}set api tmdb api_key <your key>`."
        )
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(text),
                discord.ui.ActionRow(
                    _Button(self._open, label="Set API key", style=discord.ButtonStyle.primary),
                    discord.ui.Button(
                        style=discord.ButtonStyle.link, label="TMDB API page", url=KEY_URL
                    ),
                ),
            )
        )

    async def _open(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_KeyModal(self.bot))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if await self.bot.is_owner(interaction.user):
            return True
        await interaction.response.send_message("Only the bot owner can do this.", ephemeral=True)
        return False
