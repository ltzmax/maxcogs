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

from typing import Final

import discord
from redbot.core import Config, commands
from redbot.core.bot import Red

from .commands.admin import AdminCommands
from .commands.user import UserCommands
from .game import CountingGame
from .settings import GUILD_DEFAULTS, USER_DEFAULTS, SettingsManager


class Counting(UserCommands, AdminCommands, commands.Cog):
    """Count from 1 to infinity!"""

    __version__: Final[str] = "4.0.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/Counting.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self.config = Config.get_conf(self, identifier=9008567, force_registration=True)
        self.config.register_guild(**GUILD_DEFAULTS)
        self.config.register_user(**USER_DEFAULTS)
        self.settings = SettingsManager(self.config)
        self.game = CountingGame(self)

    async def cog_load(self) -> None:
        await self.settings.load()
        self.game.start()

    async def cog_unload(self) -> None:
        self.game.stop()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        await self.settings.reset_user(user_id)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        await self.game.on_message(message)

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        await self.game.on_edit(payload)
