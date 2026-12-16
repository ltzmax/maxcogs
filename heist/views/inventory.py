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
from redbot.core import bank, commands

from ..core.tint import TintedView
from ..core.utils import ITEMS, RECIPES, fmt, item_summary
from ..systems import achievements
from .base import _PageNavBtn


class _EquipSelect(discord.ui.Select):
    """Select menu for a single equipment slot, populated from inventory."""

    def __init__(
        self,
        cog,
        equip_view: "EquipView",
        slot: str,
        inventory: dict,
        equipped: dict,
        disabled: bool = False,
    ):
        self.cog = cog
        self.equip_view = equip_view
        self.slot = slot

        item_type = slot
        options = [
            discord.SelectOption(
                label=fmt(name),
                value=name,
                emoji=ITEMS[name][0],
                description=_equip_desc(name, ITEMS[name][1]),
                default=(equipped.get(slot) == name),
            )
            for name, count in inventory.items()
            if count > 0 and name in ITEMS and ITEMS[name][1].get("type") == item_type
        ]

        slot_labels = {"shield": "🛡️ Shield", "tool": "🔧 Tool", "consumable": "💊 Consumable"}
        if options:
            super().__init__(
                placeholder=f"Equip a {slot_labels[slot]}...",
                options=options[:25],
                disabled=disabled,
            )
        else:
            super().__init__(
                placeholder=f"No {slot}s in inventory",
                options=[discord.SelectOption(label="None", value="__none__")],
                disabled=True,
            )

    async def callback(self, interaction: discord.Interaction):
        item = self.values[0]
        if item == "__none__":
            return await interaction.response.defer()

        equipped = await self.cog.config.user(interaction.user).equipped()
        equipped[self.slot] = item
        await self.cog.config.user(interaction.user).equipped.set(equipped)

        inventory = await self.cog.config.user(interaction.user).inventory()
        self.equip_view._build_content(inventory, equipped)
        await interaction.response.edit_message(view=self.equip_view)


class _UnequipBtn(discord.ui.Button):
    def __init__(
        self, cog, equip_view: "EquipView", slot: str, equipped: dict, disabled: bool = False
    ):
        self.cog = cog
        self.equip_view = equip_view
        self.slot = slot
        slot_labels = {"shield": "Shield", "tool": "Tool", "consumable": "Consumable"}
        is_equipped = equipped.get(slot) is not None
        super().__init__(
            label=f"Unequip {slot_labels[slot]}",
            style=discord.ButtonStyle.secondary,
            disabled=disabled or not is_equipped,
        )

    async def callback(self, interaction: discord.Interaction):
        equipped = await self.cog.config.user(interaction.user).equipped()
        equipped[self.slot] = None
        await self.cog.config.user(interaction.user).equipped.set(equipped)

        inventory = await self.cog.config.user(interaction.user).inventory()
        self.equip_view._build_content(inventory, equipped)
        await interaction.response.edit_message(view=self.equip_view)


def _equip_desc(name: str, data: dict) -> str:
    return item_summary(name)


