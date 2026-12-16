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

import discord
from redbot.core import commands

from ..core.meta import _PARAM_META
from ..core.tint import TintedView
from ..core.utils import HEIST_CATEGORIES, HEISTS, ITEMS, fmt
from .base import _PageNavBtn


class _HeistConfigSelect(discord.ui.Select):
    def __init__(
        self, config_view: "HeistConfigView", disabled: bool = False, events: bool = False
    ):
        self.config_view = config_view
        event_names = set(HEIST_CATEGORIES["event"][2])
        options = [
            discord.SelectOption(
                label=fmt(name),
                value=name,
                emoji=data.get("emoji", "❓"),
                default=(config_view.selected_heist == name),
            )
            for name, data in HEISTS.items()
            if (name in event_names) == events
        ]
        super().__init__(
            placeholder="Select an event heist..." if events else "Select a heist...",
            options=options[:25],
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction):
        self.config_view.selected_heist = self.values[0]
        self.config_view._build_content()
        await interaction.response.edit_message(view=self.config_view)


class _ParamSelect(discord.ui.Select):
    def __init__(self, config_view: "HeistConfigView", disabled: bool = False):
        self.config_view = config_view
        options = [
            discord.SelectOption(
                label=label,
                value=key,
                description=hint,
                default=(config_view.selected_param == key),
            )
            for key, (label, hint) in _PARAM_META.items()
        ]
        super().__init__(
            placeholder="Select a parameter...",
            options=options,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction):
        self.config_view.selected_param = self.values[0]
        self.config_view._build_content()
        await interaction.response.edit_message(view=self.config_view)


class _SetValueBtn(discord.ui.Button):
    def __init__(self, config_view: "HeistConfigView", disabled: bool = False):
        ready = config_view.selected_heist and config_view.selected_param
        super().__init__(
            label="Set Value",
            style=discord.ButtonStyle.primary,
            emoji="✏️",
            disabled=disabled or not ready,
        )
        self.config_view = config_view

    async def callback(self, interaction: discord.Interaction):
        heist = self.config_view.selected_heist
        param = self.config_view.selected_param
        current = await self.config_view.cog.get_heist_settings(heist)
        raw = current.get(param)
        if param in ("risk", "police_chance"):
            current_str = f"{raw * 100:.1f}"
        elif param in ("cooldown", "duration", "jail_time"):
            current_str = str(int(raw.total_seconds()))
        else:
            current_str = str(raw)
        await interaction.response.send_modal(
            _HeistValueModal(self.config_view.cog, heist, param, current_str)
        )


