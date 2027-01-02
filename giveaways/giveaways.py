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

import asyncio
import contextlib
import logging
import random
import time
from collections import defaultdict
from datetime import timedelta
from typing import Final

import discord
from discord.ext import tasks
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.data_manager import cog_data_path

from .levels import NOT_LOADED, get_level, level_text, levelup_loaded
from .panel import SettingsPanel
from .storage import GUILD_DEFAULTS, Giveaway, Storage
from .utils import (
    MAX_PRIZE,
    MAX_ROLES,
    MAX_WINNERS,
    MESSAGE_ID,
    channel_problem,
    has_role,
    image_problem,
    image_suffix,
    mentions,
    role_mentions,
    split_options,
)
from .views import EnterButton, GiveawayView, LeaveView, ResultView


log = logging.getLogger("red.maxcogs.giveaways")

MAX_ACTIVE = 20
DOUBLE_CLICK_SECONDS = 1.5
Duration = commands.TimedeltaConverter(
    minimum=timedelta(seconds=10), maximum=timedelta(days=90), default_unit="minutes"
)


class Giveaways(commands.Cog):
    """Host giveaways with a button to enter and automatic winners."""

    __version__: Final[str] = "1.2.1"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/Giveaways.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self.config = Config.get_conf(self, identifier=7204418839, force_registration=True)
        self.config.register_guild(**GUILD_DEFAULTS)
        self.config.init_custom("GIVEAWAY", 1)
        self.config.register_custom("GIVEAWAY")
        self.storage = Storage(self.config, cog_data_path(self))
        self.random = random.SystemRandom()
        self.outdated: set[int] = set()
        self.ending: set[int] = set()
        self.edit_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.clicks: dict[tuple[int, int], float] = {}

    async def cog_load(self) -> None:
        await self.storage.load()
        self.bot.add_dynamic_items(EnterButton)
        self.ticker.start()
        self.cleaner.start()

    async def cog_unload(self) -> None:
        self.ticker.cancel()
        self.cleaner.cancel()
        self.bot.remove_dynamic_items(EnterButton)
        await self.storage.flush()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        await self.storage.forget_user(user_id)

    @tasks.loop(seconds=5)
    async def ticker(self) -> None:
        for gw in self.storage.active():
            try:
                if gw.due:
                    await self.finish(gw)
                elif gw.message_id in self.outdated:
                    self.outdated.discard(gw.message_id)
                    await self.refresh(gw)
            except Exception:
                log.exception("Could not update giveaway %s.", gw.message_id)
        now = time.monotonic()
        self.clicks = {
            key: at for key, at in self.clicks.items() if now - at < DOUBLE_CLICK_SECONDS
        }
        try:
            await self.storage.flush()
        except Exception:
            log.exception("Could not save giveaway entries.")

    @ticker.before_loop
    async def before_ticker(self) -> None:
        await self.bot.wait_until_red_ready()

    @tasks.loop(hours=12)
    async def cleaner(self) -> None:
        await self.storage.purge()
        for message_id, lock in list(self.edit_locks.items()):
            if message_id not in self.storage.giveaways and not lock.locked():
                del self.edit_locks[message_id]

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent) -> None:
        await self.forget_message(payload.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent) -> None:
        for message_id in payload.message_ids:
            await self.forget_message(message_id)

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        await self.storage.remove_guild(guild.id)

    async def forget_message(self, message_id: int) -> None:
        if message_id in self.storage.giveaways:
            await self.storage.remove(message_id)

    def channel_of(self, gw: Giveaway) -> discord.abc.GuildChannel | discord.Thread | None:
        guild = self.bot.get_guild(gw.guild_id)
        return guild.get_channel_or_thread(gw.channel_id) if guild else None

    async def refresh(self, gw: Giveaway) -> bool:
        async with self.edit_locks[gw.message_id]:
            return await self.edit_message(gw)

    async def edit_message(self, gw: Giveaway) -> bool:
        channel = self.channel_of(gw)
        if channel is None:
            return False
        colour = await self.bot.get_embed_colour(channel)
        message = channel.get_partial_message(gw.message_id)
        nobody = discord.AllowedMentions.none()
        try:
            await message.edit(view=GiveawayView(gw, colour), allowed_mentions=nobody)
        except discord.NotFound:
            await self.storage.remove(gw.message_id)
            return False
        except discord.HTTPException:
            image_url = await self.current_image(message)
            if image_url is None:
                log.exception("Could not edit giveaway message %s.", gw.message_id)
                return False
            view = GiveawayView(gw, colour, image_url=image_url)
            await message.edit(view=view, allowed_mentions=nobody)
        return True

    @staticmethod
    async def current_image(partial: discord.PartialMessage) -> str | None:
        with contextlib.suppress(discord.HTTPException):
            message = await partial.fetch()
            for component in message.components:
                for child in getattr(component, "children", []):
                    if isinstance(child, discord.MediaGalleryComponent) and child.items:
                        return child.items[0].media.url
        return None

    async def draw(self, gw: Giveaway, amount: int) -> list[int]:
        guild = self.bot.get_guild(gw.guild_id)
        blocked = await self.config.guild(guild).blocked_roles()
        pool = [user_id for user_id in gw.entries if user_id not in gw.drawn]
        self.random.shuffle(pool)
        picked: list[int] = []
        for user_id in pool:
            if len(picked) >= amount:
                break
            member = guild.get_member(user_id)
            if member is None:
                try:
                    member = await guild.fetch_member(user_id)
                except discord.NotFound:
                    continue
            if not gw.allows(member) or has_role(member, blocked):
                continue
            picked.append(user_id)
        return picked

    async def finish(self, gw: Giveaway) -> None:
        guild = self.bot.get_guild(gw.guild_id)
        if guild is None or guild.unavailable or gw.message_id in self.ending or gw.ended:
            return
        channel = self.channel_of(gw)
        if channel is None:
            return await self.storage.remove(gw.message_id)
        self.ending.add(gw.message_id)
        try:
            won = await self.draw(gw, gw.winners)
            if gw.message_id not in self.storage.giveaways:
                return
            gw.won = won
            gw.drawn = list(won)
            gw.ended = True
            gw.ends_at = min(gw.ends_at, int(time.time()))
            await self.storage.save(gw)
        finally:
            self.ending.discard(gw.message_id)
        if not await self.refresh(gw) and gw.message_id not in self.storage.giveaways:
            return
        if won:
            title = "We have a winner!" if len(won) == 1 else "We have winners!"
            text = f"Congratulations {mentions(won)}! You won **{gw.prize}**!"
        else:
            title = "Giveaway ended"
            text = f"Nobody could win **{gw.prize}** this time."
        await self.announce(gw, channel, title, text, won)

    async def announce(
        self,
        gw: Giveaway,
        channel: discord.abc.Messageable,
        title: str,
        text: str,
        won: list[int],
    ) -> None:
        colour = await self.bot.get_embed_colour(channel)
        try:
            await channel.send(
                view=ResultView(gw, title, text, colour),
                allowed_mentions=discord.AllowedMentions(
                    everyone=False, roles=False, users=[discord.Object(u) for u in won]
                ),
            )
        except discord.HTTPException:
            log.warning("Could not announce the winners of giveaway %s.", gw.message_id)
        if not await self.config.guild_from_id(gw.guild_id).dm_winners():
            return
        guild = self.bot.get_guild(gw.guild_id)
        text = f"You won **{gw.prize}** in **{guild.name}**!"
        for user_id in won:
            with contextlib.suppress(discord.HTTPException):
                member = guild.get_member(user_id) or await guild.fetch_member(user_id)
                await member.send(view=ResultView(gw, "You won!", text, colour))

    async def enter(self, interaction: discord.Interaction) -> None:
        message = interaction.message
        user = interaction.user
        click = (message.id, user.id)
        now = time.monotonic()
        if now - self.clicks.get(click, -DOUBLE_CLICK_SECONDS) < DOUBLE_CLICK_SECONDS:
            return await interaction.response.defer()
        self.clicks[click] = now
        if (
            message.id not in self.storage.giveaways
            and (discord.utils.utcnow() - message.created_at).total_seconds() < 10
        ):
            await asyncio.sleep(1)
        blocked = await self.config.guild(interaction.guild).blocked_roles()
        gw = self.storage.giveaways.get(message.id)

        async def say(text: str, **kwargs) -> None:
            await interaction.response.send_message(text, ephemeral=True, **kwargs)

        if gw is None or gw.ended or gw.due or gw.message_id in self.ending:
            return await say("This giveaway has ended.")
        if user.id in gw.entries:
            return await say("You are already in this giveaway.", view=LeaveView(self, gw))
        if has_role(user, blocked):
            return await say("You can't enter giveaways in this server.")
        if not gw.allows(user):
            roles = [i for i in gw.required_roles if interaction.guild.get_role(i)]
            return await say(
                f"You need {role_mentions(roles)} to enter.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
        if gw.level:
            level = get_level(self.bot, user)
            if level is None:
                return await say("I couldn't check your level. Try again in a few minutes.")
            if level < gw.level:
                return await say(
                    f"You need {level_text(gw.level)} to enter. You have {level_text(level)}."
                )
        gw.entries.append(user.id)
        self.changed(gw)
        await say(f"{gw.emoji} You are in! Good luck.")

    def leave(self, gw: Giveaway, user_id: int) -> str:
        self.clicks.pop((gw.message_id, user_id), None)
        if (
            gw.ended
            or gw.due
            or gw.message_id in self.ending
            or gw.message_id not in self.storage.giveaways
        ):
            return "This giveaway has ended."
        if user_id in gw.entries:
            gw.entries.remove(user_id)
            self.changed(gw)
        return "You left the giveaway."

    def changed(self, gw: Giveaway) -> None:
        self.storage.unsaved.add(gw.message_id)
        self.outdated.add(gw.message_id)

    def pick(
        self, ctx: commands.Context, text: str | None, rows: list[Giveaway]
    ) -> Giveaway | None:
        match = MESSAGE_ID.search(text) if text else None
        if match:
            wanted = int(match[1])
        elif text is None and ctx.message.reference:
            wanted = ctx.message.reference.message_id
        else:
            return None
        return next((gw for gw in rows if gw.message_id == wanted), None)

    async def pick_active(self, ctx: commands.Context, text: str | None) -> Giveaway | None:
        rows = self.storage.active(ctx.guild.id)
        gw = self.pick(ctx, text, rows)
        if gw:
            return gw
        if not rows:
            await ctx.send("There are no giveaways running.")
        elif text or ctx.message.reference:
            await ctx.send("I can't find that giveaway. It may have ended already.")
        elif len(rows) == 1:
            return rows[0]
        else:
            await ctx.send(
                "More than one giveaway is running. Reply to the one you mean, or add its link."
            )
        return None

    @commands.guild_only()
    @commands.group(name="gw", aliases=["giveaway"], invoke_without_command=True)
    @commands.mod_or_permissions(manage_messages=True)
    async def gw(
        self,
        ctx: commands.Context,
        duration: Duration,
        *,
        prize: str,
    ) -> None:
        """Start a giveaway.

        Attach an image to use it for this giveaway only.
        Put a number and a `w` before the prize for more winners.
        Put roles before the prize to choose who can enter this giveaway. They replace the
        roles from the settings. Members need at least one of them.
        Put `lvl` and a number before the prize to need that level, or `lvl0` for none.
        Levels come from the LevelUp cog.

        **Examples:**
        - `[p]gw 1h Nitro`
        - `[p]gw 2d12h 3w Steam key` - three winners.
        - `[p]gw 1h @Booster @Member Nitro` - only for those roles. Role IDs work too.
        - `[p]gw 1h lvl10 Nitro` - only for level 10 and up.

        **Arguments:**
        - `<duration>` - How long it lasts, from 10 seconds to 90 days.
        - `<prize>` - What people can win.
        """
        winners, level, roles, prize = split_options(ctx.guild, " ".join(prize.split()))
        if not 1 <= winners <= MAX_WINNERS:
            return await ctx.send(f"You can have from 1 to {MAX_WINNERS} winners.")
        if len(roles) > MAX_ROLES:
            return await ctx.send(f"You can pick up to {MAX_ROLES} roles.")
        if len(prize) > MAX_PRIZE:
            return await ctx.send(f"The prize can be up to {MAX_PRIZE} characters.")
        if len(self.storage.active(ctx.guild.id)) >= MAX_ACTIVE:
            return await ctx.send(f"You can have up to {MAX_ACTIVE} giveaways running at once.")

        cfg = await self.config.guild(ctx.guild).all()
        if level is None:
            level = cfg["level"]
        if level and not levelup_loaded(self.bot):
            return await ctx.send(NOT_LOADED)
        channel = ctx.guild.get_channel(cfg["channel"]) if cfg["channel"] else None
        channel = channel or ctx.channel
        problem = channel_problem(channel, files=bool(cfg["image"] or ctx.message.attachments))
        if problem:
            return await ctx.send(problem)

        if ctx.message.attachments:
            attachment = ctx.message.attachments[0]
            problem = image_problem(attachment)
            if problem:
                return await ctx.send(problem)
            try:
                file = await attachment.to_file(filename=f"giveaway{image_suffix(attachment)}")
            except discord.HTTPException:
                return await ctx.send("I couldn't download that image. Try again.")
        else:
            file = self.storage.image_file(cfg["image"])

        ping_role = cfg["ping_role"]
        if ping_role and ctx.guild.get_role(ping_role) is None:
            ping_role = None
        required_roles = roles or [i for i in cfg["required_roles"] if ctx.guild.get_role(i)]
        gw = Giveaway(
            guild_id=ctx.guild.id,
            channel_id=channel.id,
            message_id=0,
            host_id=ctx.author.id,
            prize=prize,
            title=cfg["title"],
            emoji=cfg["emoji"],
            winners=winners,
            ends_at=int(time.time() + duration.total_seconds()),
            image=file.filename if file else None,
            ping_role=ping_role,
            required_roles=required_roles,
            level=level,
        )
        ping = [discord.Object(gw.ping_role)] if gw.ping_role else False
        try:
            message = await channel.send(
                view=GiveawayView(gw, await self.bot.get_embed_colour(channel)),
                file=file,
                allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=ping),
            )
        except discord.HTTPException:
            log.exception("Could not post a giveaway in %s.", channel.id)
            return await ctx.send(
                "Discord didn't accept the giveaway. Check the emoji and image in "
                f"`{ctx.clean_prefix}gw settings`."
            )
        gw.message_id = message.id
        await self.storage.add(gw)
        if channel != ctx.channel:
            return await ctx.send(f"The giveaway is up: {gw.url}")
        with contextlib.suppress(discord.HTTPException):
            await ctx.message.delete()

    @gw.command(name="end")
    @commands.mod_or_permissions(manage_messages=True)
    async def gw_end(self, ctx: commands.Context, message: str | None = None) -> None:
        """End a giveaway now and pick the winners.

        Reply to the giveaway or add its link or ID. You can leave it out if only one is running.
        """
        gw = await self.pick_active(ctx, message)
        if gw is None:
            return
        await self.finish(gw)
        await ctx.tick()

    @gw.command(name="cancel")
    @commands.mod_or_permissions(manage_messages=True)
    async def gw_cancel(self, ctx: commands.Context, message: str | None = None) -> None:
        """Stop a giveaway without a winner and delete its message.

        Reply to the giveaway or add its link or ID. You can leave it out if only one is running.
        """
        gw = await self.pick_active(ctx, message)
        if gw is None:
            return
        channel = self.channel_of(gw)
        await self.storage.remove(gw.message_id)
        if channel:
            with contextlib.suppress(discord.HTTPException):
                await channel.get_partial_message(gw.message_id).delete()
        await ctx.send(
            f"The giveaway for **{gw.prize}** is cancelled.",
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @gw.command(name="reroll")
    @commands.mod_or_permissions(manage_messages=True)
    async def gw_reroll(self, ctx: commands.Context, message: str | None = None) -> None:
        """Pick new winners for a giveaway that has ended.

        Reply to the giveaway or add its link or ID. Without one, the latest giveaway is used.
        Nobody who already won it can be picked again.
        """
        rows = self.storage.finished(ctx.guild.id)
        gw = self.pick(ctx, message, rows)
        if gw is None:
            if not rows:
                return await ctx.send("No giveaways have ended in the last 30 days.")
            if message or ctx.message.reference:
                return await ctx.send("I can't find that giveaway, or it hasn't ended yet.")
            gw = rows[0]
        channel = self.channel_of(gw)
        if channel is None:
            return await ctx.send("The channel of that giveaway is gone.")
        if gw.message_id in self.ending:
            return await ctx.send("I'm already picking winners for that giveaway.")
        self.ending.add(gw.message_id)
        try:
            won = await self.draw(gw, gw.winners)
            if gw.message_id not in self.storage.giveaways:
                return await ctx.send("That giveaway was deleted.")
            if not won:
                return await ctx.send("There is nobody left to pick.")
            gw.won = won
            gw.drawn.extend(won)
            await self.storage.save(gw)
        finally:
            self.ending.discard(gw.message_id)
        await self.refresh(gw)
        text = f"Congratulations {mentions(won)}! You won **{gw.prize}**!"
        await self.announce(gw, channel, "New draw!", text, won)
        await ctx.tick()

    @gw.command(name="list")
    @commands.mod_or_permissions(manage_messages=True)
    async def gw_list(self, ctx: commands.Context) -> None:
        """Show the giveaways that are running."""
        rows = self.storage.active(ctx.guild.id)
        if not rows:
            return await ctx.send("There are no giveaways running.")
        lines = []
        for gw in rows:
            prize = gw.prize if len(gw.prize) <= 40 else f"{gw.prize[:39]}…"
            lines.append(
                f"**{prize}** ends <t:{gw.ends_at}:R>\n-# Entries: {len(gw.entries)} · {gw.url}"
            )
        view = discord.ui.LayoutView()
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"## Running giveaways ({len(rows)})"),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines)),
                accent_colour=await ctx.embed_colour(),
            )
        )
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @gw.command(name="level")
    @commands.admin_or_permissions(manage_guild=True)
    @commands.cooldown(1, 10, commands.BucketType.user)
    async def gw_level(self, ctx: commands.Context) -> None:
        """Test if levels work, using your own level."""
        level = get_level(self.bot, ctx.author)
        if not levelup_loaded(self.bot):
            text = NOT_LOADED
        elif level is None:
            text = "❌ I couldn't read your level from LevelUp."
        else:
            text = f"✅ LevelUp works. You have {level_text(level)}."
        await ctx.send(text)

    @gw.command(name="guide")
    @commands.admin_or_permissions(manage_guild=True)
    async def gw_guide(self, ctx: commands.Context) -> None:
        """Show how to set up LevelUp levels for giveaways."""
        p = ctx.clean_prefix
        if await self.bot.is_owner(ctx.author):
            setup = (
                f"1. Add the repo: `{p}repo add vrt-cogs https://github.com/vertyco/vrt-cogs`\n"
                f"2. Install it: `{p}cog install vrt-cogs levelup`\n"
                f"3. Load it: `{p}load levelup`\n"
                f"4. Turn it on in your server: `{p}levelset toggle`"
            )
        else:
            setup = (
                "1. The bot owner has to load the LevelUp cog.\n"
                f"2. Turn it on in your server: `{p}levelset toggle`"
            )
        use = (
            f"1. Check that it works: `{p}gw level`\n"
            f"2. To set a level for one giveaway: `{p}gw 1h lvl10 Nitro`\n"
            f"3. To set a level for all new giveaways: `{p}gw settings`, under **Level needed**\n"
            f"4. To skip that level for one giveaway: `{p}gw 1h lvl0 Nitro`"
        )
        box = discord.ui.Container(accent_colour=await ctx.embed_colour())
        box.add_item(discord.ui.TextDisplay("## Levels in giveaways"))
        for title, text in (("Set up LevelUp", setup), ("How to use it", use)):
            box.add_item(discord.ui.Separator())
            box.add_item(discord.ui.TextDisplay(f"### {title}\n{text}"))
        await ctx.send(view=discord.ui.LayoutView(timeout=None).add_item(box))

    @gw.command(name="settings", aliases=["set"])
    @commands.admin_or_permissions(manage_guild=True)
    async def gw_settings(self, ctx: commands.Context) -> None:
        """Change the title, emoji, image, channel, roles and level."""
        await SettingsPanel(self, ctx).start()
