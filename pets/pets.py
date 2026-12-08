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

import asyncio
import random
import re
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable

import discord
from discord.ext import tasks
from red_commons.logging import getLogger
from redbot.core import Config, bank, commands
from redbot.core.bot import Red
from redbot.core.data_manager import cog_data_path
from redbot.core.errors import BalanceTooHigh
from redbot.core.utils.chat_formatting import humanize_list, humanize_number

from . import logic, perks
from .logic import ACTIONS, ITEMS, apply_action, check_action, new_pet, settle
from .species import DEFAULT, EMOJI, SPECIES, Species
from .storage import Storage
from .views import (
    GONE,
    SICK,
    BoutiqueView,
    GroceryView,
    PetView,
    ReleaseView,
    ShopView,
    TopView,
    show_view,
    stats_view,
)


log = getLogger("red.maxcogs.pets")

GRAVEYARD_KEEP = 10
CUSTOM_EMOJI = re.compile(r"<a?:\w{2,32}:\d{17,20}>")
EXTRA_EMOJI_KEYS = ("water", "soap", "treat")


def _clean_name(raw: str) -> str:
    name = re.sub(r"[*_~|`>#\\]", "", raw)
    name = re.sub(r"\s+", " ", name).strip()
    return discord.utils.escape_mentions(name)[:24]


def _valid_emoji(value: str) -> bool:
    if CUSTOM_EMOJI.fullmatch(value):
        return True
    return not value.isascii() and len(value) <= 12 and not value.isspace()


def _default_icon(key: str) -> str:
    return SPECIES[key].icon if key in SPECIES else ITEMS[key].icon