class _HeistValueModal(discord.ui.Modal):
    value: discord.ui.TextInput = discord.ui.TextInput(
        label="New Value",
        placeholder="Enter a number",
        max_length=12,
    )

    def __init__(self, cog, heist_type: str, param: str, current_str: str):
        label, hint = _PARAM_META[param]
        super().__init__(title=f"{fmt(heist_type)} - {label}")
        self.cog = cog
        self.heist_type = heist_type
        self.param = param
        self.value.placeholder = f"Current: {current_str} ({hint})"

    async def on_submit(self, interaction: discord.Interaction):
        param = self.param
        heist_type = self.heist_type
        try:
            raw = float(self.value.value)
        except ValueError:
            return await interaction.response.send_message(
                "That must be a number.", ephemeral=True
            )

        current_settings = await self.cog.config.heist_settings.get_raw(heist_type, default={})
        default_settings = HEISTS.get(heist_type, {})

        if param in ("risk", "police_chance"):
            v = raw / 100.0
            if not 0 <= v <= 1.0:
                return await interaction.response.send_message(
                    f"{_PARAM_META[param][0]} must be between 0 and 100.", ephemeral=True
                )
        elif param in ("min_success", "max_success"):
            v = int(raw)
            if not 0 <= v <= 100:
                return await interaction.response.send_message(
                    f"{_PARAM_META[param][0]} must be between 0 and 100.", ephemeral=True
                )
        else:
            v = int(raw)
            if v < 0:
                return await interaction.response.send_message(
                    f"{_PARAM_META[param][0]} cannot be negative.", ephemeral=True
                )
            if param in ("cooldown", "jail_time") and v < 60:
                return await interaction.response.send_message(
                    f"{_PARAM_META[param][0]} must be at least 60 seconds.", ephemeral=True
                )
            if param == "min_level" and not 1 <= v <= 120:
                return await interaction.response.send_message(
                    "Unlock level must be between 1 and 120.", ephemeral=True
                )
            if param == "duration" and v < 30:
                return await interaction.response.send_message(
                    "Duration must be at least 30 seconds.", ephemeral=True
                )

        if param == "max_reward":
            min_r = current_settings.get("min_reward", default_settings.get("min_reward", 0))
            if v < min_r:
                return await interaction.response.send_message(
                    f"Max reward cannot be less than min reward ({min_r:,}).", ephemeral=True
                )
        elif param == "min_reward":
            max_r = current_settings.get(
                "max_reward", default_settings.get("max_reward", float("inf"))
            )
            if v > max_r:
                return await interaction.response.send_message(
                    f"Min reward cannot be greater than max reward ({max_r:,}).", ephemeral=True
                )
        if param == "max_success":
            min_s = current_settings.get("min_success", default_settings.get("min_success", 0))
            if v < min_s:
                return await interaction.response.send_message(
                    f"Max success cannot be less than min success ({min_s}).", ephemeral=True
                )
        elif param == "min_success":
            max_s = current_settings.get("max_success", default_settings.get("max_success", 100))
            if v > max_s:
                return await interaction.response.send_message(
                    f"Min success cannot be greater than max success ({max_s}).", ephemeral=True
                )

        async with self.cog.config.heist_settings() as settings:
            settings.setdefault(heist_type, {})[param] = v

        display = f"{v * 100:.1f}%" if param in ("risk", "police_chance") else f"{v:,}"
        await interaction.response.send_message(
            f"✅ Set **{_PARAM_META[param][0]}** for **{fmt(heist_type)}** to **{display}**.",
            ephemeral=True,
        )


