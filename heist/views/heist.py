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
import datetime

import discord
from redbot.core import bank, commands

from ..core.handlers import begin_heist
from ..core.utils import HEIST_CATEGORIES, HEISTS, ITEMS, fmt, item_summary
from ..systems import city
from ..systems.leveling import level_success_bonus
from ..systems.planning import APPROACHES, GETAWAYS, compute_odds, driver_cost
from .base import OwnedView, _container, _duration_text, _risk_indicator, _short
from .confirm import _ConfirmDebtView


class _CategoryBtn(discord.ui.Button):
    def __init__(self, view: "HeistView", key: str):
        label, emoji, _ = HEIST_CATEGORIES[key]
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.primary
            if view.category == key
            else discord.ButtonStyle.secondary,
        )
        self.heist_view = view
        self.key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        self.heist_view.category = self.key
        self.heist_view.notice = None
        self.heist_view._build()
        await interaction.response.edit_message(view=self.heist_view)


class _TargetSelect(discord.ui.Select):
    def __init__(self, view: "HeistView", names: list[str]):
        options = []
        for name in names:
            data = view.heists[name]
            ready = view.ready_ts(name) is None
            need = view.need(name)
            if need:
                status = f"🔒 Unlocks at level {need}"
            else:
                status = (
                    f"{_risk_indicator(data['police_chance'], data['risk'])} · "
                    f"{'Ready' if ready else 'On cooldown'}"
                )
            options.append(
                discord.SelectOption(
                    label=fmt(name),
                    value=name,
                    emoji="🔒" if need else data["emoji"],
                    description=status,
                )
            )
        super().__init__(placeholder="Pick a target...", options=options)
        self.heist_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        name = self.values[0]
        need = self.heist_view.need(name)
        if need:
            self.heist_view.notice = f"🔒 {fmt(name)} unlocks at **level {need}**. You're level {self.heist_view.level}."
            self.heist_view._build()
            return await interaction.response.edit_message(view=self.heist_view)
        ready = self.heist_view.ready_ts(name)
        if ready is not None:
            self.heist_view.notice = f"⏳ {fmt(name)} is on cooldown. Ready <t:{ready}:R>."
            self.heist_view._build()
            return await interaction.response.edit_message(view=self.heist_view)
        self.heist_view.target = name
        self.heist_view.notice = None
        await self.heist_view.refresh_odds()
        self.heist_view._build()
        await interaction.response.edit_message(view=self.heist_view)


class _ApproachSelect(discord.ui.Select):
    def __init__(self, view: "HeistView"):
        options = [
            discord.SelectOption(
                label=a.label,
                value=key,
                emoji=a.emoji,
                description=a.blurb[:100],
                default=view.approach == key,
            )
            for key, a in APPROACHES.items()
        ]
        super().__init__(placeholder="Approach", options=options)
        self.heist_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        self.heist_view.approach = self.values[0]
        await self.heist_view.refresh_odds()
        self.heist_view._build()
        await interaction.response.edit_message(view=self.heist_view)


class _GetawaySelect(discord.ui.Select):
    def __init__(self, view: "HeistView"):
        data = view.heists[view.target]
        options = []
        for key, g in GETAWAYS.items():
            blurb = g.blurb
            if g.paid:
                blurb = f"Fee {_short(driver_cost(data, view.target))}. Police rarely catch you."
            options.append(
                discord.SelectOption(
                    label=g.label,
                    value=key,
                    emoji=g.emoji,
                    description=blurb[:100],
                    default=view.getaway == key,
                )
            )
        super().__init__(placeholder="Getaway", options=options)
        self.heist_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        self.heist_view.getaway = self.values[0]
        await self.heist_view.refresh_odds()
        self.heist_view._build()
        await interaction.response.edit_message(view=self.heist_view)


class _BackBtn(discord.ui.Button):
    def __init__(self, view: "HeistView"):
        super().__init__(label="Back", emoji="◀️", style=discord.ButtonStyle.secondary)
        self.heist_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        self.heist_view.target = None
        self.heist_view.notice = None
        self.heist_view._build()
        await interaction.response.edit_message(view=self.heist_view)


class _GoBtn(discord.ui.Button):
    def __init__(self, view: "HeistView"):
        super().__init__(label="Start Heist", emoji="🚀", style=discord.ButtonStyle.danger)
        self.heist_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.heist_view.start(interaction)


