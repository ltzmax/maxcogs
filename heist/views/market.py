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

from ..core import trips
from ..core.utils import ITEMS, fmt, item_summary
from ..systems import achievements, city, market, travel
from .base import OwnedView, _container


class _MarketSelect(discord.ui.Select):
    def __init__(self, view: "BlackMarketView"):
        options = []
        for name, entry in view.stock.items():
            if entry["qty"] <= 0:
                continue
            emoji = ITEMS[name][0]
            options.append(
                discord.SelectOption(
                    label=f"{fmt(name)} - {int(entry['price'] * view.state.market_discount):,}",
                    value=name,
                    emoji=emoji,
                    description=item_summary(name)[:100],
                )
            )
        if options:
            super().__init__(placeholder="Buy from the dealer...", options=options[:25])
        else:
            super().__init__(
                placeholder="Sold out for tonight",
                options=[discord.SelectOption(label="Sold out", value="__none__")],
                disabled=True,
            )
        self.market_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        name = self.values[0]
        view = self.market_view
        view.state = await city.get_state(view.cog, interaction.user)
        _, trip = await trips.status(view.cog, interaction.user)
        if trip:
            status, message = "closed", "You're in transit. The dealer will have to wait."
        else:
            status, message = await market.buy(view.cog, interaction.user, view.state, name)
        icons = {
            "ok": "✅",
            "scam": "🃏",
            "sting": "🚔",
            "broke": "💸",
            "soldout": "❌",
            "closed": "🌅",
        }
        view.notice = f"{icons.get(status, '')} {message}"
        if status in ("ok", "scam"):
            await achievements.bump(
                view.cog,
                interaction.user,
                bm_buys=int(status == "ok"),
                bm_scams=int(status == "scam"),
                themed_bought=int(status == "ok" and bool(ITEMS[name][1].get("theme"))),
            )
            unlocked = await achievements.check(view.cog, interaction.user)
            if unlocked:
                currency = await bank.get_currency_name(interaction.guild)
                view.notice += "\n" + "\n".join(achievements.unlock_lines(unlocked, currency))
        view.stock = await market.get_stock(view.cog, view.state, view.home)
        view.balance = await bank.get_balance(interaction.user)
        view._build()
        await interaction.response.edit_message(view=view)


class BlackMarketView(OwnedView):
    def __init__(self, cog, ctx, state, stock, currency, balance):
        super().__init__(cog, ctx, timeout=180)
        self.state = state
        self.stock = stock
        self.currency = currency
        self.balance = balance
        self.notice: str | None = None
        self.home = travel.DEFAULT_CITY
        self._build()

    @classmethod
    async def create(cls, cog, ctx: commands.Context) -> "BlackMarketView | discord.ui.LayoutView":
        state = await city.get_state(cog, ctx.author)
        colour = await ctx.embed_colour()
        home, trip = await trips.status(cog, ctx.author)
        if trip:
            return build_closed_market_view(state, colour, home, trip)
        if not state.market_open:
            return build_closed_market_view(state, colour, home)
        stock = await market.get_stock(cog, state, home)
        currency = await bank.get_currency_name(ctx.guild)
        balance = await bank.get_balance(ctx.author)
        view = cls(cog, ctx, state, stock, currency, balance)
        view.home = home
        view.set_colour(colour)
        return view

    def _build(self) -> None:
        self.clear_items()
        lines = []
        for name, entry in self.stock.items():
            data = ITEMS[name][1]
            rarity = market.RARITY[data["rarity"]]["emoji"]
            left = f"×{entry['qty']} left" if entry["qty"] > 0 else "sold out"
            lines.append(
                f"{rarity} {ITEMS[name][0]} **{fmt(name)}** · {int(entry['price'] * self.state.market_discount):,} · {left}"
                f"{' · 🎉 limited' if data.get('theme') else ''}\n"
                f"-# {item_summary(name)}"
            )
        header = (
            f"## 🕶️ Black Market · {travel.label(self.home)}\n"
            f"{self.state.header_line()}\n"
            f"-# Closes <t:{self.state.next_change_ts()}:R>. Stock changes every night.\n"
            f"Balance: **{self.balance:,} {self.currency}**"
        )
        if self.notice:
            header += f"\n\n{self.notice}"
        risk = int((market.SCAM_CHANCE + market.STING_CHANCE) * 100)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(header),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines)),
                discord.ui.Separator(),
                discord.ui.ActionRow(_MarketSelect(self)),
                discord.ui.TextDisplay(
                    f"-# ⚠️ About {risk}% of deals go wrong: rip-offs and police stings. "
                    "Items here are stronger than the normal shop. Equip them in `heist equip`."
                ),
            )
        )


def build_closed_market_view(
    state: city.CityState,
    colour: discord.Colour | None = None,
    home: str = travel.DEFAULT_CITY,
    trip: dict | None = None,
) -> discord.ui.LayoutView:
    if trip:
        body = (
            f"## 🕶️ Black Market\n{state.header_line()}\n"
            f"You're on the way to **{travel.label(trip['dest'])}**. "
            f"You land <t:{int(trip['arrive_at'])}:R>."
        )
    else:
        body = (
            f"## 🕶️ Black Market · {travel.label(home)}\n"
            f"{state.header_line()}\n"
            "The dealer only shows up after dark.\n\n"
            f"**Opens** <t:{state.next_night_ts()}:R> (<t:{state.next_night_ts()}:t>)"
        )
    return _container(discord.ui.TextDisplay(body), colour=colour)
