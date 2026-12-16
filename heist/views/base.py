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

import contextlib
from typing import Any

import discord
from redbot.core import commands

from ..core.tint import TintedView


CREW_SIZE = 4
LOBBY_TIMEOUT = 180
_ALL_SHOP_PAGES = [
    ("🛡️ Shields", "shield"),
    ("🔧 Tools", "tool"),
]


def _risk_indicator(police_chance: float, risk: float) -> str:
    combined = police_chance + risk
    if combined < 0.15:
        return "🟢 Low"
    elif combined < 0.35:
        return "🟡 Medium"
    elif combined < 0.55:
        return "🟠 High"
    return "🔴 Extreme"


def _short(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M".replace(".0M", "M")
    if value >= 1_000:
        return f"{value / 1_000:.1f}k".replace(".0k", "k")
    return str(value)


def _duration_text(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds / 3600:.1f}h"


def heat_bar(heat: int, max_heat: int = 20, length: int = 12) -> str:
    filled = min(round(heat / max_heat * length), length)
    pct = min(heat / max_heat * 100, 100)
    return f"{'▰' * filled}{'▱' * (length - filled)} {pct:.0f}%"


def _container(*items, colour: discord.Colour | None = None) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*items, accent_colour=colour))
    return view


class OwnedView(TintedView):
    def __init__(self, cog, ctx: commands.Context, timeout: float = 120):
        super().__init__(timeout=timeout)
        self.cog = cog
        self.ctx = ctx
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "This isn't your panel. Run the command yourself.", ephemeral=True
            )
            return False
        return True

    def disable_all(self) -> None:
        for child in self.walk_children():
            if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                child.disabled = True

    async def on_timeout(self) -> None:
        self.disable_all()
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


class _PageNavBtn(discord.ui.Button):
    def __init__(
        self,
        direction: str,
        parent_view: Any,
        disabled: bool = False,
        label: str | None = None,
        emoji: str | None = None,
    ) -> None:
        default_label = "◀" if direction == "prev" else "▶"
        super().__init__(
            label=label if label is not None else default_label,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
        )
        self.direction = direction
        self.parent_view = parent_view

    def _total_pages(self) -> int:
        total_pages = getattr(self.parent_view, "total_pages", None)
        return total_pages if total_pages is not None else len(self.parent_view.pages)

    async def callback(self, interaction: discord.Interaction) -> None:
        total = self._total_pages()
        match self.direction:
            case "prev" if self.parent_view.page > 0:
                self.parent_view.page -= 1
            case "next" if self.parent_view.page < total - 1:
                self.parent_view.page += 1
        on_navigate = getattr(self.parent_view, "_on_navigate", None)
        if on_navigate:
            await on_navigate()
        self.parent_view._build_content()
        await interaction.response.edit_message(view=self.parent_view)
