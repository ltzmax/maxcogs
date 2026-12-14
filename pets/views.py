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
import time
from typing import TYPE_CHECKING

import discord
from redbot.core import bank, commands
from redbot.core.utils.chat_formatting import humanize_list, humanize_number

from . import logic, perks
from .logic import ACTIONS, ITEMS
from .species import DEFAULT, SPECIES, Species


if TYPE_CHECKING:
    from .pets import Pets

ACCENT = discord.Colour(0x7C5CFF)
SICK = discord.Colour(0xE5484D)
GONE = discord.Colour(0x6B7280)
NEED_LINES = (
    ("hunger", "🍖", "Hunger"),
    ("thirst", "💧", "Thirst"),
    ("hygiene", "🧼", "Hygiene"),
    ("happiness", "💛", "Happiness"),
)
NEED_ACTION = {"hunger": "feed", "thirst": "water", "hygiene": "wash", "happiness": "play"}
MEDALS = ("🥇", "🥈", "🥉")


class _OwnedView(discord.ui.LayoutView):
    def __init__(self, ctx: commands.Context, *, timeout: float = 300) -> None:
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.user.id == self.ctx.author.id
            or interaction.user.id in self.ctx.bot.owner_ids
        ):
            return True
        await interaction.response.send_message("This menu isn't yours.", ephemeral=True)
        return False

    async def on_timeout(self) -> None:
        for item in self.walk_children():
            if hasattr(item, "disabled"):
                item.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


def _button(
    label: str, callback, *, style=discord.ButtonStyle.secondary, emoji=None, disabled=False
):
    btn = discord.ui.Button(label=label, style=style, emoji=emoji, disabled=disabled)
    btn.callback = callback
    return btn


def _message_view(text: str) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=GONE))
    return view


