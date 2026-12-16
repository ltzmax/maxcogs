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
from ..systems import city, seasonal, travel, treasury
from .base import OwnedView, _short


def _minutes(value: int) -> str:
    if value < 60:
        return f"{value}m"
    hours, rest = divmod(value, 60)
    return f"{hours}h {rest}m" if rest else f"{hours}h"


class _DestSelect(discord.ui.Select):
    def __init__(self, view: "TravelView"):
        options = []
        for key, entry in travel.CITIES.items():
            if key == view.home:
                continue
            km = travel.distance_km(view.home, key)
            options.append(
                discord.SelectOption(
                    label=f"{entry.name}, {entry.state}",
                    value=key,
                    emoji=entry.emoji,
                    description=f"{entry.pop:,} people · {km:,.0f} km",
                    default=key == view.dest,
                )
            )
        super().__init__(
            placeholder="Choose a destination...", options=options, disabled=view.locked
        )
        self.travel_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        self.travel_view.dest = self.values[0]
        self.travel_view.notice = None
        self.travel_view._build()
        await interaction.response.edit_message(view=self.travel_view)


class _GoBtn(discord.ui.Button):
    def __init__(self, view: "TravelView", mode: str, label: str, disabled: bool):
        entry = travel.MODES[mode]
        super().__init__(
            label=label,
            emoji=entry.emoji,
            style=discord.ButtonStyle.danger if mode == "car" else discord.ButtonStyle.primary,
            disabled=disabled,
        )
        self.travel_view = view
        self.mode = mode

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.travel_view
        ok, result = await trips.depart(
            view.cog, interaction.user, view.dest, self.mode, interaction.channel
        )
        if not ok:
            view.notice = f"❌ {result}"
        else:
            trip = result["trip"]
            view.trip = trip
            view.notice = (
                f"{travel.MODES[self.mode].emoji} You're on the way to "
                f"**{travel.label(trip['dest'])}**. You land <t:{int(trip['arrive_at'])}:R>."
            )
            view.balance = await bank.get_balance(interaction.user)
        await view.refresh()
        await interaction.response.edit_message(view=view)


class _RefreshBtn(discord.ui.Button):
    def __init__(self, view: "TravelView"):
        super().__init__(label="Refresh", emoji="🔄", style=discord.ButtonStyle.secondary)
        self.travel_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.travel_view.refresh()
        await interaction.response.edit_message(view=self.travel_view)


class TravelView(OwnedView):
    def __init__(self, cog, ctx: commands.Context):
        super().__init__(cog, ctx, timeout=180)
        self.home = travel.DEFAULT_CITY
        self.trip: dict | None = None
        self.dest: str | None = None
        self.notice: str | None = None
        self.balance = 0
        self.currency = "credits"
        self.has_car = False
        self.risk = 0
        self.pool = 0
        self.busy = False
        self.jailed = False
        self.discount = 0.0

    @property
    def locked(self) -> bool:
        return bool(self.trip) or self.busy or self.jailed

    @classmethod
    async def create(cls, cog, ctx: commands.Context) -> "TravelView":
        view = cls(cog, ctx)
        view.currency = await bank.get_currency_name(ctx.guild)
        await view.refresh()
        view.set_colour(await ctx.embed_colour())
        return view

    async def refresh(self) -> None:
        member = self.ctx.author
        self.home, self.trip = await trips.status(self.cog, member)
        user_config = self.cog.config.user(member)
        self.balance = await bank.get_balance(member)
        inventory = await user_config.inventory()
        self.has_car = inventory.get(travel.STOLEN_CAR, 0) > 0
        self.risk = await user_config.car_risk()
        self.pool = await treasury.get(self.cog, member.guild, self.home)
        self.busy = bool(await user_config.active_heist())
        self.jailed = await self.cog._is_in_jail(member)
        self.discount = seasonal.travel_discount(
            (await city.get_state(self.cog, member)).theme_keys
        )
        if self.dest == self.home:
            self.dest = None
        self._build()

    def _build(self) -> None:
        self.clear_items()
        here = travel.get(self.home)
        lines = [
            "## 🧭 Travel",
            f"📍 **{travel.label(self.home)}** · {here.pop:,} people\n*{here.blurb}*",
            f"-# Police x{travel.police_mult(self.home):.2f} · Rewards x{travel.reward_mult(self.home):.2f}"
            f" · 🏛️ Treasury {self.pool:,} {self.currency} · Balance {self.balance:,}",
            "**Known for:** " + ", ".join(h.replace("_", " ").title() for h in here.focus),
        ]
        if self.discount:
            lines.append(f"-# 🎟️ Seasonal offer: tickets {round(self.discount * 100)}% off")
        if self.trip:
            dest = travel.MODES[self.trip["mode"]].emoji
            lines.append(
                f"\n{dest} **On the way to {travel.label(self.trip['dest'])}**, "
                f"landing <t:{int(self.trip['arrive_at'])}:R>."
            )
        elif self.busy:
            lines.append("\n⏳ You can't travel while a heist is running.")
        elif self.jailed:
            lines.append("\n⛓️ You can't travel from behind bars.")
        parts: list = [discord.ui.TextDisplay("\n".join(lines))]

        if self.dest and not self.trip:
            target = travel.get(self.dest)
            quotes = travel.quote(self.home, self.dest, self.discount)
            fly, train, car = quotes["flight"], quotes["train"], quotes["car"]
            chance = int(travel.bust_chance(self.risk if self.has_car else 0) * 100)
            parts.append(discord.ui.Separator())
            parts.append(
                discord.ui.TextDisplay(
                    f"### {target.emoji} {travel.label(self.dest)}\n"
                    f"{target.blurb}\n"
                    f"-# Police x{travel.police_mult(self.dest):.2f} · "
                    f"Rewards x{travel.reward_mult(self.dest):.2f} · "
                    f"Specialties: {', '.join(h.replace('_', ' ').title() for h in target.focus)}\n\n"
                    f"✈️ **Flight** {fly.cost:,} {self.currency} · {_minutes(fly.minutes)}\n"
                    f"🚆 **Train** {train.cost:,} {self.currency} · {_minutes(train.minutes)}\n"
                    f"🚗 **Drive** free · {_minutes(car.minutes)} · "
                    + (
                        f"{chance}% bust risk"
                        if self.has_car
                        else "needs a stolen Street Car (`heist start street_car`)"
                    )
                )
            )
        if self.notice:
            parts.append(discord.ui.Separator())
            parts.append(discord.ui.TextDisplay(self.notice))
        parts.append(discord.ui.Separator(visible=False))
        parts.append(discord.ui.ActionRow(_DestSelect(self)))

        ready = bool(self.dest) and not self.locked
        quotes = travel.quote(self.home, self.dest, self.discount) if self.dest else None
        fly_label = f"Fly · {_short(quotes['flight'].cost)}" if quotes else "Fly"
        train_label = f"Train · {_short(quotes['train'].cost)}" if quotes else "Train"
        parts.append(
            discord.ui.ActionRow(
                _GoBtn(self, "flight", fly_label, not ready),
                _GoBtn(self, "train", train_label, not ready),
                _GoBtn(self, "car", "Drive · free", not ready or not self.has_car),
                _RefreshBtn(self),
            )
        )
        self.add_item(discord.ui.Container(*parts))