class HeistConfigView(TintedView):
    """Components v2 heist settings panel."""

    def __init__(self, cog, ctx: commands.Context):
        super().__init__(timeout=180)
        self.cog = cog
        self.ctx = ctx
        self.message = None
        self.selected_heist: str | None = None
        self.selected_param: str | None = None
        self._build_content()

    def _current_summary(self) -> str:
        if not self.selected_heist:
            return "-# Select a heist and parameter to edit its value."
        data = HEISTS.get(self.selected_heist, {})
        emoji = data.get("emoji", "❓")
        lines = [f"**{emoji} {fmt(self.selected_heist)}**"]
        loot_item = (
            self.selected_heist
            if self.selected_heist in ITEMS and ITEMS[self.selected_heist][1].get("type") == "loot"
            else None
        )
        for key, (label, _) in _PARAM_META.items():
            if key in ("min_reward", "max_reward") and loot_item:
                loot_data = ITEMS[loot_item][1]
                val = f"{loot_data['min_sell']:,}–{loot_data['max_sell']:,} (loot sell)"
                marker = " ◄" if key == self.selected_param else ""
                lines.append(f"-# {label}: {val}{marker}")
                continue
            raw = data.get(key)
            if raw is None:
                continue
            if key in ("risk", "police_chance"):
                val = f"{raw * 100:.0f}%"
            elif hasattr(raw, "total_seconds"):
                val = f"{int(raw.total_seconds())}s"
            else:
                val = f"{raw:,}" if isinstance(raw, int) else str(raw)
            marker = " ◄" if key == self.selected_param else ""
            lines.append(f"-# {label}: {val}{marker}")
        return "\n".join(lines)

    def _build_content(self, disabled: bool = False):
        self.clear_items()

        header = "## ⚙️ Heist Settings"
        summary = self._current_summary()

        heist_row = discord.ui.ActionRow(_HeistConfigSelect(self, disabled=disabled))
        event_row = discord.ui.ActionRow(_HeistConfigSelect(self, disabled=disabled, events=True))
        param_row = discord.ui.ActionRow(_ParamSelect(self, disabled=disabled))
        btn_row = discord.ui.ActionRow(_SetValueBtn(self, disabled=disabled))

        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"{header}\n{summary}"),
                discord.ui.Separator(),
                heist_row,
                event_row,
                param_row,
                btn_row,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in self.cog.bot.owner_ids:
            await interaction.response.send_message(
                "You are not authorized to use this.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        self._build_content(disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


class _ItemSelect(discord.ui.Select):
    def __init__(self, price_view: "ItemPriceConfigView", page: int, disabled: bool = False):
        self.price_view = price_view
        page_items = price_view.all_items[page * 25 : (page + 1) * 25]
        options = [
            discord.SelectOption(
                label=fmt(name),
                value=name,
                emoji=ITEMS[name][0],
                default=(price_view.selected_item == name),
            )
            for name, _ in page_items
        ]
        super().__init__(
            placeholder="Select an item...",
            options=options,
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction):
        self.price_view.selected_item = self.values[0]
        self.price_view._build_content()
        await interaction.response.edit_message(view=self.price_view)


class _SetPriceBtn(discord.ui.Button):
    def __init__(self, price_view: "ItemPriceConfigView", disabled: bool = False):
        super().__init__(
            label="Set Price",
            style=discord.ButtonStyle.primary,
            emoji="✏️",
            disabled=disabled or not price_view.selected_item,
        )
        self.price_view = price_view

    async def callback(self, interaction: discord.Interaction):
        item = self.price_view.selected_item
        current = await self.price_view.cog.get_item_cost(item)
        await interaction.response.send_modal(_ItemPriceModal(self.price_view.cog, item, current))


class _ItemPriceModal(discord.ui.Modal):
    new_cost: discord.ui.TextInput = discord.ui.TextInput(
        label="New Cost",
        placeholder="Enter a positive integer",
        max_length=12,
    )

    def __init__(self, cog, item_name: str, current_cost: int):
        super().__init__(title=f"Set Price - {fmt(item_name)}")
        self.cog = cog
        self.item_name = item_name
        self.new_cost.placeholder = f"Current: {current_cost:,}"

    async def on_submit(self, interaction: discord.Interaction):
        try:
            value = int(self.new_cost.value)
            if value < 0:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message(
                "Must be a non-negative integer.", ephemeral=True
            )
        async with self.cog.config.item_settings() as settings:
            settings.setdefault(self.item_name, {})["cost"] = value
        await interaction.response.send_message(
            f"✅ Set **{fmt(self.item_name)}** price to **{value:,}**.", ephemeral=True
        )


class ItemPriceConfigView(TintedView):
    """Components v2 item price panel."""

    def __init__(self, cog, ctx: commands.Context):
        super().__init__(timeout=180)
        self.cog = cog
        self.ctx = ctx
        self.message = None
        self.selected_item: str | None = None
        self.all_items = [(name, data) for name, (_, data) in ITEMS.items() if "cost" in data]
        self.page = 0
        self.total_pages = max(1, -(-len(self.all_items) // 25))
        self._build_content()

    def _build_content(self, disabled: bool = False):
        self.clear_items()

        header = f"## 💰 Item Prices - Page {self.page + 1}/{self.total_pages}"

        page_items = self.all_items[self.page * 25 : (self.page + 1) * 25]
        lines = []
        for name, data in page_items:
            emoji = ITEMS[name][0]
            cost = data.get("cost", 0)
            marker = " ◄" if name == self.selected_item else ""
            lines.append(f"-# {emoji} {fmt(name)}: {cost:,}{marker}")

        select_row = discord.ui.ActionRow(_ItemSelect(self, self.page, disabled=disabled))
        nav_row = discord.ui.ActionRow()
        if self.page > 0:
            nav_row.add_item(
                _PageNavBtn("prev", self, disabled=disabled, label="Previous", emoji="◀️")
            )
        if self.page < self.total_pages - 1:
            nav_row.add_item(_PageNavBtn("next", self, disabled=disabled, label="Next", emoji="▶️"))
        nav_row.add_item(_SetPriceBtn(self, disabled=disabled))

        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"{header}\n" + "\n".join(lines)),
                discord.ui.Separator(),
                select_row,
                nav_row,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id not in self.cog.bot.owner_ids:
            await interaction.response.send_message(
                "You are not authorized to use this.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        self._build_content(disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)
