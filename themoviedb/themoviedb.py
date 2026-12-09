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
import re

import discord
from dcv2nav import SelectPaginator
from discord.ext import tasks
from red_commons.logging import getLogger
from redbot.core import Config, app_commands, commands

from .api import MOVIE, PERSON, TMDB, TV
from .notifier import Notifier
from .pages import EMOJI, build_page, build_person_page, label, person_label, single_view
from .panels import KeyPanel, StudioPanel


log = getLogger("red.maxcogs.themoviedb")

ID_QUERY = re.compile(r"tmdb:(\d+)")
MAX_RESULTS = 20
NO_KEY = "The bot owner has not set a TMDB API key yet."


class TheMovieDB(commands.Cog):
    """
    Search for movies and TV shows from themoviedb.org.
    """

    __author__ = "MAX"
    __version__ = "3.0.0"
    __docs__ = "https://github.com/ltzmax/maxcogs/blob/master/docs/TheMovieDB.md"

    def __init__(self, bot) -> None:
        self.bot = bot
        self.config: Config = Config.get_conf(
            self, identifier=1111238727729911, force_registration=True
        )
        self.config.register_guild(
            notification_channel=None,
            channels_status={},
            ping_role=None,
            use_webhook=True,
        )
        self.tmdb = TMDB(bot)
        self.notifier = Notifier(self)

    async def cog_load(self) -> None:
        await self.tmdb.start()
        self.notify_loop.start()

    async def cog_unload(self) -> None:
        self.notify_loop.cancel()
        await self.tmdb.close()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        pre_processed = super().format_help_for_context(ctx)
        return (
            f"{pre_processed}\n\nAuthor: {self.__author__}\n"
            f"Cog Version: {self.__version__}\nDocs: {self.__docs__}"
        )

    async def red_delete_data_for_user(self, **kwargs) -> None:
        return

    @tasks.loop(minutes=5)
    async def notify_loop(self) -> None:
        try:
            await self.notifier.run()
        except Exception:
            log.exception("Trailer check failed.")

    @notify_loop.before_loop
    async def _before_notify_loop(self) -> None:
        await self.bot.wait_until_ready()

    async def _lookup(self, ctx: commands.Context, kind: str, query: str) -> None:
        if not await self.tmdb.key():
            return await ctx.send(NO_KEY)

        async with ctx.typing():
            match = ID_QUERY.fullmatch(query.strip())
            if match:
                ids = [int(match.group(1))]
            else:
                found = await self.tmdb.search(
                    kind, query, bool(getattr(ctx.channel, "nsfw", False))
                )
                ids = [item["id"] for item in found[:MAX_RESULTS]]
            if not ids:
                return await ctx.send(f"No results found for `{query}`.")
            fetched = await asyncio.gather(*(self.tmdb.details(kind, i) for i in ids))

        items = [d for d in fetched if d]
        if not items:
            return await ctx.send("TMDB did not answer. Please try again later.")

        pages = [build_person_page(d) if kind == PERSON else build_page(kind, d) for d in items]
        if len(pages) == 1:
            return await ctx.send(view=single_view(pages[0]))

        view = SelectPaginator(
            pages,
            [person_label(d) if kind == PERSON else label(kind, d) for d in items],
            ctx,
            placeholder=f"Choose a result ({len(items)} found)",
            timeout=180,
            option_emojis=[EMOJI[kind]] * len(items),
        )
        view.message = await ctx.send(view=view)

    async def _suggest(
        self, interaction: discord.Interaction, current: str, kind: str
    ) -> list[app_commands.Choice[str]]:
        if not current.strip():
            return []
        found = await self.tmdb.search(
            kind, current, bool(getattr(interaction.channel, "nsfw", False))
        )
        return [
            app_commands.Choice(
                name=f"{EMOJI[kind]} {person_label(item) if kind == PERSON else label(kind, item)}"[
                    :100
                ],
                value=f"tmdb:{item['id']}",
            )
            for item in found[:MAX_RESULTS]
        ]

    @commands.hybrid_command(aliases=["movies"])
    @app_commands.describe(query="The movie you want to search for.")
    async def movie(self, ctx: commands.Context, *, query: str) -> None:
        """Search for a movie.

        **Examples**
        - `[p]movie the dark knight`
        - `[p]movie the lord of the rings`
        """
        await self._lookup(ctx, MOVIE, query)

    @movie.autocomplete("query")
    async def _movie_suggest(self, interaction: discord.Interaction, current: str):
        return await self._suggest(interaction, current, MOVIE)

    @commands.hybrid_command(aliases=["tv"])
    @app_commands.describe(query="The series you want to search for.")
    async def tvshow(self, ctx: commands.Context, *, query: str) -> None:
        """Search for a TV show.

        **Examples**
        - `[p]tvshow the office`
        - `[p]tv game of thrones`
        """
        await self._lookup(ctx, TV, query)

    @tvshow.autocomplete("query")
    async def _tv_suggest(self, interaction: discord.Interaction, current: str):
        return await self._suggest(interaction, current, TV)

    @commands.hybrid_command(aliases=["actors", "person", "people"])
    @app_commands.describe(query="The actor or person you want to search for.")
    async def actor(self, ctx: commands.Context, *, query: str) -> None:
        """Search for an actor or other film and TV person.

        **Examples**
        - `[p]actor keanu reeves`
        - `[p]actor christopher nolan`
        """
        await self._lookup(ctx, PERSON, query)

    @actor.autocomplete("query")
    async def _actor_suggest(self, interaction: discord.Interaction, current: str):
        return await self._suggest(interaction, current, PERSON)

    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    @commands.group(invoke_without_command=True)
    async def tmdbset(self, ctx: commands.Context) -> None:
        """Set up trailer notifications. Without a subcommand, opens the settings panel."""
        await StudioPanel(self, ctx).start(ctx)

    @tmdbset.command(name="studios", aliases=["settings", "list"])
    async def tmdbset_studios(self, ctx: commands.Context) -> None:
        """Open the panel to pick which studios to follow."""
        await StudioPanel(self, ctx).start(ctx)

    @tmdbset.command(name="channel")
    async def tmdbset_channel(
        self, ctx: commands.Context, channel: discord.TextChannel | None = None
    ) -> None:
        """Set the channel for trailer notifications. Leave empty to turn them off."""
        if channel is None:
            await self.config.guild(ctx.guild).notification_channel.set(None)
            return await ctx.send("Trailer notifications are turned off.")
        if not channel.permissions_for(ctx.me).send_messages:
            return await ctx.send(f"I can't send messages in {channel.mention}.")
        await self.config.guild(ctx.guild).notification_channel.set(channel.id)
        await ctx.send(
            f"Trailers will be posted in {channel.mention}. "
            f"Pick studios with `{ctx.clean_prefix}tmdbset`."
        )

    @tmdbset.command(name="role")
    async def tmdbset_role(self, ctx: commands.Context, role: discord.Role | None = None) -> None:
        """Set the role to ping for new trailers. Leave empty to stop pinging."""
        if role is None:
            await self.config.guild(ctx.guild).ping_role.set(None)
            return await ctx.send("Trailers will no longer ping a role.")
        if role.is_default():
            return await ctx.send("I won't ping `@everyone`.")
        if role >= ctx.guild.me.top_role:
            return await ctx.send("That role is higher than my highest role.")
        await self.config.guild(ctx.guild).ping_role.set(role.id)
        await ctx.send(
            f"New trailers will ping {role.mention}.",
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @tmdbset.command(name="webhook")
    async def tmdbset_webhook(self, ctx: commands.Context, enabled: bool) -> None:
        """Turn webhooks on or off for trailer notifications."""
        if enabled and not ctx.guild.me.guild_permissions.manage_webhooks:
            return await ctx.send("I need the **Manage Webhooks** permission first.")
        await self.config.guild(ctx.guild).use_webhook.set(enabled)
        await ctx.send(f"Webhooks are now {'on' if enabled else 'off'}.")

    @commands.is_owner()
    @tmdbset.command(name="creds")
    async def tmdbset_creds(self, ctx: commands.Context) -> None:
        """How to set the TMDB API key."""
        await ctx.send(view=KeyPanel(self.bot, ctx.clean_prefix))