class Pets(commands.Cog):
    """Adopt a pet and care for it. Feed it, walk it, dress it up, teach it tricks and earn badges while it levels up with you."""

    __author__ = "MAX"
    __version__ = "1.0.0"
    __docs__ = "https://github.com/ltzmax/maxcogs/blob/master/docs/Pets.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self.config = Config.get_conf(self, identifier=0x9E7500, force_registration=True)
        self.config.register_global(emojis={})
        self.config.register_user(pet=None, graveyard=[], inventory={})
        self.config.register_member(pet=None, graveyard=[])
        self.db = Storage(cog_data_path(self) / "pets.db")
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._checked: set[int] = set()

    async def cog_load(self) -> None:
        EMOJI.update(await self.config.emojis())
        await self.db.start()
        await self._backfill()
        self._reminder_loop.start()

    def cog_unload(self) -> None:
        self._reminder_loop.cancel()
        self.db.close()
        EMOJI.clear()

    async def _backfill(self) -> None:
        for user_id, pet in await self.db.unscheduled():
            sp = SPECIES.get(pet["species"], DEFAULT)
            await self.db.set_schedule(user_id, logic.next_sick(pet, sp), logic.deadline(pet, sp))

    def format_help_for_context(self, ctx: commands.Context) -> str:
        pre = super().format_help_for_context(ctx)
        return f"{pre}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        await self.db.delete_user(user_id)
        await self.config.user_from_id(user_id).clear()
        for guild_id, members in (await self.config.all_members()).items():
            if user_id in members:
                await self.config.member_from_ids(guild_id, user_id).clear()

    def _lock(self, member: discord.Member) -> asyncio.Lock:
        return self._locks[member.id]

    async def _migrate(self, member: discord.Member) -> None:
        if member.id in self._checked:
            return
        member_conf = self.config.member(member)
        pet, grave = await member_conf.pet(), await member_conf.graveyard()
        if pet:
            await self.db.import_user(member.id, pet, {}, grave)
            await member_conf.clear()
        user_conf = self.config.user(member)
        data = await user_conf.all()
        if data["pet"] or data["inventory"] or data["graveyard"]:
            await self.db.import_user(member.id, data["pet"], data["inventory"], data["graveyard"])
            await user_conf.clear()
        pet = await self.db.get_pet(member.id)
        if pet:
            await self.db.convert_item(
                member.id, "food", SPECIES.get(pet["species"], DEFAULT).food
            )
        self._checked.add(member.id)

    async def inventory(self, member: discord.Member) -> dict[str, int]:
        inv = await self.db.inventory(member.id)
        return {key: int(inv.get(key, 0)) for key in ITEMS}

    async def with_pet(
        self,
        member: discord.Member,
        fn: Callable[[dict, Species, float], Awaitable[object]] | None = None,
    ) -> tuple[dict | None, Species | None, object]:
        async with self._lock(member):
            await self._migrate(member)
            return await self._update(member.id, fn)

    async def _update(self, user_id: int, fn=None) -> tuple[dict | None, Species | None, object]:
        pet = await self.db.get_pet(user_id)
        if not pet:
            return None, None, None
        sp = SPECIES.get(pet["species"], DEFAULT)
        now = time.time()
        died = settle(pet, sp, now)
        result = await fn(pet, sp, now) if fn else None
        logic.sync_warning(pet, sp, now)
        await self.db.save_pet(
            user_id,
            pet,
            logic.next_sick(pet, sp) if pet["alive"] else None,
            logic.deadline(pet, sp) if pet["alive"] else None,
        )
        if died:
            await self.db.add_grave(
                user_id,
                {k: pet[k] for k in ("name", "species", "level", "born", "died")},
                GRAVEYARD_KEEP,
            )
            await self.db.bump("died")
        return pet, sp, result

    async def act(
        self, member: discord.Member, key: str
    ) -> tuple[dict | None, Species | None, str]:
        action = ACTIONS[key]

        async def run(pet: dict, sp: Species, now: float) -> str:
            why = check_action(pet, action, now, sp)
            if why:
                return why
            item_key = logic.item_for(action, sp)
            if item_key and not await self.db.take_item(member.id, item_key):
                return f"You're out of {ITEMS[item_key].label.lower()}. Buy more with the `pets grocery` command."
            trick = random.choice(perks.learned(pet["level"])) if key == "trick" else None
            text = apply_action(pet, action, now, sp)
            if trick:
                text = f"🎓 **{pet['name']}** performed **{trick}**!\n{text}"
            if key == "pet":
                text = f"{perks.reaction(sp.key, pet['name'])}\n{text}"
            if key == "walk":
                await self.db.bump("walks")
                text += await self._finds(member, sp)
            return text + perks.award_text(pet, now)

        return await self.with_pet(member, run)

    async def _finds(self, member: discord.Member, sp: Species) -> str:
        coins = logic.walk_find(sp)
        if not coins:
            return "\n🍃 Nothing found this time."
        try:
            await bank.deposit_credits(member, coins)
        except BalanceTooHigh:
            return "\n🍃 Found some coins, but your balance is full."
        currency = await bank.get_currency_name(member.guild)
        return f"\n🪙 Found **{humanize_number(coins)}** {currency} along the way."

    async def vet(self, member: discord.Member) -> tuple[dict | None, Species | None, str]:
        async def run(pet: dict, sp: Species, now: float) -> str:
            if not pet["alive"]:
                return "Your pet has passed away."
            if not logic.is_sick(pet):
                return f"{pet['name']} isn't sick."
            price = logic.vet_price(sp)
            currency = await bank.get_currency_name(member.guild)
            try:
                await bank.withdraw_credits(member, price)
            except ValueError:
                return f"The vet costs **{humanize_number(price)}** {currency} and you can't afford it."
            fixed = logic.apply_vet(pet)
            await self.db.bump("vets")
            text = (
                f"🩺 The vet treated **{pet['name']}** for **{humanize_number(price)}** {currency}. "
                f"{humanize_list(fixed).capitalize()} back up to {int(logic.VET_RESTORE)}%."
            )
            return text + perks.award_text(pet, now)

        return await self.with_pet(member, run)

    async def wear(
        self, member: discord.Member, key: str | None
    ) -> tuple[dict | None, Species | None, str]:
        async def run(pet: dict, sp: Species, now: float) -> str:
            if not pet["alive"]:
                return "Your pet has passed away."
            if key is None:
                pet["extra"]["accessory"] = None
                return f"🧺 **{pet['name']}** took the accessory off."
            item = perks.ACCESSORIES.get(key)
            if item is None:
                return "That accessory isn't available."
            stock = await self.db.inventory(member.id)
            if stock.get(f"acc_{key}", 0) < 1 and not perks.in_season(item):
                return "That accessory isn't in season right now."
            bought = ""
            if stock.get(f"acc_{key}", 0) < 1:
                currency = await bank.get_currency_name(member.guild)
                try:
                    await bank.withdraw_credits(member, item.price)
                except ValueError:
                    return f"You need **{humanize_number(item.price)}** {currency} for that."
                await self.db.add_items(member.id, {f"acc_{key}": 1})
                bought = f" for **{humanize_number(item.price)}** {currency}"
            pet["extra"]["accessory"] = key
            text = (
                f"{item.emoji} **{pet['name']}** is now wearing the {item.label.lower()}{bought}."
            )
            return text + perks.award_text(pet, now)

        return await self.with_pet(member, run)

    async def roll_event(self, member: discord.Member) -> tuple[dict | None, Species | None, str]:
        async def run(pet: dict, sp: Species, now: float) -> str:
            if not pet["alive"] or now < pet["extra"]["next_event"]:
                return ""
            pet["extra"]["next_event"] = now + logic.EVENT_COOLDOWN
            if random.random() > logic.EVENT_CHANCE:
                return ""
            return logic.random_event(pet)

        return await self.with_pet(member, run)

    async def daily_ready(self, member: discord.Member) -> bool:
        day, _ = await self.db.get_daily(member.id)
        return day != int(time.time() // 86400)

    async def daily(self, member: discord.Member) -> tuple[dict | None, Species | None, str]:
        async def run(pet: dict, sp: Species, now: float) -> str:
            if not pet["alive"]:
                return "Your pet has passed away."
            today = int(now // 86400)
            last, streak = await self.db.get_daily(member.id)
            if last == today:
                return f"You already claimed today. Come back <t:{(today + 1) * 86400}:R>."
            streak = streak + 1 if last == today - 1 else 1
            await self.db.set_daily(member.id, today, streak)
            await self.db.bump("dailies")
            coins = logic.daily_reward(streak)
            currency = await bank.get_currency_name(member.guild)
            try:
                await bank.deposit_credits(member, coins)
                text = f"🎁 **Daily reward:** {humanize_number(coins)} {currency}."
            except BalanceTooHigh:
                text = "🎁 **Daily reward:** your balance is full, so the credits were skipped."
            text += f"\n🔥 Streak: **{streak}** day{'s' * (streak != 1)}."
            if streak % 7 == 0:
                await self.db.add_items(member.id, {"treat": 1})
                text += "\n🍪 Weekly bonus: a free treat!"
            pet["extra"]["best_streak"] = max(pet["extra"]["best_streak"], streak)
            return text + perks.award_text(pet, now)

        return await self.with_pet(member, run)

    async def adopt(self, member: discord.Member, key: str, raw_name: str) -> tuple[bool, str]:
        sp = SPECIES.get(key)
        name = _clean_name(raw_name)
        if sp is None:
            return False, "That animal isn't available."
        if not name:
            return False, "Please give your pet a name."
        async with self._lock(member):
            await self._migrate(member)
            current = await self.db.get_pet(member.id)
            if current and current["alive"]:
                return False, "You already have a pet."
            try:
                await bank.withdraw_credits(member, sp.price)
            except ValueError:
                return False, "You can't afford that animal."
            pet = new_pet(sp, name, time.time())
            await self.db.save_pet(
                member.id, pet, logic.next_sick(pet, sp), logic.deadline(pet, sp)
            )
            await self.db.bump("adopted")
        return True, f"🐾 You adopted **{name}** the {sp.name.lower()}! Keep it fed and watered."

    async def release(self, member: discord.Member) -> None:
        async with self._lock(member):
            await self.db.delete_pet(member.id)
            await self.db.bump("released")

    async def buy(self, member: discord.Member, amounts: dict[str, int]) -> tuple[bool, str]:
        amounts = {k: n for k, n in amounts.items() if n > 0 and k in ITEMS}
        if not amounts:
            return False, "You didn't enter anything to buy."
        total = sum(ITEMS[k].price * n for k, n in amounts.items())
        currency = await bank.get_currency_name(member.guild)
        async with self._lock(member):
            await self._migrate(member)
            try:
                await bank.withdraw_credits(member, total)
            except ValueError:
                return False, f"You need **{humanize_number(total)}** {currency} for that."
            await self.db.add_items(member.id, amounts)
        bought = ", ".join(f"{n}× {ITEMS[k].label.lower()}" for k, n in amounts.items())
        return True, f"🛒 Bought {bought} for **{humanize_number(total)}** {currency}."

    @tasks.loop(minutes=5)
    async def _reminder_loop(self) -> None:
        try:
            await self._tick()
        except Exception:
            log.exception("Pet reminder check failed")

    @_reminder_loop.before_loop
    async def _before_reminders(self) -> None:
        await self.bot.wait_until_red_ready()

    async def _tick(self) -> None:
        for user_id in await self.db.due_reminders(time.time(), logic.WARN_FINAL):
            try:
                async with self._locks[user_id]:
                    await self._update(
                        user_id,
                        lambda pet, sp, now, uid=user_id: self._remind(uid, pet, sp, now),
                    )
            except Exception:
                log.exception("Could not remind user %s", user_id)

    async def _remind(self, user_id: int, pet: dict, sp: Species, now: float) -> None:
        stage = logic.reminder_stage(pet, sp, now)
        if stage <= pet.get("warned", 0):
            return
        name = f"{sp.emoji} **{pet['name']}**"
        if stage == 3:
            text = f"🪦 {name} passed away. You can adopt a new pet any time with the pet command."
        else:
            needs = humanize_list([n for n in logic.NEEDS if n in pet["zero_since"]]) or "care"
            die = int(logic.deadline(pet, sp))
            if stage == 2:
                text = (
                    f"🚨 **Last warning.** {name} will die <t:{die}:R> unless you take care of it."
                )
            else:
                text = (
                    f"⚠️ {name} is sick. It has run out of {needs} and will die <t:{die}:R> "
                    "unless you take care of it."
                )
        pet["warned"] = stage
        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=SICK))
        try:
            await user.send(view=view)
        except discord.Forbidden:
            await self.db.set_reminders(user_id, False)
        except discord.HTTPException:
            log.warning("Could not DM user %s because their DMs are disabled.", user_id)

    @commands.guild_only()
    @commands.hybrid_group(name="pets", invoke_without_command=True, fallback="view")
    async def pets(self, ctx: commands.Context) -> None:
        """Open your pet, or the pet shop if you don't have one."""
        view = PetView(self, ctx)
        if await view.load():
            view.message = await ctx.send(view=view)
            return
        await self._open_shop(ctx)

    async def _open_shop(self, ctx: commands.Context) -> None:
        shop = ShopView(self, ctx)
        await shop.load()
        shop.message = await ctx.send(view=shop)

    @pets.command(name="shop")
    async def pets_shop(self, ctx: commands.Context) -> None:
        """Browse the animals you can adopt."""
        pet, _, _ = await self.with_pet(ctx.author)
        if pet and pet["alive"]:
            await ctx.send(f"You already have a pet. Use `{ctx.clean_prefix}pets` to see it.")
            return
        await self._open_shop(ctx)

    @pets.command(name="grocery", aliases=["groceries", "buy"])
    async def pets_grocery(self, ctx: commands.Context) -> None:
        """Buy food, water and soap for your pet."""
        view = GroceryView(self, ctx)
        await view.load()
        view.message = await ctx.send(view=view)

    @pets.command(name="boutique", aliases=["wardrobe"])
    async def pets_boutique(self, ctx: commands.Context) -> None:
        """Buy and wear accessories for your pet."""
        view = BoutiqueView(self, ctx)
        await view.load()
        view.message = await ctx.send(view=view)

    @pets.command(name="pet", aliases=["cuddle"])
    async def pets_pet(self, ctx: commands.Context) -> None:
        """Give your pet some attention."""
        pet, _, text = await self.act(ctx.author, "pet")
        await ctx.send(text if pet else "You don't have a pet.")

    @pets.command(name="daily")
    async def pets_daily(self, ctx: commands.Context) -> None:
        """Claim your daily reward. Come back every day to build a streak."""
        pet, _, text = await self.daily(ctx.author)
        await ctx.send(text if pet else "You don't have a pet.")

    @pets.command(name="show", aliases=["profile"])
    async def pets_show(
        self, ctx: commands.Context, member: discord.Member | None = None
    ) -> None:
        """Look at your pet, or someone else's."""
        member = member or ctx.author
        pet, sp, _ = await self.with_pet(member)
        if pet is None:
            who = "You don't" if member == ctx.author else f"{member.display_name} doesn't"
            await ctx.send(f"{who} have a pet.")
            return
        await ctx.send(view=show_view(pet, sp, member))

    @pets.command(name="walk", aliases=["roam"])
    async def pets_walk(self, ctx: commands.Context) -> None:
        """Take your pet outside. Dogs go for a walk and cats roam on their own."""
        pet, _, text = await self.act(ctx.author, "walk")
        await ctx.send(text if pet else "You don't have a pet.")

    @pets.command(name="vet")
    async def pets_vet(self, ctx: commands.Context) -> None:
        """Pay the vet to treat a sick pet."""
        pet, _, text = await self.vet(ctx.author)
        await ctx.send(text if pet else "You don't have a pet.")

    @pets.command(name="top", aliases=["leaderboard", "lb"])
    async def pets_top(self, ctx: commands.Context) -> None:
        """See the best pets in this server."""
        view = TopView(self, ctx)
        await view.load()
        view.message = await ctx.send(view=view)

    @pets.command(name="badges", aliases=["tricks"])
    async def pets_badges(self, ctx: commands.Context) -> None:
        """See your pet's tricks and badges."""
        pet, _, _ = await self.with_pet(ctx.author)
        if pet is None:
            await ctx.send("You don't have a pet.")
            return
        tricks = "\n".join(
            f"{'✅' if pet['level'] >= level else '🔒'} **{name}** · level {level}"
            for level, name in perks.TRICKS
        )
        owned = pet["extra"]["badges"]
        badges = "\n".join(
            f"{'✅' if b.key in owned else '🔒'} {b.emoji} **{b.label}** · {b.hint}"
            for b in perks.BADGES
        )
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"## 🎓 Tricks\n{tricks}"),
                discord.ui.Separator(),
                discord.ui.TextDisplay(f"## 🏅 Badges\n{badges}"),
                accent_colour=discord.Colour(0x7C5CFF),
            )
        )
        await ctx.send(view=view)

    @pets.command(name="reminders", aliases=["reminder", "notify"])
    async def pets_reminders(self, ctx: commands.Context, setting: bool | None = None) -> None:
        """Turn DM reminders for a sick or dying pet on or off.

        Use it without an option to switch. You get a DM when your pet gets
        sick, a last warning before it would die, and a message if it dies.
        """
        current = await self.db.get_reminders(ctx.author.id)
        new = (not current) if setting is None else setting
        if new:
            try:
                await ctx.author.send(
                    "🔔 Pet reminders are on. I'll DM you if your pet gets sick."
                )
            except discord.HTTPException:
                await ctx.send(
                    "I couldn't send you a DM. Allow DMs from this server's members and try again."
                )
                return
        await self.db.set_reminders(ctx.author.id, new)
        await ctx.send("🔔 Reminders are **on**." if new else "🔕 Reminders are **off**.")

    @pets.command(name="rename")
    async def pets_rename(self, ctx: commands.Context, *, name: str) -> None:
        """Rename your pet."""
        new = _clean_name(name)
        if not new:
            await ctx.send("Please give your pet a name.")
            return

        async def run(pet: dict, sp: Species, now: float) -> bool:
            if not pet["alive"]:
                return False
            pet["name"] = new
            return True

        pet, _, ok = await self.with_pet(ctx.author, run)
        if pet is None or not ok:
            await ctx.send("You don't have a living pet to rename.")
            return
        await ctx.send(f"Your pet is now called **{new}**.")

    @pets.command(name="release")
    async def pets_release(self, ctx: commands.Context) -> None:
        """Give your pet up for good."""
        pet, sp, _ = await self.with_pet(ctx.author)
        if pet is None:
            await ctx.send("You don't have a pet.")
            return
        view = ReleaseView(self, ctx, pet, sp)
        view.message = await ctx.send(view=view)

    @pets.command(name="graveyard", aliases=["memorial"])
    async def pets_graveyard(self, ctx: commands.Context) -> None:
        """See the pets you've lost."""
        await self._migrate(ctx.author)
        grave = await self.db.graveyard(ctx.author.id)
        if not grave:
            await ctx.send("Your graveyard is empty. Keep it that way.")
            return
        lines = []
        for g in reversed(grave):
            sp = SPECIES.get(g["species"], DEFAULT)
            lived = logic.age_text(g["died"] - g["born"])
            lines.append(
                f"🪦 {sp.emoji} **{g['name']}** · level {g['level']} · lived {lived} · <t:{int(g['died'])}:d>"
            )
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## 🪦 Pet graveyard\n" + "\n".join(lines)),
                accent_colour=GONE,
            )
        )
        await ctx.send(view=view)

    @commands.is_owner()
    @pets.group(name="owner", with_app_command=False)
    async def pets_owner(self, ctx: commands.Context) -> None:
        """Owner tools for the pets cog."""

    @pets_owner.command(name="stats", with_app_command=False)
    async def pets_owner_stats(self, ctx: commands.Context) -> None:
        """Show statistics for all pets."""
        await ctx.send(view=stats_view(await self.db.stats()))

    @pets_owner.command(name="emoji", with_app_command=False)
    async def pets_owner_emoji(
        self, ctx: commands.Context, key: str | None = None, emoji: str | None = None
    ) -> None:
        """Change the emoji for an animal, or for water, soap and treat.

        Use a unicode emoji or a custom one like `<:dog:123456789012345678>`.
        Use `reset` instead of an emoji to restore the default.
        Without options it lists the current emojis.
        """
        keys = [*SPECIES, *EXTRA_EMOJI_KEYS]
        if key is None:
            lines = [
                f"{EMOJI.get(k, _default_icon(k))} `{k}`{' (custom)' if k in EMOJI else ''}"
                for k in keys
            ]
            await ctx.send("\n".join(lines))
            return
        key = key.lower()
        if key not in keys:
            await ctx.send(f"Unknown key. Use one of: {humanize_list([f'`{k}`' for k in keys])}.")
            return
        if emoji is None:
            await ctx.send("Give an emoji, or `reset` to restore the default.")
            return
        if emoji.lower() == "reset":
            EMOJI.pop(key, None)
            async with self.config.emojis() as stored:
                stored.pop(key, None)
            await ctx.send(f"`{key}` is back to {_default_icon(key)}.")
            return
        if not _valid_emoji(emoji):
            await ctx.send("That doesn't look like an emoji.")
            return
        EMOJI[key] = emoji
        async with self.config.emojis() as stored:
            stored[key] = emoji
        await ctx.send(f"`{key}` now uses {emoji}.")