class HeistView(OwnedView):
    def __init__(self, cog, ctx, state, heists, cooldowns, level, currency):
        super().__init__(cog, ctx, timeout=180)
        self.state = state
        self.heists = heists
        self.cooldowns = cooldowns
        self.level = level
        self.currency = currency
        self.category = "street"
        self.target: str | None = None
        self.approach = "balanced"
        self.getaway = "car"
        self.odds: dict | None = None
        self.notice: str | None = None
        self._build()

    @classmethod
    async def create(cls, cog, ctx: commands.Context) -> "HeistView":
        state = await city.get_state(cog, ctx.author)
        heists = {
            name: await cog.get_heist_settings(name)
            for name in HEISTS
            if not HEISTS[name].get("crew_size")
            and (not HEISTS[name].get("theme") or HEISTS[name]["theme"] in state.theme_keys)
        }
        cooldowns = await cog.config.user(ctx.author).heist_cooldowns()
        level = await cog.config.user(ctx.author).level()
        currency = await bank.get_currency_name(ctx.guild)
        view = cls(cog, ctx, state, heists, cooldowns, level, currency)
        view.locks = await cog.config.level_locks()
        view.set_colour(await ctx.embed_colour())
        return view

    def need(self, name: str) -> int:
        need = self.heists[name].get("min_level", 1) if getattr(self, "locks", True) else 0
        return need if self.level < need else 0

    def _event_names(self) -> list[str]:
        return [n for n in HEIST_CATEGORIES["event"][2] if n in self.heists]

    def ready_ts(self, name: str) -> int | None:
        last = self.cooldowns.get(name)
        if not last:
            return None
        ready = last + self.heists[name]["cooldown"].total_seconds()
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        return int(ready) if ready > now else None

    async def refresh_odds(self) -> None:
        self.odds = await compute_odds(
            self.cog,
            self.ctx.author,
            self.target,
            self.heists[self.target],
            self.state,
            self.approach,
            self.getaway,
        )

    def _build(self) -> None:
        self.clear_items()
        if self.target is None:
            self._build_list()
        else:
            self._build_plan()

    def _build_list(self) -> None:
        if self.category == "event" and not self._event_names():
            self.category = "street"
        label, emoji, names = HEIST_CATEGORIES[self.category]
        names = [n for n in names if n in self.heists]
        bonus = int(level_success_bonus(self.level) * 100)
        lines = []
        for name in names:
            data = self.heists[name]
            mods = city.phase_modifiers(name, self.state)
            low = max(2, min(97, data["min_success"] + bonus + mods.success_add))
            high = max(2, min(97, data["max_success"] + bonus + mods.success_add))
            entry = ITEMS.get(name)
            if entry and entry[1].get("type") == "loot":
                reward = f"loot {_short(entry[1]['min_sell'])}-{_short(entry[1]['max_sell'])}"
            elif data.get("treasury"):
                reward = f"{data['min_reward']}-{data['max_reward']}% of the city treasury"
            else:
                reward = (
                    f"{_short(int(data['min_reward'] * mods.reward_mult))}-"
                    f"{_short(int(data['max_reward'] * mods.reward_mult))}"
                )
            ready = self.ready_ts(name)
            status = "✅ Ready" if ready is None else f"⏳ <t:{ready}:R>"
            star = " ✨" if city.favourable(name, self.state) else ""
            lines.append(
                f"{data['emoji']} **{fmt(name)}** {city.time_icon(name)}{star} · "
                f"{_risk_indicator(data['police_chance'], data['risk'])}\n"
                f"-# 💰 {reward} · 🎯 {low}-{high}% · "
                f"⏱️ {_duration_text(data['duration'].total_seconds())} · {status}"
            )
        header = f"## 🎯 Pick a target - {emoji} {label}\n{self.state.header_line()}"
        if self.notice:
            header += f"\n⚠️ {self.notice}"
        footer = (
            "-# 🌙 pays best at night, ☀️ by day, 🌗 any time. ✨ means the bonus is active now. "
            "Success includes your level bonus and the current city."
        )
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(header),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines)),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    *[_CategoryBtn(self, key) for key in HEIST_CATEGORIES if key != "event"]
                ),
                *(
                    [discord.ui.ActionRow(_CategoryBtn(self, "event"))]
                    if self._event_names()
                    else []
                ),
                discord.ui.ActionRow(_TargetSelect(self, names)),
                discord.ui.TextDisplay(footer),
            )
        )

    def _build_plan(self) -> None:
        data = self.heists[self.target]
        odds = self.odds
        mods = odds["mods"]
        reward = (
            f"loot {_short(odds['reward_low'])}-{_short(odds['reward_high'])}"
            if odds["is_loot"]
            else f"{odds['reward_low']:,}-{odds['reward_high']:,} {self.currency}"
        )
        duration = data["duration"].total_seconds() * odds["duration_scale"]
        lines = [
            f"🎯 **Success** {odds['success_low'] * 100:.0f}-{odds['success_high'] * 100:.0f}%",
            f"🚨 **Police** {odds['police'] * 100:.0f}%  ·  🌡️ Heat {odds['heat']}",
            f"💰 **Reward** {reward}",
            f"💸 **Risk** lose up to {int(data['max_loss'] * mods.loss_mult):,} {self.currency}",
            f"⏱️ **Duration** {_duration_text(duration)}",
        ]
        if odds["tool"]:
            lines.append(f"🔧 {fmt(odds['tool'])} equipped ({item_summary(odds['tool'])})")
        if odds["consumable"]:
            lines.append(
                f"💊 {fmt(odds['consumable'])} equipped ({item_summary(odds['consumable'])})"
            )
        header = (
            f"## {data['emoji']} {fmt(self.target)} {city.time_icon(self.target)}\n"
            f"{self.state.header_line()}\n"
            f"-# Plan your approach and getaway, then go."
        )
        if self.notice:
            header += f"\n⚠️ {self.notice}"
        parts: list = [
            discord.ui.TextDisplay(header),
            discord.ui.Separator(),
            discord.ui.TextDisplay("\n".join(lines)),
        ]
        if mods.tags:
            parts.append(discord.ui.TextDisplay("-# " + " · ".join(dict.fromkeys(mods.tags))))
        parts += [
            discord.ui.Separator(),
            discord.ui.ActionRow(_ApproachSelect(self)),
            discord.ui.ActionRow(_GetawaySelect(self)),
            discord.ui.ActionRow(_BackBtn(self), _GoBtn(self)),
        ]
        self.add_item(discord.ui.Container(*parts))

    async def start(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        user = interaction.user
        data = self.heists[self.target]
        tax_agreed = False
        balance = await bank.get_balance(user)
        if balance < data["max_loss"]:
            confirm = _ConfirmDebtView(user, timeout=60)
            tax = int(data["max_loss"] * 0.2)
            prompt = await interaction.followup.send(
                f"⚠️ Your balance ({balance:,} {self.currency}) is too low to cover a loss of up to "
                f"{data['max_loss']:,} {self.currency}.\n"
                f"If you fail you may owe up to **{data['max_loss'] + tax:,}** (including 20% tax).",
                view=confirm,
                ephemeral=True,
                wait=True,
            )
            confirm.message = prompt
            await confirm.wait()
            if not confirm.confirmed:
                with contextlib.suppress(discord.HTTPException):
                    await prompt.edit(content="Heist cancelled.", view=None)
                return
            tax_agreed = True

        ok, info = await begin_heist(
            self.cog,
            user,
            interaction.channel,
            self.target,
            self.approach,
            self.getaway,
            tax_agreed,
        )
        if not ok:
            self.notice = info
            self.cooldowns = await self.cog.config.user(user).heist_cooldowns()
            self._build()
            return await interaction.edit_original_response(view=self)

        odds = info["odds"]
        incidents = 0 if info["duration"] < 120 else (1 if info["duration"] <= 480 else 2)
        lines = [
            f"**Results** <t:{info['end_ts']}:R> (<t:{info['end_ts']}:t>)",
            f"🎯 **Success** {odds['success_low'] * 100:.0f}-{odds['success_high'] * 100:.0f}%",
            f"🚨 **Police** {odds['police'] * 100:.0f}%",
        ]
        if info["cost"]:
            lines.append(f"🚘 Driver fee paid: {info['cost']:,} {self.currency}")
        if incidents:
            lines.append(
                f"-# ⚠️ Expect {incidents} decision{'s' if incidents > 1 else ''} on the way. Stay close."
            )
        started = _container(
            discord.ui.TextDisplay(
                f"## {data['emoji']} {fmt(self.target)} - In Progress\n"
                f"{user.mention} is in. No turning back now."
            ),
            discord.ui.Separator(),
            discord.ui.TextDisplay("\n".join(lines)),
            discord.ui.TextDisplay(
                "-# " + " · ".join(dict.fromkeys(odds["mods"].tags))
                if odds["mods"].tags
                else "-# No special conditions."
            ),
            colour=self.colour,
        )
        self.stop()
        await interaction.edit_original_response(view=started)
