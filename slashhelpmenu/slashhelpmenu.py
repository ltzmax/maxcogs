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
from types import SimpleNamespace

import discord
from dcv2nav import LayoutViewPaginator
from red_commons.logging import getLogger
from redbot.core import Config, app_commands, commands
from redbot.core.bot import Red

from .formatters import HEADER, MentionBuilder, collect_commands


log = getLogger("red.maxcogs.slashhelpmenu")

_TEXT_LIMIT = 3800
_SECTIONS_PER_PAGE = 20


class HelpPaginator(LayoutViewPaginator):
    def __init__(self, pages: list, author: discord.abc.User, colour: discord.Colour) -> None:
        self.colour = colour
        super().__init__(pages, SimpleNamespace(author=author), timeout=180)

    def _build_content(self, disabled: bool = False) -> None:
        super()._build_content(disabled)
        for item in self.children:
            if isinstance(item, discord.ui.Container):
                item.accent_colour = self.colour


def _chunk(mentions: list[str], limit: int) -> list[str]:
    parts: list[str] = []
    current = ""
    for mention in mentions:
        candidate = f"{current} {mention}" if current else mention
        if len(candidate) > limit and current:
            parts.append(current)
            current = mention
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


class SlashHelpMenu(commands.Cog):
    """
    A simple help menu that shows all available slash commands grouped by their cog names.

    This is a slash command version of the default help command. It will not show context menu commands.
    """

    __version__ = "2.0.0"
    __author__ = "MAX"
    __docs__ = "https://github.com/ltzmax/maxcogs/blob/master/docs/SlashHelpMenu.md"

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=987638, force_registration=True)
        self.config.register_global(eph=False)

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        """No user data to delete."""

    @commands.group()
    @commands.is_owner()
    async def slashhelpset(self, ctx: commands.Context) -> None:
        """Settings for the slash help menu."""
        if ctx.invoked_subcommand is None:
            eph = await self.config.eph()
            view = discord.ui.LayoutView()
            view.add_item(
                discord.ui.Container(
                    discord.ui.TextDisplay(
                        f"## SlashHelpMenu Settings\n**Ephemeral messages:** {eph}"
                    ),
                    accent_colour=await ctx.embed_colour(),
                )
            )
            await ctx.send(view=view)

    @slashhelpset.command()
    async def toggle(self, ctx: commands.Context, toggle: bool) -> None:
        """Whether the help menu should be sent as an ephemeral message."""
        await self.config.eph.set(toggle)
        await ctx.send(f"Set ephemeral to {toggle}.")

    async def _build_pages(self, interaction: discord.Interaction) -> list[list]:
        tree_commands = list(self.bot.tree.get_commands())
        if interaction.guild is not None:
            tree_commands += self.bot.tree.get_commands(guild=interaction.guild)
        cog_commands = collect_commands(tree_commands)
        if not cog_commands:
            return []

        builder = await MentionBuilder.create(self.bot, interaction)
        sections: list[str] = []
        for cog_name, cmds in sorted(cog_commands.items(), key=lambda item: item[0].casefold()):
            mentions = [
                await builder.mention(name, cmd) for name, cmd in sorted(cmds, key=lambda c: c[0])
            ]
            room = _TEXT_LIMIT - len(HEADER) - len(cog_name) - 20
            parts = _chunk(mentions, room)
            for i, part in enumerate(parts, 1):
                title = f"{cog_name} (Part {i})" if len(parts) > 1 else cog_name
                sections.append(f"**{title}**\n{part}")

        pages: list[list] = []
        current: list[str] = []
        chars = len(HEADER)
        for section in sections:
            if current and (
                len(current) >= _SECTIONS_PER_PAGE or chars + len(section) > _TEXT_LIMIT
            ):
                pages.append(current)
                current, chars = [], len(HEADER)
            current.append(section)
            chars += len(section)
        if current:
            pages.append(current)

        return [
            [
                discord.ui.TextDisplay(HEADER),
                discord.ui.Separator(),
                *[discord.ui.TextDisplay(section) for section in page],
            ]
            for page in pages
        ]

    @app_commands.command(name="help", description="Shows all available slash commands.")
    async def help_command(self, interaction: discord.Interaction) -> None:
        eph = await self.config.eph()
        await interaction.response.defer(ephemeral=eph, thinking=True)
        try:
            pages = await self._build_pages(interaction)
            if not pages:
                await interaction.followup.send("No slash commands available to you.")
                return
            colour = await self.bot.get_embed_colour(interaction.channel)
            if len(pages) == 1:
                view = discord.ui.LayoutView()
                view.add_item(discord.ui.Container(*pages[0], accent_colour=colour))
                await interaction.followup.send(view=view)
                return
            view = HelpPaginator(pages, interaction.user, colour)
            view.message = await interaction.followup.send(view=view, wait=True)
        except Exception:
            log.exception("Unhandled error in /help command")
            with contextlib.suppress(discord.HTTPException):
                await interaction.followup.send(
                    "Something went wrong while generating the help menu."
                )
