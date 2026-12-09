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

import re

import discord


MAX_NUMBER_LENGTH = 18
MIN_DURATION = 60
MAX_DURATION = 30 * 86400
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_number(text: str) -> int | None:
    text = text.strip()
    if text.isascii() and text.isdigit() and len(text) <= MAX_NUMBER_LENGTH:
        return int(text)
    return None


def parse_ints(text: str) -> list[int]:
    parts = [part for part in re.split(r"[\s,;]+", text.strip()) if part]
    if not parts or not all(part.isascii() and part.isdigit() for part in parts):
        raise ValueError("Enter whole numbers separated by spaces or commas.")
    return [int(part) for part in parts]


def parse_duration(text: str) -> int:
    match = re.fullmatch(r"(\d+)\s*([smhd])", text.strip().lower())
    if not match:
        raise ValueError("Use a number followed by `s`, `m`, `h` or `d`, like `30m`.")
    seconds = int(match[1]) * UNITS[match[2]]
    if not MIN_DURATION <= seconds <= MAX_DURATION:
        raise ValueError("The duration must be between 1 minute and 30 days.")
    return seconds


def compact_duration(seconds: int) -> str:
    for unit in ("d", "h", "m"):
        size = UNITS[unit]
        if seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def channel_problem(channel: discord.abc.GuildChannel, me: discord.Member) -> str | None:
    perms = channel.permissions_for(me)
    if perms.view_channel and perms.send_messages and perms.manage_messages:
        return None
    return f"I need View Channel, Send Messages and Manage Messages in {channel.mention}."


async def check_reaction(message: discord.Message, emoji: str) -> bool:
    try:
        await message.add_reaction(emoji)
        await message.remove_reaction(emoji, message.guild.me)
    except (discord.HTTPException, TypeError):
        return False
    return True