class PetView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.pet: dict | None = None
        self.sp: Species | None = None
        self.notice = ""
        self.stock: dict[str, int] = {}
        self.daily = False

    async def load(self) -> bool:
        pet, sp, event = await self.cog.roll_event(self.ctx.author)
        if pet is None:
            return False
        self.pet, self.sp, self.notice = pet, sp, event or ""
        self.stock = await self.cog.inventory(self.ctx.author)
        self.daily = await self.cog.daily_ready(self.ctx.author)
        self.render()
        return True

    def render(self) -> None:
        self.clear_items()
        pet = self.pet
        if not pet["alive"]:
            container = discord.ui.Container(accent_colour=GONE)
            self._dead(container)
        else:
            container = discord.ui.Container(accent_colour=SICK if logic.is_sick(pet) else ACCENT)
            self._alive(container)
        self.add_item(container)

    def _alive(self, c: discord.ui.Container) -> None:
        pet, sp = self.pet, self.sp
        age = logic.age_text(time.time() - pet["born"])
        worn = perks.ACCESSORIES.get(pet["extra"].get("accessory"))
        c.add_item(
            discord.ui.TextDisplay(
                f"## {sp.emoji} {pet['name']}{' ' + worn.emoji if worn else ''}\n"
                f"-# {sp.name} · Level {pet['level']} · Age {age}"
            )
        )

        if logic.is_sick(pet):
            at_zero = humanize_list([n for n in logic.NEEDS if n in pet["zero_since"]])
            die = int(logic.death_time(pet, sp))
            status = (
                f"⚠️ **Sick**: {at_zero} at 0. It will die <t:{die}:R> unless you take care of it."
            )
        elif pet["happiness"] < 25:
            status = "😟 Healthy, but very sad. Play with it."
        else:
            status = "✅ Healthy"
        c.add_item(discord.ui.TextDisplay(status))

        c.add_item(discord.ui.Separator())
        for key, emoji, label in NEED_LINES:
            a = ACTIONS[NEED_ACTION[key]]
            c.add_item(
                discord.ui.Section(
                    f"{emoji} `{label:<9}` {logic.bar(pet[key])} **{int(pet[key])}%**",
                    accessory=_button(
                        a.label,
                        self._action(a.key),
                        emoji=a.emoji,
                        style=discord.ButtonStyle.primary,
                    ),
                )
            )
        need = logic.xp_needed(pet["level"])
        c.add_item(
            discord.ui.TextDisplay(
                f"⭐ `{'Level ' + str(pet['level']):<9}` {logic.bar(pet['xp'] / need * 100)} **{pet['xp']}/{need} XP**"
            )
        )
        c.add_item(
            discord.ui.TextDisplay(
                "🎒 "
                + " · ".join(
                    f"{ITEMS[k].emoji} {ITEMS[k].label} **{self.stock.get(k, 0)}**"
                    for k in logic.shop_items(sp)
                )
            )
        )
        c.add_item(
            discord.ui.TextDisplay(
                f"🎓 Tricks **{len(perks.learned(pet['level']))}/{len(perks.TRICKS)}** · "
                f"🏅 Badges **{len(pet['extra']['badges'])}/{len(perks.BADGES)}**"
            )
        )

        if self.notice:
            c.add_item(discord.ui.Separator())
            c.add_item(discord.ui.TextDisplay(self.notice))

        c.add_item(discord.ui.Separator(visible=False))
        care = [
            _button("Treat", self._action("treat"), emoji="🍪"),
            _button("Pet", self._action("pet"), emoji="🤗"),
        ]
        if perks.learned(pet["level"]):
            care.append(_button("Trick", self._action("trick"), emoji="🎓"))
        if sp.home != "indoor":
            label, emoji = logic.display(ACTIONS["walk"], sp)
            care.append(_button(label, self._action("walk"), emoji=emoji))
        if logic.is_sick(pet):
            care.append(
                _button(
                    f"Vet · {humanize_number(logic.vet_price(sp))}",
                    self._vet,
                    emoji="🩺",
                    style=discord.ButtonStyle.danger,
                )
            )
        if self.daily:
            care.append(
                _button("Daily", self._daily, emoji="🎁", style=discord.ButtonStyle.success)
            )
        menus = [
            _button("Boutique", self._boutique, emoji="👗"),
            _button("Grocery", self._grocery, emoji="🛒"),
            _button("Refresh", self._refresh, emoji="🔄"),
        ]
        if len(care) + len(menus) <= 5:
            rows = [care + menus]
        else:
            rows = [care[i : i + 5] for i in range(0, len(care), 5)] + [menus]
        for buttons in rows:
            row = discord.ui.ActionRow()
            for button in buttons:
                row.add_item(button)
            c.add_item(row)

    def _dead(self, c: discord.ui.Container) -> None:
        pet, sp = self.pet, self.sp
        lived = logic.age_text(pet.get("died", time.time()) - pet["born"])
        reason = humanize_list([n for n in logic.NEEDS if n in pet["zero_since"]]) or "care"
        c.add_item(
            discord.ui.TextDisplay(
                f"## 🪦 {pet['name']}\n"
                f"-# {sp.emoji} {sp.name} · Reached level {pet['level']} · Lived {lived}"
            )
        )
        c.add_item(
            discord.ui.TextDisplay(
                f"{pet['name']} passed away after going too long without {reason}.\n"
                "You can adopt a new pet whenever you're ready."
            )
        )
        c.add_item(discord.ui.Separator(visible=False))
        row = discord.ui.ActionRow()
        row.add_item(
            _button("Adopt a new pet", self._shop, emoji="🐾", style=discord.ButtonStyle.success)
        )
        row.add_item(_button("Grocery", self._grocery, emoji="🛒"))
        c.add_item(row)

    def _action(self, key: str):
        async def callback(interaction: discord.Interaction) -> None:
            pet, sp, text = await self.cog.act(self.ctx.author, key)
            await self._show(interaction, pet, sp, text)

        return callback

    async def _vet(self, interaction: discord.Interaction) -> None:
        pet, sp, text = await self.cog.vet(self.ctx.author)
        await self._show(interaction, pet, sp, text or "")

    async def _daily(self, interaction: discord.Interaction) -> None:
        pet, sp, text = await self.cog.daily(self.ctx.author)
        await self._show(interaction, pet, sp, text or "")

    async def _refresh(self, interaction: discord.Interaction) -> None:
        pet, sp, _ = await self.cog.with_pet(self.ctx.author)
        await self._show(interaction, pet, sp, "")

    async def _show(self, interaction, pet, sp, notice: str) -> None:
        if pet is None:
            self.stop()
            await interaction.response.edit_message(
                view=_message_view("You don't have a pet anymore.")
            )
            return
        self.pet, self.sp, self.notice = pet, sp, notice
        self.stock = await self.cog.inventory(self.ctx.author)
        self.daily = await self.cog.daily_ready(self.ctx.author)
        self.render()
        await interaction.response.edit_message(view=self)

    async def _grocery(self, interaction: discord.Interaction) -> None:
        view = GroceryView(self.cog, self.ctx, back=True)
        await view.load()
        view.message = self.message
        self.stop()
        await interaction.response.edit_message(view=view)

    async def _boutique(self, interaction: discord.Interaction) -> None:
        view = BoutiqueView(self.cog, self.ctx)
        await view.load()
        view.message = self.message
        self.stop()
        await interaction.response.edit_message(view=view)

    async def _shop(self, interaction: discord.Interaction) -> None:
        shop = ShopView(self.cog, self.ctx)
        await shop.load()
        shop.message = self.message
        self.stop()
        await interaction.response.edit_message(view=shop)


