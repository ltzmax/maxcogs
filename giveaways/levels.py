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

import logging

import discord
from redbot.core.bot import Red
from redbot.core.utils.chat_formatting import humanize_number


log = logging.getLogger("red.maxcogs.giveaways.levels")

MAX_LEVEL = 1_000_000_000
NOT_LOADED = "The LevelUp cog isn't loaded on this bot."


def level_text(level: int) -> str:
    return f"level {humanize_number(level)}"


def levelup_loaded(bot: Red) -> bool:
    return bot.get_cog("LevelUp") is not None


def get_level(bot: Red, member: discord.Member) -> int | None:
    cog = bot.get_cog("LevelUp")
    if cog is None:
        return None
    try:
        profile = cog.db.get_conf(member.guild).users.get(member.id)
        return int(profile.level) if profile else 0
    except (AttributeError, TypeError, ValueError):
        log.exception("Could not read a level from LevelUp.")
        return None
