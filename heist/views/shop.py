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

import discord
from redbot.core import bank, commands

from ..core.utils import ITEMS, fmt, item_summary
from .base import _ALL_SHOP_PAGES, OwnedView


class _ShopTabBtn(discord.ui.Button):
    def __init__(self, view: "ShopView", index: int):
        label, _ = view.pages[index]
        super().__init__(
            label=label.split(" ", 1)[1],
            emoji=label.split(" ", 1)[0],
            style=discord.ButtonStyle.primary
            if view.page == index
            else discord.ButtonStyle.secondary,
        )
        self.shop_view = view
        self.index = index

    async def callback(self, interaction: discord.Interaction) -> None:
        self.shop_view.page = self.index
        self.shop_view.notice = None
        await self.shop_view.refresh()
        self.shop_view._build()
        await interaction.response.edit_message(view=self.shop_view)


class _ShopSelect(discord.ui.Select):
    def __init__(self, view: "ShopView", items: list):
        options = [
            discord.SelectOption(
                label=f"{fmt(name)} - {view.costs.get(name, data.get('cost', 0)):,}",
                value=name,
                emoji=emoji,
                description=item_summary(name)[:100],
            )
            for name, emoji, data in items
        ]
        super().__init__(placeholder="Select an item to purchase...", options=options[:25])
        self.shop_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        name = self.values[0]
        emoji, _ = ITEMS[name]
        cost = await self.shop_view.cog.get_item_cost(name)
        balance = await bank.get_balance(interaction.user)
        if balance < cost:
            self.shop_view.notice = (
                f"Not enough funds. Need **{cost:,}**, you have **{balance:,}**."
            )
        else:
            await bank.withdraw_credits(interaction.user, cost)
            inventory = await self.shop_view.cog.config.user(interaction.user).inventory()
            inventory[name] = inventory.get(name, 0) + 1
            await self.shop_view.cog.config.user(interaction.user).inventory.set(inventory)
            self.shop_view.notice = (
                f"Bought {emoji} **{fmt(name)}** for **{cost:,}**. You now own {inventory[name]}."
            )
        await self.shop_view.refresh()
        self.shop_view._build()
        await interaction.response.edit_message(view=self.shop_view)


class ShopView(OwnedView):
    def __init__(self, cog, ctx: commands.Context, currency_name: str, costs: dict):
        super().__init__(cog, ctx, timeout=180)
        self.currency_name = currency_name
        self.costs = costs
        self.balance = 0
        self.notice: str | None = None
        self.pages = [
            (label, itype)
            for label, itype in _ALL_SHOP_PAGES
            if any(data["type"] == itype and "cost" in data for _, data in ITEMS.values())
        ]
        self.page = 0
        self._build()

    @classmethod
    async def create(cls, cog, ctx: commands.Context) -> "ShopView":
        currency = await bank.get_currency_name(ctx.guild)
        costs = {
            name: await cog.get_item_cost(name)
            for name, (_, data) in ITEMS.items()
            if "cost" in data
        }
        view = cls(cog, ctx, currency, costs)
        view.set_colour(await ctx.embed_colour())
        await view.refresh()
        view._build()
        return view

    async def refresh(self) -> None:
        self.costs = {
            name: await self.cog.get_item_cost(name)
            for name, (_, data) in ITEMS.items()
            if "cost" in data
        }
        self.balance = await bank.get_balance(self.ctx.author)

    def _build(self) -> None:
        self.clear_items()
        section_label, item_type = self.pages[self.page]
        items = [
            (name, emoji, data)
            for name, (emoji, data) in ITEMS.items()
            if data["type"] == item_type and "cost" in data
        ]
        lines = []
        for name, emoji, data in items:
            cost = self.costs.get(name, data.get("cost", 0))
            lines.append(
                f"{emoji} **{fmt(name)}** · {cost:,}\n-# {item_summary(name)} (single use)"
            )
        header = (
            f"## 🛒 Heist Shop - {section_label}\n"
            f"-# Balance: {self.balance:,} {self.currency_name}"
        )
        if self.notice:
            header += f"\n{self.notice}"
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(header),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines)),
                discord.ui.Separator(),
                discord.ui.ActionRow(*[_ShopTabBtn(self, i) for i in range(len(self.pages))]),
                discord.ui.ActionRow(_ShopSelect(self, items)),
                discord.ui.TextDisplay(
                    "-# Looking for something stronger? The black market opens after dark."
                ),
            )
        )