class NameModal(discord.ui.Modal, title="Name your new pet"):
    name = discord.ui.TextInput(label="Name", min_length=1, max_length=24, placeholder="Rex")

    def __init__(self, shop: ShopView) -> None:
        super().__init__()
        self.shop = shop

    async def on_submit(self, interaction: discord.Interaction) -> None:
        shop = self.shop
        ok, text = await shop.cog.adopt(interaction.user, shop.selected, str(self.name))
        if not ok:
            await interaction.response.send_message(text, ephemeral=True)
            return
        panel = PetView(shop.cog, shop.ctx)
        await panel.load()
        panel.notice = text
        panel.render()
        panel.message = shop.message
        shop.stop()
        await interaction.response.edit_message(view=panel)


class ShopView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.selected = next(iter(SPECIES))
        self.balance = 0
        self.currency = "credits"

    async def load(self) -> None:
        self.balance = await bank.get_balance(self.ctx.author)
        self.currency = await bank.get_currency_name(self.ctx.guild)
        self.render()

    def render(self) -> None:
        self.clear_items()
        c = discord.ui.Container(accent_colour=ACCENT)
        sp = SPECIES[self.selected]
        c.add_item(
            discord.ui.TextDisplay(
                f"## 🛒 Pet shop\n-# Your balance: **{humanize_number(self.balance)}** {self.currency}"
            )
        )
        c.add_item(discord.ui.Separator())
        c.add_item(
            discord.ui.TextDisplay(
                f"### {sp.emoji} {sp.name} · {humanize_number(sp.price)} {self.currency}\n"
                f"{sp.blurb}\n\n"
                f"🍖 Needs food about every **{100 / sp.hunger:.0f}h**\n"
                f"💧 Needs water about every **{100 / sp.thirst:.0f}h**\n"
                f"🧼 Needs a wash about every **{100 / sp.hygiene:.0f}h**\n"
                f"🩺 Survives **{sp.grace}h** of neglect once a need runs out"
            )
        )
        c.add_item(discord.ui.Separator(visible=False))

        select = discord.ui.Select(
            placeholder="Choose an animal…",
            options=[
                discord.SelectOption(
                    label=f"{s.name} · {humanize_number(s.price)}",
                    value=s.key,
                    emoji=s.emoji,
                    default=s.key == self.selected,
                )
                for s in SPECIES.values()
            ],
        )
        select.callback = self._select
        row = discord.ui.ActionRow()
        row.add_item(select)
        c.add_item(row)

        adopt = discord.ui.ActionRow()
        can_buy = self.balance >= sp.price
        adopt.add_item(
            _button(
                "Adopt" if can_buy else "Not enough funds",
                self._adopt,
                emoji="🐾",
                style=discord.ButtonStyle.success,
                disabled=not can_buy,
            )
        )
        c.add_item(adopt)
        self.add_item(c)

    async def _select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        self.balance = await bank.get_balance(self.ctx.author)
        self.render()
        await interaction.response.edit_message(view=self)

    async def _adopt(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(NameModal(self))


class BuyModal(discord.ui.Modal, title="Grocery"):
    def __init__(self, view: GroceryView) -> None:
        super().__init__()
        self.grocery = view
        self.inputs: dict[str, discord.ui.TextInput] = {}
        for key in view.keys:
            item = ITEMS[key]
            field = discord.ui.TextInput(
                label=f"{item.label} ({humanize_number(item.price)} each)"[:45],
                default="0",
                min_length=1,
                max_length=3,
                required=False,
            )
            self.inputs[key] = field
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        amounts = {}
        for key, field in self.inputs.items():
            raw = str(field).strip() or "0"
            if not raw.isdigit():
                await interaction.response.send_message(
                    f"`{raw}` isn't a whole number. Use plain numbers like 5.", ephemeral=True
                )
                return
            amounts[key] = int(raw)
        ok, text = await self.grocery.cog.buy(interaction.user, amounts)
        if not ok:
            await interaction.response.send_message(text, ephemeral=True)
            return
        self.grocery.notice = text
        await self.grocery.load()
        await interaction.response.edit_message(view=self.grocery)


class GroceryView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context, *, back: bool = False) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.back = back
        self.notice = ""
        self.stock: dict[str, int] = {}
        self.keys: list[str] = []
        self.has_pet = False
        self.balance = 0
        self.currency = "credits"

    async def load(self) -> None:
        pet, sp, _ = await self.cog.with_pet(self.ctx.author)
        self.has_pet = bool(pet and pet["alive"])
        self.keys = logic.shop_items(sp if self.has_pet else None)
        self.stock = await self.cog.inventory(self.ctx.author)
        self.balance = await bank.get_balance(self.ctx.author)
        self.currency = await bank.get_currency_name(self.ctx.guild)
        self.render()

    def render(self) -> None:
        self.clear_items()
        c = discord.ui.Container(accent_colour=ACCENT)
        c.add_item(
            discord.ui.TextDisplay(
                f"## 🛒 Grocery\n-# Your balance: **{humanize_number(self.balance)}** {self.currency}"
            )
        )
        c.add_item(discord.ui.Separator())
        lines = [
            f"{ITEMS[k].emoji} **{ITEMS[k].label}** · {humanize_number(ITEMS[k].price)} {self.currency} each · you have **{self.stock.get(k, 0)}**"
            for k in self.keys
        ]
        c.add_item(discord.ui.TextDisplay("\n".join(lines)))
        notes = ["-# One unit is used each time you feed, water, wash or give a treat."]
        if self.has_pet:
            notes.append("-# Every animal only eats its own food.")
        else:
            notes.append("-# Adopt a pet to buy its food.")
        others = [
            f"{ITEMS[k].label} ×{n}"
            for k, n in self.stock.items()
            if n and k in ITEMS and k not in self.keys
        ]
        if others:
            notes.append("-# Also in your bag: " + ", ".join(others))
        c.add_item(discord.ui.TextDisplay("\n".join(notes)))
        if self.notice:
            c.add_item(discord.ui.Separator())
            c.add_item(discord.ui.TextDisplay(self.notice))
        c.add_item(discord.ui.Separator(visible=False))
        row = discord.ui.ActionRow()
        row.add_item(
            _button("Buy items", self._buy, emoji="🛒", style=discord.ButtonStyle.success)
        )
        if self.back:
            row.add_item(_button("Back to pet", self._back, emoji="↩️"))
        c.add_item(row)
        self.add_item(c)

    async def _buy(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(BuyModal(self))

    async def _back(self, interaction: discord.Interaction) -> None:
        panel = PetView(self.cog, self.ctx)
        if not await panel.load():
            self.stop()
            await interaction.response.edit_message(
                view=_message_view("You don't have a pet anymore.")
            )
            return
        panel.message = self.message
        self.stop()
        await interaction.response.edit_message(view=panel)


class BoutiqueView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.pet: dict | None = None
        self.owned: set[str] = set()
        self.notice = ""
        self.balance = 0
        self.currency = "credits"

    async def load(self) -> None:
        self.pet, _, _ = await self.cog.with_pet(self.ctx.author)
        stock = await self.cog.db.inventory(self.ctx.author.id)
        self.owned = {k for k in perks.ACCESSORIES if stock.get(f"acc_{k}", 0) > 0}
        self.balance = await bank.get_balance(self.ctx.author)
        self.currency = await bank.get_currency_name(self.ctx.guild)
        self.render()

    def shelf(self) -> list[perks.Accessory]:
        return [a for a in perks.ACCESSORIES.values() if perks.in_season(a) or a.key in self.owned]

    def render(self) -> None:
        self.clear_items()
        c = discord.ui.Container(accent_colour=ACCENT)
        if not self.pet or not self.pet["alive"]:
            c.add_item(
                discord.ui.TextDisplay("## 👗 Boutique\nYou need a living pet to shop for it.")
            )
            row = discord.ui.ActionRow()
            row.add_item(_button("Back to pet", self._back, emoji="↩️"))
            c.add_item(row)
            self.add_item(c)
            return

        worn_key = self.pet["extra"].get("accessory")
        worn = perks.ACCESSORIES.get(worn_key)
        c.add_item(
            discord.ui.TextDisplay(
                f"## 👗 Boutique\n-# Your balance: **{humanize_number(self.balance)}** {self.currency}"
            )
        )
        c.add_item(discord.ui.Separator())
        lines = [
            f"**{self.pet['name']}** is wearing: {worn.emoji + ' ' + worn.label if worn else 'nothing'}"
        ]
        for a in self.shelf():
            status = (
                "owned" if a.key in self.owned else f"{humanize_number(a.price)} {self.currency}"
            )
            lines.append(f"{a.emoji} **{a.label}** · {status}")
        c.add_item(discord.ui.TextDisplay("\n".join(lines)))
        if self.notice:
            c.add_item(discord.ui.Separator())
            c.add_item(discord.ui.TextDisplay(self.notice))
        c.add_item(discord.ui.Separator(visible=False))

        select = discord.ui.Select(
            placeholder="Buy or wear an accessory…",
            options=[
                discord.SelectOption(
                    label=f"{a.label} · {'owned' if a.key in self.owned else humanize_number(a.price)}",
                    value=a.key,
                    emoji=a.emoji,
                    default=a.key == worn_key,
                )
                for a in self.shelf()
            ],
        )
        select.callback = self._pick
        pick = discord.ui.ActionRow()
        pick.add_item(select)
        c.add_item(pick)

        row = discord.ui.ActionRow()
        row.add_item(_button("Take off", self._take_off, emoji="🧺", disabled=worn is None))
        row.add_item(_button("Back to pet", self._back, emoji="↩️"))
        c.add_item(row)
        self.add_item(c)

    async def _pick(self, interaction: discord.Interaction) -> None:
        _, _, text = await self.cog.wear(self.ctx.author, interaction.data["values"][0])
        await self._refresh(interaction, text)

    async def _take_off(self, interaction: discord.Interaction) -> None:
        _, _, text = await self.cog.wear(self.ctx.author, None)
        await self._refresh(interaction, text)

    async def _refresh(self, interaction: discord.Interaction, text: str | None) -> None:
        self.notice = text or ""
        await self.load()
        await interaction.response.edit_message(view=self)

    async def _back(self, interaction: discord.Interaction) -> None:
        panel = PetView(self.cog, self.ctx)
        if not await panel.load():
            self.stop()
            await interaction.response.edit_message(
                view=_message_view("You don't have a pet anymore.")
            )
            return
        panel.message = self.message
        self.stop()
        await interaction.response.edit_message(view=panel)


class TopView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.order = "level"
        self.rows: list[tuple[dict, discord.Member]] = []

    async def load(self) -> None:
        found = await self.cog.db.top(self.order, 100)
        members = ((r, self.ctx.guild.get_member(r["user_id"])) for r in found)
        self.rows = [(r, m) for r, m in members if m][:10]
        self.render()

    def render(self) -> None:
        self.clear_items()
        c = discord.ui.Container(accent_colour=ACCENT)
        title = "Highest level" if self.order == "level" else "Longest living"
        c.add_item(discord.ui.TextDisplay(f"## 🏆 Pet leaderboard\n-# {title} in this server"))
        c.add_item(discord.ui.Separator())
        now = time.time()
        lines = []
        for i, (r, member) in enumerate(self.rows):
            rank = MEDALS[i] if i < len(MEDALS) else f"`{i + 1}.`"
            sp = SPECIES.get(r["species"], DEFAULT)
            stat = (
                f"level **{r['level']}**"
                if self.order == "level"
                else f"lived **{logic.age_text(now - r['born'])}**"
            )
            lines.append(f"{rank} {sp.emoji} **{r['name']}** · {member.display_name} · {stat}")
        c.add_item(discord.ui.TextDisplay("\n".join(lines) or "No pets here yet."))
        c.add_item(discord.ui.Separator(visible=False))
        row = discord.ui.ActionRow()
        row.add_item(
            _button(
                "Highest level",
                self._switch("level"),
                emoji="⭐",
                style=(
                    discord.ButtonStyle.primary
                    if self.order == "level"
                    else discord.ButtonStyle.secondary
                ),
            )
        )
        row.add_item(
            _button(
                "Longest living",
                self._switch("age"),
                emoji="⏳",
                style=(
                    discord.ButtonStyle.primary
                    if self.order == "age"
                    else discord.ButtonStyle.secondary
                ),
            )
        )
        c.add_item(row)
        self.add_item(c)

    def _switch(self, order: str):
        async def callback(interaction: discord.Interaction) -> None:
            self.order = order
            await self.load()
            await interaction.response.edit_message(view=self)

        return callback


class ReleaseView(_OwnedView):
    def __init__(self, cog: Pets, ctx: commands.Context, pet: dict, sp: Species) -> None:
        super().__init__(ctx, timeout=60)
        self.cog = cog
        c = discord.ui.Container(accent_colour=SICK)
        c.add_item(
            discord.ui.TextDisplay(
                f"## Release {sp.emoji} {pet['name']}?\n"
                "It will leave for good and you won't get a refund. This can't be undone."
            )
        )
        row = discord.ui.ActionRow()
        row.add_item(_button("Release", self._release, style=discord.ButtonStyle.danger))
        row.add_item(_button("Keep", self._keep, style=discord.ButtonStyle.secondary))
        c.add_item(row)
        self.add_item(c)

    async def _release(self, interaction: discord.Interaction) -> None:
        await self.cog.release(self.ctx.author)
        self.stop()
        await interaction.response.edit_message(
            view=_message_view("Your pet has been released. Take care of it out there.")
        )

    async def _keep(self, interaction: discord.Interaction) -> None:
        self.stop()
        await interaction.response.edit_message(view=_message_view("Good choice. Your pet stays."))


def stats_view(s: dict) -> discord.ui.LayoutView:
    t, n = s["totals"], s["counters"]
    best = s["best"]
    top = (
        f"{SPECIES.get(best['species'], DEFAULT).emoji} **{best['name']}** (level {best['level']})"
        if best
        else "none"
    )
    overview = (
        "## 📊 Pet statistics\n"
        f"🐾 **Pets:** {t['alive']} alive · {t['sick']} sick · {t['dead']} dead (not yet replaced)\n"
        f"📈 **Lifetime:** {n.get('adopted', 0)} adopted · {n.get('died', 0)} died · "
        f"{n.get('released', 0)} released\n"
        f"⭐ **Levels:** average {t['level'] or 0:.1f} · highest {top}"
    )
    needs = (
        f"🍖 **{t['hunger'] or 0:.0f}%** · 💧 **{t['thirst'] or 0:.0f}%** · "
        f"🧼 **{t['hygiene'] or 0:.0f}%** · 💛 **{t['happiness'] or 0:.0f}%**"
    )
    activity = (
        f"🦮 **{n.get('walks', 0)}** walks · 🩺 **{n.get('vets', 0)}** vet visits · "
        f"🎁 **{n.get('dailies', 0)}** daily claims\n"
        f"🎒 **{s['items']}** items in bags · 🪦 **{s['graves']}** graveyard entries · "
        f"🔔 **{s['reminders']}** with reminders on"
    )
    breakdown = (
        "\n".join(
            f"{SPECIES.get(r['species'], DEFAULT).emoji} {SPECIES.get(r['species'], DEFAULT).name}: "
            f"**{r['alive']}** alive · {r['dead']} dead"
            for r in s["species"]
        )
        or "No pets yet."
    )
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(overview),
            discord.ui.Separator(),
            discord.ui.TextDisplay(f"**Average needs of living pets**\n{needs}"),
            discord.ui.Separator(),
            discord.ui.TextDisplay(f"**Activity**\n{activity}"),
            discord.ui.Separator(),
            discord.ui.TextDisplay(f"**By animal**\n{breakdown}"),
            discord.ui.TextDisplay("-# Lifetime counts start from the update that added them."),
            accent_colour=ACCENT,
        )
    )
    return view