class EquipView(TintedView):
    """Components v2 equip panel."""

    def __init__(self, cog, ctx: commands.Context, inventory: dict, equipped: dict):
        super().__init__(timeout=120)
        self.cog = cog
        self.ctx = ctx
        self.message = None
        self._build_content(inventory, equipped)

    def _build_content(self, inventory: dict, equipped: dict, disabled: bool = False):
        self.clear_items()

        def _slot_line(slot: str) -> str:
            item = equipped.get(slot)
            if item and item in ITEMS:
                emoji = ITEMS[item][0]
                return f"**{slot.title()}:** {emoji} {fmt(item)}"
            return f"**{slot.title()}:** *None*"

        summary = (
            f"## ⚙️ Equipment\n"
            f"{_slot_line('shield')}\n"
            f"{_slot_line('tool')}\n"
            f"{_slot_line('consumable')}"
        )

        unequip_row = discord.ui.ActionRow(
            _UnequipBtn(self.cog, self, "shield", equipped, disabled=disabled),
            _UnequipBtn(self.cog, self, "tool", equipped, disabled=disabled),
            _UnequipBtn(self.cog, self, "consumable", equipped, disabled=disabled),
        )

        components: list = [
            discord.ui.TextDisplay(summary),
            discord.ui.Separator(),
            discord.ui.ActionRow(
                _EquipSelect(self.cog, self, "shield", inventory, equipped, disabled)
            ),
            discord.ui.ActionRow(
                _EquipSelect(self.cog, self, "tool", inventory, equipped, disabled)
            ),
            discord.ui.ActionRow(
                _EquipSelect(self.cog, self, "consumable", inventory, equipped, disabled)
            ),
            discord.ui.Separator(),
            unequip_row,
        ]
        self.add_item(discord.ui.Container(*components))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "This isn't your equipment panel.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        equipped = await self.cog.config.user(self.ctx.author).equipped()
        inventory = await self.cog.config.user(self.ctx.author).inventory()
        self._build_content(inventory, equipped, disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


class _CraftSelect(discord.ui.Select):
    def __init__(self, craft_view: "CraftView", craftable: list, disabled: bool = False):
        self.craft_view = craft_view
        options = [
            discord.SelectOption(
                label=fmt(name),
                value=name,
                emoji=ITEMS[name][0] if name in ITEMS else "🔨",
                description=_craft_desc(recipe),
            )
            for name, recipe in craftable
        ]
        super().__init__(
            placeholder="Choose a recipe...",
            options=options[:25],
            disabled=disabled,
        )

    async def callback(self, interaction: discord.Interaction):
        self.craft_view.selected = self.values[0]
        self.craft_view._build_content()
        await interaction.response.edit_message(view=self.craft_view)


class _CraftBtn(discord.ui.Button):
    def __init__(self, craft_view: "CraftView", disabled: bool = False):
        super().__init__(
            label="Craft",
            style=discord.ButtonStyle.success,
            emoji="🔨",
            disabled=disabled,
        )
        self.craft_view = craft_view

    async def callback(self, interaction: discord.Interaction):
        selected = self.craft_view.selected
        if not selected:
            return await interaction.response.defer()

        recipe = RECIPES[selected]
        inventory = await self.craft_view.cog.config.user(interaction.user).inventory()

        missing = [
            f"{fmt(mat)} (need {qty}, have {inventory.get(mat, 0)})"
            for mat, qty in recipe["materials"].items()
            if inventory.get(mat, 0) < qty
        ]
        if missing:
            return await interaction.response.send_message(
                f"Missing materials: {', '.join(missing)}", ephemeral=True
            )

        for mat, qty in recipe["materials"].items():
            inventory[mat] -= qty
            if inventory[mat] <= 0:
                del inventory[mat]

        result = recipe["result"]
        inventory[result] = inventory.get(result, 0) + recipe["quantity"]
        await self.craft_view.cog.config.user(interaction.user).inventory.set(inventory)

        self.craft_view.inventory = inventory
        self.craft_view._build_content()
        await interaction.response.edit_message(view=self.craft_view)
        await achievements.bump(self.craft_view.cog, interaction.user, crafts=1)
        unlocked = await achievements.check(self.craft_view.cog, interaction.user)
        currency = await bank.get_currency_name(interaction.guild)
        extra = "\n".join(achievements.unlock_lines(unlocked, currency))
        await interaction.followup.send(
            f"✅ Crafted **{recipe['quantity']}× {fmt(result)}**!"
            + (f"\n{extra}" if extra else ""),
            ephemeral=True,
        )


def _craft_desc(recipe: dict) -> str:
    mats = ", ".join(f"{qty}× {fmt(m)}" for m, qty in recipe["materials"].items())
    return mats[:100]


RECIPES_PER_PAGE = 10


class CraftView(TintedView):
    """Components v2 crafting panel."""

    def __init__(self, cog, ctx: commands.Context, inventory: dict):
        super().__init__(timeout=120)
        self.cog = cog
        self.ctx = ctx
        self.inventory = inventory
        self.selected: str | None = None
        self.page = 0
        self.all_recipes = list(RECIPES.items())
        self.total_pages = max(1, -(-len(self.all_recipes) // RECIPES_PER_PAGE))
        self.message = None
        self._build_content()

    def _can_craft(self, recipe: dict) -> bool:
        return all(self.inventory.get(mat, 0) >= qty for mat, qty in recipe["materials"].items())

    def _build_content(self, disabled: bool = False):
        self.clear_items()

        start = self.page * RECIPES_PER_PAGE
        page_recipes = self.all_recipes[start : start + RECIPES_PER_PAGE]

        lines = [f"## 🔨 Crafting - Page {self.page + 1}/{self.total_pages}\n"]
        for name, recipe in page_recipes:
            emoji = ITEMS[name][0] if name in ITEMS else "🔨"
            can = "✅" if self._can_craft(recipe) else "❌"
            mats = " · ".join(
                f"{qty}× {fmt(m)} ({self.inventory.get(m, 0)} owned)"
                for m, qty in recipe["materials"].items()
            )
            lines.append(f"**{emoji} {fmt(name)}** {can}\n-# {mats}\n")

        detail = ""
        if self.selected and self.selected in RECIPES:
            recipe = RECIPES[self.selected]
            result_emoji = ITEMS[self.selected][0] if self.selected in ITEMS else "🔨"
            mat_lines = "\n".join(
                f"-# {fmt(m)}: need {qty}, have {self.inventory.get(m, 0)}"
                for m, qty in recipe["materials"].items()
            )
            can_craft = self._can_craft(recipe)
            detail = (
                f"\n**Selected:** {result_emoji} {fmt(self.selected)} "
                f"{'✅ Ready to craft' if can_craft else '❌ Missing materials'}\n{mat_lines}"
            )

        select_row = discord.ui.ActionRow(_CraftSelect(self, page_recipes, disabled=disabled))
        craft_btn = _CraftBtn(
            self,
            disabled=disabled
            or not self.selected
            or not self._can_craft(RECIPES.get(self.selected, {})),
        )
        nav_row = discord.ui.ActionRow()
        if self.page > 0:
            nav_row.add_item(
                _PageNavBtn("prev", self, disabled=disabled, label="Previous", emoji="◀️")
            )
        if self.page < self.total_pages - 1:
            nav_row.add_item(_PageNavBtn("next", self, disabled=disabled, label="Next", emoji="▶️"))
        nav_row.add_item(craft_btn)

        components: list = [
            discord.ui.TextDisplay("".join(lines) + detail),
            discord.ui.Separator(),
            select_row,
            nav_row,
        ]
        self.add_item(discord.ui.Container(*components))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "This isn't your crafting panel.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        self._build_content(disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)
