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
import emoji
from redbot.core import commands
from redbot.core.bot import Red


IMAGE_TYPES: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PRIZE = 200
MAX_WINNERS = 20
MAX_ROLES = 25
ROLE = re.compile(r"<@&(\d{17,20})>|(\d{17,20})")
LEVEL = re.compile(r"(?:lvl|level)(\d{1,9})", re.IGNORECASE)
WINNERS = re.compile(r"(\d{1,2})w", re.IGNORECASE)
MESSAGE_ID = re.compile(r"(\d{17,20})>?/?$")


def split_options(guild: discord.Guild, text: str) -> tuple[int, int | None, list[int], str]:
    winners = None
    level = None
    roles: list[int] = []
    text = re.sub(r"(<@&\d{17,20}>)(?=\S)", r"\1 ", text.strip())
    while True:
        first, _, rest = text.partition(" ")
        if not rest:
            break
        if winners is None and (match := WINNERS.fullmatch(first)):
            winners = int(match[1])
        elif level is None and (match := LEVEL.fullmatch(first)):
            level = int(match[1])
        elif match := ROLE.fullmatch(first):
            role = guild.get_role(int(match[1] or match[2]))
            if role is None and match[2]:
                break
            if role is None or role.is_default():
                raise commands.UserFeedbackCheckFailure("I can't find one of those roles.")
            if role.id not in roles:
                roles.append(role.id)
        else:
            break
        text = rest.strip()
    return 1 if winners is None else winners, level, roles, text


def valid_emoji(bot: Red, text: str) -> bool:
    if emoji.is_emoji(text):
        return True
    parsed = discord.PartialEmoji.from_str(text)
    return parsed.id is not None and bot.get_emoji(parsed.id) is not None


def has_role(member: discord.Member, role_ids: list[int]) -> bool:
    return any(member.get_role(role_id) for role_id in role_ids)


def image_problem(attachment: discord.Attachment) -> str | None:
    kind = (attachment.content_type or "").split(";")[0]
    if kind not in IMAGE_TYPES:
        return "That file is not a PNG, JPG, GIF or WEBP image."
    if attachment.size > MAX_IMAGE_BYTES:
        return "That image is too big. It can be up to 8 MB."
    return None


def image_suffix(attachment: discord.Attachment) -> str:
    return IMAGE_TYPES[(attachment.content_type or "").split(";")[0]]


def channel_problem(
    channel: discord.abc.GuildChannel | discord.Thread, *, files: bool = False
) -> str | None:
    perms = channel.permissions_for(channel.guild.me)
    can_send = (
        perms.send_messages_in_threads
        if isinstance(channel, discord.Thread)
        else perms.send_messages
    )
    needed = {
        "View Channel": perms.view_channel,
        "Send Messages": can_send,
        "Attach Files": perms.attach_files or not files,
        "Read Message History": perms.read_message_history,
    }
    missing = [name for name, allowed in needed.items() if not allowed]
    if missing:
        return f"I need these permissions in {channel.mention}: {', '.join(missing)}."
    return None


def mentions(user_ids: list[int]) -> str:
    return ", ".join(f"<@{user_id}>" for user_id in user_ids)


def role_mentions(role_ids: list[int]) -> str:
    return " or ".join(f"<@&{role_id}>" for role_id in role_ids)