def show_view(pet: dict, sp: Species, owner: discord.Member) -> discord.ui.LayoutView:
    worn = perks.ACCESSORIES.get(pet["extra"].get("accessory"))
    head = (
        f"## {sp.emoji} {pet['name']}{' ' + worn.emoji if worn else ''}\n"
        f"-# {sp.name} · owned by {owner.display_name}"
    )
    if not pet["alive"]:
        lived = logic.age_text(pet.get("died", time.time()) - pet["born"])
        body = f"🪦 Passed away at level **{pet['level']}** after **{lived}**."
        colour = GONE
    else:
        owned = pet["extra"]["badges"]
        badges = " ".join(b.emoji for b in perks.BADGES if b.key in owned) or "No badges yet"
        status = "⚠️ Sick" if logic.is_sick(pet) else "✅ Healthy"
        body = (
            f"{status}\n"
            f"⭐ Level **{pet['level']}** · Age **{logic.age_text(time.time() - pet['born'])}**\n"
            f"🎓 Tricks **{len(perks.learned(pet['level']))}/{len(perks.TRICKS)}**\n"
            f"🏅 Badges {badges}"
        )
        colour = SICK if logic.is_sick(pet) else ACCENT
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(head),
            discord.ui.Separator(),
            discord.ui.TextDisplay(body),
            accent_colour=colour,
        )
    )
    return view
